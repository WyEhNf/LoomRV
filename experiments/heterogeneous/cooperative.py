"""End-to-end cooperative runs. Validate every shared output against a scalar
reference in external memory, including publication before its writer exits."""
import argparse,hashlib,json,os,random,re,subprocess,tempfile,time
from pathlib import Path
from build_model import ROOT,HERE,EVIDENCE,DEFAULT_BUILD,save,sha

TOOL=ROOT/".deps/riscv-toolchain-install/xpack-riscv-none-elf-gcc-15.2.0-1/bin"
NATIVE=HERE/"kernels"
BASE={"multiply":100,"vvadd":300,"median":400}
OPS={"multiply":0,"vvadd":1,"median":2}
U=0xffffffff
def compile_worker(base):
    out=base/"cooperative";out.mkdir(parents=True,exist_ok=True)
    deps=[NATIVE/"worker.ld",NATIVE/"entry.S",NATIVE/"worker.c",ROOT/"CPU-2026-Benchmark/multiply/multiply.c",TOOL/"riscv-none-elf-gcc.exe",TOOL/"riscv-none-elf-objcopy.exe",Path(__file__)]
    sig=hashlib.sha256("".join(sha(x) for x in deps).encode()).hexdigest()[:20]
    target=out/("worker-"+sig+".bin")
    if target.is_file():return target.read_bytes()
    build=tempfile.TemporaryDirectory(dir=out);stage=Path(build.name);elf=stage/"worker.elf";binfile=stage/"worker.bin"
    cmd=[str(TOOL/"riscv-none-elf-gcc.exe"),"-march=rv32im","-mabi=ilp32","-mno-relax","-msmall-data-limit=0","-O2","-fwrapv","-ffreestanding","-fno-builtin","-nostdlib","-nostartfiles","-Wl,--build-id=none","-Wl,-T,"+str(NATIVE/"worker.ld"),str(NATIVE/"entry.S"),str(NATIVE/"worker.c"),str(ROOT/"CPU-2026-Benchmark/multiply/multiply.c"),"-o",str(elf)]
    subprocess.run(cmd,check=True);subprocess.run([str(TOOL/"riscv-none-elf-objcopy.exe"),"-O","binary",str(elf),str(binfile)],check=True)
    binary=binfile.read_bytes();os.replace(binfile,target);build.cleanup();return binary
def arrays(work,scale,seed):
    ds=(ROOT/"CPU-2026-Benchmark"/work/"dataset1.h").read_text()
    matches=re.findall(r"\bint\s+(\w+)\s*\[[^\]]+\]\s*=\s*\{([^}]+)\}",ds,re.S)
    vals=[list(map(int,re.findall(r"(?<!\w)-?\d+",body))) for k,body in matches if not ("verify" in k or "result" in k)]
    n=BASE[work]*scale
    if seed==0 and scale==1:
        assert vals and len(vals[0])==n,(work,[len(v) for v in vals])
        return vals[0],(vals[1] if len(vals)>1 else [0]*n)
    rng=random.Random(seed);return ([rng.randrange(-2048,2048) for _ in range(n)],[rng.randrange(-2048,2048) for _ in range(n)])
def run(cores,work,scale,weights,seed,priority,scratch,assign=None,policy="weighted",chunks=None):
    tag="-".join(cores)+f"-p{priority}-shared"
    exe=scratch/"clusters"/tag/"obj/sim_cluster.exe"
    bin_data=compile_worker(scratch)
    key=f"{work}-x{scale}-s{seed}-w"+"-".join(str(w) for w in weights)
    if chunks is not None:key+=f"-{policy}-{chunks}"
    if assign is not None:key+="-map"+__import__("hashlib").sha256(str(assign).encode()).hexdigest()[:12]
    root=scratch/"cooperative"/tag/key;root.mkdir(parents=True,exist_ok=True)
    gold=root/"shared.fixture";manifest=root/"jobs.tsv";text=[];rows=[]
    if work=="empty":
        assert sum(weights)>0 and len(weights)==len(cores)
        n=0;blocks=[(i,0,0) for i,w in enumerate(weights) if w];ops=[1]*len(blocks);expected=[0]*len(blocks)
    elif work=="handoff":
        assert len(cores)>=2
        n=3;ops=[3,4];blocks=[(0,0,0),(1,0,0)];expected=[7,13]
        text=["O 40000000 89abcdef 0","O 40000004 1 0",f"O 40000008 {0x89abcdef^0x13579bdf:x} 1"]
    else:
        a,b=arrays(work,scale,seed);n=len(a);total=sum(weights);assert total>0 and len(weights)==len(cores)
        if chunks is not None:
            assert assign is None and len(cores)<=chunks<=min(32,n) and policy in ("dynamic","cyclic","weighted-chunks")
            assert all(v>0 for v in weights)
            blocks=[];load=[0]*len(cores)
            for j in range(chunks):
                lo=n*j//chunks;hi=n*(j+1)//chunks
                core=(j%len(cores) if j<len(cores) or policy!="weighted-chunks" else min(range(len(cores)),key=lambda c:((load[c]+hi-lo)/weights[c],c)))
                blocks.append((core,lo,hi));load[core]+=hi-lo
        elif assign is None:
            ends=[n*sum(weights[:i+1])//total for i in range(len(cores))]
            blocks=[(i,(ends[i-1] if i else 0),ends[i]) for i in range(len(cores)) if weights[i]]
        else:blocks=assign
        ops=[OPS[work]]*len(blocks);expected=[0]*len(blocks)
        for i in range(n):
            text.append(f"I {0x41000000+i*4:x} {a[i]&U:x} -1")
            if work!="median":text.append(f"I {0x41080000+i*4:x} {b[i]&U:x} -1")
        for j,(_,lo,hi) in enumerate(blocks):
            for i in range(lo,hi):
                y=a[i]*b[i] if work=="multiply" else a[i]+b[i] if work=="vvadd" else sorted(a[i-1:i+2])[1] if 0<i<n-1 else 0
                text.append(f"O {0x40000000+i*4:x} {y&U:x} {j}")
    for j,(c,lo,hi) in enumerate(blocks):
        img=root/f"job{j}.data"
        args=b"".join(v.to_bytes(4,"little") for v in [ops[j],n,lo,hi])
        img.write_text("@0\n"+bin_data.hex(" ")+"\n@e0000\n"+args.hex(" ")+"\n")
        rows.append(f"{c} {expected[j]} {work}-{j} {img}\n")
    gold.write_text("\n".join(text)+"\n");manifest.write_text("".join(rows))
    cmd=[str(exe),str(manifest),"0","10","0","10000000",str(gold),str(int(policy=="dynamic"))]
    dest=EVIDENCE/"cooperative"/tag/(key+".json")
    identity={"profile":tag,"kernel":work,"scale":scale,"seed":seed,"policy":policy,"blocks":[list(t) for t in blocks],"worker_sha256":hashlib.sha256(bin_data).hexdigest(),"exe_sha256":sha(exe),"fixture_sha256":sha(gold),"manifest_sha256":sha(manifest)}
    if dest.is_file():
        old=json.loads(dest.read_text())
        if old.get("pass") and old.get("measurement",{}).get("checked_output_words")==n and all(old.get(k)==v for k,v in identity.items()):return old
    start=time.monotonic();proc=subprocess.run(cmd,capture_output=True,text=True)
    result={**identity,"elapsed_s":time.monotonic()-start,"pass":proc.returncode==0}
    if proc.returncode==0:
        result["measurement"]=json.loads(proc.stdout.strip().splitlines()[-1])
        assert result["measurement"]["checked_output_words"]==n
    else:result["log"]=proc.stderr+proc.stdout
    save(dest,result)
    print(tag,key,"cycles",result.get("measurement",{}).get("cycles"),"pass",result["pass"],flush=True)
    if not result["pass"]:raise RuntimeError(result["log"][-1200:])
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("cores",nargs="+");p.add_argument("--kernel",nargs="+",default=["handoff","multiply","median","vvadd"])
    p.add_argument("--scale",type=int,nargs="+",default=[1]);p.add_argument("--weights",type=int,nargs="+");p.add_argument("--seed",type=int,default=0);p.add_argument("--priority",type=int,default=0);p.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    p.add_argument("--policy",choices=["weighted","dynamic","cyclic","weighted-chunks"],default="weighted");p.add_argument("--chunks",type=int)
    a=p.parse_args()
    if (a.policy=="weighted")!=(a.chunks is None):p.error("use --chunks with dynamic, cyclic or weighted-chunks")
    if a.chunks is not None and "handoff" in a.kernel:p.error("select a data-parallel kernel for --chunks")
    for k in a.kernel:
        for s in a.scale:run(a.cores,k,s,a.weights or [1]*len(a.cores),a.seed,a.priority,a.scratch,policy=a.policy,chunks=a.chunks)
