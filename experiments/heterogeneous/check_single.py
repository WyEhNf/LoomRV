"""Run original single-core course memory/exit protocol against the cluster model archive."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import shutil
import time
from build_model import ROOT, HERE, KIT, EVIDENCE, DEFAULT_BUILD, setup, save, sha

def link_direct(name, scratch):
    out=scratch/name
    env,_=setup()
    src=(ROOT/"scripts/sim.cpp").read_text()
    src=src.replace('#include "Vstudent_top.h"',f'#include "V{name}.h"\nusing Vstudent_top=V{name};')
    src=src.replace("VerilatedVcdC trace;",'if(argc==6) throw std::runtime_error("This build does not capture VCD");')
    src=src[:src.index("        if (argc == 6) {")]+src[src.index("        auto tick = "):]
    src=re.sub(r"^\s*if \(argc == 6\) trace\.(?:dump|close)\(.*?\);\s*$","",src,flags=re.M)
    # The bundled MinGW Verilator expects the legacy symbol at model time zero.
    # All nonzero times are advanced on the explicit context by the course driver.
    (out/"solo.cpp").write_text(src+"\ndouble sc_time_stamp() {return 0.0;}\n")
    import json
    meta=out/"solo-link.json";exe=out/"solo.exe"
    link_inputs={f.name:sha(f) for f in (out/"solo.cpp",out/f"V{name}__ALL.a",out/"verilated.o",out/"verilated_threads.o",out/f"V{name}.h")}
    if meta.exists() and exe.exists():
        old=json.loads(meta.read_text())
        if old.get("inputs")==link_inputs and old.get("exe_sha256")==sha(exe):return exe
    inc=KIT/"share/verilator/include"
    cmd=[shutil.which("g++"),"-std=c++20","-O2","-DVL_TIME_CONTEXT","-I"+str(inc),"-I"+str(inc/"vltstd"),"-I"+str(out),str(out/"solo.cpp"),str(out/f"V{name}__ALL.a"),str(out/"verilated.o"),str(out/"verilated_threads.o"),"-pthread","-o",str(out/"solo.exe")]
    subprocess.run(cmd,env=env,check=True)
    save(meta,{"inputs":link_inputs,"exe_sha256":sha(exe),"command":cmd})
    return out/"solo.exe"

def run_case(a):
    model,exe,case=a
    record=EVIDENCE/"solo"/model/(case.name+".json")
    image=case/"program.data"
    expected=int((case/"expected.txt").read_text().strip())
    ident={"exe_sha256":sha(exe),"image_sha256":sha(image),"expected":expected,"latency":10}
    if record.exists():
        old=json.loads(record.read_text())
        if old.get("pass") and all(old.get(k)==v for k,v in ident.items()):
            return
    start=time.perf_counter()
    proc=subprocess.run([str(exe),str(image),str(expected),"1000000000","10"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    match=re.search(r"PASS cycles=(\d+) result=(\d+)",proc.stdout)
    ok=proc.returncode==0 and match is not None and int(match[2])==expected
    save(record,{**ident,"case":case.name,"profile":model,"pass":ok,"cycles":int(match[1]) if match else None,"elapsed_s":round(time.perf_counter()-start,3),"log":proc.stdout.strip()})
    print(model,case.name,ok,match[1] if match else proc.stdout[:100],flush=True)

if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--models",nargs="+",default=["Big","Little"])
    a.add_argument("--jobs",type=int,default=3)
    a.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    a.add_argument("--patterns",nargs="+",default=["perf_*","correctness_*"])
    opt=a.parse_args()
    cases=sorted({p for pattern in opt.patterns for p in (ROOT/"testcases").glob(pattern) if (p/"program.data").exists()},key=lambda p:(p.name=="correctness_pi",not p.name.startswith("perf"),p.name))
    exes={m:link_direct(m,opt.scratch) for m in opt.models}
    with ThreadPoolExecutor(max_workers=opt.jobs) as pool:
        list(pool.map(run_case,[(m,exes[m],c) for c in cases for m in opt.models]))
