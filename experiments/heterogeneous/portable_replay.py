"""Replay the packaged RTL and job images. Requires Verilator 5, make, C++20."""
import argparse,hashlib,json,os,shutil,subprocess
from pathlib import Path

def main():
    q=argparse.ArgumentParser();q.add_argument("--verilator",default="verilator");q.add_argument("--jobs",type=int,default=1)
    q.add_argument("--make-shell",default=None);q.add_argument("--run-only",action="store_true");a=q.parse_args()
    root=Path(__file__).resolve().parent;example=json.loads((root/"example.json").read_text(encoding="utf8"))
    if not a.run_only:
        shell=("SHELL="+a.make_shell+" ") if a.make_shell else ""
        cmd=[a.verilator,"--cc","--exe","--build","--assert","-Wno-fatal","+define+CPU2026_WORD_SIM","+define+HET_OBSERVE",
             "--unroll-count","1024","--unroll-stmts","1000000","--output-split","10000","--output-split-cfuncs","400",
             "--top-module","student_top","--prefix","Vcluster_top","--Mdir","obj","-Irtl","-I.","-CFLAGS",
             f"-std=c++20 -DVL_TIME_CONTEXT -DHET_SHARED -DHET_N={len(example['cores'])}","-j",str(a.jobs),
             "-o","sim_cluster","-MAKEFLAGS",shell+"OPT_FAST=-O2 OPT_SLOW=-O0","-f","sources.f",str(root/"verification/cluster_main.cpp")]
        subprocess.run(cmd,cwd=root,check=True)
    rows=example["manifest"];exe=root/"obj"/("sim_cluster.exe" if os.name=="nt" else "sim_cluster")
    for job in rows:
        p=root/job["image"]
        assert hashlib.sha256(p.read_bytes()).hexdigest()==job["sha256"],p
    manifest=root/"replay-jobs.tsv"
    manifest.write_text("".join(f"{j['core']} {j['expected']} {j['name']} {j['image']}\n" for j in rows),encoding="utf8")
    cmd=[str(exe),manifest.name,str(example["foreground"]),str(example["latency"]),str(int(example["stress"])),"100000000"]
    if example["runtime_pool"]:cmd+=["-","1"]
    runtime=os.environ.copy()
    if os.name=="nt":
        # HDL tool bundles can carry older MinGW DLLs. Load the runtime from
        # the compiler used to build this executable before the HDL-tool DLLs.
        cxx=shutil.which(runtime.get("CXX","g++"))
        if cxx and (Path(cxx).parent/"libstdc++-6.dll").is_file():
            runtime["PATH"]=str(Path(cxx).parent)+os.pathsep+runtime.get("PATH","")
    r=subprocess.run(cmd,cwd=root,env=runtime,capture_output=True,text=True)
    if r.returncode:raise RuntimeError(f"Simulator exit {r.returncode}. {r.stderr.strip()} {r.stdout[-512:]}")
    actual=json.loads(r.stdout.strip().splitlines()[-1]);expected=example["expected_measurement"]
    if actual!=expected:
        (root/"replay-mismatch.json").write_text(json.dumps({"actual":actual,"expected":expected},indent=2))
        raise RuntimeError("RTL replay differs from the recorded measurement. See replay-mismatch.json.")
    record={"pass":True,"cycles":actual["cycles"],"jobs":len(actual["jobs"]),"source_measurement_sha256":example["source_measurement_sha256"],
            "comparison":"whole measurement, including per-job result, worker, completion, total cycles, bus counts and drain"}
    (root/"replay-result.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf8")
    print(f"PASS. {record['jobs']} jobs, {record['cycles']:,} cycles, all measurement fields matched.")
if __name__=="__main__":main()
