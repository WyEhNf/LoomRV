"""Measure inter-job turnaround on one active tile of a real shared system."""
import argparse
from build_model import DEFAULT_BUILD,EVIDENCE,save
from run_cluster import cost,execute

def run(cores,p):
    rows=[];tag="-".join(cores)+f"-p{p}-shared"
    for i,c in enumerate(cores):
        if cores.index(c)!=i:continue
        for w in ("vvadd","multiply"):
            solo=cost(c,w);lanes=[[] for _ in cores];lanes[i]=[w]*4
            r=execute(cores,p,lanes,f"dispatch-four-{i}-{w}",DEFAULT_BUILD,shared=True,front_core=i)
            jobs=r["measurement"]["jobs"];t=[j["completed"] for j in jobs]
            assert t[0]==solo and all(j["core"]==i and j["name"]==w for j in jobs)
            rows.append({"tile":i,"profile":c,"program":w,"isolated_cold_cycles":solo,"completion_cycles":t,
                         "extra_cycles_over_cold_service":[b-a-solo for a,b in zip(t,t[1:])],"source":r["name"]+".json",
                         "exe_sha256":r["exe_sha256"]})
    save(EVIDENCE/"planning"/(tag+"-dispatch.json"),{"definition":"Identical cold jobs on one active tile; other tiles parked. Subtract isolated service from consecutive observed result-to-result intervals. Includes restart and drain; excludes input and descriptor loading.","rows":rows})
    return rows
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("cores",nargs="+");a.add_argument("--priority",type=int,default=0);o=a.parse_args();run(o.cores,o.priority)
