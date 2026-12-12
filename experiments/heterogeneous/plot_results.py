"""Publish figures only for measured data. Panel captions identify calibration
versus reserved workloads and distinguish unmeasured physical feasibility."""
import argparse,collections,csv,json,math,statistics
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from build_model import EVIDENCE
from run_cluster import BENCH
from summarize import collect,summary,ppa
INK="#263742";TEAL="#087b72";AMBER="#b65f25";BLUE="#537796";GRAY="#85959c"
def write(fig,name):
    out=EVIDENCE/"figures";out.mkdir(parents=True,exist_ok=True)
    fig.savefig(out/(name+".svg"),bbox_inches="tight",facecolor="white")
    fig.savefig(out/(name+".png"),dpi=145,bbox_inches="tight",facecolor="white");plt.close(fig)
def style():
    plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False,"axes.labelcolor":INK,"text.color":INK,
                        "axes.titlecolor":INK,"axes.edgecolor":"#b4bfc3","font.family":"DejaVu Sans","svg.fonttype":"none"})
def draw(tag,phase):
    style();data=collect();seed=101 if phase=="calibration" else 501
    p0=tag.replace("-p1-","-p0-");p1=tag.replace("-p0-","-p1-")
    lookup={(r["topology"],r["foreground"]):r for r in data if r["mix"]=="batch" and r["seed"]==seed and r["policy"]=="aware"}
    if p0!=p1 and all((t,f) in lookup for f in BENCH for t in [p0,p1]):
        fig,ax=plt.subplots(figsize=(7.4,3.2),layout="constrained");x=range(len(BENCH));ax.axhline(10,color=AMBER,ls="--",lw=1.2,label="10% limit");ax.axhline(0,color=GRAY,lw=0.8)
        for t,c,s,title in [(p0,BLUE,-.12,"Round robin"),(p1,TEAL,.12,"Foreground priority")]:
            ax.scatter([i+s for i in x],[(lookup[t,f]["foreground_ratio"]-1)*100 for f in BENCH],s=45,color=c,label=title,zorder=3)
        ax.set_xticks(list(x),BENCH);ax.set_ylabel("Foreground delay over isolated Tier 3 (%)");ax.set_title("Effect of memory arbitration on each foreground job",loc="left",weight="bold")
        ax.legend(frameon=False,ncol=3,loc="upper left");ax.grid(axis="y",alpha=.15);write(fig,phase+"-foreground-"+tag)
    coop=EVIDENCE/"cooperative"/tag/"study-index.json"
    if coop.exists():
        rows=json.loads(coop.read_text())["rows"];kernels=["multiply","vvadd","median"];policies={"equal":"Equal split","proportional":"Rate-proportional","runtime-blocks":"Dynamic blocks"}
        index={(r["kernel"],r["scale"],r["policy"]):r["measured_cycles"] for r in rows if r["seed"]==0}
        if all((k,s,p) in index for k in kernels for s in (1,4,16) for p in ["serial-big",*policies]):
            fig,axes=plt.subplots(1,3,figsize=(8.3,3),sharey=True,layout="constrained")
            for ax,k in zip(axes,kernels):
                ax.axhline(1,color=GRAY,lw=.9,ls="--");ax.set_title(k);ax.set_xticks([0,1,2],["1×","4×","16×"]);ax.set_xlabel("Input size")
                for (p,title),c,mark in zip(policies.items(),[BLUE,TEAL,AMBER],["o","D","s"]):
                    ax.plot([0,1,2],[index[k,s,"serial-big"]/index[k,s,p] for s in (1,4,16)],color=c,marker=mark,label=title)
                ax.grid(axis="y",alpha=.15)
            axes[0].set_ylabel("Speedup over Tier 3 serial worker");handles,labels=axes[0].get_legend_handles_labels()
            fig.legend(handles,labels,loc="outside lower center",ncol=3,frameon=False)
            write(fig,"cooperative-"+tag)
    timeline=summary(data,phase)
    for flow in ("flat","partition"):
        ref=ppa("Big-Big-p0-shared",flow)
        if not ref:continue
        groups=collections.defaultdict(list)
        for r in timeline:
            if r["complete"]:groups[r["topology"]].append(r)
        points=[]
        for name,rs in groups.items():
            qualified=[r for r in rs if r["worst_foreground_ratio"]<=1.10]
            r=min(qualified or rs,key=lambda o:o["geometric_cycles"]);area=r[flow+"_area_um2"]
            area_only=EVIDENCE/"partition"/name/"area-screen.json"
            if area is None and flow=="partition" and area_only.exists():area=json.loads(area_only.read_text())["area_um2"]
            if area is None:continue
            status="qualified" if r[flow+"_status"]=="feasible" else "failed" if not qualified or area>ref[0] or r[flow+"_status"]=="fails timing" else "pending"
            cores=name.split("-p")[0].split("-");small=sum(x.startswith("Little") for x in cores)
            points.append((r,area,status,len(cores)-small,small))
        if len(points)<2:continue
        fig,(ax,bycount)=plt.subplots(1,2,figsize=(9.0,3.6),layout="constrained",gridspec_kw={"width_ratios":[1.35,1]})
        ax.axvline(ref[0]/1000,ls="--",color=GRAY,lw=1,label="Area budget")
        visible=set()
        for r,area,status,b,l in points:
            name={"qualified":"Passed all gates","failed":"Failed a gate","pending":"Timing pending"}[status]
            ax.scatter(area/1000,24e6/r["geometric_cycles"],s=27,alpha=.8,
                       color={"qualified":TEAL,"failed":AMBER,"pending":GRAY}[status],marker={"qualified":"o","failed":"x","pending":"+"}[status],
                       label=name if name not in visible else None);visible.add(name)
        ax.grid(alpha=.13);ax.legend(frameon=False,fontsize=8);ax.set_xlabel("Complete system area (thousand µm²)");ax.set_ylabel("Jobs per million cycles")
        ax.set_title("Area and batch throughput",loc="left",weight="bold")
        counts=sorted({l for r,a,s,b,l in points if b==1 and s=="qualified"})
        for default,color,m,title in [(False,TEAL,"o","Best measured parameters"),(True,BLUE,"s","Unmodified core parameters")]:
            vals=[]
            for n in counts:
                rows=[r for r,a,s,b,l in points if s=="qualified" and b==1 and l==n and (not default or r["topology"].split("-p")[0].split("-")==["Big"]+["Little"]*n)]
                vals.append(24e6/min(r["geometric_cycles"] for r in rows) if rows else math.nan)
            if any(math.isfinite(y) for y in vals):bycount.plot(counts,vals,ls="none",marker=m,lw=1.2,markerfacecolor="none" if default else color,markersize=8 if default else 5,color=color,label=title)
        bycount.set_title("One big core and its workers",loc="left",weight="bold");bycount.set_xlabel("Little cores");bycount.set_ylabel("Jobs per million cycles")
        bycount.set_xticks(range(max([4,*counts])+1));bycount.grid(axis="y",alpha=.14)
        if counts:bycount.legend(frameon=False,fontsize=8)
        fig.suptitle(phase.capitalize()+" results at 300 MHz",weight="bold",fontsize=12)
        write(fig,phase+"-area-throughput-"+flow)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("tag");a.add_argument("--phase",choices=["calibration","validation"],default="calibration");x=a.parse_args();draw(x.tag,x.phase)
