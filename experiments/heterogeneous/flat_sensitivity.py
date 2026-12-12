"""Independent implementation check against the flattened reference budget.
This does not change the frozen primary selection or its hierarchy.
"""
import argparse,json
from build_model import EVIDENCE,save,sha
from match_ppa import verify
from summarize import ppa
from validate_selection import LOCK
def compare():
    lock=json.loads(LOCK.read_text());tag=lock["main"].split("@")[0];reference="Big-Big-p0-shared"
    rt=ppa(reference,"flat");hw=ppa(tag,"flat")
    if not rt or not hw:return None
    rr=verify(reference,"flat");cr=verify(tag,"flat")
    assert cr["exe_sha256"]==next(s["exe"] for s in lock["systems"] if s["key"]==lock["main"])
    out={"freeze_sha256":sha(LOCK),"primary_flow":lock["flow"],"flat_reference":reference,"flat_reference_um2":rt[0],"flat_reference_mhz":rt[1],
         "flat_candidate":tag,"flat_candidate_um2":hw[0],"flat_candidate_mhz":hw[1],"flat_headroom_um2":rt[0]-hw[0],
         "flat_candidate_fits":hw[0]<=rt[0]+1e-6,"flat_candidate_meets_300mhz":hw[1]>=300,
         "reference_netlist_sha256":rr["netlist_sha256"],"candidate_netlist_sha256":cr["netlist_sha256"],
         "scope":"Course whole-design flattening on the frozen candidate and identical-feature budget reference. No flat-flow throughput superiority claim over other homogeneous designs."}
    save(EVIDENCE/"flat-sensitivity.json",out);return out
if __name__=="__main__":
    result=compare();print(result if result else "The flattened candidate or reference has no complete area and STA result yet.")
