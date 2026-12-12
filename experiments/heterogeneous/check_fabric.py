"""Run randomized standalone fabric scoreboards with the installed Icarus kit."""
import re,subprocess
from build_model import KIT,DEFAULT_BUILD,HERE,EVIDENCE,save,sha,setup
def main():
    env,_=setup();iv=KIT/"bin/iverilog.exe";vvp=KIT/"bin/vvp.exe"
    out=DEFAULT_BUILD/"fabric-tests";out.mkdir(parents=True,exist_ok=True)
    source=[HERE/"cluster_fabric.sv",HERE/"fabric_tb.sv"]
    for p in [0,1]:
        tb=out/f"fabric{p}.vvp";cmd=[str(iv),"-g2012","-s","fabric_tb",f"-Pfabric_tb.PRIORITY={p}","-o",str(tb),*map(str,source)]
        subprocess.run(cmd,env=env,check=True);r=subprocess.run([str(vvp),str(tb)],env=env,text=True,capture_output=True)
        print(r.stdout,r.stderr,flush=True)
        assert r.returncode==0 and "PASS priority=" in r.stdout
        counts={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",r.stdout)}
        save(EVIDENCE/"checks"/f"fabric-priority-{p}.json",{"pass":True,"counts":counts,"source_sha256":{x.name:sha(x) for x in source},"log":r.stdout})
if __name__=="__main__":main()
