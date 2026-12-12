"""Measure complete DUTs with the course opt mapping and STA, using isolated sources."""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from build_model import DEFAULT_BUILD, EVIDENCE, HERE, ROOT, inputs, profile, save, sha
import json

def specialize(text, params):
    # Use Verilog elaboration to apply overrides, including options declared by
    # includes. Never try to regex-edit individual default expressions.
    top=text.replace("module student_top #(", "module hetero_cpu_tile #(",1)
    start=top.index("    input wire clock, reset")
    end=top.index(");",start)
    ports=top[start:end]
    bindings=",\n".join(f".{k}({v})" for k,v in params.items())
    return top+"\nmodule student_top(\n"+ports+");\nhetero_cpu_tile #("+bindings+") tile(.*);\nendmodule\n"

def measure(key,base,generated=None):
    scratch=base/"physical"/key
    src=scratch/"source"
    src.mkdir(parents=True,exist_ok=True)
    for dirname in ["scripts","rtl","verilog"]:
        shutil.copytree(ROOT/dirname,src/dirname,dirs_exist_ok=True,ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT/"rv32im_defs.vh",src/"rv32im_defs.vh")
    tile=src/"rtl/course/student_top.v"
    if generated is None:
        tile.write_text(specialize(tile.read_text(),profile(key)))
    else:
        tile.write_text(tile.read_text().replace("module student_top #(","module hetero_cpu_tile #(",1))
        for fn in ["cluster_fabric.sv","cluster_sequencer.sv","cluster_top.sv"]:
            shutil.copyfile((generated if (generated/fn).exists() else HERE)/fn,src/"verilog"/fn)
        if (generated/"cpu_core.v").exists():
            shutil.copyfile(generated/"cpu_core.v",src/"rtl/cpu_core.v")
        with (src/"verilog/filelist.f").open("a") as f: f.write("\ncluster_fabric.sv\ncluster_sequencer.sv\ncluster_top.sv\n")
    host=Path("F:/CPU2026CourseTools/win54fc150")
    env=os.environ.copy()
    env["PATH"]=os.pathsep.join(["F:/c26/msys64/mingw64/bin","F:/c26/msys64/usr/bin",env["PATH"]])
    cmd=[sys.executable,str(src/"scripts/synth.py"),"--filelist","verilog/filelist.f","--out",str(scratch/"synth"),"--mode","opt","--clock-period","1.0","--appimage","","--yosys",str(host/"yosys/bin/yosys.exe"),"--abc",str(host/"yosys/bin/yosys-abc.exe"),"--sta",str(host/"opensta/bin/sta.exe"),"--asap7-lib",str(host/"asap7/lib")]
    dst=EVIDENCE/"ppa"/key
    dst.mkdir(parents=True,exist_ok=True)
    started=time.time()
    sources={str(p.relative_to(src).as_posix()):sha(p) for p in sorted(src.rglob("*")) if p.is_file() and p.suffix in [".v",".sv",".vh",".f",".tcl",".py"]}
    save(dst/"input.json",{"sources":sources,"command":cmd,"started":started})
    with (scratch/"console.log").open("w") as f: proc=subprocess.run(cmd,cwd=src,env=env,stdout=f,stderr=subprocess.STDOUT)
    stage=scratch/"synth/opt"
    summary={"exit_code":proc.returncode,"elapsed_s":time.time()-started,"console":str(scratch/"console.log")}
    if not proc.returncode:
        for fn in ["report.json","report.txt","timing.rpt","timing.json","area.json","constraints.sdc"]:
            if (stage/fn).is_file():shutil.copyfile(stage/fn,dst/fn)
        summary["netlist_sha256"]=sha(stage/"mapped.v")
    save(dst/"result.json",summary)
    if proc.returncode:raise SystemExit(proc.returncode)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("names",nargs="+");p.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    p.add_argument("--generated",type=Path)
    a=p.parse_args()
    for name in a.names:measure(name,a.scratch,a.generated)
