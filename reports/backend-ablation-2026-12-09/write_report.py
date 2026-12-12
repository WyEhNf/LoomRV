"""Build the Markdown and CSV from immutable per-run records."""
import csv
import json
from pathlib import Path
import statistics

archive = Path(__file__).resolve().parent
raw = archive / "raw"
link = archive.name + "/"
output = archive.parent / "backend_ablation_2026-12-09.md"
programs = "median multiply qsort rsort towers vvadd".split()

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else None

def table(headers, rows):
    return "\n".join(["| "+" | ".join(headers)+" |","| "+" | ".join("---" for _ in headers)+" |",
                      *("| "+" | ".join(map(str,row))+" |" for row in rows)])

def fmt(x, digits=2):
    return f"{x:,.{digits}f}" if x is not None else "—"

def delta(x, base):
    return f"{(x/base-1)*100:+.2f}%" if x is not None and base else "—"

def tag(row):
    key=row["id"]
    return f"[{key}]({link}raw/{key}/profile.json)"

names = {
    "decode":("译码队列","DECODE_QUEUE_DEPTH",4),
    "prf":("物理寄存器","PHYS_REGS",56),"rob":("ROB","ROB_ENTRIES",32),"rs":("整数保留站","RS_ENTRIES",8),
    "issue":("整数发射宽度","INT_ISSUE_WIDTH",2),"lsq":("LSQ","LSQ_ENTRIES",16),
    "dmshr":("D-Cache MSHR","DCACHE_MSHRS",4),"cdb":("公共完成宽度","CDB_WIDTH",2),
    "axi-response":("AXI 响应 FIFO","AXI_RESPONSE_FIFO_DEPTH",2),
}
mechanisms={
    "rename":"重命名空闲号预选池","load-address":"Load 提前算地址","load-wake":"Load 返回直接唤醒",
    "load-completion":"Load 完成旁路","recovery":"直接应用分支恢复","retire":"Store 次席提前授权","axi-response":"AXI 响应 FIFO"}
rows=read(archive/"matrix.json")
manifest=read(archive/"manifest.json")
for row in rows:
    root=raw/row["id"]
    row["sim"]=read(root/"result.json") or {}
    row["ppa"]=read(root/"ppa/result.json") or {}
    row["cases"]={n:read(root/("perf_"+n+".json")) or {} for n in programs}
    row["ipc"]=row["sim"].get("geomean_ipc")
    row["status"]={"PASS":"通过","BUILD_FAILED":"构建失败","TEST_FAILED":"有用例失败","HARNESS_FAILED":"测量脚本失败"}.get(row["sim"].get("status"),"未完成")
    if row["ipc"] is not None:
        geomean=statistics.geometric_mean(r["dynamic_instructions"]/r["cycles"] for r in row["cases"].values())
        assert abs(geomean-row["ipc"])<1e-12
        assert all(r["cycles"]==r["counters"]["cycles"] and r["pass"] for r in row["cases"].values())
base=rows[0]
base_ipc=base["ipc"]
base_ppa=base["ppa"]
passed=[row for row in rows if row["status"]=="通过"]
mapped=[row for row in rows if row["ppa"].get("area_um2") is not None]
complete=[row for row in rows if row["sim"]]
successes=sum(sum(c["pass"] for c in r["sim"].get("cases",[])) for r in complete)
tests=sum(len(r["sim"].get("cases",[])) for r in complete)
with (archive/"summary.csv").open("w",encoding="utf-8-sig",newline="") as stream:
    writer=csv.writer(stream)
    writer.writerow(["id","kind","family","overrides","status","geomean_ipc","ipc_delta_pct",
                     "area_um2","fmax_mhz","minimum_period_ns",*["cycles_"+n for n in programs]])
    for r in rows:
        p=r["ppa"]
        writer.writerow([r["id"],r["kind"],r["family"],json.dumps(r["overrides"]),r["status"],r["ipc"],
            (r["ipc"]/base_ipc-1)*100 if r["ipc"] and base_ipc else None,
            p.get("area_um2"),p.get("fmax_mhz"),p.get("minimum_period_ns"),
            *[r["cases"][n].get("cycles") for n in programs]])

sections=[
"# Tier3 后端消融实验",
"",
f"实验日期为 2026 年 12 月 9 日。基线使用工作树的 `student_top` 默认参数，Git 基准为 `{manifest['git_head'][:12]}`。工作树包含尚未提交的改动，实验身份以源文件和测试镜像的 SHA-256 清单为准。",
"",
f"计划 {len(rows)} 个配置，已记录 {len(complete)} 个。{len(passed)} 个通过统一仿真门槛，{len(mapped)} 个完成课程综合和 OpenSTA。统一测试共 {successes}/{tests} 次通过。",
"",
f"- [参数矩阵]({link}matrix.json) · [快照清单]({link}manifest.json) · [汇总 CSV]({link}summary.csv)",
f"- [原始记录]({link}raw/) · [测量脚本]({link}run_experiment.py) · [工具版本]({link}tool-versions.txt)",
f"- [清理逐文件记录]({link}cleanup-deleted.jsonl) · [清理前空间]({link}cleanup-free-before.csv) · [清理后空间]({link}cleanup-free-after.csv)",
"",
"## 实验口径",
"",
"- **存在性消融**。以共同基线为参照，每次关闭一项机制，使用保留功能的原有路径。**参数消融**。保持机制启用，每次改变一个参数，各档位都对照同一基线。",
"- 所有配置使用同一批测试镜像、课程驱动和外存延迟参数 10。周期从解除复位到退出写响应握手。每个性能用例的 IPC 用基准元数据的动态指令数除以总周期，汇总取六项几何平均。",
"- 统一功能门槛包含 6 个课程正确性程序和 10 个定向程序。定向程序覆盖同拍重命名、物理号复用、分支恢复与回绕、错误路径 Store、JALR、字节转发和连续乘法。每次运行检查退出返回值和周期计数，六个性能程序还逐项核对了实际退休数与基准指令数。",
"- 观察代码只暴露性能计数器，综合使用未插入观察标记的冻结 RTL。ROB、RS、LSQ 满载分别按各自容量计数。后端停顿指译码队列有有效输出而后端所有接收路均未准备好。各计数可能重叠。",
"- 物理测量采用课程 `opt` 流程、ASAP7 RVT TT、1.0 ns 的 ABC 目标、同一驱动单元和 5 fF 负载。面积包含 SRAM，频率为 OpenSTA 的综合网表估计。未测物理指标用横线表示。",
"",
"## 基线",
"",
table(["程序","基准指令数","周期","IPC"],
      [[n,f"{c['dynamic_instructions']:,}",f"{c['cycles']:,}",f"{c['ipc']:.6f}"]
       for n,c in base["cases"].items() if c.get("pass")]),
"",
f"基线 IPC 几何平均为 **{fmt(base_ipc,6)}**。",
"",
"## 一、存在性消融",
"",f"![关闭各机制后的 IPC 变化]({link}feature-ablations.svg)", "",
table(["配置","关闭的机制","参数覆盖","结果","IPC 几何平均","相对基线"],
      [[tag(r),mechanisms[r["family"]],
        "、".join(f"`{k}={v}`" for k,v in r["overrides"].items()),r["status"],
        fmt(r["ipc"],6),delta(r["ipc"],base_ipc)] for r in rows if r["kind"]=="existence"]),
"",
"早算地址、直接唤醒和完成旁路作用在同一条 Load 的不同位置。恢复对照保持提前改道，由后端改用分阶段应用恢复。AXI 响应 FIFO 关闭后走原有响应出口。",
"",
"## 二、参数消融",
"",f"![各参数档位的 IPC 变化]({link}parameter-sweeps.svg)", "",
"各容量按档位排序，粗体为基线。译码队列基线的四项由双路后端推导。参数图中的每个面板单独设置纵轴范围。",
""]
capacity=[]
for family,(title,parameter,default) in names.items():
    variants=[(default,base)]+[(r["overrides"][parameter],r) for r in rows if r["family"]==family and r["kind"]=="parameter"]
    for value,r in sorted(variants,key=lambda v:v[0]):
        capacity.append([title,f"**{value}**" if r is base else value,tag(r),fmt(r["ipc"],6),delta(r["ipc"],base_ipc),
                         fmt(r["ppa"].get("area_um2")),fmt(r["ppa"].get("fmax_mhz")),r["status"]])
sections.extend([table(["资源","档位","配置","IPC 几何平均","IPC 变化","面积 μm²","Fmax MHz","仿真"],capacity),"",
 "整数发射宽度对照保留双路重命名和退休。CDB 宽度对照保留双路发射。AXI 深度扫描保留 FIFO。",
 "",
 "## 三、逐程序周期",
 "",table(["配置",*programs,"IPC 几何平均","IPC 变化"],
           [[tag(r),*[f"{r['cases'][n]['cycles']:,}" for n in programs],fmt(r["ipc"],6),delta(r["ipc"],base_ipc)] for r in passed]),"",
 "## 四、后端计数",
 "",
 "下表将六个程序的计数分别求和。运行周期较长的程序在这张表中权重较大。IPC 几何平均中各程序等权。",
 ""])
fields=(("perf_backend_stall_cycles","后端停顿"),("perf_rob_full_cycles","ROB 满"),("perf_rs_full_cycles","RS 满"),
        ("perf_lsq_full_cycles","LSQ 满"),("perf_d_stalls","D-Cache 停顿"),("perf_branch_pending_cycles","分支挂起"))
sections.extend([table(["配置","总周期",*[name for _,name in fields]],
                     [[tag(r),f"{sum(c['cycles'] for c in r['cases'].values()):,}",
                       *[f"{sum(c['counters'][key] for c in r['cases'].values()):,}" for key,_ in fields]]
                      for r in passed]),"",
                 "## 五、物理实现","","物理样本覆盖完整译码队列曲线及重命名预选、ROB、RS、LSQ、Load 地址与分支恢复的代表点。仿真结果齐全的其他档位用于功能与周期筛查。","",
                 table(["配置","面积 μm²","面积变化","最小周期 ns","Fmax MHz","频率变化","状态"],
                     [[tag(r),fmt((p:=r["ppa"]).get("area_um2")),delta(p.get("area_um2"),base_ppa.get("area_um2")),
                      fmt(p.get("minimum_period_ns"),4),fmt(p.get("fmax_mhz")),
                      delta(p.get("fmax_mhz"),base_ppa.get("fmax_mhz")),
                      "综合与 STA 完成" if p.get("area_um2") is not None else f"退出码 {p.get('exit_code')}"]
                      for r in rows if r["ppa"]]),""])
if mapped:
    ref_throughput=base_ipc*base_ppa["fmax_mhz"]
    sections.extend(["固定外存为 10 拍时，可用 IPC 乘 OpenSTA 估计频率作为指令吞吐的换算值。下表以 M 指令每秒表示，适用于这轮统一的延迟模型。","",
        table(["配置","IPC × Fmax","相对基线"],[[tag(r),fmt(r["ipc"]*r["ppa"]["fmax_mhz"]),
             delta(r["ipc"]*r["ppa"]["fmax_mhz"],ref_throughput)] for r in mapped if r["ipc"] is not None]),""])
for r in mapped:
    sections.append(f"- `{r['id']}` 的[原始面积和时序报告]({link}raw/{r['id']}/ppa/report.json)和[关键路径]({link}raw/{r['id']}/ppa/critical_paths.json)。")
sections.extend(["","## 六、结果分析","",(archive/"analysis.md").read_text(encoding="utf-8").strip(),"",
                 "## 七、失败记录与复现",""])
failed=[r for r in complete if r["status"]!="通过"]
if failed:
    sections.extend([table(["配置","状态","证据"],[[tag(r),r["status"],"、".join(c["case"] for c in r["sim"].get("cases",[]) if not c["pass"])
       or f'[构建日志]({link}raw/{r["id"]}/build.log)'] for r in failed]),"",
                     "这些配置不进入 IPC 排名。失败用例与原始退出码保留在各自目录。",""])
extra=read(archive/"baseline-extra-checks.json")
if extra:
    sections.extend(["基线额外正确性检查独立于统一门槛。","",
      table(["程序","结果","周期"],[[r["case"],r["status"],fmt(r.get("cycles"),0)] for r in extra]),""])
sections.extend(["首轮 Windows 默认 Shell 在静态归档命令处失败。切换到兼容的 Bash 后重新构建。原始失败证据留在 `attempt-win-make-default`。",
 "",
 "E 盘清理 141 个文件，F 盘清理 139 个文件，共 1,858,465,520 字节。保留了冻结版本、源文件、教程、基准输入和原始测量报告。",
 "",
 "在工程根目录用 `python -X utf8 reports/backend-ablation-2026-12-09/run_experiment.py sim <配置编号>` 复跑指定仿真。将 `sim` 换成 `ppa` 可以启动课程综合和 STA。脚本复用已有有效结果，工具和临时目录采用清单中的本机路径。",
 ""])
temp=output.with_suffix(".tmp")
temp.write_text("\n".join(sections),encoding="utf-8")
temp.replace(output)
print(output, "configs",len(complete),"passing",len(passed),"PPA",len(mapped))

