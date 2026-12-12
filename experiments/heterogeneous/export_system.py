"""Export a measured full shared topology as relocatable synthesizable RTL."""
import argparse,hashlib,json,shutil,subprocess,tempfile,zipfile
from pathlib import Path
from build_model import DEFAULT_BUILD,EVIDENCE,HERE,ROOT,inputs,save,setup,sha
from build_cluster import generate
from match_ppa import verify
from resolved_params import parse,tile

def export(tag,flow,zip_path,base=DEFAULT_BUILD,example_source=None):
    identity=verify(tag,flow,base);cores=identity["cores"];pr=int(tag.rsplit("-p",1)[1].split("-")[0])
    signed=EVIDENCE/("ppa" if flow=="flat" else "partition")/tag
    physical=json.loads((signed/"report.json").read_text())
    if flow=="partition":values={c:tile(c,base) for c in set(cores)}
    else:
        actual=parse(base/"physical"/tag/"synth/opt/elaborated.json")
        values={c:actual["tile"+str(i)] for i,c in enumerate(cores)}
        assert all(actual["tile"+str(i)]==values[c] for i,c in enumerate(cores))
    with tempfile.TemporaryDirectory(dir=base) as temp:
        stage=Path(temp);gen=stage/"generated";generate(cores,pr,gen,True)
        paths=[]
        for f in inputs():
            rel=f.relative_to(ROOT);dest=stage/rel;dest.parent.mkdir(parents=True,exist_ok=True)
            if rel.as_posix()=="rtl/cpu_core.v":shutil.copyfile(gen/"cpu_core.v",dest)
            elif rel.as_posix()=="rtl/course/student_top.v":
                src=f.read_text();assert src.count("module student_top #(")==1
                dest.write_text(src.replace("module student_top #(","module hetero_cpu_tile #(",1))
            else:shutil.copyfile(f,dest)
            paths.append(rel.as_posix())
        for f in [*(ROOT/"rtl").rglob("*.vh"),ROOT/"rv32im_defs.vh"]:
            dest=stage/f.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,dest)
        for name in ("cluster_fabric.sv","cluster_sequencer.sv","cluster_top.sv"):
            rel="cluster/"+name;(stage/"cluster").mkdir(exist_ok=True);shutil.copyfile(gen/name,stage/rel);paths.append(rel)
        listing=stage/"sources.f";listing.write_text("\n".join(paths)+"\n")
        readme=["# VerilogCPU shared multicore system","",f"The top-level module is student_top. Its processor instances, in physical order, are {', '.join(cores)}.",
            "Each core has private caches and reaches a single 32-bit external memory port. The external memory, job images and processor testbench are outside the hardware area.",
            "Use sources.f from the extracted archive root, with that root and rtl on the include path. Keep the course SRAM library mapping when estimating area or frequency.",
            "","## Launch","",
            "Keep reset asserted during initialization. Load job images and shared inputs into external memory. After reset, load descriptors with cfg_valid. cfg_head identifies a tile's initial job, and cfg_has_next/cfg_next link further private jobs.",
            "Set front_job to the foreground descriptor, select static lists or the runtime pool with dyn_mode, and assert start for one cycle. In pool mode, the first jobs are assigned in tile order. A private program exits by writing its result to the course MMIO exit address. The shared top tracks each writer separately and drains outstanding responses before reusing a tile.",
            "A writable shared aperture is uncached; the separately mapped common input aperture is read-only. This protocol provides explicit software publication for the demonstrated kernels. It does not implement general private-cache coherence.",
            "","## Contents","","parameters.json contains the actual elaborated RTL parameters for every distinct profile. verification.json identifies the corresponding RTL simulator and the complete mapped netlist used for timing. The timing report assumes the course's ideal-clock, pre-layout standard-cell and SRAM model."]
        extra=[]
        if example_source is not None:
            row=json.loads(example_source.read_text());assert row["pass"] and row["topology"]==cores and row["priority"]==pr and row["exe_sha256"]==identity["exe_sha256"]
            jobs=[]
            for i,e,w,h in row["manifest"]:
                case=ROOT/"testcases"/("perf_"+w)
                if not case.is_dir():case=ROOT/"testcases"/w
                f=case/"program.data";assert sha(f)==h and int((case/"expected.txt").read_text())==e
                rel="verification/images/"+case.name+".data";dest=stage/rel
                if not dest.exists():dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,dest);extra.append(dest)
                jobs.append({"core":i,"expected":e,"name":w,"image":rel,"sha256":h})
            for fn in ("cluster_main.cpp","shared_ram.hpp"):
                target=stage/"verification"/fn;shutil.copyfile(HERE/fn,target);extra.append(target)
            shutil.copyfile(HERE/"portable_replay.py",stage/"replay.py")
            save(stage/"example.json",{"cores":cores,"source_measurement_sha256":sha(example_source),"source_name":example_source.name,
                "foreground":row["foreground"],"latency":row["latency"],"stress":row["stress"],"runtime_pool":row.get("runtime_pool",False),
                "manifest":jobs,"expected_measurement":row["measurement"]})
            extra.extend([stage/"replay.py",stage/"example.json"])
            readme+=["","## Runnable example","",
                "The archive includes the benchmark images, job-to-core assignments, external RAM testbench and recorded full result for one measured batch. From the extracted directory run python replay.py. Set up Verilator 5, GNU make and a C++20 compiler first. The original Windows host uses --verilator with its bundled verilator_bin.exe and --make-shell C:/Git/usr/bin/sh.exe.",
                "The runner compiles the exported student_top directly, enables observation ports for verification, loads the packaged images, and compares every measured field. Multiple worker counts change the generated top and the harness build flag. No original repository or FPGA board is needed for this example."]
        (stage/"README.md").write_text("\n".join(readme)+"\n",encoding="utf8")
        save(stage/"parameters.json",{"cores":cores,"external_port_count":1,"priority":pr,"effective_core_parameters":values})
        shutil.copyfile(signed/"timing.rpt",stage/"timing.rpt")
        env,verilator=setup();cmd=[verilator,"--lint-only","--assert","-Wno-fatal","+define+CPU2026_WORD_SIM","--unroll-count","1024","--unroll-stmts","1000000","--top-module","student_top","-Irtl","-I.","-f","sources.f"]
        res=subprocess.run(cmd,cwd=stage,env=env,capture_output=True,text=True)
        if res.returncode:raise RuntimeError(res.stderr[-4000:])
        save(stage/"verification.json",{**identity,"area_um2":physical["area_um2"] if flow=="partition" else physical["area"]["area_um2"],
            "estimated_fmax_mhz":physical["timing"]["estimated_fmax_mhz"],"standalone_lint":"pass","lint_command":["verilator",*cmd[1:]],"port_sources":paths})
        selected=[stage/x for x in ["README.md","parameters.json","verification.json","sources.f","timing.rpt",*paths]]+extra
        selected.extend([*(stage/"rtl").rglob("*.vh"),stage/"rv32im_defs.vh"])
        zip_path.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(zip_path,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for f in dict.fromkeys(selected):z.write(f,f.relative_to(stage).as_posix())
        with zipfile.ZipFile(zip_path) as z:
            assert z.testzip() is None
            for n in paths:assert hashlib.sha256(z.read(n)).hexdigest()==sha(stage/n)
    print(tag,"verified and packaged",zip_path,sha(zip_path),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("tag");p.add_argument("zip",type=Path);p.add_argument("--flow",choices=["flat","partition"],default="partition")
    p.add_argument("--example",type=Path);x=p.parse_args();export(x.tag,x.flow,x.zip,example_source=x.example)
