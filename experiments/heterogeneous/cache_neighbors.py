"""Prospective local four-worker cache-allocation screen, using standalone costs.
Only new area-qualified mixed candidates enter RTL calibration. All modeled
points, including untested ones, retain a separate record from actual timings.
"""
import argparse,concurrent.futures,itertools,json,time
from build_model import DEFAULT_BUILD,EVIDENCE,save,sha
from calibrate import evaluate
from discover import ensure
from partition_ppa import compose,finish_screened,tilekey
from physical_search import enough,roster
from run_cluster import BENCH,batches,cost
from summarize import csvfile,geo

BIG=("BigF2Q8","BigQ8")
SMALL={64:"LittleD64",128:"Little",256:"LittleD256"}
OUTPUT=EVIDENCE/"planning/cache-allocation-screen.json"
TABLE=EVIDENCE/"tables/cache-allocation-model.csv"
DECISIONS=EVIDENCE/"planning/cache-allocation-decisions.json"

def model():
    original=roster();rows=[]
    costs={c:{w:cost(c,w) for w in BENCH} for c in [*BIG,*SMALL.values()]}
    for b in BIG:
        for ns in itertools.combinations_with_replacement([256,128,64],4):
            cores=[b,*[SMALL[n] for n in ns]];tag="-".join(cores)+"-p1-shared";pol={}
            for p in ("aware","balanced"):
                pred={}
                for f in BENCH:
                    lanes=batches(cores,f,101,p)
                    assert sum(len(l) for l in lanes)==24 and all(sum(l.count(w) for l in lanes)==4 for w in BENCH)
                    pred[f]=max(sum(costs[c][w] for w in l)+max(0,len(l)-1)*7 for c,l in zip(cores,lanes))
                pol[p]={"by_foreground":pred,"geomean_predicted_cycles":geo(list(pred.values()))}
            best=min(pol,key=lambda p:pol[p]["geomean_predicted_cycles"])
            rows.append({"tag":tag,"big":b,"cache_lines":list(ns),"cores":cores,"known_roster":tag in original,
                         "policies":pol,"better_predicted_policy":best,"predicted_cycles":pol[best]["geomean_predicted_cycles"]})
    rows.sort(key=lambda r:(r["big"],r["predicted_cycles"],r["tag"]))
    assert len(rows)==30 and all(sum(r["big"]==b for r in rows)==15 for b in BIG)
    save(OUTPUT,{"method":"Six fixed foregrounds, four copies per type, isolated per-core service costs plus seven predicted restart clocks. No shared-memory timing or held-out measurements are inputs. The faster fixed policy is chosen across the complete six-case set.",
                 "costs":costs,"rows":rows})
    lookup=[{"big":r["big"],"cache_lines":",".join(map(str,r["cache_lines"])),"sampled_in_original_physical_roster":r["known_roster"],
             "greedy_estimate":r["policies"]["aware"]["geomean_predicted_cycles"],"integer_estimate":r["policies"]["balanced"]["geomean_predicted_cycles"],
             "topology":r["tag"]} for r in rows]
    csvfile(TABLE,list(lookup[0]),lookup);return rows

def wait_memory(a):
    while not enough(a):time.sleep(18)

def pilot(base,parallel):
    rows=model();selections={}
    ref_file=EVIDENCE/"partition/Big-Big-p0-shared/report.json"
    pending=list(BIG)
    while pending:
        ready=[b for b in pending if all((EVIDENCE/"ppa"/tilekey(c)/"partition-input.json").exists() for c in {b,*SMALL.values()})]
        if not ref_file.exists() or not ready:time.sleep(20);continue
        b=ready[0];pending.remove(b);needed={b,*SMALL.values()}
        ref=json.loads(ref_file.read_text())["area_um2"]
        tile={c:json.loads((EVIDENCE/"ppa"/tilekey(c)/"report.json").read_text())["area"]["area_um2"] for c in needed}
        tested=[];choice=None
        for r in rows:
            if r["big"]!=b or r["known_roster"] or len(set(r["cache_lines"]))==1:continue
            tag=r["tag"];cores=r["cores"];floor=sum(tile[c] for c in cores)
            row={"tag":tag,"predicted_cycles":r["predicted_cycles"],"tile_area_lower_bound_um2":floor};tested.append(row)
            if floor>ref+0.05:
                row["finding"]="mapped tiles already exceed reference area";continue
            folder=EVIDENCE/"partition"/tag;screen=folder/"area-screen.json";rep=folder/"report.json"
            if not screen.exists():
                wait_memory(floor);compose(cores,1,base,True)
            chip=json.loads(screen.read_text());row["full_area_um2"]=chip["area_um2"]
            if chip["area_um2"]>ref:
                row["finding"]="complete linked area exceeds reference";continue
            row["finding"]="selected as the highest ranked new mixed allocation that fits";choice=r;break
        selections[b]={"reviewed":tested,"chosen":choice["tag"] if choice else None}
        save(DECISIONS,{"model_sha256":sha(OUTPUT),"reference_sha256":sha(ref_file),"screens":selections})
        if not choice:continue
        cores=choice["cores"];tag=choice["tag"];folder=EVIDENCE/"partition"/tag
        if not (folder/"report.json").exists():
            wait_memory(json.loads((folder/"area-screen.json").read_text())["area_um2"]);finish_screened(cores,1,base)
        print("Area-screened local candidate",tag,flush=True)
        ensure(cores,1,base,1,True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
            for p in ("aware","balanced"):
                for s in (101,103):
                    fs=[pool.submit(evaluate,cores,1,f,s,p,base) for f in BENCH]
                    for job in fs:assert job.result()["pass"]
        print("Calibrated local candidate",tag,flush=True)
    save(DECISIONS,{"model_sha256":sha(OUTPUT),"reference_sha256":sha(ref_file),"screens":selections,"finished":True})

if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("--pilot",action="store_true");q.add_argument("--parallel",type=int,default=2)
    x=q.parse_args()
    if x.pilot:pilot(DEFAULT_BUILD,x.parallel)
    else:
        for r in model()[::5]:print(r["big"],r["cache_lines"],round(r["predicted_cycles"]))
