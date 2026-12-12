"""Does priority protect a short foreground when the slave intermittently
deasserts ready? Separate stress model, paired with its own isolated reference.
"""
import argparse
from build_model import DEFAULT_BUILD,EVIDENCE,save
from run_cluster import batches,cost,execute
def run(cores,p,f):
    idx=min(range(len(cores)),key=lambda i:cost(cores[i],f));single=[[] for _ in cores];single[idx]=[f]
    alone=execute(cores,p,single,"stress-alone-"+f,front_core=idx,stress=True,shared=True)
    joint=execute(cores,p,batches(cores,f,101,"aware"),"stress-batch-"+f,front_core=idx,stress=True,shared=True)
    a=alone["measurement"]["cycles"];b=joint["measurement"]["jobs"][joint["foreground"]]["completed"]
    tag="-".join(cores)+f"-p{p}-shared"
    save(EVIDENCE/"stress"/(tag+"-"+f+".json"),{"foreground":f,"model":tag,"isolated_foreground_cycles":a,"co_run_foreground_cycles":b,
          "stress_latency_ratio":b/a,"batch_cycles":joint["measurement"]["cycles"],"exe_sha256":joint["exe_sha256"],"note":"Staggered AR, AW and W acceptance; excluded from primary ranking."})
    print(f,"stressed foreground ratio",b/a,flush=True)
if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("cores",nargs="+");q.add_argument("--priority",type=int,default=1);q.add_argument("--fronts",nargs="+",default=["vvadd","rsort"]);a=q.parse_args()
    for fg in a.fronts:run(a.cores,a.priority,fg)
