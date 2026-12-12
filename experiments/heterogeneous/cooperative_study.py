"""Calibrate per-core rates on an independent input. Reproduce serial, equal,
proportional, identical-chunk cyclic, and runtime-pool comparisons."""
import argparse,concurrent.futures,json
from pathlib import Path
from cooperative import run,BASE
from build_model import DEFAULT_BUILD,EVIDENCE,save,sha

def study(cores,priority,scratch,scales,seeds,parallel):
    tag="-".join(cores)+f"-p{priority}-shared";n=len(cores)
    assert 1<=n<=16 and all(s!=131 for s in seeds)
    data=[];identity=[1]*n
    def launch(k,s,w,seed,p="weighted",chunks=None):
        return run(cores,k,s,w,seed,priority,scratch,policy=p,chunks=chunks)
    launch("empty",1,identity,0)
    if n>=2:launch("handoff",1,identity,0)
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
        for kernel in BASE:
            one=[[int(i==j) for i in range(n)] for j in range(n)]
            unique={c:cores.index(c) for c in cores}
            calibration={c:pool.submit(launch,kernel,4,one[i],131) for c,i in unique.items()}
            t={c:f.result()["measurement"]["cycles"] for c,f in calibration.items()}
            # Quantize to 1/1000 of the slowest calibrated rate.
            weights=[round(1000*max(t.values())/t[c]) for c in cores]
            for scale in scales:
                for seed in seeds:
                    tests={"serial-big":(one[0],"weighted",None),"equal":(identity,"weighted",None),
                           "proportional":(weights,"weighted",None),"cyclic-blocks":(identity,"cyclic",min(32,4*n)),
                           "runtime-blocks":(identity,"dynamic",min(32,4*n)),"weighted-blocks":(weights,"weighted-chunks",min(32,4*n))}
                    if len(unique)>1:tests["serial-little"]=(one[unique[cores[-1]]],"weighted",None)
                    if n==1:tests={"serial":tests["serial-big"]}
                    results={l:pool.submit(launch,kernel,scale,w,seed,p,b) for l,(w,p,b) in tests.items()}
                    for label,f in results.items():
                        rec=f.result();m=rec["measurement"]
                        assert rec["pass"] and m["checked_output_words"]==BASE[kernel]*scale
                        data.append({"kernel":kernel,"scale":scale,"seed":seed,"policy":label,"measured_cycles":m["cycles"],
                                     "calibration_s131_cycles":t,"weights":weights if label in ["proportional","weighted-blocks"] else tests[label][0],
                                     "verified_words":m["checked_output_words"],"exe_sha256":rec["exe_sha256"],"fixture_sha256":rec["fixture_sha256"],
                                     "completed_on":[j["core"] for j in m["jobs"]]})
                    save(EVIDENCE/"cooperative"/tag/"study-index.json",{"topology":cores,"calibration_seed":131,"rows":data})

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("cores",nargs="+");a.add_argument("--priority",type=int,default=0);a.add_argument("--scales",nargs="+",type=int,default=[1,4,16]);a.add_argument("--seeds",nargs="+",type=int,default=[0,503]);a.add_argument("--jobs",type=int,default=4);a.add_argument("--scratch",type=Path,default=DEFAULT_BUILD)
    x=a.parse_args();study(x.cores,x.priority,x.scratch,x.scales,x.seeds,x.jobs)
