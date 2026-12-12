"""Compile a single parameter specialization for use by the multi-core RTL testbench.

Build each distinct core once. Multiple model instances have independent registers
and caches. The simulator and the synthesized top must use identical overrides.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KIT = ROOT / ".deps/oss-cad-suite-install/oss-cad-suite"
DEFAULT_BUILD = Path(os.environ.get("VERILOGCPU_HET_BUILD", "F:/CPU2026CourseRuns/heterogeneous-20261212" if os.name == "nt" else str(ROOT/"build/heterogeneous")))
EVIDENCE = ROOT / "reports/heterogeneous"


def sha(p):
    digest=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            digest.update(block)
    return digest.hexdigest()


def save(p, data):
    from tempfile import NamedTemporaryFile
    p.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w",encoding="utf8",dir=p.parent,prefix=p.name+".",suffix=".tmp",delete=False) as f:
        json.dump(data,f,indent=2,ensure_ascii=False);f.write("\n");tmp=Path(f.name)
    try:tmp.replace(p)
    finally:tmp.unlink(missing_ok=True)


def profile(name):
    choices = json.loads((HERE/"profiles.json").read_text())
    inherit = choices[name]["tier"]
    return {**json.loads((ROOT/f"configs/tier{inherit}.json").read_text())["parameters"], **choices[name]["overrides"]}


def inputs():
    listing = ROOT/"verilog/filelist.f"
    files = [(listing.parent/line.split("#")[0].strip()).resolve() for line in listing.read_text().splitlines() if line.split("#")[0].strip()]
    return files + [ROOT/"scripts/ram/sram_fakeram.sv"]


def setup():
    env=os.environ.copy()
    if os.name == "nt":
        vl=KIT/"bin/verilator_bin.exe"
        env["VERILATOR_ROOT"]=str(KIT/"share/verilator")
        env["PATH"]=os.pathsep.join([str(KIT/"bin"),str(KIT/"lib"),env["PATH"],"C:/Git/usr/bin"])
        temp=DEFAULT_BUILD/"tool-tmp";temp.mkdir(parents=True,exist_ok=True)
        for key in ("TEMP","TMP","TMPDIR"):env[key]=temp.as_posix()
    else:
        vl=shutil.which("verilator")
    return env,str(vl)


def build(name, scratch, jobs, opt):
    env,vl = setup()
    out=scratch/name
    out.mkdir(parents=True,exist_ok=True)
    prefix="V"+name
    overrides=profile(name)
    files=inputs()
    tracked=set(files)|set((ROOT/"rtl").rglob("*.vh"))|{ROOT/"rv32im_defs.vh",ROOT/"verilog/filelist.f"}
    fingerprint={str(p.relative_to(ROOT).as_posix()):sha(p) for p in sorted(tracked)}
    cmd=[vl,"--cc","--assert","-Wno-fatal","+define+CPU2026_WORD_SIM",
         "--unroll-count","1024","--unroll-stmts","1000000",
         "--output-split","10000","--output-split-cfuncs","400",
         "--prefix",prefix,"--top-module","student_top","--Mdir",str(out),
         "-I"+str(ROOT/"rtl"),"-I"+str(ROOT),*[f"-G{k}={v}" for k,v in overrides.items()],*[str(p) for p in files]]
    make=[shutil.which("make"),"-f",prefix+".mk","-j"+str(jobs),"OPT_FAST="+opt,"OPT_SLOW=-O0",prefix+"__ALL.a","verilated.o","verilated_threads.o"]
    if os.name=="nt":
        make.insert(1,"SHELL=C:/Git/usr/bin/sh.exe")
    record={"profile":name,"parameters":overrides,"rtl_sha256":fingerprint,"started":time.time(),"verilator":subprocess.check_output([vl,"--version"],env=env,text=True).strip(),"commands":[cmd,make]}
    log=out/"build.log"
    with log.open("w") as f:
        for c,d in [(cmd,ROOT),(make,out)]:
            p=subprocess.run(c,cwd=d,env=env,stdout=f,stderr=subprocess.STDOUT)
            if p.returncode:
                record.update(exit_code=p.returncode,log=str(log))
                save(EVIDENCE/f"build-{name}.json",record)
                raise RuntimeError(f"{name} failed ({p.returncode}), see {log}")
    record.update(exit_code=0,elapsed_s=round(time.time()-record["started"],2),archive_hash=sha(out/(prefix+"__ALL.a")))
    save(EVIDENCE/f"build-{name}.json",record)
    print(f"Built {name} in {record['elapsed_s']} s.",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("profile")
    parser.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    parser.add_argument("--jobs",type=int,default=4)
    parser.add_argument("--opt",default="-O2")
    args=parser.parse_args()
    build(args.profile,args.scratch,args.jobs,args.opt)
