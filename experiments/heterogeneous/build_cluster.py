"""Generate synthesizable full topology and compile its complete RTL simulator."""
import argparse
from pathlib import Path
import json, os, shutil, subprocess, time
from build_model import ROOT,HERE,KIT,DEFAULT_BUILD,EVIDENCE,inputs,profile,setup,sha,save

def generator_hash(shared):
    names=["build_cluster.py","cluster_main.cpp","cluster_fabric.sv",
           "cluster_pool.sv" if shared else "cluster_sequencer.sv"]
    if shared:names+=["shared_ram.hpp","uncached_aperture.vh","shared_tile.py"]
    return {f:sha(HERE/f) for f in names}

def generate(cores,protect,out,shared=False):
    n=len(cores); iw=max(1,(n-1).bit_length())
    common=f"""
module TOPNAME(input wire clock,reset,start,cfg_valid,cfg_head,cfg_has_next,
 input wire [{iw-1}:0] cfg_core,input wire [4:0] cfg_job,cfg_next,front_job,
 output wire finished,output wire [31:0] araddr,awaddr,wdata,
 output wire [3:0] wstrb,output wire arvalid,awvalid,wvalid,rready,bready,
 input wire arready,awready,wready,rvalid,bvalid,input wire [31:0] rdata,input wire [1:0] rresp,bresp
 \u0060ifdef HET_OBSERVE
 ,output wire [{n-1}:0] watch_run,watch_wait,watch_error,
 output wire [{n-1}:0] watch_ack,output wire [{5*n-1}:0] watch_job
 \u0060endif
);
 localparam N={n};
 wire [N-1:0] tile_reset,enable,foreground,exit_issue,exit_ack,drained;
 wire [5*N-1:0] job;
 wire [N-1:0] arv,awv,wv,rr,br,arr,awr,wr,rv,bv,errors;
 wire [32*N-1:0] ara,awa,wd,rd;
 wire [4*N-1:0] ws;
 wire [2*N-1:0] rp,bp;
 cluster_sequencer #(.N(N)) sequencer(.*);
 cluster_fabric #(.N(N),.PROTECT_FG({protect})) fabric(.*);
 \u0060ifdef HET_OBSERVE
 assign watch_ack=exit_ack; assign watch_job=job; assign watch_run=enable;
 assign watch_wait=enable&((arv&~arr)|(awv&~awr)|(wv&~wr)); assign watch_error=errors;
 \u0060endif
"""
    for i,core in enumerate(cores):
        param=",".join(f".{k}({v})" for k,v in profile(core).items())
        common+=f"""
 TILENAME #({param}) tile{i}(.clock(clock),.reset(tile_reset[{i}]),
 .araddr(ara[{i}*32+:32]),.arvalid(arv[{i}]),.arready(arr[{i}]),.rdata(rd[{i}*32+:32]),
 .rresp(rp[{i}*2+:2]),.rvalid(rv[{i}]),.rready(rr[{i}]),
 .awaddr(awa[{i}*32+:32]),.awvalid(awv[{i}]),.awready(awr[{i}]),
 .wdata(wd[{i}*32+:32]),.wstrb(ws[{i}*4+:4]),.wvalid(wv[{i}]),.wready(wr[{i}]),
 .bresp(bp[{i}*2+:2]),.bvalid(bv[{i}]),.bready(br[{i}]),.debug_error(errors[{i}]),
 .debug_core_cycles(),.debug_instret());
"""
    common+="endmodule\n"
    if shared:common=common.replace("reset,start,cfg_valid","reset,start,dyn_mode,cfg_valid")
    out.mkdir(parents=True,exist_ok=True)
    (out/"cluster_top.sv").write_text(common.replace("TOPNAME","student_top").replace("TILENAME","hetero_cpu_tile"))
    (out/"cluster_sim.sv").write_text(common.replace("TOPNAME","cluster_top").replace("TILENAME","student_top"))
    for name in ("cluster_fabric.sv","cluster_sequencer.sv"):
        data=(HERE/("cluster_pool.sv" if shared and name=="cluster_sequencer.sv" else name)).read_text()
        if shared and name=="cluster_fabric.sv":
            data=data.replace("else if(a[31:24]==8'h40) physical=a;", """else if(a[31:24]==8'h08) physical={8'h40,a[23:0]};
        else if(a[31:24]==8'h07) physical={8'h41,a[23:0]};""")
        (out/name).write_text(data)
    if shared:
        from shared_tile import shared_core
        (out/"cpu_core.v").write_text(shared_core())
    return out/"cluster_sim.sv"

def build(cores, protect,base,jobs,opt,shared=False):
    tag="-".join(cores)+f"-p{protect}"+("-shared" if shared else "")
    dst=base/"clusters"/tag
    obj=dst/"obj"
    src=generate(cores,protect,dst,shared)
    env,vl=setup()
    sources=[dst/"cpu_core.v" if shared and f.name=="cpu_core.v" else f for f in inputs()]+[dst/"cluster_fabric.sv",dst/"cluster_sequencer.sv",src]
    harness=dst/"cluster_main.cpp"
    shutil.copyfile(HERE/"cluster_main.cpp",harness)
    if shared:shutil.copyfile(HERE/"shared_ram.hpp",dst/"shared_ram.hpp")
    cmd=[vl,"--cc","--exe","--build","--assert","-Wno-fatal","+define+CPU2026_WORD_SIM","+define+HET_OBSERVE",
         "--unroll-count","1024","--unroll-stmts","1000000","--output-split","10000","--output-split-cfuncs","400",
         "--top-module","cluster_top","--Mdir",str(obj),"-I"+str(ROOT/"rtl"),"-I"+str(ROOT),
         "-CFLAGS",f"-std=c++20 -DVL_TIME_CONTEXT -DHET_N={len(cores)}"+(" -DHET_SHARED" if shared else "" ),"-j",str(jobs),"-o","sim_cluster",
         "-MAKEFLAGS",(f"SHELL=C:/Git/usr/bin/sh.exe " if os.name=="nt" else "")+f"OPT_FAST={opt} OPT_SLOW=-O0",
         *map(str,sources),str(harness)]
    t=time.time()
    with (dst/"build.log").open("w") as log:
        status=subprocess.run(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT).returncode
    exe=obj/("sim_cluster.exe" if os.name=="nt" else "sim_cluster")
    rec={"topology":cores,"shared":shared,"priority":protect,"parameters":[profile(c) for c in cores],"command":cmd,"source_hash":{str(p):sha(p) for p in sources+[harness,*([dst/"shared_ram.hpp"] if shared else []),*sorted((ROOT/"rtl").rglob("*.vh")),ROOT/"rv32im_defs.vh"]},"elapsed_s":time.time()-t,"exit_code":status}
    rec["generator_hash"]=generator_hash(shared)
    if not status:rec["exe_sha256"]=sha(exe)
    save(EVIDENCE/"models"/(tag+".json"),rec)
    if status:raise RuntimeError(f"{tag} failed, see {dst/'build.log'}")
    return exe

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("cores",nargs="+");p.add_argument("--priority",type=int,default=0,choices=[0,1]);p.add_argument("--scratch",type=Path,default=DEFAULT_BUILD);p.add_argument("--jobs",type=int,default=4);p.add_argument("--opt",default="-O2")
    p.add_argument("--shared",action="store_true")
    a=p.parse_args();print(build(a.cores,a.priority,a.scratch,a.jobs,a.opt,a.shared),flush=True)
