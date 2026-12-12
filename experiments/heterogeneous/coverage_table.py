"""Make an audit-ready matrix of the measured design space and explicit gaps."""
import argparse,json
from collections import defaultdict
from build_model import EVIDENCE,save
from physical_search import roster
from summarize import collect,summary,ppa,csvfile
def coverage(flow):
    rows=collect();group=defaultdict(list)
    for r in summary(rows):group[r["topology"]].append(r)
    top=roster()
    for path in (EVIDENCE/"models").glob("*-shared.json"):
        spec=json.loads(path.read_text())
        if spec.get("exit_code")==0:top.setdefault(path.stem,(spec["topology"],spec["priority"]))
    if flow=="partition":
        for path in (EVIDENCE/"partition").glob("*-shared/area-screen.json"):
            spec=json.loads(path.read_text());top.setdefault(path.parent.name,(spec["topology"],spec["priority"]))
    budget=ppa("Big-Big-p0-shared",flow);out=[]
    refsrc=EVIDENCE/"partition/Big-Big-p0-shared/area-screen.json"
    measured_ref=budget[0] if budget else None
    floor_inputs={}
    floor_file=EVIDENCE/"partition/count-bounds.json"
    if flow=="partition" and refsrc.exists():
        actual=json.loads(refsrc.read_text());measured_ref=actual["area_um2"]
        if floor_file.exists():
            floors=json.loads(floor_file.read_text())
            if floors["reference_netlist_sha256"]==actual["complete_netlist_sha256"]:floor_inputs=floors["mapped_tile_um2"]
    bounds=json.loads((EVIDENCE/"width-bound.json").read_text())
    for tag,(cores,p) in top.items():
        tested=group[tag];hardware=ppa(tag,flow);area=hardware[0] if hardware else None;freq=hardware[1] if hardware else None
        area_src=EVIDENCE/"partition"/tag/"area-screen.json"
        if area is None and flow=="partition" and area_src.exists():area=json.loads(area_src.read_text())["area_um2"]
        small=all(c in bounds["profiles"] for c in cores)
        valid=[r for r in tested if r["complete"] and r["worst_foreground_ratio"]<=1.1]
        best=min(valid,key=lambda r:r["geometric_cycles"]) if valid else None
        lower=sum(floor_inputs[c] for c in cores) if all(c in floor_inputs for c in cores) else None
        if small:why="excluded by single-thread width bound"
        elif area is not None and measured_ref and area>measured_ref:why="above complete-system area budget"
        elif lower and measured_ref and lower>measured_ref+0.05:why="mapped tiles alone exceed the complete reference area"
        elif hardware and (freq or 0)<300:why="timing below 300 MHz"
        elif best and hardware and budget:why="feasible"
        elif best:why="performance candidate; physical test incomplete"
        elif tested and all(r["worst_foreground_ratio"]>1.1 for r in tested):why="foreground failed for every measured mapping"
        else:why="performance coverage incomplete"
        out.append({"topology":tag,"cores":",".join(cores),"priority":p,"status":why,"flow":flow,"area_um2":area,"fmax_mhz":freq,
                    "tile_only_area_lower_bound_um2":lower,"reference_um2":measured_ref,
                    "qualified_calibration_cycles":best["geometric_cycles"] if best else None,"qualified_policy":best["policy"] if best else None,
                    "tested_policies":",".join(r["policy"] for r in tested),"complete_policies":",".join(r["policy"] for r in tested if r["complete"])})
    out.sort(key=lambda r:(r["qualified_calibration_cycles"] is None,r["qualified_calibration_cycles"] or 0,r["topology"]))
    csvfile(EVIDENCE/"tables"/("coverage-"+flow+".csv"),list(out[0]),out)
    for row in out[:8]:print(row["topology"],row["qualified_policy"],round(row["qualified_calibration_cycles"] or 0),row["status"])
    return out
if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("--flow",choices=["flat","partition"],default="partition");coverage(q.parse_args().flow)
