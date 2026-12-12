"""Resumable calibration sweep. Validation orders are kept out of this stage."""
import argparse, json, os, subprocess, sys, time
from pathlib import Path
from build_model import DEFAULT_BUILD, EVIDENCE, HERE, sha, save
from build_cluster import build,generator_hash
from run_cluster import BENCH,batches,execute,cost
from build_slot import slot

def ensure(cores,p,base,jobs,shared=False):
    tag="-".join(cores)+f"-p{p}"+("-shared" if shared else "")
    record=EVIDENCE/"models"/(tag+".json")
    exe=base/"clusters"/tag/"obj"/("sim_cluster.exe" if os.name=="nt" else "sim_cluster")
    def current():
        if not record.exists() or not exe.exists():return False
        r=json.loads(record.read_text())
        from build_model import profile
        return (r.get("exit_code")==0 and r.get("exe_sha256")==sha(exe) and r.get("parameters")==[profile(c) for c in cores]
            and r.get("generator_hash")==generator_hash(shared)
            and all(Path(f).exists() and sha(Path(f))==v for f,v in r["source_hash"].items()))
    if current():return exe
    with slot(base):
        if current():return exe
        try:return build(cores,p,base,jobs,"-O2",shared)
        except RuntimeError:
            log=base/"clusters"/tag/"build.log"
            if jobs<=1 or not log.is_file() or "out of memory" not in log.read_text(errors="replace").lower():raise
            # Keep the original diagnostic. The generated model and optimizer
            # settings are unchanged; compile one translation unit at a time.
            import shutil
            shutil.copyfile(log,log.with_name("parallel-build-memory-error.log"))
    with slot(base):
        if current():return exe
        return build(cores,p,base,1,"-O2",shared)

def sweep(specs,priority,base,jobs,fronts,policies,seeds,shared=False):
    for spec in specs:
        cores=spec.split(",");ensure(cores,priority,base,jobs,shared)
        for f in fronts:
            for seed in seeds:
                for policy in policies:
                    lanes=batches(cores,f,seed,policy)
                    idx=min(range(len(cores)),key=lambda i:cost(cores[i],f))
                    execute(cores,priority,lanes,f"batch-{policy}-{seed}-{f}",scratch=base,front_core=idx,shared=shared)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("specs",nargs="+",help="Each topology is e.g. Big,Little,Little")
    p.add_argument("--priority",type=int,default=0)
    p.add_argument("--jobs",type=int,default=3)
    p.add_argument("--fronts",nargs="+",default=["rsort","multiply","vvadd"])
    p.add_argument("--policies",nargs="+",default=["aware"])
    p.add_argument("--seeds",nargs="+",type=int,default=[101])
    p.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    p.add_argument("--shared",action="store_true")
    a=p.parse_args();sweep(a.specs,a.priority,a.scratch,a.jobs,a.fronts,a.policies,a.seeds,a.shared)
