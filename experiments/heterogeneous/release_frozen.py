"""Validate and package an already frozen system. This entry point cannot select hardware."""
import argparse,concurrent.futures,json,subprocess,sys
from build_model import DEFAULT_BUILD,EVIDENCE,HERE,ROOT,save,sha
from validate_selection import LOCK,validate
from run_cluster import BENCH

def chosen():
    lock=json.loads(LOCK.read_text());s=next(s for s in lock["systems"] if s["key"]==lock["main"])
    return lock,s,s["key"].split("@")[0]

def diagnostics():
    from calibrate import evaluate
    from cooperative_study import study
    from independent_ports import probe
    from dispatch_costs import run as turnaround
    from measure_planner import measure
    lock,s,tag=chosen();cores=s["cores"];p=s["priority"]
    # These additional comparisons are after selection and never alter the freeze.
    subprocess.run([sys.executable,str(HERE/"run_cluster.py"),*cores,"--priority",str(p),"--suite","smoke","--shared"],cwd=ROOT,check=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for method in ("aware","balanced","runtime-fifo"):
            for seed in (101,103):
                fs=[pool.submit(evaluate,cores,p,f,seed,method,DEFAULT_BUILD) for f in BENCH]
                for t in fs:assert t.result()["pass"]
    if s["policy"]!="runtime-fifo":
        for f in ("rsort","vvadd"):probe(cores,p,f,101,DEFAULT_BUILD,s["policy"])
    turnaround(cores,p);measure(cores,p,150);study(cores,p,DEFAULT_BUILD,[1,4,16],[0,503],3)
    coop=json.loads((EVIDENCE/"cooperative"/tag/"study-index.json").read_text())
    assert len(coop["rows"])==126 and all(r["exe_sha256"]==s["exe"] for r in coop["rows"])
    save(EVIDENCE/"release-diagnostics.json",{"freeze_sha256":sha(LOCK),"model":tag,"cooperative_checks":126,
         "independent_port_workloads":[] if s["policy"]=="runtime-fifo" else ["rsort","vvadd"],"cold_worker_smoke":True})

def write_report(path,flow,tag):
    from final_results import publish as report
    accepted=report();out=EVIDENCE/"RESULTS.md"
    with out.open("a",encoding="utf8") as f:
        f.write("\n## 复现\n\n[冻结配置的可运行 RTL 包](../../output/heterogeneous/VerilogCPU-frozen-system-RTL.zip)内含顶层、展开参数、六种程序、例程与测试平台。已从新目录编译并逐项重放一次预留批次。[独立编译与重放记录](packaging/VerilogCPU-frozen-system-RTL.json)给出源包和网表校验值。\n\n"
                +"[面积与校准吞吐图](figures/calibration-area-throughput-"+flow+".png) · [分块加速图](figures/cooperative-"+tag+".png)\n")
    save(EVIDENCE/"release.json",{"primary_success":accepted,"freeze_sha256":sha(LOCK),"report_sha256":sha(out),
         "source_archive_sha256":sha(path),"independent_replay_sha256":sha(EVIDENCE/"packaging/VerilogCPU-frozen-system-RTL.json"),
         "validation_sha256":sha(EVIDENCE/"validation-summary.json")})
    print("Report and verified source package saved. Primary success:",accepted,flush=True)

def publish():
    from coverage_table import coverage
    from export_system import export
    from plot_results import draw
    from replay_archive import check
    from flat_sensitivity import compare
    from summarize import export as metrics
    lock,s,tag=chosen();flow=lock["flow"];verified=json.loads((EVIDENCE/"validation-summary.json").read_text())
    assert sha(LOCK)==verified["freeze_sha256"]==json.loads((EVIDENCE/"release-diagnostics.json").read_text())["freeze_sha256"]
    path=ROOT/"output/heterogeneous/VerilogCPU-frozen-system-RTL.zip"
    row=EVIDENCE/"runs"/tag/("batch-"+s["policy"]+"-501-rsort.json")
    assert json.loads(row.read_text())["replay_scope"]==sha(LOCK)+"-"+s["key"]
    export(tag,flow,path,example_source=row);check(path)
    metrics("validation");coverage(flow);draw(tag,"calibration");draw(tag,"validation");compare();write_report(path,flow,tag)

def refresh():
    lock,s,tag=chosen();old=json.loads((EVIDENCE/"release.json").read_text());path=ROOT/"output/heterogeneous/VerilogCPU-frozen-system-RTL.zip"
    proof=EVIDENCE/"packaging/VerilogCPU-frozen-system-RTL.json"
    assert old["freeze_sha256"]==sha(LOCK) and old["validation_sha256"]==sha(EVIDENCE/"validation-summary.json")
    assert old["independent_replay_sha256"]==sha(proof) and old["source_archive_sha256"]==sha(path)==json.loads(proof.read_text())["archive_sha256"]
    write_report(path,lock["flow"],tag)

if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("phase",choices=["all","validation","diagnostics","publish","refresh"]);q.add_argument("--jobs",type=int,default=6);args=q.parse_args()
    if args.phase=="all":
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            v=pool.submit(validate,args.jobs);d=pool.submit(diagnostics);v.result();d.result()
        publish()
    elif args.phase=="validation":validate(args.jobs)
    elif args.phase=="diagnostics":diagnostics()
    elif args.phase=="refresh":refresh()
    else:publish()
