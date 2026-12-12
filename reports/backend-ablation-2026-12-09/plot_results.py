"""Plot measured IPC changes from completed experiments only."""
import json
from pathlib import Path
import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, PercentFormatter

root=Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
matrix=read(root/"matrix.json")
for row in matrix:
    row["ipc"]=read(root/"raw"/row["id"]/"result.json").get("geomean_ipc")
base=matrix[0]["ipc"]
assert base is not None
def delta(r):
    return 100*(r["ipc"]/base-1)
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9,"axes.spines.right":False,
                     "axes.spines.top":False,"svg.fonttype":"path"})
families=[
    ("decode","Decode queue",4),("prf","Physical registers",56),("rob","ROB entries",32),
    ("rs","Reservation station",8),("issue","Integer issue width",2),("lsq","LSQ entries",16),
    ("dmshr","D-Cache MSHRs",4),("cdb","CDB width",2),("axi-response","AXI response FIFO",2)]
fig, axes=plt.subplots(3,3,figsize=(11,8),layout="constrained")
for (family,title,default),ax in zip(families,axes.flat):
    variants=[r for r in matrix if r["kind"]=="parameter" and r["family"]==family]
    observed=[(default,0)]+[(next(iter(r["overrides"].values())),delta(r)) for r in variants if r["ipc"] is not None]
    points=sorted(observed)
    ax.set_title(title,loc="left",fontsize=11,fontweight="semibold")
    ax.axhline(0,color="#c9d4dc",linewidth=1,zorder=0)
    ax.plot(*zip(*points),color="#346581",marker="o",markersize=4,linewidth=1.4)
    ax.scatter([default],[0],color="#117a6a",s=37,zorder=3)
    ax.set_xticks([x for x,_ in points])
    ax.yaxis.set_major_locator(MaxNLocator(4))
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=100))
    ax.locator_params(axis="y",nbins=4)
    ax.grid(axis="y",alpha=0.15)
    ax.set_ylabel("IPC change")
fig.suptitle("Tier3 backend capacity and width sweeps",x=0.03,ha="left",fontsize=17,fontweight="bold")
fig.savefig(root/"parameter-sweeps.svg",bbox_inches="tight")
plt.close(fig)

titles={"rename":"Rename free-list pool","load-address":"Early load address","load-wake":"Load return wakeup",
    "load-completion":"Load completion bypass","recovery":"Direct recovery","retire":"Early store admission",
    "axi-response":"AXI response FIFO"}
chosen=[r for r in matrix if r["kind"]=="existence" and r["ipc"] is not None]
if chosen:
    fig,ax=plt.subplots(figsize=(8.7,4.1),layout="constrained")
    values=[delta(r) for r in chosen]
    y=list(range(len(chosen)))
    ax.barh(y,values,height=.58,color=["#9f5a36" if v<0 else "#117a6a" for v in values])
    for i,v in enumerate(values):
        ax.plot([v],[i],marker="o",markersize=3,color="#244759")
    ax.set_yticks(y,[titles[r["family"]] for r in chosen])
    ax.invert_yaxis()
    ax.axvline(0,color="#8194a0",linewidth=1)
    ax.set_xlabel("Geometric-mean IPC change after disabling")
    ax.xaxis.set_major_formatter(PercentFormatter(xmax=100))
    ax.grid(axis="x",alpha=.17)
    ax.set_title("Tier3 backend feature ablations",loc="left",fontsize=16,fontweight="bold")
    fig.savefig(root/"feature-ablations.svg",bbox_inches="tight")

