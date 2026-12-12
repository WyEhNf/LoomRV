"""Stress shared subword stores and sign extension in both migration directions."""
import json,subprocess
from build_model import HERE,DEFAULT_BUILD,EVIDENCE,sha,save
from cooperative import TOOL
def main():
    tag="Big-Little-p0-shared";base=DEFAULT_BUILD/"publish-subword";base.mkdir(parents=True,exist_ok=True)
    src=HERE/"kernels/publication.S";exe=DEFAULT_BUILD/"clusters"/tag/"obj/sim_cluster.exe"
    imgs=[]
    for i in (1,0):
        elf=base/f"w{i}.elf";bn=base/f"w{i}.bin";img=base/f"w{i}.data"
        subprocess.run([str(TOOL/"riscv-none-elf-gcc.exe"),"-march=rv32im","-mabi=ilp32","-nostdlib","-mno-relax","-Wl,--build-id=none","-Wl,-Ttext=0","-Wl,-e,_start",f"-DPRODUCER={i}",str(src),"-o",str(elf)],check=True)
        subprocess.run([str(TOOL/"riscv-none-elf-objcopy.exe"),"-O","binary",str(elf),str(bn)],check=True)
        img.write_text("@0\n"+bn.read_bytes().hex(" ")+"\n");imgs.append(img)
    fixture=base/"data.fixture";fixture.write_text("O 40000000 fedcab89 0\nO 40000004 1 0\nO 40000008 c001c0de 1\n")
    for producer in (0,1):
        layout=base/f"core-{producer}.tsv"
        layout.write_text(f"{producer} 7 producer {imgs[0]}\n{1-producer} 13 consumer {imgs[1]}\n")
        for stress in (0,1):
            cmd=[str(exe),str(layout),"0","10",str(stress),"100000",str(fixture),"0"]
            proc=subprocess.run(cmd,capture_output=True,text=True)
            rec={"producer_core":producer,"stress":stress,"exe_sha256":sha(exe),"images":[sha(f) for f in imgs],"source_sha256":sha(src),"fixture_sha256":sha(fixture),"pass":proc.returncode==0}
            if rec["pass"]:
                rec["measurement"]=json.loads(proc.stdout.splitlines()[-1]);assert rec["measurement"]["checked_output_words"]==3
            else:rec["log"]=proc.stderr+proc.stdout
            save(EVIDENCE/"checks"/f"subword-publication-p{producer}-stress{stress}.json",rec)
            if not rec["pass"]:raise RuntimeError(rec["log"])
            print("shared subword visibility",producer,stress,rec["measurement"]["cycles"])
if __name__=="__main__":main()
