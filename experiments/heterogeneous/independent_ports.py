"""Unlimited-port diagnostic for known private-job schedules. Simulate each lane
on the same full RTL with every other tile parked; merge the timestamps from
simultaneous release. Each lane therefore has its own real ten-cycle slave.
Never apply this superposition to communicating or dynamically scheduled jobs.
"""
import argparse,concurrent.futures
from build_model import EVIDENCE,DEFAULT_BUILD,save
from run_cluster import BENCH,batches,cost,execute

def probe(cores,p,front,seed,base,policy="aware"):
    if seed not in (101,103) or policy not in ("aware","balanced","cyclic","fifo-predicted"):
        raise ValueError("Use a static policy and a calibration seed for the bandwidth diagnostic.")
    schedule=batches(cores,front,seed,policy);tag="-".join(cores)+f"-p{p}-shared"
    idx=min(range(len(cores)),key=lambda i:cost(cores[i],front)); key=f"batch-{policy}-{seed}-{front}"
    baseline=execute(cores,p,schedule,key,base,front_core=idx,shared=True)
    def lane(i):
        ls=[[] for _ in cores];ls[i]=schedule[i];prefix="independent" if policy=="aware" else "independent-"+policy;name=f"{prefix}-{seed}-{front}-lane{i}"
        r=execute(cores,p,ls,name,base,front_core=i,shared=True,allow_equivalent=True)
        return {"core":i,"name":name,"elapsed":r["measurement"]["cycles"],"jobs":r["measurement"]["jobs"]}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(cores)) as w:
        rows=list(w.map(lane,[i for i,s in enumerate(schedule) if s]))
    shared=baseline["measurement"];ideal=max(c["elapsed"] for c in rows)
    save(EVIDENCE/"bandwidth"/tag/(key+".json"),{"topology":cores,"foreground":front,"ten_cycle_private_ports":ideal,"single_shared_port":shared["cycles"],
        "ideal_foreground":next(c["jobs"][0]["completed"] for c in rows if c["core"]==idx),"shared_foreground":shared["jobs"][baseline["foreground"]]["completed"],
        "reference_manifest":key,"policy":policy,"exe_sha256":baseline["exe_sha256"],"per_port":rows})
    print(tag,front,shared["cycles"],ideal,flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("cores",nargs="+");a.add_argument("--priority",type=int,default=0);a.add_argument("--fronts",nargs="+",default=["rsort","vvadd"]);a.add_argument("--seed",type=int,default=101,choices=[101,103]);a.add_argument("--policy",default="aware",choices=["aware","balanced","cyclic","fifo-predicted"]);x=a.parse_args()
    for f in x.fronts:probe(x.cores,x.priority,f,x.seed,DEFAULT_BUILD,x.policy)
