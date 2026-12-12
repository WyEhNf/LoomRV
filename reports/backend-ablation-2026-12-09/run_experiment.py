"""Ordered Tier3 backend ablation. Freeze files, archive raw results, and support resuming."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ARCHIVE = Path(__file__).resolve().parent
REPO = ARCHIVE.parents[1]
SCRATCH = Path("F:/CPU2026CourseRuns/backend-ablation-2026-12-09")
SOURCE = ARCHIVE / "snapshot"
KIT = REPO / ".deps/oss-cad-suite-install/oss-cad-suite"
VL = KIT / "bin/verilator_bin.exe"
HOST = Path("F:/CPU2026CourseTools/win54fc150")
YOSYS = HOST / "yosys/bin/yosys.exe"
ABC = HOST / "yosys/bin/yosys-abc.exe"
STA = HOST / "opensta/bin/sta.exe"
LIB = HOST / "asap7/lib"
RUNTIME = Path("F:/c26/msys64/mingw64/bin")
PERF = ("median", "multiply", "qsort", "rsort", "towers", "vvadd")
SMOKE = ("add_to_100", "array_test1", "gcd", "manyarguments", "statement_test", "hanoi")
ALL_CORRECTNESS = tuple(p.name[12:] for p in sorted((REPO/"testcases").glob("correctness_*")) if p.name!="correctness_pi")
DIRECTED = dict(rename=43,branch=13,wrap=13,wrong_store=15,jalr=104,bytes=0x4433CCAA,
                lh=0xFFFFCCAA,lhu=0xCCAA,mdus=40,longchain=105)
COUNTERS = """cycles instret perf_frontend_empty_cycles perf_backend_stall_cycles
perf_no_commit_cycles perf_commit_active_cycles perf_issue_count perf_rob_full_cycles
perf_rs_full_cycles perf_lsq_full_cycles perf_branch_pending_cycles perf_mdu_busy_cycles
perf_d_misses perf_d_stalls""".split()

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")
    temp.replace(path)

def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()

def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")

def git(*arguments):
    return subprocess.check_output(["git", *arguments], cwd=REPO, text=True, encoding="utf-8", errors="replace").strip()

def freeze():
    manifest = ARCHIVE / "manifest.json"
    if manifest.exists():
        saved = read(manifest)
        assert all(sha(SOURCE/rel)==digest for rel,digest in saved["source_sha256"].items()), "Snapshot changed"
        assert sha(ARCHIVE/"matrix.json")==saved["matrix_sha256"], "Matrix changed"
        return
    SOURCE.mkdir()
    for subdir in ("rtl", "verilog", "scripts"):
        shutil.copytree(REPO/subdir, SOURCE/subdir, ignore=shutil.ignore_patterns("__pycache__",".gitkeep"))
    for name in ("rv32im_defs.vh",):
        if (REPO/name).is_file():
            shutil.copyfile(REPO/name, SOURCE/name)
    for name in ["perf_"+n for n in PERF]+["correctness_"+n for n in ALL_CORRECTNESS]+["correctness_pi"]:
        dst = SOURCE/"testcases"/name
        dst.mkdir(parents=True)
        for file in ("program.data","expected.txt","metrics.json"):
            shutil.copyfile(REPO/"testcases"/name/file,dst/file)
    for name, expected in DIRECTED.items():
        dst = SOURCE/"directed"/name
        dst.mkdir(parents=True)
        shutil.copyfile(REPO/"build/textbook/alignment"/(name+".bin"),dst/"program.bin")
        (dst/"expected.txt").write_text(str(expected))
    for filename in ("examples.py","cross.py"):
        shutil.copyfile(REPO/"build/textbook/alignment"/filename, SOURCE/"directed"/filename)
    shutil.copyfile(REPO/"configs/tier3.json", SOURCE/"tier3.json")
    tools = {str(p):sha(p) for p in (VL,YOSYS,ABC,STA,*sorted(LIB.glob("*.lib")))}
    save(manifest, {"started_at":stamp(),"git_head":git("rev-parse","HEAD"),
        "testcases_commit":git("-C","testcases","rev-parse","HEAD"),
        "working_tree_scope":git("status","--short","--","rtl","verilog","scripts","configs"),
        "source_sha256":{p.relative_to(SOURCE).as_posix():sha(p) for p in sorted(SOURCE.rglob("*")) if p.is_file()},
        "tool_sha256":tools,"matrix_sha256":sha(ARCHIVE/"matrix.json"),"memory_latency_cycles":10,
        "abc_clock_target_ns":1.0,"abc_driving_cell":"INVx1_ASAP7_75t_R","abc_output_load_ff":5.0})
    print("frozen",stamp(),flush=True)

def top_text(overrides):
    path = SOURCE/"rtl/course/student_top.v"
    content = path.read_text(encoding="utf-8")
    for key,value in overrides.items():
        content,count = re.subn(r"(\bparameter integer [^\n]*?\b"+key+r"\s*=\s*)\d+\b",
            lambda match:match[1]+str(value),content)
        if count!=1:
            raise ValueError(f"Expected one top parameter {key}; got {count}")
    return content

def simulate_copy(variant, target):
    target.mkdir(parents=True,exist_ok=True)
    core = (SOURCE/"rtl/cpu_core.v").read_text(encoding="utf-8")
    for signal in COUNTERS:
        core,count = re.subn(r"(\b"+signal+r")(?=[ \t]*[,;])", r"\1 /*verilator public_flat_rd*/", core, count=1)
        if count!=1:
            raise RuntimeError(f"Missing performance signal {signal}")
    (target/"cpu_core.v").write_text(core,encoding="utf-8")
    (target/"student_top.v").write_text(top_text(variant["overrides"]),encoding="utf-8")
    for item in ("cpu_core.v","student_top.v"):
        shutil.copyfile(target/item,ARCHIVE/"raw"/variant["id"]/("sim-"+item))
    fields = "".join(f'            << ",\\"{key}\\":" << +top.rootp->student_top__DOT__core__DOT__{key}\n'
                     for key in COUNTERS)
    driver = (SOURCE/"scripts/sim.cpp").read_text(encoding="utf-8")
    driver = driver.replace('#include "Vstudent_top.h"', '#include "Vstudent_top.h"\n#include "Vstudent_top___024root.h"')
    driver = driver.replace("        top.final();", '        std::cerr << "COUNTERS {\\"external_cycles\\":" << memory.cycle\n'
                            +fields+'            << "}\\n";\n        top.final();')
    (target/"sim_observed.cpp").write_text(driver,encoding="utf-8")
    if not (ARCHIVE/"observer.cpp").exists():
        shutil.copyfile(target/"sim_observed.cpp",ARCHIVE/"observer.cpp")
    sources = []
    for line in (SOURCE/"verilog/filelist.f").read_text().splitlines():
        line = line.split("#",1)[0].strip()
        if line:
            source = (SOURCE/"verilog"/line).resolve()
            if source.name in ("student_top.v","cpu_core.v"):
                source = target/source.name
            sources.append(str(source))
    return sources+[str(SOURCE/"scripts/ram/sram_fakeram.sv"),str(target/"sim_observed.cpp")]

def capture(command, cwd, out, env=None, timeout=None):
    started = stamp()
    t = time.monotonic()
    try:
        with out.open("wb") as stream:
            result = subprocess.run(command,cwd=cwd,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=timeout)
        status = result.returncode
    except subprocess.TimeoutExpired:
        status = "TIMEOUT"
    return dict(command=command,cwd=str(cwd),start=started,end=stamp(),elapsed_s=round(time.monotonic()-t,3),exit_code=status)

def build(variant, raw, scratch):
    objects = scratch/"obj"
    inputs = simulate_copy(variant,scratch/"sim_source")
    env = os.environ.copy()
    env["VERILATOR_ROOT"] = str(KIT/"share/verilator")
    env["PATH"] = os.pathsep.join([str(KIT/"bin"),str(KIT/"lib"),env["PATH"],"C:/Git/usr/bin"])
    command=[str(VL),"--cc","--exe","--build","--trace","--trace-depth","1","--assert","-Wno-fatal",
             "-I"+str(SOURCE/"rtl"),"-I"+str(SOURCE),"--top-module","student_top","--Mdir",str(objects),
             "--output-split","16000","--output-split-cfuncs","400","-o","sim_course","-j","8",
             "-CFLAGS","-std=c++17 -DVL_TIME_CONTEXT","-MAKEFLAGS","SHELL=C:/Git/usr/bin/sh.exe OPT_FAST=-O0 OPT_SLOW=-O0",*inputs]
    state = capture(command,SOURCE,raw/"build.log",env,480)
    binary=objects/"sim_course.exe"
    if state["exit_code"]==0:
        if not binary.is_file(): raise FileNotFoundError(binary)
        state["sim_sha256"]=sha(binary)
    save(raw/"build.json",state)
    return binary,state["exit_code"]

def run_case(binary, raw, case, group):
    src = SOURCE/("directed" if group=="directed" else "testcases")/case
    input_file = src/("program.bin" if group=="directed" else "program.data")
    expected = int((src/"expected.txt").read_text().strip()) % (2**32)
    dynamic = read(src/"metrics.json")["dynamic_instructions"] if group=="perf" else None
    limit = (1_000_000_000 if case=="correctness_pi" else 10_000_000)
    command = [str(binary),str(input_file),str(expected),str(limit),"10"]
    log=raw/(case+".log")
    ret = capture(command,SOURCE,log,timeout=330 if case!="correctness_pi" else 3600)
    message=log.read_text(encoding="utf-8",errors="replace")
    match=re.search(r"(?m)^PASS cycles=(\d+) result=(\d+) expected=(\d+)", message)
    stats=re.search(r"(?m)^COUNTERS (\{.+\})",message)
    count=json.loads(stats[1]) if stats else {}
    passed=(ret["exit_code"]==0 and match is not None and int(match[2])==int(match[3])==expected
            and count.get("external_cycles")==int(match[1])==count.get("cycles"))
    cycles=int(match[1]) if passed else None
    row={**ret,"case":case,"group":group,"expected":expected,"pass":passed,"cycles":cycles,
         "dynamic_instructions":dynamic,"ipc":dynamic/cycles if dynamic and cycles else None,
         "counters":count,"log":log.name}
    save(raw/(case+".json"),row)
    return row

def simulate(variant):
    key=variant["id"]
    raw=ARCHIVE/"raw"/key
    if (raw/"result.json").exists(): return
    raw.mkdir(parents=True,exist_ok=True)
    save(raw/"profile.json",variant)
    start=stamp()
    print("SIM START",key,start,flush=True)
    try:
        executable = SCRATCH/"v2"/key/"obj/sim_course.exe"
        record = raw/"build.json"
        if record.exists() and executable.exists() and read(record).get("sim_sha256")==sha(executable):
            code=0
        else:
            executable,code=build(variant,raw,SCRATCH/"v2"/key)
        if code!=0:
            save(raw/"result.json",{**variant,"status":"BUILD_FAILED","started_at":start,"exit_code":code})
            print("BUILD FAILED",key,code,flush=True)
            return
        suite = SMOKE
        jobs=[("correctness_"+n,"correctness") for n in suite]+[(n,"directed") for n in DIRECTED]+[("perf_"+n,"perf") for n in PERF]
        def run_or_use(item):
            record=raw/(item[0]+".json")
            if record.is_file() and read(record).get("pass",False):
                return read(record)
            return run_case(executable,raw,*item)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(run_or_use,jobs))
        perfs=[row for row in results if row["group"]=="perf"]
        functional_pass=all(r["pass"] for r in results if r["group"]!="perf")
        geomean=math.exp(sum(math.log(r["ipc"]) for r in perfs)/len(perfs)) if functional_pass and all(r["pass"] for r in perfs) else None
        save(raw/"result.json",{**variant,"status":"PASS" if geomean is not None else "TEST_FAILED",
            "started_at":start,"finished_at":stamp(),"cases":results,"geomean_ipc":geomean})
        print("SIM END",key,geomean,sum(r["pass"] for r in results),"/",len(results),flush=True)
    except Exception as error:
        save(raw/"result.json",{**variant,"status":"HARNESS_FAILED","error":repr(error),"started_at":start})
        print("HARNESS FAILED",key,repr(error),flush=True)

def synthesize(variant):
    key=variant["id"]
    raw=ARCHIVE/"raw"/key/"ppa"
    if (raw/"result.json").exists(): return
    raw.mkdir(parents=True,exist_ok=True)
    claim=raw/"running.json"
    try:
        with claim.open("x",encoding="utf-8") as stream:
            json.dump({"pid":os.getpid(),"started_at":stamp()},stream)
    except FileExistsError:
        print("PPA already active",key,flush=True)
        return
    try:
        synthesize_claimed(variant, raw)
    finally:
        claim.unlink(missing_ok=True)

def synthesize_claimed(variant, raw):
    key=variant["id"]
    scratch=SCRATCH/"s"/key
    source=scratch/"source"
    source.mkdir(parents=True,exist_ok=True)
    for directory in ("rtl","verilog","scripts"):
        shutil.copytree(SOURCE/directory,source/directory,dirs_exist_ok=True)
    if (SOURCE/"rv32im_defs.vh").is_file():
        shutil.copyfile(SOURCE/"rv32im_defs.vh", source/"rv32im_defs.vh")
    (source/"rtl/course/student_top.v").write_text(top_text(variant["overrides"]),encoding="utf-8")
    env=os.environ.copy()
    env["PATH"]=os.pathsep.join([str(RUNTIME),"F:/c26/msys64/usr/bin",env["PATH"]])
    out=scratch/"synth"
    command=[sys.executable,str(source/"scripts/synth.py"),"--filelist","verilog/filelist.f",
             "--out",str(out),"--mode","opt","--clock-period","1.0","--appimage","",
             "--yosys",str(YOSYS),"--abc",str(ABC),"--sta",str(STA),"--asap7-lib",str(LIB)]
    print("PPA START",key,stamp(),flush=True)
    state=capture(command,source,raw/"console.log",env,2700)
    stage=out/"opt"
    for path in sorted(stage.glob("*")):
        if path.is_file() and path.suffix in (".log",".ys",".constr",".rpt",".txt",".sdc",".tcl",".json") and path.name not in ("design.json","elaborated.json"):
            shutil.copyfile(path,raw/path.name)
    if state["exit_code"]==0:
        report=read(raw/"report.json")
        state.update(area_um2=report["area"]["area_um2"],fmax_mhz=report["timing"]["estimated_fmax_mhz"],
                     minimum_period_ns=report["timing"]["minimum_period_ns"],tools=report["tools"],
                     mapped_netlist_sha256=sha(stage/"mapped.v"))
    save(raw/"result.json",state)
    print("PPA END",key,state.get("area_um2"),state.get("fmax_mhz"),state["exit_code"],flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("freeze","sim","ppa"))
    parser.add_argument("ids",nargs="*")
    args=parser.parse_args()
    freeze()
    if args.phase=="freeze": return
    matrix=read(ARCHIVE/"matrix.json")
    selected=[row for row in matrix if not args.ids or row["id"] in args.ids]
    if args.ids and len(selected)!=len(set(args.ids)): raise ValueError(args.ids)
    for row in selected:
        (simulate if args.phase=="sim" else synthesize)(row)

if __name__=="__main__":
    main()

