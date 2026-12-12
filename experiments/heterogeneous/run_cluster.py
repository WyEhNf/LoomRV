"""Build a work manifest, execute full cluster RTL, and retain row-level evidence."""
import argparse
from pathlib import Path
import itertools, json, os, random, subprocess, time
from build_model import ROOT, HERE, DEFAULT_BUILD, EVIDENCE, save, sha

BENCH=("median","multiply","qsort","rsort","towers","vvadd")

def cost(model,work):
    p=EVIDENCE/"solo"/model/f"perf_{work}.json"
    row=json.loads(p.read_text())
    if not row["pass"]:raise ValueError("Invalid solo measurement "+str(p))
    return row["cycles"]

def submission(front,seed,counts=None):
    work=[p for p,n in zip(BENCH,counts) for _ in range(n)] if counts is not None else list(BENCH)*4
    assert front in work and 1<=len(work)<=32 and (counts is None or len(counts)==len(BENCH))
    work.remove(front);random.Random(seed).shuffle(work);return [front]+work

def batches(cores,front,seed,policy,counts=None):
    # Foreground always released first; only it is preferentially assigned.
    # Use solo profiles only, never timing data from the tested co-run.
    if policy=="balanced":
        from static_balance import balanced
        return balanced(cores,front,counts if counts is not None else [4]*len(BENCH))
    work=submission(front,seed,counts)[1:]
    loads=[0]*len(cores)
    out=[[] for _ in cores]
    def place(w,i):
        loads[i]+=cost(cores[i],w);out[i].append(w)
    place(front,min(range(len(cores)),key=lambda i:cost(cores[i],front)))
    if policy=="aware":
        # Stable ties respect submission order. Prioritize jobs with a high
        # absolute wrong-core cost, then those with longest service time.
        work.sort(key=lambda w:(max(cost(c,w) for c in cores)-min(cost(c,w) for c in cores),max(cost(c,w) for c in cores)),reverse=True)
    for w in work:
        if policy=="cyclic":idx=(len(work)+sum(map(len,out))-len(work))%len(cores)
        elif policy=="fifo-predicted":idx=min(range(len(cores)),key=lambda i:(loads[i],i))
        else:idx=min(range(len(cores)),key=lambda i:(loads[i]+cost(cores[i],w),i))
        place(w,idx)
    return out

def execute(cores,priority,lanes,name,scratch=DEFAULT_BUILD,stress=False,latency=10,front_core=0,limit=100000000,reuse=True,shared=False,ordered=None,allow_equivalent=False,equivalence_scope=None):
    tag="-".join(cores)+f"-p{priority}"+("-shared" if shared else "")
    out=EVIDENCE/"runs"/tag
    run=scratch/"clusters"/tag
    exe=run/"obj"/("sim_cluster.exe" if os.name=="nt" else "sim_cluster")
    layout=run/"manifests"/(name+".tsv")
    layout.parent.mkdir(parents=True,exist_ok=True)
    entries=[]
    fg=None
    for i,lane in enumerate(lanes):
        if i==front_core and lane:fg=len(entries)
        for work in lane:
            case=ROOT/"testcases"/("perf_"+work)
            if not case.is_dir():case=ROOT/"testcases"/work
            img=case/"program.data"
            entries.append((i,int((case/"expected.txt").read_text().strip()),work,img))
    if ordered is not None:
        assert shared and not any(lanes) and front_core==0
        fg=0
        for j,work in enumerate(ordered):
            case=ROOT/"testcases"/("perf_"+work)
            if not case.is_dir():case=ROOT/"testcases"/work
            entries.append((j%len(cores),int((case/"expected.txt").read_text().strip()),work,case/"program.data"))
    if fg is None:raise ValueError("empty front core")
    layout.write_text("".join(f"{i} {exp} {work} {path}\n" for i,exp,work,path in entries))
    meta={"topology":cores,"priority":priority,"latency":latency,"stress":stress,"foreground":fg,"exe_sha256":sha(exe),
          "manifest":[[i,e,w,sha(p)] for i,e,w,p in entries]}
    if ordered is not None:meta["runtime_pool"]=True
    if equivalence_scope is not None:meta["replay_scope"]=equivalence_scope
    dest=out/(name+".json")
    if reuse and dest.exists():
        old=json.loads(dest.read_text())
        if old.get("pass") and all(old.get(k)==v for k,v in meta.items()):return old
    if allow_equivalent:
        for other in sorted(out.glob("*.json")):
            row=json.loads(other.read_text())
            if row.get("pass") and not row.get("equivalent_run") and bool(row.get("runtime_pool"))==(ordered is not None) and all(row.get(k)==v for k,v in meta.items()):
                mirrored={**row,"name":name,"equivalent_run":other.name,"equivalent_evidence_sha256":sha(other),"elapsed_s":0}
                save(dest,mirrored);return mirrored
    cmd=[str(exe),str(layout),str(fg),str(latency),str(int(stress)),str(limit)]
    if ordered is not None:cmd+=["-","1"]
    t=time.monotonic();proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    rec={**meta,"name":name,"exit_code":proc.returncode,"elapsed_s":round(time.monotonic()-t,3),"pass":False}
    if proc.returncode==0:
        rec["measurement"]=json.loads(proc.stdout.strip().splitlines()[-1])
        row=rec["measurement"]
        assert len(row["jobs"])==len(entries) and all((j["core"]==i or (ordered is not None and k>=len(cores) and 0<=j["core"]<len(cores))) and j["id"]==k and j["result"]==e and j["name"]==w for k,(j,(i,e,w,p)) in enumerate(zip(row["jobs"],entries)))
        rec["pass"]=True
    else:rec["log"]=proc.stdout[-4000:]
    save(dest,rec)
    print(tag,name,rec["pass"],rec.get("measurement",{}).get("cycles"),flush=True)
    if not rec["pass"]:raise RuntimeError(f"Failed {dest}: "+proc.stdout[-400:])
    return rec

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("cores",nargs="+");a.add_argument("--priority",type=int,default=0);a.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    a.add_argument("--suite",choices=["smoke","pairs","batch","isolate"],default="smoke");a.add_argument("--seeds",nargs="+",type=int,default=[101]);a.add_argument("--fronts",nargs="+",default=list(BENCH));a.add_argument("--policy",choices=["aware","cyclic","fifo-predicted"],default="aware")
    a.add_argument("--shared",action="store_true")
    o=a.parse_args();cores=o.cores
    def run(lanes,key,**kwargs):return execute(cores,o.priority,lanes,key,scratch=o.scratch,shared=o.shared,**kwargs)
    if o.suite=="smoke":
        for i,c in enumerate(cores):
            for w in ("median","vvadd"):
                lanes=[[] for _ in cores];lanes[i]=[w]
                r=run(lanes,f"isolated-{i}-{w}",front_core=i)
                assert r["measurement"]["cycles"]==cost(c,w),(i,w,r["measurement"]["cycles"],cost(c,w))
        lanes=[["multiply","vvadd","median"] if i%2==0 else ["median","multiply"] for i in range(len(cores))]
        run(lanes,"reuse-and-drain");run(lanes,"separate-write-handshakes",stress=True)
    elif o.suite=="isolate":
        for i,c in enumerate(cores):
            for w in BENCH:
                lanes=[[] for _ in cores];lanes[i]=[w]
                r=run(lanes,f"isolated-{i}-{w}",front_core=i)
                assert r["measurement"]["cycles"]==cost(c,w)
    elif o.suite=="pairs":
        assert len(cores)==2
        for a,b in itertools.product(BENCH,repeat=2):run([[a],[b]],"pair-"+a+"-"+b)
    else:
        for seed in o.seeds:
            for fg in o.fronts:
                lanes=batches(cores,fg,seed,o.policy);idx=min(range(len(cores)),key=lambda i:cost(cores[i],fg))
                run(lanes,f"batch-{o.policy}-{seed}-{fg}",front_core=idx)
