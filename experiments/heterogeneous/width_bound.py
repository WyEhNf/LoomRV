"""Recount real course binaries to bound the latency of a single FE1 stream."""
import json,math,sys
from build_model import ROOT,EVIDENCE,save,sha,profile
from run_cluster import BENCH,cost
sys.path.insert(0,str(ROOT/"tools"))
from rv32im_arch_oracle import execute

def main():
    profiles=json.loads((ROOT/"experiments/heterogeneous/profiles.json").read_text())
    small=[name for name,v in profiles.items() if v["tier"]==1]
    assert all(profile(c)["FE_WIDTH"]==profile(c)["BE_WIDTH"]==1 for c in small)
    results={}
    for w in BENCH:
        case=ROOT/"testcases"/("perf_"+w);file=case/"program.data"
        ram=bytearray(2**20);pc=0
        for line in file.read_text().splitlines():
            for tok in line.split("//")[0].split("#")[0].split():
                if tok.startswith("@"):pc=int(tok[1:],16)
                else:ram[pc]=int(tok,16);pc+=1
        r=execute(ram,300000,course_ram=ram)
        count=r["instructions_through_exit_store"];b=cost("Big",w)
        assert r["expected_u32"]==int((case/"expected.txt").read_text()) and count==json.loads((case/"metrics.json").read_text())["dynamic_instructions"]
        results[w]={"instructions_through_exit":count,"golden_result":r["expected_u32"],"reference_big_cycles":b,
                    "FE1_optimistic_minimum_cycles":count-1,"lower_bound_ratio":(count-1)/b,
                    "violated_tolerance":[s for s in (0,.10,.20) if count-1>(1+s)*b],"trace_sha256":r["trace_sha256"],"image_sha256":sha(file)}
    instructions=4*sum(r["instructions_through_exit"] for r in results.values())
    save(EVIDENCE/"width-bound.json",{"profiles":small,"method":"One immutable unmodified single-thread foreground per job, FE_WIDTH=BE_WIDTH=1. Through its mandatory last exit store, all earlier architectural instructions must pass single-lane dispatch. Subtract one cycle for start-edge convention. Additional independent jobs, extra memory ports and cache parameters cannot shorten this instruction-issue lower bound.","cases":results,
         "primary_batch_instructions":instructions,"batch_lower_bound_by_total_dispatch_width":{str(w):math.ceil(instructions/w)-1 for w in range(1,13)},
         "batch_bound_method":"Four copies of each immutable binary. Each architectural instruction through a job's exit must pass its core's in-order dispatch, even when the exit MMIO is observed before all pipeline state drains. Sum physical dispatch slots across cores, assume ideal utilization, and conservatively discount a cycle."})
    for k,v in results.items():print(k,v["instructions_through_exit"],round(v["lower_bound_ratio"],4),v["violated_tolerance"])
if __name__=="__main__":main()
