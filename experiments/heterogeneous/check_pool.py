import re,subprocess
from build_model import KIT,DEFAULT_BUILD,HERE,EVIDENCE,save,sha,setup
def main():
    env,_=setup();iv=KIT/"bin/iverilog.exe";vvp=KIT/"bin/vvp.exe";out=DEFAULT_BUILD/"fabric-tests";out.mkdir(parents=True,exist_ok=True)
    src=[HERE/"cluster_pool.sv",HERE/"pool_tb.sv"]
    for cores,n in [(1,1),(1,32),(5,2),(5,5),(5,32),(8,24)]:
        for d in [0,1]:
            name=f"pool-n{cores}-j{n}-d{d}";tb=out/(name+".vvp")
            subprocess.run([str(iv),"-g2012","-s","pool_tb",f"-Ppool_tb.N={cores}",f"-Ppool_tb.COUNT={n}",f"-Ppool_tb.DYNAMIC={d}","-o",str(tb),*map(str,src)],env=env,check=True)
            p=subprocess.run([str(vvp),str(tb)],env=env,text=True,capture_output=True);print(p.stdout,flush=True)
            assert p.returncode==0 and "PASS" in p.stdout
            save(EVIDENCE/"checks"/(name+".json"),{"pass":True,"counts":{k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",p.stdout)},"source_sha256":{x.name:sha(x) for x in src}})
if __name__=="__main__":main()
