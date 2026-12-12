"""Write a concise interim status from measured data."""
import csv,datetime,json
from collections import Counter
from build_model import ROOT,EVIDENCE,sha
from summarize import collect,summary

def main():
    z=summary(collect());now=datetime.datetime.now().astimezone().isoformat(timespec="minutes")
    lines=["# Tier 3 与 Tier 1 异构实验记录","",f"本页记录 {now} 的实测进展。核数与参数推荐须通过整机面积、时序和预留负载验证。","",
           "## 固定工作量","",
           "每批包括六种原版程序，每种四份，共 24 项。所有任务同时就绪，轮流指定一种程序为前台。整批耗时从启动到最后一个正确退出结果可见。所有核共用一个 32 位外存端口。","",
           "下表只列六种前台和两个校准排列记录齐全、且所有前台均满足 10% 延迟门槛的配置。对每个配置列出已完成策略中整批周期最少的一项。同一策略可能将两种排列转换为相同的执行清单。","",
           "| 核心配置 | 外存仲裁 | 任务分配 | 不同执行清单 | 整批周期（几何平均） | 最大前台延迟比 | 整机物理验收 |",
           "|---|---|---|---:|---:|---:|---|"]
    cov=EVIDENCE/"tables/coverage-partition.csv"
    with cov.open(encoding="utf8") as rd:coverage={r["topology"]:r for r in csv.DictReader(rd)}
    grouped={}
    for a in z:
        if not a["complete"] or a["worst_foreground_ratio"]>1.1:continue
        if a["topology"] not in grouped or a["geometric_cycles"]<grouped[a["topology"]]["geometric_cycles"]:grouped[a["topology"]]=a
    for x in sorted(grouped.values(),key=lambda r:r["geometric_cycles"])[:12]:
        tag=x["topology"];cores=tag.split("-p")[0].split("-");co=" + ".join(f"{n}×{c}" for c,n in Counter(cores).items())
        status="分层流程通过" if x["partition_status"]=="feasible" else "平坦流程通过" if x["flat_status"]=="feasible" else "面积超限" if "area exceeds reference" in [x["partition_status"],x["flat_status"]] else "尚未通过完整验收"
        verdict=coverage.get(tag,{}).get("status")
        if status=="尚未通过完整验收" and verdict=="mapped tiles alone exceed the complete reference area":status="分层流程仅各核面积已超限"
        if status=="尚未通过完整验收" and verdict=="above complete-system area budget":status="分层流程整机面积超限"
        lines.append(f"| {co} | {'前台优先' if '-p1-' in tag else '轮询'} | {x['policy']} | {x['unique_manifests']} | {x['geometric_cycles']:,.0f} | {x['worst_foreground_ratio']:.5f} | {status} |")
    ref=EVIDENCE/"partition/Big-Big-p0-shared/area-screen.json"
    if ref.exists():
        refarea=json.loads(ref.read_text())["area_um2"]
        lines+=["",f"固定分层流程中，双默认 Tier 3 的完整映射网表面积为 {refarea:,.2f} µm²。若各核的实际映射面积之和已经超过预算，则加入互连和派发逻辑也无法满足预算。若各核之和低于预算，仍需核对完整整机的面积和时序。[各配置的面积下界](tables/partition-area-bounds.csv)与完整整机测量分列。"]
    passed=sorted((r for r in z if r["partition_status"]=="feasible"),key=lambda r:(r["geometric_cycles"],r["partition_area_um2"],r["worst_foreground_ratio"]))
    mixed=next((r for r in passed if "Little" in r["topology"] and "Big" in r["topology"]),None)
    homo=next((r for r in passed if len(set(r["topology"].split("-p")[0].split("-")))==1),None)
    if mixed and homo:
        lines+=["","## 已通过整机面积与时序的候选","",
                "| 当前校准最快的配置 | 仲裁 | 分配 | 整机面积 (µm²) | 时序估计 (MHz) | 整批周期 | 最大前台比 |",
                "|---|---|---|---:|---:|---:|---:|"]
        for r in (mixed,homo):
            tag=r["topology"];name=" + ".join(f"{n}×{c}" for c,n in Counter(tag.split("-p")[0].split("-")).items())
            lines.append(f"| {name} | {'前台优先' if '-p1-' in tag else '轮询'} | {r['policy']} | {r['partition_area_um2']:,.2f} | {r['partition_fmax_mhz']:.2f} | {r['geometric_cycles']:,.0f} | {r['worst_foreground_ratio']:.5f} |")
        lines+=["",f"在已取得完整校准数据和整机物理结果的范围内，上述异构与同构系统的吞吐比为 {homo['geometric_cycles']/mixed['geometric_cycles']:.3f}×。本比较尚未使用预留批次。"]
    lines+=["","Big 与 Little 分别表示默认 Tier 3、Tier 1。后缀 F2、Q8 分别表示大核取指宽度为 2、队列为 8 项。LittleD256 表示小核数据缓存有 256 行，LittleF8 表示指令行过滤器有 8 项。所有参数组合见[实验配置](../../experiments/heterogeneous/profiles.json)。","",
        "## 任务分配和共享外存","",
        "在一大一小上，对六个原版程序做了 36 组有序配对。15 组不同程序中，仅凭单核周期选出的分配在 15 组都选中了实测较快者。把 rsort 放大核、qsort 放小核耗时 231,712 周期，交换后为 455,241 周期。见[配对记录](tables/ordered-pair-comparisons.csv)。","",
        "默认一大四小的轮询仲裁在 vvadd 前台上实测为 4,361 周期，大核独占为 3,725 周期。采用前台优先后，在原版十周期内存模型中恢复到 3,725 周期。用额外背压分别阻塞地址与数据时，大核独占为 3,889 周期，与后台并发为 3,941 周期。优先权无法撤回已经受理的事务。","",
        "## 单程序协作","",
        "在默认一大四小上，输入规模为原版的 16 倍，按独立输入校准的速率划分每颗核的输出范围。串行和并行运行使用相同的程序与对外可见的输出。","",
        "| 内核 | 大核独占周期 | 协作周期 | 加速比 |","|---|---:|---:|---:|"]
    c=json.loads((EVIDENCE/"cooperative/Big-Little-Little-Little-Little-p1-shared/study-index.json").read_text())
    for k in ["multiply","vvadd","median"]:
        v={r["policy"]:r["measured_cycles"] for r in c["rows"] if r["scale"]==16 and r["seed"]==0 and r["kernel"]==k}
        lines.append(f"| {k} | {v['serial-big']:,} | {v['proportional']:,} | {v['serial-big']/v['proportional']:.2f}× |")
    lines+=["","[三种输入规模的完整记录](cooperative/Big-Little-Little-Little-Little-p1-shared/study-index.json)包括静态等分、按速率分配和运行时领块，每一项都在外存中逐元素校验。","",
        "## 证据边界","",
        "校准结果不证明哪个核数最合适。预留负载用于检验事先冻结的候选。比较只在相同综合方法、相同公共频率下进行。整机面积包括私有缓存、共享接口和派发电路。","",
        "主实验的任务清单在启动前已知。运行时的授权、核重启和响应等待均计时。若清单到达后才开始软件规划，应另计规划成本。此实验没有测量功耗、运行操作系统或实现通用硬件缓存一致性。","",
        "[完整实验矩阵](tables/coverage-partition.csv) · [原始运行记录](runs) · [独立指令计数与小核延迟下界](width-bound.json) · [复现方法](README.md)"]
    name="Tier3-3xTier1D256-calibration-RTL"
    arc=ROOT/"output/heterogeneous"/(name+".zip");proof=EVIDENCE/"packaging"/(name+".json")
    if arc.exists() and proof.exists():
        checked=json.loads(proof.read_text());r=checked["standalone_replay"]
        if r["pass"] and checked["archive_sha256"]==sha(arc):
            lines+=["","## 可复现的校准原型","",f"[一大三小 RTL 与可运行样例](../../output/heterogeneous/{name}.zip)包括可综合顶层、各核展开参数、六种课程二进制、清单和测试平台。从新目录解压并重新编译后，rsort 前台的 {r['jobs']} 项作业批次耗时 {r['cycles']:,} 周期，逐项输出、完成时刻、总线计数与排空时刻均完全一致。该包保留用于复现实测，最终配置须经预留负载检验。[独立重放记录](packaging/{name}.json)"]
    if (EVIDENCE/"release.json").exists():
        lines[2:2]=["本页仅汇总校准数据。预留负载、已冻结的核心配置和适用范围见[最终报告](RESULTS.md)及[独立验收记录](release-audit.json)。",""]
    (EVIDENCE/"STATUS.md").write_text("\n".join(lines)+"\n",encoding="utf8")
if __name__=="__main__":main()
