"""Audit the finite search and snapshot it before any reserved timings exist."""
import argparse,csv,json,shutil
from build_model import EVIDENCE,HERE,save,sha
from area_bounds import bounds
from selection_audit import run
from validate_selection import LOCK,collect_heldout,freeze

def prepare(do_freeze):
    if LOCK.exists() or collect_heldout():raise RuntimeError("This is a pre-validation review only.")
    bounds();a=run();ranking=a["ranked_best_physical_and_performance"];m=ranking["1.10"]["mixed"];h=ranking["1.10"]["homogeneous"]
    local=json.loads((EVIDENCE/"planning/cache-allocation-decisions.json").read_text())
    cb=json.loads((EVIDENCE/"partition/count-bounds.json").read_text());pending=[]
    if not m or not h:pending.append("no fully measured 10%-tolerance comparison")
    if not local.get("finished"):pending.append("local cache-allocation calibration not finished")
    if cb["missing_tile_profiles"]:pending.append("unmeasured isolated area for "+str(cb["missing_tile_profiles"]))
    for k,r in a["unresolved_faster_measured_by_tolerance_and_class"].items():
        if r and (k.startswith("1.10") or k.endswith("homogeneous") or k=="1.00 mixed"):pending.append((k,[x["key"] for x in r]))
    for x in a["roster_with_incomplete_primary_performance_or_QoS_failure"]:
        if x["status"]!="performance coverage incomplete":continue
        cs=x["tag"].split("-p")[0].split("-");mixed=any(c.startswith("Little") for c in cs) and any(c.startswith("Big") for c in cs)
        rival=m if mixed else h
        if not rival or not x["optimistic_batch_cycle_bound"] or x["optimistic_batch_cycle_bound"]<=rival["calibration_cycles"]:
            pending.append(("unresolved primary topology",x["tag"]))
    print("Remaining selection questions:",pending,flush=True)
    if not do_freeze:return pending
    if pending:raise RuntimeError("Selection review is incomplete.")
    from run_cluster import BENCH
    ref=EVIDENCE/"tables/coverage-partition.csv";snap=EVIDENCE/"tables/coverage-at-freeze.csv"
    shutil.copyfile(ref,snap)
    with snap.open(encoding="utf8") as stream:rows=list(csv.DictReader(stream))
    alt=ranking["1.00"]["mixed"]
    secondary=[alt["key"]] if alt and alt["key"]!=m["key"] else []
    record={**a,"reviewed_topologies":[r["topology"] for r in rows],"topology_count":len(rows),
            "scope_evidence":{"topology_table":"tables/coverage-at-freeze.csv","snapshot_sha256":sha(snap),"count_bounds":cb,"cache_neighborhood":local},
            "primary_selection":m["key"],"independent_homogeneous_controls":a["recommended_controls"],"strict_zero_secondary":secondary,
            "limits":["The rank is for the finite design-policy space. A measured foreground failure eliminates the measured policy; omitted mappings are not conclusive.",
                      "The 15 cache distributions for each of two big-core profiles were cost-modeled; only the declared area-screened shortlist was fully simulated. Optimization across arbitrary RTL parameter values is not claimed.",
                      "All primary systems use identical external memory and common fixed-hierarchy synthesis. The separately flattened course flow is a sensitivity check.",
                      "The 24 independent RV32IM jobs arrive together. Host planning, energy, arbitrary online arrivals and general cache coherence are outside the primary metric."]}
    evidence=EVIDENCE/"selection-coverage.json";save(evidence,record)
    freeze(m["key"],a["recommended_controls"],"partition",evidence,secondary)
    print("Frozen primary",m["key"],"with",len(a["recommended_controls"]),"homogeneous controls and",secondary,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--freeze",action="store_true");prepare(p.parse_args().freeze)
