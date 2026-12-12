"""Separate load-time scheduling from timed hardware execution. Profile with an
already available cost table, and separately report the first integer solve."""
import argparse,json,platform,statistics,time
from pathlib import Path
import run_cluster as rc
from build_model import EVIDENCE,save
def measure(cores,p,repeats):
    original=rc.cost;table={(c,w):original(c,w) for c in set(cores) for w in rc.BENCH}
    rc.cost=lambda c,w:table[c,w]
    tag="-".join(cores)+f"-p{p}-shared";rows=[]
    try:
        for front in rc.BENCH:
            for policy in ("aware","cyclic","fifo-predicted","runtime-fifo"):
                def work():return rc.submission(front,101) if policy=="runtime-fifo" else rc.batches(cores,front,101,policy)
                for _ in range(10):work()
                values=[]
                for _ in range(repeats):
                    t=time.perf_counter_ns();work();values.append(time.perf_counter_ns()-t)
                rows.append({"front":front,"policy":policy,"median_us":statistics.median(values)/1000,"min_us":min(values)/1000,"p90_us":sorted(values)[int(.9*len(values))]/1000})
    finally:rc.cost=original
    integer=[]
    for file in sorted((EVIDENCE/"offline-assignments").glob("*.json")):
        r=json.loads(file.read_text())
        if r["inputs"]["profiles"]==cores and r["inputs"]["counts"]==[4]*len(rc.BENCH):
            integer.append({k:r[k] for k in ("solve_seconds","mip_gap","predicted_max_lane_cost")}|{"front":r["inputs"]["front"],"assignment_source":file.name})
    save(EVIDENCE/"planning"/(tag+".json"),{"topology":cores,"python":platform.python_version(),"host_cpu":platform.processor(),"sample_repetitions":repeats,"priority":p,
         "one_time_cost_table_assumption":"isolated RTL costs already loaded; numbers include construction/shuffling of the batch and planning, exclude file IO and performance-model calibration",
         "descriptor_load_clocks":24,"formal_hardware_timing":"start edge to last visible checked result; descriptor preload occurs before simultaneous release",
         "walltime_note":"host timings are contextual measurements, not RTL clock cycles. Store a fixed manifest once if replaying identical work.",
         "planner":rows,"offline_integer_solver":integer})
    return rows
if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("cores",nargs="+");q.add_argument("--priority",type=int,default=0);q.add_argument("--samples",type=int,default=200)
    a=q.parse_args();x=measure(a.cores,a.priority,a.samples);print([(r["policy"],round(r["median_us"],2)) for r in x[:4]])
