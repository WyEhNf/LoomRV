"""Rank calibration evidence and identify specific unresolved rivals.
No held-out durations, schedules, or outcomes enter selection.
"""
import argparse,csv,json
from collections import defaultdict
from build_model import EVIDENCE,HERE,save,sha
from coverage_table import coverage
from summarize import collect,summary

def run():
    flow="partition";space=coverage(flow);hw={r["topology"]:r for r in space}
    table=summary(collect());known=json.loads((HERE/"profiles.json").read_text())
    ref=hw["Big-Big-p0-shared"]["area_um2"];assert ref
    width=json.loads((EVIDENCE/"width-bound.json").read_text())
    def kinds(r):return [known[c]["tier"] for c in r["topology"].split("-p")[0].split("-")]
    def cls(r):
        cores=r["topology"].split("-p")[0].split("-")
        return "mixed" if len(set(kinds(r)))==2 else "homogeneous" if len(set(cores))==1 else "same-tier nonidentical"
    def state(r):
        t=hw[r["topology"]]
        if set(kinds(r))=={1}:return "single-thread dispatch bound"
        if t["area_um2"] is not None and t["area_um2"]>ref+1e-6:return "linked area exceeds reference"
        if (t["tile_only_area_lower_bound_um2"] or 0)>ref+0.05:return "mapped tile area bound exceeds reference"
        if t["fmax_mhz"] is not None and t["fmax_mhz"]<300:return "fails timing"
        return "qualified hardware" if t["area_um2"] is not None and t["fmax_mhz"] is not None else "physical qualification incomplete"
    def key(r):return (r["geometric_cycles"],hw[r["topology"]]["area_um2"] or float("inf"),r["worst_foreground_ratio"],r["topology"],r["policy"])
    def label(r):return r["topology"]+"@"+r["policy"]
    def rec(r):
        return {"key":label(r),"calibration_cycles":r["geometric_cycles"],"max_foreground_ratio":r["worst_foreground_ratio"],
                "area_um2":hw[r["topology"]]["area_um2"],"fmax_mhz":hw[r["topology"]]["fmax_mhz"],"physical_status":state(r)}
    ranks={};rivals={};recommended=[]
    for bound in (1.0,1.10,1.20):
        eligible=[r for r in table if r["complete"] and r["worst_foreground_ratio"]<=bound]
        levels={}
        for target in ("mixed","homogeneous"):
            measured=sorted((r for r in eligible if cls(r)==target),key=key)
            fit=[r for r in measured if state(r)=="qualified hardware"]
            best=fit[0] if fit else None
            levels[target]=rec(best) if best else None
            rivals[f"{bound:.2f} {target}"]=[rec(r) for r in measured if state(r)=="physical qualification incomplete" and (not best or key(r)<=key(best))]
            if target=="homogeneous" and best:recommended.append(label(best))
        ranks[f"{bound:.2f}"]=levels
    if ranks["1.10"]["homogeneous"]:
        near=ranks["1.10"]["homogeneous"]["calibration_cycles"]*1.005
        for r in sorted(table,key=lambda r:(r["topology"],r["policy"])):
            if cls(r)=="homogeneous" and r["complete"] and r["worst_foreground_ratio"]<=1.10 and state(r)=="qualified hardware":
                if r["geometric_cycles"]<=near or r["topology"]=="Big-Big-p0-shared" and r["policy"]=="balanced":recommended.append(label(r))
        runtime=sorted((r for r in table if cls(r)=="homogeneous" and r["policy"]=="runtime-fifo" and r["complete"]
                        and r["worst_foreground_ratio"]<=1.10 and state(r)=="qualified hardware"),key=key)
        if runtime:recommended.append(label(runtime[0]))
    incomplete=[]
    for tag,t in hw.items():
        rows=[r for r in table if r["topology"]==tag];cores=t["cores"].split(",")
        slots=sum(2 if known[c]["tier"]==3 else 1 for c in cores)
        bound=width["batch_lower_bound_by_total_dispatch_width"].get(str(slots))
        if not rows or not any(r["complete"] and r["worst_foreground_ratio"]<=1.1 for r in rows):
            incomplete.append({"tag":tag,"status":t["status"],"optimistic_batch_cycle_bound":bound,
                               "partial_or_complete_policies":[{"name":r["policy"],"cases":r["scenarios"],"max_observed_foreground_ratio":r["worst_foreground_ratio"]} for r in rows]})
    outfile=EVIDENCE/"planning/selection-audit.json"
    record={"phase":"calibration only","primary_flow":flow,"complete_reference_um2":ref,
            "ranked_best_physical_and_performance":ranks,"unresolved_faster_measured_by_tolerance_and_class":rivals,
            "recommended_primary":ranks["1.10"]["mixed"]["key"] if ranks["1.10"]["mixed"] else None,
            "recommended_controls":list(dict.fromkeys(recommended)),"roster_with_incomplete_primary_performance_or_QoS_failure":incomplete,
            "reviewed_topologies":len(space),"coverage_table_sha256":sha(EVIDENCE/"tables/coverage-partition.csv"),
            "search_limits":"Finite local search over core count, front-end width and queue, and private cache/filter configurations in search-plan.json; modeled allocations are not measured performance. Incomplete rows with a partial foreground failure exclude that mapping only."}
    save(outfile,record)
    print("Qualified calibration leaders",ranks["1.10"])
    for c in ("mixed","homogeneous"):
        print("Faster points waiting for hardware",c,[r["key"] for r in rivals["1.10 "+c]])
    print("Suggested controls",record["recommended_controls"])
    return record
if __name__=="__main__":run()
