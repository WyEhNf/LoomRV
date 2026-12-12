"""Parallel independent full-RTL runs; this entry point never reads held-out results.
Negative QoS controls can be falsified by one witnessed failing foreground.
"""
import argparse,concurrent.futures,json
from build_model import DEFAULT_BUILD,EVIDENCE,sha
from run_cluster import BENCH,batches,cost,execute,submission
from discover import ensure

def evaluate(cores,p,front,seed,policy,base,counts=None,mix="batch",replay_scope=None):
    if seed not in (101,103) or mix!="batch" or counts is not None:
        lock=EVIDENCE/"selection-freeze.json"
        tag="-".join(cores)+f"-p{p}-shared@"+policy
        expected=(sha(lock)+"-"+tag+("" if mix=="batch" else "-"+mix)) if lock.exists() else None
        if expected is None or replay_scope!=expected:raise ValueError("Reserved workloads require their frozen primary or control replay scope.")
    pool=policy=="runtime-fifo"
    lanes=[[] for _ in cores] if pool else batches(cores,front,seed,policy,counts)
    idx=min(range(len(cores)),key=lambda i:cost(cores[i],front))
    assert not pool or idx==0,"put the preferred foreground core first"
    name=f"{mix}-{policy}-{seed}-{front}"
    row=execute(cores,p,lanes,name,base,shared=True,front_core=idx,
                ordered=submission(front,seed,counts) if pool else None,allow_equivalent=True,equivalence_scope=replay_scope)
    return row

if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("specs",nargs="+");q.add_argument("--priority",type=int,default=0)
    q.add_argument("--parallel",type=int,default=5);q.add_argument("--jobs",type=int,default=3);q.add_argument("--fronts",nargs="+",choices=BENCH,default=list(BENCH))
    q.add_argument("--policies",nargs="+",choices=["aware","balanced","runtime-fifo","cyclic","fifo-predicted"],default=["aware"])
    q.add_argument("--seeds",nargs="+",type=int,choices=[101,103],default=[101,103]);q.add_argument("--mixes",nargs="+",choices=["batch"],default=["batch"])
    a=q.parse_args();from pathlib import Path
    mix={"batch":None,**json.loads((Path(__file__).parent/"search-plan.json").read_text())["secondary_mixes_in_program_order_median_multiply_qsort_rsort_towers_vvadd"]}
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.parallel) as workers:
        for spec in a.specs:
            cores=spec.split(",");ensure(cores,a.priority,DEFAULT_BUILD,a.jobs,True)
            # Complete each seed before inspecting later equivalent manifests.
            for seed in a.seeds:
                tasks=[workers.submit(evaluate,cores,a.priority,f,seed,p,DEFAULT_BUILD,mix[m],m) for m in a.mixes for p in a.policies for f in a.fronts]
                for t in tasks:t.result()
