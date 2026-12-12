"""Freeze a calibrated primary candidate and named homogeneous controls, then
replay the predeclared cases. Missing PPA never qualifies as a physical pass.
Run only after reviewing the separate search coverage and its unresolved points.
"""
import argparse,concurrent.futures,datetime,json
from pathlib import Path
from build_model import HERE,ROOT,EVIDENCE,DEFAULT_BUILD,profile,save,sha
from calibrate import evaluate
from run_cluster import BENCH
from summarize import collect,geo,ppa,summary
from match_ppa import verify
PROTOCOL=HERE/"protocol.json";SEARCH=HERE/"search-plan.json";LOCK=EVIDENCE/"selection-freeze.json"
def scalar_evidence(name):
    """Bind the original cold correctness and performance suites to their actual binary and images."""
    cases=sorted(c for c in (ROOT/"testcases").iterdir() if (c/"program.data").is_file()
                 and c.name.startswith(("correctness_","perf_")))
    assert sum(c.name.startswith("correctness_") for c in cases)==19 and {c.name for c in cases if c.name.startswith("perf_")}=={"perf_"+n for n in BENCH}
    exe_sha=sha(DEFAULT_BUILD/name/"solo.exe");build=EVIDENCE/("build-"+name+".json");b=json.loads(build.read_text())
    assert b["parameters"]==profile(name) and b["exit_code"]==0
    assert b["archive_hash"]==sha(DEFAULT_BUILD/name/("V"+name+"__ALL.a"))
    sources={}
    for c in cases:
        f=EVIDENCE/"solo"/name/(c.name+".json");r=json.loads(f.read_text())
        expected=int((c/"expected.txt").read_text().strip())
        assert r["pass"] and r["profile"]==name and r["case"]==c.name and r["exe_sha256"]==exe_sha
        assert r["image_sha256"]==sha(c/"program.data") and r["expected"]==expected and r["latency"]==10 and r["cycles"]>0
        sources[f.relative_to(EVIDENCE).as_posix()]=sha(f)
    return {"profile":name,"standalone_simulator_sha256":exe_sha,"archive_sha256":b["archive_hash"],"suite_files":sources}
def freeze(main,controls,flow,coverage,secondary_heterogeneous=()):
    if LOCK.exists():raise RuntimeError("A selection has already been frozen; retain it.")
    if collect_heldout():raise RuntimeError("A reserved measurement exists; this is no longer a prospective freeze.")
    if flow!=json.loads(SEARCH.read_text())["primary_physical_flow"]:raise ValueError("Use the recorded common primary physical flow.")
    audit=json.loads(coverage.read_text())
    if not audit.get("reviewed_topologies") or not audit.get("search_limits"):raise ValueError("Document reviewed topologies and search limits.")
    rows=collect();best={r["topology"]+"@"+r["policy"]:r for r in summary(rows)}
    systems=[]
    allkeys=[main,*controls,*secondary_heterogeneous]
    if not controls or len(set(allkeys))!=len(allkeys):raise ValueError("Name distinct primary, homogeneous controls and optional secondary systems.")
    for k in allkeys:
        row=best[k];tag=row["topology"];p=EVIDENCE/"models"/(tag+".json");m=json.loads(p.read_text());cores=m["topology"]
        mix={json.loads((HERE/"profiles.json").read_text())[c]["tier"] for c in cores}
        if ((k==main or k in secondary_heterogeneous) and mix!={1,3}) or (k in controls and len(set(cores))!=1):raise ValueError("Wrong class "+k)
        cost_area=ppa(tag,flow);budget=ppa("Big-Big-p0-shared",flow)
        if not (row["complete"] and cost_area and budget and cost_area[0]<=budget[0]+1e-6 and cost_area[1]>=300):
            raise ValueError(("no verified calibration/PPA",k,row))
        limit=1.10 if k==main else 1.0 if k in secondary_heterogeneous else 1.20
        if row["worst_foreground_ratio"]>limit:raise ValueError(("foreground exceeds calibration limit",limit,k))
        verify(tag,flow)
        q=EVIDENCE/("ppa" if flow=="flat" else "partition")/tag/"report.json"
        systems.append({"key":k,"cores":cores,"priority":m["priority"],"policy":row["policy"],"model":sha(p),"exe":m["exe_sha256"],"ppa_report":sha(q),"calibration":row,
                        "calibration_evidence":{v["source"]:sha(EVIDENCE/v["source"]) for v in rows if v["topology"]==tag and v["policy"]==row["policy"] and v["mix"]=="batch" and v["seed"] in [101,103]}})
    assert any(s["key"] in controls and s["calibration"]["worst_foreground_ratio"]<=1.10 for s in systems),"primary comparison requires a 10%-feasible fixed homogeneous control"
    profiles={c for s in systems for c in s["cores"]}|{"Big"}
    from run_cluster import cost
    costs={c:{w:cost(c,w) for w in BENCH} for c in sorted(profiles)}
    planners={x:sha(HERE/x) for x in ["run_cluster.py","calibrate.py","static_balance.py"]}
    assignments={}
    for file in (EVIDENCE/"offline-assignments").glob("*.json"):
        a=json.loads(file.read_text())
        if a["inputs"]["counts"]==[4]*6 and any(s["policy"]=="balanced" and s["cores"]==a["inputs"]["profiles"] for s in systems):
            assignments[file.name]=sha(file)
    record={"utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"main":main,"controls":controls,"secondary_heterogeneous":list(secondary_heterogeneous),"flow":flow,"systems":systems,"protocol_sha256":sha(PROTOCOL),
            "isolated_costs":costs,"scalar_correctness":{c:scalar_evidence(c) for c in sorted(profiles)},
            "planner_sources":planners,"calibrated_integer_assignments":assignments,
            "search_sha256":sha(SEARCH),"coverage":audit,"coverage_sha256":sha(coverage),"note":"Scores certify only the recorded search scope. Equivalent schedules are deterministic replays, not independent inputs."}
    save(LOCK,record)
def collect_heldout():
    import re
    names=json.loads(SEARCH.read_text())["secondary_mixes_in_program_order_median_multiply_qsort_rsort_towers_vvadd"]
    reserved=re.compile(r"batch-.+-(50[1-9]|510)-[^-]+$")
    return [p for p in (EVIDENCE/"runs").glob("*-shared/*.json") if reserved.fullmatch(p.stem) or any(p.stem.startswith(m+"-") for m in names)]
def validate(parallel):
    lock=json.loads(LOCK.read_text());protocol=json.loads(PROTOCOL.read_text());assert sha(PROTOCOL)==lock["protocol_sha256"] and sha(SEARCH)==lock["search_sha256"]
    from run_cluster import cost
    assert all(cost(c,w)==v for c,values in lock["isolated_costs"].items() for w,v in values.items())
    assert all(scalar_evidence(c)==e for c,e in lock["scalar_correctness"].items())
    assert all(sha(HERE/f)==v for f,v in lock["planner_sources"].items())
    assert all(sha(EVIDENCE/"offline-assignments"/f)==v for f,v in lock["calibrated_integer_assignments"].items())
    release=sha(LOCK);mixes=json.loads(SEARCH.read_text())["secondary_mixes_in_program_order_median_multiply_qsort_rsort_towers_vvadd"]
    for s in lock["systems"]:
        tag=s["key"].split("@")[0];model=EVIDENCE/"models"/(tag+".json")
        assert sha(model)==s["model"] and all(sha(EVIDENCE/k)==v for k,v in s["calibration_evidence"].items())
        hw=EVIDENCE/("ppa" if lock["flow"]=="flat" else "partition")/tag/"report.json";assert sha(hw)==s["ppa_report"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as ex:
        # Distinct frozen systems may run concurrently. Finish a seed before
        # submitting its successors so equivalent manifests always have a
        # completed direct replay from this freeze to anchor their evidence.
        for seed in protocol["held_out_seeds"]:
            fs=[(ex.submit(evaluate,s["cores"],s["priority"],f,seed,s["policy"],DEFAULT_BUILD,None,"batch",release+"-"+s["key"]),s)
                for f in BENCH for s in lock["systems"]]
            for t,s in fs:assert t.result()["exe_sha256"]==s["exe"]
        for mix,counts in mixes.items():
            fs=[(ex.submit(evaluate,s["cores"],s["priority"],f,501,s["policy"],DEFAULT_BUILD,counts,mix,release+"-"+s["key"]+"-"+mix),s)
                for f in BENCH for s in lock["systems"]]
            for t,s in fs:assert t.result()["exe_sha256"]==s["exe"]
    allrows=collect(); rows=[r for r in allrows if r["mix"]=="batch" and r["seed"] in protocol["held_out_seeds"]]
    scores={}
    for s in lock["systems"]:
        tag=s["key"].split("@")[0];v=[r for r in rows if r["topology"]==tag and r["policy"]==s["policy"]]
        assert len(v)==60 and len({(r["foreground"],r["seed"]) for r in v})==60
        direct={r["manifest_hash"] for r in v if not r["equivalent_to"]}
        assert direct=={r["manifest_hash"] for r in v} and all(json.loads((EVIDENCE/r["source"]).read_text()).get("replay_scope")==release+"-"+s["key"] for r in v)
        scores[s["key"]]={(r["foreground"],r["seed"]):r for r in v}
    sensitivity=[]
    for bound in [1.,1.1,1.2]:
        feasible=[k for k,val in scores.items() if max(r["foreground_ratio"] for r in val.values())<=bound]
        competitors=[k for k in feasible if k in lock["controls"]]
        comp=min(competitors,key=lambda k:geo([r["cycles"] for r in scores[k].values()])) if competitors else None
        primary=scores[lock["main"]];pairs=[scores[comp][k]["cycles"]/primary[k]["cycles"] for k in primary] if comp else []
        sensitivity.append({"foreground_bound":bound,"primary_feasible":lock["main"] in feasible,"best_feasible_frozen_homogeneous":comp,"paired_geomean":geo(pairs) if pairs else None,
                            "paired_range":[min(pairs),max(pairs)] if pairs else None,"meets_improvement_threshold":bool(pairs and lock["main"] in feasible and geo(pairs)>=1.05)})
    secondary={}
    for mix,counts in mixes.items():
        vals={}
        for s in lock["systems"]:
            tag=s["key"].split("@")[0]
            cases=[r for r in allrows if r["topology"]==tag and r["policy"]==s["policy"] and r["mix"]==mix and r["seed"]==501]
            assert len(cases)==6 and {r["foreground"] for r in cases}==set(BENCH)
            for r in cases:
                raw=json.loads((EVIDENCE/r["source"]).read_text());assert raw["replay_scope"]==release+"-"+s["key"]+"-"+mix
                assert [sum(j[2]==w for j in raw["manifest"]) for w in BENCH]==counts
            vals[s["key"]]={"geometric_cycles":geo([r["cycles"] for r in cases]),"worst_foreground_ratio":max(r["foreground_ratio"] for r in cases),"by_foreground":{r["foreground"]:r["cycles"] for r in cases}}
        secondary[mix]=vals
    save(EVIDENCE/"validation-summary.json",{"freeze_sha256":sha(LOCK),"sensitivity":sensitivity,"secondary_mixes":secondary,
        "by_system":{k:{"unique_manifests":len({r["manifest_hash"] for r in val.values()}),"max_foreground_ratio":max(r["foreground_ratio"] for r in val.values()),"geomean_cycles":geo([r["cycles"] for r in val.values()])} for k,val in scores.items()}})
if __name__=="__main__":
    p=argparse.ArgumentParser();sp=p.add_subparsers(required=True,dest="stage");f=sp.add_parser("freeze");f.add_argument("main");f.add_argument("controls",nargs="+");f.add_argument("--flow",required=True,choices=["flat","partition"]);f.add_argument("--coverage",type=Path,required=True)
    f.add_argument("--secondary-heterogeneous",nargs="*",default=[])
    v=sp.add_parser("validate");v.add_argument("--jobs",type=int,default=6);a=p.parse_args()
    if a.stage=="freeze":freeze(a.main,a.controls,a.flow,a.coverage,a.secondary_heterogeneous)
    else:validate(a.jobs)
