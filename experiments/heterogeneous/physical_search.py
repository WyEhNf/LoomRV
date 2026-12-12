"""Process ready mapped tiles in priority order, never estimate complete timing.
Area-infeasible and all-small QoS-infeasible controls need no timing for elimination.
One worker executes this list. Stop once all listed configurations are classified.
"""
import argparse,ctypes,json,time,traceback
from build_model import DEFAULT_BUILD,EVIDENCE
from partition_ppa import compose,finish_screened,tilekey,tilepath
from pathlib import Path
def roster():
    B,L="Big","Little"; rows=[]
    def add(c,p):rows.append((c,p))
    add([B,B],0);add([B,B],1);add([B]+[L]*4,1);add([B]+["LittleD256"]*3,1)
    for b,l,n in [("BigF2Q8",L,4),("BigF2Q8","LittleF8",4),("BigQ8",L,4),("BigQ8","LittleF8",4),
                  ("BigF2Q8","LittleD256F8",4),("BigF2Q8","LittleD256",4),("BigQ8","LittleD256",4),
                  (B,L,3),("BigQ8","LittleD256",3),("BigQ8","LittleD256Q4",3),
                  ("BigF2Q8","LittleD64F8",4),("BigF2Q8","LittleD64F8",5)]:
        add([b]+[l]*n,1)
    for b,small in [("BigF2Q8",["LittleD256",L,"LittleD64","LittleD64"]),(B,["LittleD256",*["LittleD64"]*3]),
                    ("BigQ8",["LittleD256","LittleF8","LittleD64F8","LittleD64F8"]),("BigF2Q8",["LittleD256F8",*["LittleD64F8"]*3])]:
        add([b]+small,1)
    for b in ["BigQ8","BigF2Q8","BigF2"]:
        add([b,b],0);add([b,b],1)
    for n in (0,1,2,3,4):
        add([B]+[L]*n,0);add([B]+[L]*n,1)
    for l in ["LittleD256","LittleF8","LittleD64"]:
        for n in [3,4]:add([B]+[l]*n,0)
    for n in [1,2,3,4,5,6,7,8]:add([L]*n,0)
    add(["BigF2Q8","BigF2Q8","LittleD64F8"],1)
    unique={}
    for c,p in rows:unique["-".join(c)+f"-p{p}-shared"]=(c,p)
    return unique
def enough(area):
    class Status(ctypes.Structure):
        _fields_=[("length",ctypes.c_uint32),("load",ctypes.c_uint32)]+[(n,ctypes.c_uint64) for n in ("total","free","commit","avail_commit","virtual","avail_virtual","extra")]
    s=Status();s.length=ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):raise ctypes.WinError()
    # Allow roughly 60 MB per thousand um2 for an active full STA, plus reserve.
    return s.avail_commit>max(3.2e9,2.5e9+area*60000) and s.free>2.3e9
def main(base):
    todo=roster();ref=EVIDENCE/"partition/Big-Big-p0-shared/report.json"
    while todo:
        budget=json.loads(ref.read_text())["area_um2"] if ref.exists() else None
        eligible=False
        for tag,(cores,p) in list(todo.items()):
            folder=EVIDENCE/"partition"/tag;scr=folder/"area-screen.json"
            if (folder/"report.json").is_file():del todo[tag];continue
            lower=all(m.startswith("Little") for m in cores)
            if not all((EVIDENCE/"ppa"/tilekey(c)/"partition-input.json").exists() for c in cores):continue
            if tag!="Big-Big-p0-shared" and not budget:continue
            if scr.is_file():
                area=json.loads(scr.read_text())["area_um2"]
                if lower or (budget and area>budget):del todo[tag];continue
            else:
                area=sum(json.loads((tilepath(c,base)/"area.json").read_text())["area_um2"] for c in cores)
            if not enough(area):break
            if not scr.is_file() and (lower or (budget and area>budget*.985)):
                compose(cores,p,base,True)
                area=json.loads(scr.read_text())["area_um2"]
                if lower or (budget and area>budget):del todo[tag];eligible=True;break
            if scr.is_file():finish_screened(cores,p,base)
            else:compose(cores,p,base)
            del todo[tag];eligible=True;break
        if todo and not eligible:time.sleep(20)
if __name__=="__main__":
    q=argparse.ArgumentParser();q.add_argument("--scratch",type=Path,default=DEFAULT_BUILD);main(q.parse_args().scratch)
