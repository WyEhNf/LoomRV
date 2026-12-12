"""Run additional predeclared mapping controls on already compiled tops only."""
import concurrent.futures,json,time
from build_model import DEFAULT_BUILD,EVIDENCE
from calibrate import evaluate
from run_cluster import BENCH
def main():
    B,Q,F,L="Big","BigQ8","BigF2Q8","Little";targets=[]
    def add(c,p):targets.append((c,p))
    add([B,L,L,L],0);add([B,L,L,L],1);add([B,"LittleD256","LittleD256"],0)
    for cores in [[Q]+[L]*4,[Q]+["LittleF8"]*4,[F]+["LittleD256F8"]*4,[F]+["LittleD256"]*4,[Q]+["LittleD256"]*4,
                  [F]+["LittleD64F8"]*4,[F]+["LittleD64F8"]*5,[F,F]]:add(cores,1)
    add([Q]+["LittleD256Q4"]*3,0);add([Q]+["LittleD256"]*3,0);add(["BigF2","BigF2"],0)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        while targets:
            progress=False
            for cores,p in list(targets):
                tag="-".join(cores)+f"-p{p}-shared";model=EVIDENCE/"models"/(tag+".json")
                if not model.exists() or json.loads(model.read_text()).get("exit_code")!=0:continue
                for seed in [101,103]:
                    fs=[pool.submit(evaluate,cores,p,f,seed,"balanced",DEFAULT_BUILD) for f in BENCH]
                    for fut in fs:fut.result()
                targets.remove((cores,p));progress=True;break
            if targets and not progress:time.sleep(18)
if __name__=="__main__":main()
