"""Map real shared CPU tiles once, map the real cluster shell, then link all cells
and run full-chip STA. Separate this uniform fixed-hierarchy experiment from the
course's flattened full-chip results. No area or delay is assigned to an opaque tile.
"""
import argparse, collections, functools, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from build_model import ROOT,HERE,EVIDENCE,DEFAULT_BUILD,save,sha,profile
from build_cluster import generate
from shared_tile import shared_core
from measure_ppa import measure
sys.path.insert(0,str(ROOT/"scripts"))
from timing import analyze
from synth import quote,run_yosys

HOST=Path("F:/CPU2026CourseTools/win54fc150")
PORTS="""input wire clock,reset,output wire [31:0] araddr,awaddr,wdata,
 output wire [3:0] wstrb,output wire arvalid,awvalid,wvalid,rready,bready,
 input wire arready,awready,wready,rvalid,bvalid,input wire [31:0] rdata,input wire [1:0] rresp,bresp"""
def tilekey(p):return "shared-tile-"+p
def tilepath(p,base):return base/"physical"/tilekey(p)/"synth/opt"
def tile(p,base):
    src=base/"partition"/("template-"+p);src.mkdir(parents=True,exist_ok=True)
    key=tilekey(p);f=src/"cluster_top.sv"
    params=",".join(f".{k}({v})" for k,v in profile(p).items())
    f.write_text(f"module student_top({PORTS});\nhetero_cpu_tile #({params}) tile(.debug_error(),.debug_instret(),.debug_core_cycles(),.*);\nendmodule\n")
    (src/"cpu_core.v").write_text(shared_core())
    for m in ("cluster_fabric.sv","cluster_sequencer.sv"):(src/m).write_text("// Shell is mapped after composing this shared tile.\n")
    from build_model import inputs
    sig={str(x):sha(x) for x in [f,src/"cpu_core.v",*inputs(),*(ROOT/"rtl").rglob("*.vh"),ROOT/"rv32im_defs.vh",HERE/"measure_ppa.py"]}
    tag=EVIDENCE/"ppa"/key/"partition-input.json"
    if tag.exists() and json.loads(tag.read_text())==sig and (tilepath(p,base)/"mapped.v").exists() and (EVIDENCE/"ppa"/key/"result.json").exists():
        r=json.loads((EVIDENCE/"ppa"/key/"result.json").read_text())
        if r["exit_code"]==0 and sha(tilepath(p,base)/"mapped.v")==r["netlist_sha256"]:return
    measure(key,base,src);save(tag,sig)

def renamed_netlist(p,base):
    text=(tilepath(p,base)/"mapped.v").read_text()
    names=re.findall(r"(?m)^module\s+([A-Za-z_][A-Za-z_0-9]*)\s*\(",text)
    if len(names)!=len(re.findall(r"(?m)^module\s",text)) or "student_top" not in names:raise ValueError(names)
    rename={n:("core_"+p if n=="student_top" else "core_"+p+"_"+n) for n in names}
    return re.sub(r"(?<![A-Za-z_0-9$])("+"|".join(map(re.escape,names))+r")(?![A-Za-z0-9_$])",lambda m:rename[m[0]],text)

def restore_tool_path(fn):
    @functools.wraps(fn)
    def wrapped(*args,**kwargs):
        prior=os.environ.get("PATH")
        try:return fn(*args,**kwargs)
        finally:
            if prior is None:os.environ.pop("PATH",None)
            else:os.environ["PATH"]=prior
    return wrapped

@restore_tool_path
def compose(cores,p,base,area_only=False):
    for m in dict.fromkeys(cores):tile(m,base)
    key="-".join(cores)+f"-p{p}-shared"
    out=base/"partition"/key;out.mkdir(parents=True,exist_ok=True)
    src=out/"source";generate(cores,p,src,True)
    rtl=(src/"cluster_top.sv").read_text()
    for i,model in enumerate(cores):
        rtl,n=re.subn(r"hetero_cpu_tile #\([^\n]*\) tile"+str(i)+r"\(","core_"+model+" tile"+str(i)+"(",rtl)
        assert n==1
    rtl,n=re.subn(r",\.debug_error\(errors\[\d+\]\),\s*\.debug_core_cycles\(\),\.debug_instret\(\)", "",rtl)
    assert n==len(cores)
    decl=out/"shell_input.sv";decl.write_text(rtl+"\n"+"\n".join(f"(* blackbox *) module core_{c}({PORTS}); endmodule" for c in dict.fromkeys(cores)))
    names=["cluster_fabric.sv","cluster_sequencer.sv"];libs=sorted((HOST/"asap7/lib").glob("*.lib"));assert len(libs)==5
    ys=HOST/"yosys/bin/yosys.exe";abc=HOST/"yosys/bin/yosys-abc.exe";sta=HOST/"opensta/bin/sta.exe"
    os.environ["PATH"]=os.pathsep.join(["F:/c26/msys64/mingw64/bin","F:/c26/msys64/usr/bin",os.environ["PATH"]])
    constraints=out/"abc.constr";constraints.write_text("set_driving_cell INVx1_ASAP7_75t_R\nset_load 5\n")
    largs=" ".join("-liberty "+quote(x) for x in libs)
    run_yosys(ys,out,"shell",[*(f"read_verilog -sv {quote(src/n)}" for n in names),f"read_verilog -sv {quote(decl)}",*("read_liberty -lib -ignore_miss_func "+quote(l) for l in libs),
        "hierarchy -check -top student_top","synth -top student_top -noabc -flatten","check -assert","select -assert-none a:init t:$dlatch* t:$_DLATCH*",
        "dfflibmap -liberty "+quote(next(x for x in libs if "_SEQ_" in x.name)),f"abc -exe {quote(abc)} {largs} -constr {quote(constraints)} -D 1000","clean","delete t:$scopeinfo","clean -purge",
        "hilomap -hicell TIEHIx1_ASAP7_75t_R H -locell TIELOx1_ASAP7_75t_R L","check -assert -mapped",
        "tee -o "+quote(out/"shell-stat.json")+" stat -json "+largs,
        "write_verilog -noattr -noexpr "+quote(out/"shell_mapped.v")])
    shell=(out/"shell_mapped.v").read_text()
    assert len(re.findall(r"(?m)^module ",shell))==1
    assert collections.Counter(re.findall(r"(?m)^  core_(\w+) tile\d+ \(",shell))==collections.Counter(cores)
    (out/"mapped.v").write_text(shell+"\n"+"\n".join(renamed_netlist(c,base) for c in dict.fromkeys(cores)))
    ram={}
    for c in dict.fromkeys(cores):
        for l in (tilepath(c,base)/"ram").glob("*.lib"):
            if l.name in ram:assert sha(l)==sha(ram[l.name])
            ram[l.name]=l
    all_libs=libs+list(ram.values())
    # Check the re-read, linked complete design against leaf cell libraries.
    run_yosys(ys,out,"linked",[*("read_liberty -lib -ignore_miss_func "+quote(l) for l in all_libs),
        "read_verilog "+quote(out/"mapped.v"),"hierarchy -check -top student_top","check -assert -mapped",
        "tee -o "+quote(out/"linked-stat.json")+" stat -json "+" ".join("-liberty "+quote(l) for l in all_libs)])
    stats=json.loads((out/"linked-stat.json").read_text())
    area=stats["design"]["area"]
    # An independent check from the actual linked shell cell counts and tile-area reports.
    shellstat=json.loads((out/"shell-stat.json").read_text())["modules"]["\\student_top"]; local=shellstat["area"]
    assert all(t.endswith("_ASAP7_75t_R") or t.removeprefix("\\").removeprefix("core_") in cores for t in shellstat["num_cells_by_type"])
    tileareas=[json.loads((tilepath(c,base)/"area.json").read_text())["area_um2"] for c in cores]
    if abs(area-local-sum(tileareas))>max(0.05,0.00002*area):raise ValueError(("hierarchy area mismatch",area,local,tileareas))
    dst=EVIDENCE/"partition"/key;dst.mkdir(parents=True,exist_ok=True)
    area_record={"topology":cores,"priority":p,"area_um2":area,"shell_um2":local,"tile_areas_um2":tileareas,"complete_netlist_sha256":sha(out/"mapped.v"),
                 "library_hash":{l.name:sha(l) for l in all_libs},"tile_hash":{c:sha(tilepath(c,base)/"mapped.v") for c in dict.fromkeys(cores)},
                 "shell_sources":{f.name:sha(f) for f in [decl,*[src/n for n in names]]}}
    save(dst/"area-screen.json",area_record)
    if area_only:return area_record
    timing=analyze(str(sta),out,all_libs,1.0,"clock")
    for file in ["linked-stat.json","timing.rpt","constraints.sdc","timing_checks.rpt","clock_checks.rpt","shell.ys","linked.ys"]:
        shutil.copyfile(out/file,dst/file)
    save(dst/"report.json",{**area_record,"flow":"mapped tile partitions, mapped complete shell, linked full-chip STA and re-read netlist area","timing":timing})
    print("complete hierarchical PPA",key,area,timing["estimated_fmax_mhz"],flush=True)

@restore_tool_path
def finish_screened(cores,p,base):
    """Time the exact chip already re-read for area. Never remap it between
    gates; validate every saved physical input before reusing the netlist."""
    key="-".join(cores)+f"-p{p}-shared";out=base/"partition"/key;dst=EVIDENCE/"partition"/key
    area=json.loads((dst/"area-screen.json").read_text())
    assert cores==area["topology"] and p==area["priority"] and sha(out/"mapped.v")==area["complete_netlist_sha256"]
    for n,h in area["shell_sources"].items():
        assert sha((out if n=="shell_input.sv" else out/"source")/n)==h,(key,n)
    libs={l.name:l for l in (HOST/"asap7/lib").glob("*.lib")}
    for c in dict.fromkeys(cores):
        assert sha(tilepath(c,base)/"mapped.v")==area["tile_hash"][c]
        for l in (tilepath(c,base)/"ram").glob("*.lib"):
            if l.name in libs:assert sha(l)==sha(libs[l.name])
            libs[l.name]=l
    assert {n:sha(l) for n,l in libs.items()}==area["library_hash"]
    os.environ["PATH"]=os.pathsep.join(["F:/c26/msys64/mingw64/bin","F:/c26/msys64/usr/bin",os.environ["PATH"]])
    timing=analyze(str(HOST/"opensta/bin/sta.exe"),out,[libs[n] for n in area["library_hash"]],1.0,"clock")
    for name in ["linked-stat.json","timing.rpt","constraints.sdc","timing_checks.rpt","clock_checks.rpt","shell.ys","linked.ys"]:shutil.copyfile(out/name,dst/name)
    save(dst/"report.json",{**area,"flow":"mapped tile partitions, mapped complete shell, linked full-chip STA and re-read netlist area","timing":timing})
    print("timed the area-screened complete netlist",key,area["area_um2"],timing["estimated_fmax_mhz"],flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("specs",nargs="+");p.add_argument("--tile-only",action="store_true");p.add_argument("--area-only",action="store_true");p.add_argument("--scratch",type=Path,default=DEFAULT_BUILD);p.add_argument("--priority",type=int,default=0)
    a=p.parse_args()
    for spec in a.specs:
        if a.tile_only:tile(spec,a.scratch)
        else:compose(spec.split(","),a.priority,a.scratch,a.area_only)
