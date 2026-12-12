"""Check the frozen inputs and link each summary row to original simulation output."""
import hashlib
import json
from pathlib import Path
import re
import statistics

base = Path(__file__).resolve().parent
raw = base/"raw"

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def digest(path):
    with path.open("rb") as inp:
        return hashlib.file_digest(inp,"sha256").hexdigest()

def params(path):
    return dict(re.findall(r"\b([A-Z][A-Z0-9_]*)\s*=\s*(\d+)",path.read_text(encoding="utf-8")))

manifest=read(base/"manifest.json")
assert digest(base/"matrix.json")==manifest["matrix_sha256"]
for name,key in manifest["source_sha256"].items():
    assert digest(base/"snapshot"/name)==key,name
defaults=params(base/"snapshot/rtl/course/student_top.v")
common_core=None
done=passes=tests=ppa=0
for profile in read(base/"matrix.json"):
    key=profile["id"]
    root=raw/key
    result=root/"result.json"
    if not result.is_file():
        print("PENDING",key)
        continue
    r=read(result)
    done+=1
    assert all(r[field]==profile[field] for field in ("id","kind","family","overrides")),key
    if (root/"sim-student_top.v").is_file():
        observed=params(root/"sim-student_top.v")
        assert observed==defaults|{k:str(v) for k,v in profile["overrides"].items()},key
        if common_core is None:
            common_core=digest(root/"sim-cpu_core.v")
        assert digest(root/"sim-cpu_core.v")==common_core,key
    if (root/"ppa/result.json").is_file() and read(root/"ppa/result.json")["exit_code"]==0:
        state=read(root/"ppa/result.json")
        assert state["fmax_mhz"]>0 and state["area_um2"]>0,key
        report=read(root/"ppa/report.json")
        assert state["area_um2"]==report["area"]["area_um2"]
        assert state["fmax_mhz"]==report["timing"]["estimated_fmax_mhz"]
        assert "-D 1000" in (root/"ppa/synth.ys").read_text()
        top=next(x for x in report["inputs"] if Path(x["path"]).name=="student_top.v")
        assert top["sha256"]==digest(root/"sim-student_top.v"),key
        host_libraries={Path(x["path"]).name:x["sha256"] for x in report["libraries"] if "RVT_TT" in Path(x["path"]).name}
        expected_libraries={Path(p).name:sha for p,sha in manifest["tool_sha256"].items() if "RVT_TT" in Path(p).name}
        assert host_libraries==expected_libraries,key
        ppa+=1
    if r["status"]!="PASS":
        print(r["status"],key)
        continue
    passes+=1
    assert len(r["cases"])==22
    numbers=[]
    for c in r["cases"]:
        tests+=1
        assert c==read(root/(c["case"]+".json")),key
        detail=(root/c["log"]).read_text(encoding="utf-8",errors="replace")
        match=re.search(r"^PASS cycles=(\d+) result=(\d+) expected=(\d+)$",detail,re.M)
        assert c["pass"] and match and tuple(map(int,match.groups()))==(c["cycles"],c["expected"],c["expected"]),key
        assert c["cycles"]==c["counters"]["external_cycles"]==c["counters"]["cycles"],key
        if c["group"]=="perf":
            assert c["counters"]["instret"]==c["dynamic_instructions"],(key,c["case"])
            assert c["ipc"]==c["dynamic_instructions"]/c["cycles"]
            numbers.append(c["ipc"])
    assert len(numbers)==6 and abs(statistics.geometric_mean(numbers)-r["geomean_ipc"])<1e-12,key
print("verified_profiles",done,"passing_profiles",passes,"passing_cases",tests,"ppa",ppa)

