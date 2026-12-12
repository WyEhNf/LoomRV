"""Conservative count bounds for the fixed-hierarchy physical experiment.
The linked reference includes the shell. A candidate lower bound omits its
nonnegative shell area. It can rule out a proposed count, never qualify one.
"""
import json
from build_model import DEFAULT_BUILD,EVIDENCE,HERE,sha,save
from partition_ppa import tilekey,tilepath
from physical_search import roster
from summarize import csvfile

def bounds(base=DEFAULT_BUILD):
    tag="Big-Big-p0-shared";ref=EVIDENCE/"partition"/tag/"area-screen.json"
    if not ref.exists():return None
    actual=json.loads(ref.read_text());ref_area=actual["area_um2"]
    assert actual["complete_netlist_sha256"]==sha(base/"partition"/tag/"mapped.v")
    assert abs(ref_area-actual["shell_um2"]-sum(actual["tile_areas_um2"]))<0.05
    profiles=json.loads((HERE/"profiles.json").read_text())
    area={};hashes={}
    for c in profiles:
        folder=EVIDENCE/"ppa"/tilekey(c);path=folder/"partition-input.json"
        if not path.exists():continue
        r=json.loads((folder/"report.json").read_text());res=json.loads((folder/"result.json").read_text())
        if not (res["exit_code"]==0 and res["netlist_sha256"]==sha(tilepath(c,base)/"mapped.v")):continue
        a=r["area"]["area_um2"];assert a>0;area[c]=a;hashes[c]=res["netlist_sha256"]
    top=roster()
    for m in (EVIDENCE/"models").glob("*-shared.json"):
        s=json.loads(m.read_text())
        if s["exit_code"]==0:top.setdefault(m.stem,(s["topology"],s["priority"]))
    rows=[];known={}
    for key,(cores,p) in top.items():
        if not all(c in area for c in cores):continue
        floor=sum(area[c] for c in cores);excl=floor>ref_area+0.05
        known[key]=floor
        rows.append({"topology":key,"tile_only_lower_bound_um2":floor,"complete_reference_um2":ref_area,
                     "minimum_excess_um2":max(0,floor-ref_area),"definitely_above_budget":excl})
    rows.sort(key=lambda x:x["topology"])
    if rows:csvfile(EVIDENCE/"tables/partition-area-bounds.csv",list(rows[0]),rows)
    families={}
    for tier in (1,3):
        candidates=[k for k,x in profiles.items() if x["tier"]==tier]
        if all(k in area for k in candidates):
            cheapest=min(candidates,key=area.get);families[tier]={"profile":cheapest,"um2":area[cheapest]}
    count_bounds=[]
    if len(families)==2:
        # Floors in the uniform hierarchy are additive for every mix of these
        # independently mapped tile profiles, including arrangements not built.
        for b in range(int(ref_area/families[3]["um2"])+2):
            for l in range(int(ref_area/families[1]["um2"])+2):
                floor=b*families[3]["um2"]+l*families[1]["um2"]
                count_bounds.append(dict(big=b,little=l,minimum_tile_um2=floor,definitely_above_budget=floor>ref_area+0.05))
    save(EVIDENCE/"partition/count-bounds.json",{"reference":tag,"reference_um2":ref_area,"reference_netlist_sha256":actual["complete_netlist_sha256"],
        "domain":"same fixed-hierarchy synthesis only; private caches and transistors are never shared between replicated tile instances; top-level shell is omitted from the candidate lower bound",
        "mapped_tile_um2":area,"mapped_tile_netlist_sha256":hashes,"missing_tile_profiles":sorted(set(profiles)-set(area)),
        "complete_tier_minima":families,"count_bounds":count_bounds})
    print("Complete reference area",round(ref_area,2),"um2;",len(rows),"mapped combinations;",sum(x["definitely_above_budget"] for x in rows),"already exceed it without a shell")
    return ref_area,known
if __name__=="__main__":bounds()
