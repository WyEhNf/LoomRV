"""Extract paired, correctness- and identity-checked measurements. Unknown PPA
and partial foreground coverage cannot be classified as feasible. No imputation."""
import argparse,csv,hashlib,json,math,re,statistics
from collections import defaultdict
from pathlib import Path
from build_model import EVIDENCE,HERE,save,sha
from run_cluster import BENCH,cost
POLICIES=("aware","balanced","runtime-fifo","fifo-predicted","cyclic")
def geo(x):return math.exp(statistics.fmean(math.log(v) for v in x))
def csvfile(file,cols,rows):
    file.parent.mkdir(parents=True,exist_ok=True)
    tmp=file.with_suffix(".partial")
    with tmp.open("w",newline="",encoding="utf8") as w:
        out=csv.DictWriter(w,fieldnames=cols,extrasaction="ignore");out.writeheader();out.writerows(rows)
    tmp.replace(file)
def ppa(tag,flow):
    path=EVIDENCE/("ppa" if flow=="flat" else "partition")/tag/"report.json"
    if not path.is_file():return None
    r=json.loads(path.read_text());area=r["area"]["area_um2"] if flow=="flat" else r["area_um2"]
    return (area,r["timing"]["estimated_fmax_mhz"])
def collect():
    rows=[]
    for path in sorted((EVIDENCE/"runs").glob("*-shared/*.json")):
        match=re.fullmatch(r"(batch|sort-heavy|short-heavy|software-multiply-heavy|small-batch)-(aware|balanced|runtime-fifo|fifo-predicted|cyclic)-(\d+)-(\w+)",path.stem)
        if not match:continue
        mix,policy,seed,front=match.groups();j=json.loads(path.read_text());tag=path.parent.name
        model=EVIDENCE/"models"/(tag+".json")
        if not j.get("pass") or not model.exists():continue
        identity=json.loads(model.read_text())
        if identity.get("exe_sha256")!=j["exe_sha256"] or not identity.get("generator_hash"):continue
        m=j["measurement"];idx=j["foreground"];jobs=m["jobs"];end=m["cycles"]
        assert jobs[idx]["name"]==front and len(jobs)==len(j["manifest"]) and max(a["completed"] for a in jobs)==end
        assert all(a["result"]==e[1] and a["name"]==e[2] and a["id"]==i for i,(a,e) in enumerate(zip(jobs,j["manifest"])))
        assert len(jobs)!=0 and m["drained_cycles"]>=end
        if mix=="batch":assert all(sum(z["name"]==n for z in jobs)==4 for n in BENCH)
        eq=j.get("equivalent_run")
        if eq:assert sha(path.with_name(eq))==j["equivalent_evidence_sha256"]
        manifest_hash=hashlib.sha256(json.dumps([j["foreground"],j["manifest"],j.get("runtime_pool",False)]).encode()).hexdigest()
        fg=jobs[idx]["completed"]
        rows.append(dict(topology=tag,core_list=",".join(j["topology"]),mix=mix,policy=policy,seed=int(seed),foreground=front,
          cycles=end,foreground_cycles=fg,foreground_ratio=fg/cost("Big",front),jobs=len(jobs),
          jobs_per_million_cycles=len(jobs)*1e6/end,read_words=m["reads"],write_words=m["writes"],
          bus_wait_cycles=sum(a["bus_wait"] for a in m["cores"]),source=path.relative_to(EVIDENCE).as_posix(),
          exe_sha256=j["exe_sha256"],manifest_hash=manifest_hash,equivalent_to=eq or ""))
    return rows
def summary(rows,phase="calibration"):
    seeds=[101,103] if phase=="calibration" else list(range(501,511))
    grouped=defaultdict(list)
    for row in rows:
        if row["mix"]=="batch" and row["seed"] in seeds:grouped[(row["topology"],row["policy"])].append(row)
    ref={f:ppa("Big-Big-p0-shared",f) for f in ("flat","partition")}
    result=[]
    for (tag,policy),v in sorted(grouped.items()):
        cases={(r["foreground"],r["seed"]) for r in v};complete=cases=={(f,s) for f in BENCH for s in seeds}
        ratio=max(r["foreground_ratio"] for r in v)
        entry=dict(topology=tag,policy=policy,scenarios=len(cases),complete=complete,
                   unique_manifests=len({r["manifest_hash"] for r in v}),worst_foreground_ratio=ratio,
                   geometric_cycles=geo([r["cycles"] for r in v]) if complete else None,phase=phase)
        for flow,budget in ref.items():
            hw=ppa(tag,flow);entry[flow+"_area_um2"]=hw[0] if hw else None
            entry[flow+"_fmax_mhz"]=hw[1] if hw else None
            entry[flow+"_status"]=("fails observed foreground" if ratio>1.10 else "area exceeds reference" if hw and budget and hw[0]>budget[0]+1e-6 else
                "fails timing" if hw and (hw[1] or 0)<300 else "incomplete cases" if not complete else "unmeasured hardware" if not hw or not budget else "feasible")
        result.append(entry)
    return result
def export(phase):
    rows=collect();summary_rows=summary(rows,phase)
    if rows:csvfile(EVIDENCE/"tables"/"runs.csv",list(rows[0]),rows)
    if summary_rows:csvfile(EVIDENCE/"tables"/(phase+".csv"),list(summary_rows[0]),summary_rows)
    for r in summary_rows:print(r["topology"],r["policy"],r["scenarios"],round(r["worst_foreground_ratio"],3),round(r["geometric_cycles"] or 0),r["flat_status"])
if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("--phase",choices=["calibration","validation"],default="calibration");export(q.parse_args().phase)
