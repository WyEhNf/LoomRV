"""Verify the measured hardware and simulator specialize the same CPU tiles and
interfaces. Word-simulation RAM and library-backed physical RAM are deliberately
different implementations of the original course memory macros.
"""
import argparse,json,tempfile
from pathlib import Path
from build_model import DEFAULT_BUILD,ROOT,EVIDENCE,profile,sha,save,inputs
from build_cluster import generate
from partition_ppa import tilekey,tilepath
def verify(tag,flow,base=DEFAULT_BUILD):
    rec=json.loads((EVIDENCE/"models"/(tag+".json")).read_text());cores=rec["topology"];priority=rec["priority"]
    assert rec["shared"] and rec["exit_code"]==0 and rec["parameters"]==[profile(c) for c in cores]
    gen=base/"clusters"/tag;exe=gen/"obj/sim_cluster.exe";assert rec["exe_sha256"]==sha(exe)
    for f,h in rec["source_hash"].items():assert Path(f).is_file() and sha(Path(f))==h,("stale simulator input",f)
    with tempfile.TemporaryDirectory(dir=base) as check:
        snap=Path(check);generate(cores,priority,snap,True)
        for f in ["cluster_fabric.sv","cluster_sequencer.sv","cluster_top.sv","cluster_sim.sv","cpu_core.v"]:
            assert sha(snap/f)==sha(gen/f),("generated source mismatch",f)
    if flow=="flat":
        evidence=EVIDENCE/"ppa"/tag;physical=base/"physical"/tag/"source";r=json.loads((evidence/"report.json").read_text())
        manifest=json.loads((evidence/"input.json").read_text())["sources"]
        for f in ["cluster_fabric.sv","cluster_sequencer.sv","cluster_top.sv"]:
            assert sha(gen/f)==manifest["verilog/"+f]==sha(physical/"verilog"/f)
        assert sha(gen/"cpu_core.v")==manifest["rtl/cpu_core.v"]==sha(physical/"rtl/cpu_core.v")
        for path in inputs():
            rel=path.relative_to(ROOT).as_posix()
            if rel=="rtl/cpu_core.v":continue
            if rel=="rtl/course/student_top.v":
                assert (physical/rel).read_text()==path.read_text().replace("module student_top #(","module hetero_cpu_tile #(",1)
            else:assert sha(path)==sha(physical/rel),("physical source differs",rel)
        net=base/"physical"/tag/"synth/opt/mapped.v";net_hash=json.loads((evidence/"result.json").read_text())["netlist_sha256"]
        assert net_hash==sha(net)
    else:
        evidence=EVIDENCE/"partition"/tag;r=json.loads((evidence/"report.json").read_text())
        physical=base/"partition"/tag
        for f in ["cluster_fabric.sv","cluster_sequencer.sv"]:
            assert sha(gen/f)==r["shell_sources"][f]
        assert sha(physical/"shell_input.sv")==r["shell_sources"]["shell_input.sv"]
        assert sha(gen/"cluster_top.sv")==sha(physical/"source/cluster_top.sv")
        for c in dict.fromkeys(cores):
            key=tilekey(c);special=base/"partition"/("template-"+c)
            bound=json.loads((EVIDENCE/"ppa"/key/"partition-input.json").read_text())
            for f,h in bound.items():assert sha(Path(f))==h,("stale tile input",c,f)
            assert sha(special/"cpu_core.v")==sha(gen/"cpu_core.v")
            assert sha(tilepath(c,base)/"mapped.v")==r["tile_hash"][c]
            params=",".join(f".{k}({v})" for k,v in profile(c).items())
            assert "hetero_cpu_tile #("+params+") tile(" in (special/"cluster_top.sv").read_text()
        net_hash=r["complete_netlist_sha256"];assert sha(physical/"mapped.v")==net_hash
    out={"verified":True,"tag":tag,"flow":flow,"cores":cores,"exe_sha256":rec["exe_sha256"],"netlist_sha256":net_hash,
         "ppa_report_sha256":sha(evidence/"report.json"),"simulation_build_sha256":sha(EVIDENCE/"models"/(tag+".json"))}
    save(EVIDENCE/"matches"/(tag+"-"+flow+".json"),out);return out
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("tag");a.add_argument("--flow",choices=["flat","partition"],required=True);x=a.parse_args();print(verify(x.tag,x.flow))
