"""Recompute the scientific decision directly from raw frozen records."""
import collections,csv,hashlib,json,math,statistics,zipfile
from pathlib import Path
from build_model import EVIDENCE,HERE,ROOT,save,sha
from validate_selection import LOCK,scalar_evidence

def read(p):return json.loads(p.read_text(encoding="utf8"))
def g(xs):return math.exp(statistics.fmean(math.log(x) for x in xs))
def close(x,y):assert math.isclose(x,y,rel_tol=1e-10,abs_tol=1e-8),(x,y)
def audit():
    l=read(LOCK);seal=sha(LOCK);base=EVIDENCE;r=read(base/"release.json");v=read(base/"validation-summary.json")
    assert seal==r["freeze_sha256"]==v["freeze_sha256"] and r["report_sha256"]==sha(base/"RESULTS.md")
    assert r["validation_sha256"]==sha(base/"validation-summary.json") and l["coverage_sha256"]==sha(base/"selection-coverage.json")
    assert l["protocol_sha256"]==sha(HERE/"protocol.json") and l["search_sha256"]==sha(HERE/"search-plan.json")
    assert sha(base/"tables/coverage-at-freeze.csv")==l["coverage"]["scope_evidence"]["snapshot_sha256"]
    assert not l["coverage"]["unresolved_faster_measured_by_tolerance_and_class"]["1.10 mixed"]
    assert not l["coverage"]["unresolved_faster_measured_by_tolerance_and_class"]["1.10 homogeneous"]
    programs=read(HERE/"protocol.json")["batch"]["programs"]
    mixes=read(HERE/"search-plan.json")["secondary_mixes_in_program_order_median_multiply_qsort_rsort_towers_vvadd"]
    hashes={w:sha(ROOT/"testcases"/("perf_"+w)/"program.data") for w in programs}
    exp={w:int((ROOT/"testcases"/("perf_"+w)/"expected.txt").read_text()) for w in programs}
    points={};primary=secondary=direct=0;sys_counts={}
    budget=read(base/"partition/Big-Big-p0-shared/report.json")["area_um2"]
    for s in l["systems"]:
        key=s["key"];t,p=key.split("@");chip=base/"partition"/t/"report.json"
        assert sha(chip)==s["ppa_report"] and sha(base/"models"/(t+".json"))==s["model"]
        chipdata=read(chip);match=read(base/"matches"/(t+"-partition.json"))
        assert chipdata["area_um2"]<=budget and chipdata["timing"]["estimated_fmax_mhz"]>=300
        assert match["verified"] and match["netlist_sha256"]==chipdata["complete_netlist_sha256"] and match["exe_sha256"]==s["exe"]
        cases={};manifests={};names=set()
        for mix,counts,seeds in [("batch",[4]*6,range(501,511)),*((k,n,[501]) for k,n in mixes.items())]:
            durations=[];ratios=[]
            for seed in seeds:
                for f in programs:
                    source=base/"runs"/t/f"{mix}-{p}-{seed}-{f}.json";o=read(source);m=o["measurement"];fg=o["foreground"]
                    assert o["pass"] and o["exe_sha256"]==s["exe"] and o["latency"]==10 and not o["stress"]
                    assert o["replay_scope"]==seal+"-"+key+("" if mix=="batch" else "-"+mix)
                    assert o["topology"]==s["cores"] and o["priority"]==s["priority"] and len(o["manifest"])==len(m["jobs"])==sum(counts)
                    assert [sum(j[2]==w for j in o["manifest"]) for w in programs]==counts
                    for i,(job,desc) in enumerate(zip(m["jobs"],o["manifest"])):
                        assert job["id"]==i and desc[2]==job["name"] and desc[1]==job["result"]==exp[desc[2]] and desc[3]==hashes[desc[2]]
                        if not o.get("runtime_pool") or i<len(s["cores"]):assert desc[0]==job["core"]
                    assert m["jobs"][fg]["name"]==f and m["cycles"]==max(j["completed"] for j in m["jobs"])<=m["drained_cycles"]
                    ft=m["jobs"][fg]["completed"]/l["isolated_costs"]["Big"][f];durations.append(m["cycles"]);ratios.append(ft)
                    signature=json.dumps([o["manifest"],fg,o.get("runtime_pool",False)])
                    if o.get("equivalent_run"):
                        anchor=source.with_name(o["equivalent_run"]);aa=read(anchor)
                        assert sha(anchor)==o["equivalent_evidence_sha256"] and not aa.get("equivalent_run") and aa["replay_scope"]==o["replay_scope"]
                        assert aa["manifest"]==o["manifest"] and aa["measurement"]==m and aa["foreground"]==fg
                    else:direct+=1
                    if mix=="batch":
                        primary+=1;cases[seed,f]=(m["cycles"],ft);names.add(signature)
                        if not o.get("equivalent_run"):manifests[signature]=source.name
                    else:secondary+=1
            if mix!="batch":
                bucket=v["secondary_mixes"][mix][key];close(g(durations),bucket["geometric_cycles"]);close(max(ratios),bucket["worst_foreground_ratio"])
        assert len(cases)==60 and set(manifests)==names and len(names)==v["by_system"][key]["unique_manifests"]
        close(g([x for x,y in cases.values()]),v["by_system"][key]["geomean_cycles"]);close(max(y for x,y in cases.values()),v["by_system"][key]["max_foreground_ratio"])
        points[key]=cases;sys_counts[key]=len(names)
    main=l["main"];tag=main.split("@")[0]
    for level in v["sensitivity"]:
        b=level["foreground_bound"];fits={k for k,rr in points.items() if all(fg<=b for x,fg in rr.values())}
        test=[k for k in l["controls"] if k in fits];best=min(test,key=lambda k:g([x for x,_ in points[k].values()])) if test else None
        assert best==level["best_feasible_frozen_homogeneous"] and (main in fits)==level["primary_feasible"]
        if best:
            gain=[points[best][j][0]/points[main][j][0] for j in points[main]]
            close(g(gain),level["paired_geomean"]);close(min(gain),level["paired_range"][0]);close(max(gain),level["paired_range"][1])
            assert (g(gain)>=1.05 and main in fits)==level["meets_improvement_threshold"]
    accepted=next(x["meets_improvement_threshold"] for x in v["sensitivity"] if x["foreground_bound"]==1.10)
    assert accepted and r["primary_success"] and read(base/"frozen-config-evaluation.json")["supports_primary_hypothesis"]
    assert all(scalar_evidence(c)==e for c,e in l["scalar_correctness"].items())
    cb=l["coverage"]["scope_evidence"]["count_bounds"];assert not cb["missing_tile_profiles"]
    lim={(z["big"],z["little"]):z for z in cb["count_bounds"]};assert all(lim[k]["definitely_above_budget"] for k in ((1,5),(2,1),(3,0)))
    archive=ROOT/"output/heterogeneous/VerilogCPU-frozen-system-RTL.zip";proof=read(base/"packaging/VerilogCPU-frozen-system-RTL.json")
    assert sha(archive)==r["source_archive_sha256"]==proof["archive_sha256"] and r["independent_replay_sha256"]==sha(base/"packaging/VerilogCPU-frozen-system-RTL.json")
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        params=json.loads(z.read("parameters.json"));ident=json.loads(z.read("verification.json"));sample=json.loads(z.read("example.json"))
        assert params["cores"]==l["systems"][0]["cores"] and params["effective_core_parameters"]==read(base/"frozen-config-evaluation.json")["effective_parameters"]
        assert ident["tag"]==tag and ident["standalone_lint"]=="pass" and sample["source_measurement_sha256"]==proof["standalone_replay"]["source_measurement_sha256"]
        assert proof["standalone_replay"]["pass"] and proof["standalone_replay"]["cycles"]==sample["expected_measurement"]["cycles"]
    flat=read(base/"flat-sensitivity.json");assert flat["freeze_sha256"]==seal and flat["flat_candidate"]==tag
    for filename,n in [("frozen-pairs.csv",60),("frozen-resource-use.csv",60*sum(len(s["cores"]) for s in l["systems"]))]:
        with (base/"tables"/filename).open(encoding="utf8") as f:assert len(list(csv.DictReader(f)))==n
    diag=read(base/"release-diagnostics.json");assert diag["freeze_sha256"]==seal and diag["cooperative_checks"]==126 and diag["cold_worker_smoke"]
    for pth in (base/"figures/calibration-area-throughput-partition.png",base/"figures"/("cooperative-"+tag+".png")):assert pth.stat().st_size>0
    out={"all_checks_passed":True,"primary_success":accepted,"freeze_sha256":seal,"release_sha256":sha(base/"release.json"),
         "calibration_topologies_in_snapshot":l["coverage"]["topology_count"],"frozen_system_policy_pairs":len(l["systems"]),
         "primary_rows_verified":primary,"secondary_rows_verified":secondary,"direct_rtl_runs_across_both_suites":direct,
         "primary_distinct_manifests_by_system":sys_counts,"cooperative_cases":126,"flat_candidate_fits":flat["flat_candidate_fits"],
         "flat_timing_passes":flat["flat_candidate_meets_300mhz"],"standalone_frozen_replay_cycles":proof["standalone_replay"]["cycles"]}
    save(base/"release-audit.json",out);print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=="__main__":audit()
