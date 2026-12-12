"""Publish the frozen, paired comparison. Never substitute calibration rows for validation."""
from collections import Counter
import csv,json,math,statistics
from build_model import EVIDENCE, HERE, save, sha
from run_cluster import BENCH
from summarize import collect, csvfile, geo, ppa
from validate_selection import LOCK

def read(path):
    return json.loads(path.read_text(encoding="utf8"))

def publish():
    lock=read(LOCK);validation=read(EVIDENCE/"validation-summary.json")
    assert validation["freeze_sha256"]==sha(LOCK)
    main=lock["main"];tag=main.split("@")[0];flow=lock["flow"]
    systems={s["key"]:s for s in lock["systems"]};ref=ppa("Big-Big-p0-shared",flow)
    protocol=read(HERE/"protocol.json");seeds=protocol["held_out_seeds"];mhz=protocol["clock_mhz"]
    profile=read(HERE/"profiles.json");val=validation["by_system"];levels=validation["sensitivity"]
    primary=next(l for l in levels if l["foreground_bound"]==1.10);control=primary["best_feasible_frozen_homogeneous"]
    success=primary["meets_improvement_threshold"];assert val.keys()==systems.keys()
    rows=collect();bycase={(r["topology"]+"@"+r["policy"],r["foreground"],r["seed"]):r for r in rows if r["mix"]=="batch" and r["seed"] in seeds}
    chosen=systems[main];group=Counter(chosen["cores"])
    def label(k):
        return " + ".join(f"{n}×{c}" for c,n in Counter(systems[k]["cores"]).items())
    def arb(k):return "前台优先" if systems[k]["priority"] else "轮询"
    def policy(k):return {"aware":"按大核收益排序后贪心分配","balanced":"离线整数分配","runtime-fifo":"运行时按序领任务","cyclic":"循环分配","fifo-predicted":"按预计空闲时间分配"}[systems[k]["policy"]]
    def hw(k):
        a,h=ppa(k.split("@")[0],flow);assert a<=ref[0]+1e-6 and h>=mhz;return a,h
    for k in systems:
        assert len([r for (key,f,s),r in bycase.items() if key==k])==len(seeds)*len(BENCH)
        m=read(EVIDENCE/"matches"/(k.split("@")[0]+"-"+flow+".json"))
        assert m["verified"] and m["exe_sha256"]==systems[k]["exe"] and m["ppa_report_sha256"]==systems[k]["ppa_report"]
    details=[]
    if control:
        for f in BENCH:
            for s in seeds:
                a,b=bycase[main,f,s],bycase[control,f,s]
                details.append(dict(foreground=f,seed=s,heterogeneous_cycles=a["cycles"],homogeneous_cycles=b["cycles"],heterogeneous_foreground=a["foreground_cycles"],
                    homogeneous_foreground=b["foreground_cycles"],heterogeneous_foreground_ratio=a["foreground_ratio"],homogeneous_foreground_ratio=b["foreground_ratio"],
                    paired_throughput_ratio=b["cycles"]/a["cycles"],heterogeneous_source=a["source"],homogeneous_source=b["source"]))
        assert abs(geo([r["paired_throughput_ratio"] for r in details])-primary["paired_geomean"])<1e-9
        csvfile(EVIDENCE/"tables/frozen-pairs.csv",list(details[0]),details)
    a,h=hw(main)
    intro=("主实验达到预先规定的成功标准。" if success else "主实验未达到预先规定的成功标准。")
    lines=["# Tier 3 与 Tier 1 异构多核实验","",intro+
           f"冻结的异构配置为 **{label(main)}**，采用{arb(main)}仲裁和{policy(main)}。完整系统面积为 {a:,.1f} µm²，预算为 {ref[0]:,.1f} µm²，布局布线前的最高频率估计为 {h:.1f} MHz。",
           "",f"系统在 {mhz} MHz 下使用一个 32 位外存端口和十周期外存。六种原版 RV32IM 程序各运行四份。所有作业同时就绪，每批有一个前台作业。整批耗时从启动算到最后一个正确结果可见，前台延迟相对于同频默认 Tier 3 独占运行归一化。",
           "","## 核心配置","","| 数量 | 核型 | 取指宽度 | 后端宽度 | ROB 项数 | 取指队列项数 | 小循环过滤器行数 | 数据缓存行数 |","|---:|---|---:|---:|---:|---:|---:|---:|"]
    parameters={}
    for c,n in group.items():
        params=read(EVIDENCE/"parameters"/(c+".json"))["resolved"];parameters[c]=params
        lines.append("| "+" | ".join(map(str,[n,f"Tier {profile[c]['tier']} ({c})",*[params[x] for x in ("FE_WIDTH","BE_WIDTH","ROB_ENTRIES","FETCH_QUEUE_DEPTH","ICACHE_LOOP_LINES","DCACHE_LINES")]]))+" |")
    lines+=["","## 预留批次","",
            "每种前台分别重放十个预留排列。表中周期对所有场景等权取几何平均，延迟比取最坏值。同一策略可能把不同排列变为完全相同的逐核清单。每份不同清单都在配置冻结后重新运行，重复排列不作为独立统计样本。","",
            "| 角色与系统 | 仲裁 | 任务分配 | 整机面积 (µm²) | 时序估计 (MHz) | 整批周期 | 每毫秒作业数 | 最大前台延迟比 | 不同清单数 |","|---|---|---|---:|---:|---:|---:|---:|---:|"]
    for k,r in val.items():
        ar,fr=hw(k);t=r["geomean_cycles"]
        role="主配置" if k==main else "严格前台备选" if k in lock.get("secondary_heterogeneous",[]) else "同构对照"
        lines.append(f"| {role} {label(k)} | {arb(k)} | {policy(k)} | {ar:,.1f} | {fr:.1f} | {t:,.0f} | {24*mhz*1000/t:.2f} | {r['max_foreground_ratio']:.5f} | {r['unique_manifests']} |")
    if control:
        z=primary["paired_geomean"];lo,hi=primary["paired_range"]
        lines += ["",f"在 10% 前台容限下，最快的已冻结可行同构对照为 {label(control)}（{arb(control)}，{policy(control)}）。异构与同构的配对吞吐比为 **{z:.3f}×**，各场景范围为 {lo:.3f}–{hi:.3f}×。验收门槛为 1.05×。","",
                  "| 前台程序 | 异构整批周期 | 同构整批周期 | 配对吞吐比 | 异构最坏前台比 |","|---|---:|---:|---:|---:|"]
        for f in BENCH:
            g=[x for x in details if x["foreground"]==f]
            lines.append(f"| {f} | {geo([x['heterogeneous_cycles'] for x in g]):,.0f} | {geo([x['homogeneous_cycles'] for x in g]):,.0f} | {geo([x['paired_throughput_ratio'] for x in g]):.3f}× | {max(x['heterogeneous_foreground_ratio'] for x in g):.5f} |")
    cov=EVIDENCE/"tables/coverage-at-freeze.csv"
    with cov.open(encoding="utf8") as stream:space=list(csv.DictReader(stream))
    groups={}
    for row in space:
        cc=row["cores"].split(",");bs=sum(profile[c]["tier"]==3 for c in cc)
        if bs!=1 or row["status"]!="feasible":continue
        n=len(cc)-1
        if n not in groups or float(row["qualified_calibration_cycles"])<float(groups[n]["qualified_calibration_cycles"]):groups[n]=row
    if groups:
        lines+=["","## 核数与参数选择","","下表按小核数量分组。每组只列满足面积、频率和前台要求且完成校准的最快配置。不同组可以使用不同的缓存容量、前端参数或分配策略，因此相邻行的差值也包含这些变化。","","| 小核数 | 已验证的最快单大核配置 | 分配 | 面积 (µm²) | 校准整批周期 |","|---:|---|---|---:|---:|"]
        for n,r in sorted(groups.items()):
            name=" + ".join(f"{v}×{c}" for c,v in Counter(r["cores"].split(",")).items())
            lines.append(f"| {n} | {name} | {r['qualified_policy']} | {float(r['area_um2']):,.1f} | {float(r['qualified_calibration_cycles']):,.0f} |")
        bound=read(EVIDENCE/"width-bound.json")["cases"]["rsort"]
        lines+=["",f"单线程 rsort 到退出需要 {bound['instructions_through_exit']:,} 条架构指令。所有本轮 Tier 1 均为单路派发，即使无访存等待也至少需要 {bound['FE1_optimistic_minimum_cycles']:,} 周期，超过前台允许的 {1.1*bound['reference_big_cycles']:,.1f} 周期。增加小核数量可以处理更多后台作业，无法缩短这条前台线程的派发下界。"]
        count_path=EVIDENCE/"partition/count-bounds.json"
        if flow=="partition" and count_path.exists():
            evidence=read(count_path)
            if not evidence["missing_tile_profiles"]:
                lower={(r["big"],r["little"]):r for r in evidence["count_bounds"]}
                if all(lower[k]["definitely_above_budget"] for k in [(1,5),(2,1),(3,0)]):
                    lines+=["",f"在全部 {len(evidence['mapped_tile_um2'])} 种已映射核型中，选择最省面积的大核和小核，一大五小仅核心就需要 {lower[1,5]['minimum_tile_um2']:,.1f} µm²。两大一小至少需要 {lower[2,1]['minimum_tile_um2']:,.1f} µm²，三大核至少需要 {lower[3,0]['minimum_tile_um2']:,.1f} µm²。三者都已超出完整系统预算，继续增加同类核心也无法放入。[核数面积下界](partition/count-bounds.json)适用于本次固定分层实现。"]
    base_mix=["BigQ8","Little","Little","LittleD64","LittleD64"]
    if chosen["cores"]==base_mix and chosen["priority"]==1:
        variants=[("主配置",base_mix,1),("大核取指队列恢复至 16 项",["Big",*base_mix[1:]],1),
                  ("大核取指宽度缩至 2",["BigF2Q8",*base_mix[1:]],1),
                  ("四颗小核均使用 128 行数据缓存",["BigQ8",*["Little"]*4],1),
                  ("四颗小核均使用 64 行数据缓存",["BigQ8",*["LittleD64"]*4],1),
                  ("外存改用轮询仲裁",base_mix,0)]
        lines+=["","## 关键参数对照","","每行相对于主配置只改变表内所列因素。有校准运行数据的各行均采用与主配置相同的任务分配算法。面积超预算即可排除该行，未运行的性能项不作估算。","",
                "| 变动 | 完整系统面积 (µm²) | 校准整批周期 | 最大前台比 | 预算或前台结果 |","|---|---:|---:|---:|---|"]
        for desc,cs,p in variants:
            t="-".join(cs)+f"-p{p}-shared";phys=EVIDENCE/"partition"/t/"area-screen.json"
            if not phys.exists():continue
            ar=read(phys)["area_um2"]
            rr=[x for x in rows if x["topology"]==t and x["mix"]=="batch" and x["policy"]==chosen["policy"] and x["seed"] in (101,103)]
            cyc=geo([x["cycles"] for x in rr]) if len(rr)==12 else None;fg=max((x["foreground_ratio"] for x in rr),default=None)
            reason="面积超限" if ar>ref[0] else "前台超限" if fg and fg>1.1 else "两项满足" if cyc else "性能不全"
            lines.append(f"| {desc} | {ar:,.2f} | "+(f"{cyc:,.0f}" if cyc else "—")+" | "+(f"{fg:.5f}" if fg else "—")+f" | {reason} |")
        mixed_counts=Counter(chosen["cores"]);assert mixed_counts["Little"]==mixed_counts["LittleD64"]==2
        sample=read(EVIDENCE/bycase[main,"rsort",seeds[0]]["source"])
        mapping={i:Counter(j["name"] for j in sample["measurement"]["jobs"] if j["core"]==i) for i in range(len(base_mix))}
        large_r=sum(mapping[i]["rsort"] for i,c in enumerate(base_mix) if c=="Little")
        small_r=sum(mapping[i]["rsort"] for i,c in enumerate(base_mix) if c=="LittleD64")
        lines+=["",f"以预留的 rsort 前台批次为例，四份 rsort 中有 {mapping[0]['rsort']} 份在大核执行，{large_r} 份在 128 行缓存的小核运行，{small_r} 份在 64 行缓存的小核运行。调度器分别使用各核型的单核成本；缓存容量不同的小核并未被假定为等速。"]
    lines+=["","## 约束与负载敏感性","","| 前台容限 | 异构满足约束 | 最快可行的冻结同构对照 | 配对吞吐比 |","|---:|---|---|---:|"]
    for t in levels:
        k=t["best_feasible_frozen_homogeneous"];ratio=t["paired_geomean"]
        lines.append(f"| {(t['foreground_bound']-1)*100:.0f}% | {'是' if t['primary_feasible'] else '否'} | "+(label(k)+"，"+arb(k)+"，"+policy(k) if k else "无")+" | "+(f"{ratio:.3f}×" if ratio and t["primary_feasible"] else "—")+" |")
    for k in lock.get("secondary_heterogeneous",[]):
        strict=next(t["best_feasible_frozen_homogeneous"] for t in levels if t["foreground_bound"]==1.0)
        ok=val[k]["max_foreground_ratio"]<=1.0
        lines+=["",f"另外冻结的严格前台备选为 {label(k)}，最坏延迟比为 {val[k]['max_foreground_ratio']:.5f}，{'满足' if ok else '未满足'}零额外延迟约束。"+
                (f"与该约束下最快的冻结同构对照相比，配对吞吐比为 {val[strict]['geomean_cycles']/val[k]['geomean_cycles']:.3f}×。" if strict and ok else "")+
                "此备选单列，不参与主假设的判定。"]
    if control:
        lines+=["","下表始终使用主实验选定的同一对异构与同构系统。四种新批次改变程序份数，各测六个前台，单列前台超限的情形。","",
                "| 新批次 | 作业数 | 异构整批周期 | 同构整批周期 | 吞吐比 | 异构最大前台比 | 同构最大前台比 |","|---|---:|---:|---:|---:|---:|---:|"]
        counts=read(HERE/"search-plan.json")["secondary_mixes_in_program_order_median_multiply_qsort_rsort_towers_vvadd"]
        for mix,x in validation["secondary_mixes"].items():
            m,c=x[main],x[control];cy,bc=m["geometric_cycles"],c["geometric_cycles"]
            lines.append(f"| {mix} | {sum(counts[mix])} | {cy:,.0f} | {bc:,.0f} | {bc/cy:.3f}× | {m['worst_foreground_ratio']:.5f} | {c['worst_foreground_ratio']:.5f} |")
        for mix in ("small-batch","short-heavy"):
            pfx=f"{mix}-";systems_pair=[]
            for k in (main,control):
                tt,pp=k.split("@");raw=read(EVIDENCE/"runs"/tt/(pfx+pp+"-501-rsort.json"));js=raw["measurement"]["jobs"]
                q=next(j for j in js if j["name"]=="qsort")
                systems_pair.append((raw["topology"][q["core"]],q["completed"],raw["measurement"]["cycles"]))
            (c1,t1,m1),(c2,t2,m2)=systems_pair
            if t1==m1 and m1>m2:
                lines+=["",f"在 {mix} 的 rsort 前台场景中，qsort 落在异构系统的 {c1} 上，于第 {t1:,} 周期完成，并决定整批结束。双大核把 qsort 交给另一颗 {c2}，该作业于第 {t2:,} 周期完成，整批耗时 {m2:,} 周期。这个场景中，两项长排序同时拥有大核的收益超过了增加小核的收益。"]
    cal=[r for r in rows if r["topology"]==tag and r["mix"]=="batch" and r["seed"] in (101,103)]
    sched={p:[r for r in cal if r["policy"]==p] for p in {r["policy"] for r in cal}}
    full={p:v for p,v in sched.items() if len({(r['foreground'],r['seed']) for r in v})==12}
    if full:
        lines+=["","## 任务分配与访存竞争","","同一异构硬件在校准批次上更换任务分配。表内保持存储仲裁、输入构成与前台选择一致。","","| 分配策略 | 整批周期 | 最大前台延迟比 |","|---|---:|---:|"]
        for p,v in sorted(full.items(),key=lambda kv:geo([r['cycles'] for r in kv[1]])):
            lines.append(f"| {p} | {geo([r['cycles'] for r in v]):,.0f} | {max(r['foreground_ratio'] for r in v):.5f} |")
        if control and "runtime-fifo" in full:
            ct=control.split("@")[0]
            cf=[r for r in rows if r["topology"]==ct and r["mix"]=="batch" and r["seed"] in (101,103) and r["policy"]=="runtime-fifo"]
            if len(cf)==12:
                he=geo([r["cycles"] for r in full["runtime-fifo"]]);ho=geo([r["cycles"] for r in cf])
                lines+=["",f"两种硬件都改用运行时先进先出领任务时，异构和同构在校准批次中分别耗时 {he:,.0f} 与 {ho:,.0f} 周期，异构相对吞吐为 {ho/he:.3f}×。"+
                        ("在这种分配方式下，主实验的吞吐优势消失。" if ho/he<1 else "")+
                        "此对照使用相同的就绪清单与释放时刻，只检验已实现的运行时策略。"]
    resource_rows=[]
    for k,spec in systems.items():
        ar,_=hw(k)
        for f in BENCH:
            for seed in seeds:
                obs=bycase[k,f,seed];raw=read(EVIDENCE/obs["source"]);m=raw["measurement"];dt=m["drained_cycles"]
                for i,c in enumerate(m["cores"]):
                    resource_rows.append({"system":k,"foreground":f,"seed":seed,"core":i,"profile":spec["cores"][i],
                        "batch_cycles":obs["cycles"],"drained_cycles":dt,"active_cycles":c["busy"],"axi_request_stalled_cycles":c["bus_wait"],"read_words":m["reads"],"write_words":m["writes"],"area_um2":ar,
                        "active_fraction":c["busy"]/dt,"axi_request_stalled_fraction":c["bus_wait"]/dt,
                        "read_words_per_cycle":m["reads"]/dt,"write_words_per_cycle":m["writes"]/dt,
                        "jobs_per_million_cycles_per_10000_um2":24e10/(obs["cycles"]*ar),"source":obs["source"]})
    csvfile(EVIDENCE/"tables/frozen-resource-use.csv",list(resource_rows[0]),resource_rows)
    lines+=["","下表对六十个主场景等权汇总。面积效率为每百万周期、每一万 µm² 完成的作业数。读写通道各自每周期最多服务一个字，表中分别给出平均服务比例。核活跃时间可以包含等总线的时间。[逐核心活跃与总线等待记录](tables/frozen-resource-use.csv)保留每个场景的分母和数据来源。","",
            "| 系统 | 仲裁与分配 | 面积效率 | 读通道服务比例 | 写通道服务比例 |","|---|---|---:|---:|---:|"]
    for k in [main,*([control] if control else [])]:
        flat=[x for x in resource_rows if x["system"]==k and x["core"]==0]
        lines.append(f"| {label(k)} | {arb(k)}，{policy(k)} | {geo([x['jobs_per_million_cycles_per_10000_um2'] for x in flat]):.3f} | {statistics.fmean(x['read_words_per_cycle'] for x in flat):.1%} | {statistics.fmean(x['write_words_per_cycle'] for x in flat):.1%} |")
    disp=EVIDENCE/"planning"/(tag+"-dispatch.json")
    if disp.exists():
        checks=read(disp)["rows"];assert all(r["exe_sha256"]==chosen["exe"] for r in checks)
        extra=[n for r in checks for n in r["extra_cycles_over_cold_service"]]
        lines+=["",f"令其余核停驻，在每种核型上各连续执行四份相同的 vvadd 或 multiply。相邻两项结果的间隔减去同核冷启动的单份运行时间，实测附加周转开销为 {min(extra)}–{max(extra)} 周期。它包含排空和重启。[逐项完成时刻](planning/{tag}-dispatch.json)可用于复核。"]
    port=EVIDENCE/"bandwidth"/tag
    for f in ("rsort","vvadd"):
        path=port/(f"batch-{chosen['policy']}-101-{f}.json")
        if not path.exists():continue
        d=read(path);assert d["exe_sha256"]==chosen["exe"]
        lines+=["",f"前台为 {f} 时，在相同逐核清单下共享端口耗时 {d['single_shared_port']:,} 周期。分别让每颗核独占相同延迟的外存端口，再对齐释放时刻，整批耗时为 {d['ten_cycle_private_ports']:,} 周期。两者差值 {d['single_shared_port']-d['ten_cycle_private_ports']:,} 周期，仅用于解释私有作业之间的端口竞争。"]
    timefile=EVIDENCE/"planning"/(tag+".json")
    if control and timefile.exists() and chosen["policy"] in ("aware","balanced"):
        times=read(timefile)
        if chosen["policy"]=="balanced":
            micro={r["front"]:r["solve_seconds"]*1e6 for r in times["offline_integer_solver"] if r.get("assignment_source")}
        else:
            micro={r["front"]:r["median_us"] for r in times["planner"] if r["policy"]=="aware"}
        if set(micro)==set(BENCH):
            amort=[]
            for f in BENCH:
                v=[r for r in details if r["foreground"]==f]
                saved=statistics.fmean((r["homogeneous_cycles"]-r["heterogeneous_cycles"])/mhz for r in v)
                if saved>0:amort.append(math.ceil(micro[f]/saved))
            method="首次整数求解" if chosen["policy"]=="balanced" else "内存中生成贪心分配清单"
            lines+=["",f"在测量主机上，六种前台的{method}耗时范围为 {min(micro.values())/1000:.3f}–{max(micro.values())/1000:.3f} ms。此项是软件时间，计时前已取得单核成本表。"]
            if len(amort)==len(BENCH):
                lines += [f"若同构清单已经就绪，而异构首次规划需要另付这笔成本，按每种前台实测的硬件节时估算，同一清单需复用 {min(amort)}–{max(amort)} 批才能抵消首次规划时间。两种系统均可缓存固定清单，该估算不适用于未知到达的在线任务。"]
    coop=EVIDENCE/"cooperative"/tag/"study-index.json"
    if coop.exists():
        data=read(coop)["rows"];idx={(r["kernel"],r["scale"],r["seed"],r["policy"]):r for r in data}
        if all((w,n,s,p) in idx for w in ("multiply","median","vvadd") for n in (1,4,16) for s in (0,503) for p in ("serial-big","proportional","runtime-blocks")):
            lines+=["","## 单程序分块","","每个输入都在外存中逐元素与串行参考值核对。下表列出两个输入种子在各规模下相对于同程序大核独占的几何平均加速比。各核的分块权重由另一个输入校准。","","| 程序 | 分配方法 | 原规模 | 4 倍 | 16 倍 |","|---|---|---:|---:|---:|"]
            for w in ("multiply","vvadd","median"):
                for p,title in [("proportional","按速率分块"),("runtime-blocks","运行时领块")]:
                    v=[geo([idx[w,n,s,"serial-big"]["measured_cycles"]/idx[w,n,s,p]["measured_cycles"] for s in (0,503)]) for n in (1,4,16)]
                    lines.append(f"| {w} | {title} | "+" | ".join(f"{x:.2f}×" for x in v)+" |")
    lines+=["","## 证据范围","",
            f"完整面积和时序均使用同一{('固定分层' if flow=='partition' else '平坦')}综合流程，包含私有 SRAM、互连和任务派发。频率为理想时钟、无布线寄生条件下的估计，结论不涉及流片频率或功耗。各入选核型通过全部 19 个单核正确性程序和 6 个性能程序。",
            "静态分配适用于事先已知的作业清单。主实验计时包括硬件启动、授权、访存等待与完成发布。输入和描述符的预装、软件生成清单所需的时间单独计算。实验不含通用缓存一致性协议、操作系统迁移或任意到达过程。",
            "核心参数的选择仅限于公开覆盖的候选。完整系统共享同一个外存端口，私有缓存之间的通信仅使用约定的共享区域。",
            "","[核数与参数搜索覆盖](selection-coverage.json) · [冻结记录](selection-freeze.json) · [逐批数据](tables/runs.csv) · [校准与淘汰记录](tables/coverage-"+flow+".csv) · [预留结果](validation-summary.json) · [复现方法](README.md)"]
    check=EVIDENCE/"flat-sensitivity.json"
    if check.exists():
        sc=read(check);assert sc["freeze_sha256"]==sha(LOCK) and sc["flat_candidate"]==tag
        margin=sc["flat_headroom_um2"]
        lines+=["","## 平坦综合复核","",
            f"采用课程的全顶层平坦综合流程，重新综合同一个候选与双默认 Tier 3 参照。候选面积 {sc['flat_candidate_um2']:,.2f} µm²，同流程参照面积 {sc['flat_reference_um2']:,.2f} µm²，"+
            (f"候选留有 {margin:,.2f} µm² 余量。" if margin>=0 else f"候选超过该流程预算 {-margin:,.2f} µm²。")+
            f"候选时序估计为 {sc['flat_candidate_mhz']:.2f} MHz。主实验始终按冻结的固定分层流程判定。[平坦综合与仿真版本匹配证据](flat-sensitivity.json)"]
    (EVIDENCE/"RESULTS.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    save(EVIDENCE/"frozen-config-evaluation.json",{"supports_primary_hypothesis":success,"configuration":main,
        "ranking_scope":lock["coverage"]["search_limits"],"counts":dict(group),"effective_parameters":parameters,
        "frequency_test_mhz":mhz,"post_synthesis_estimated_mhz":h,"area_um2":a,"budget_um2":ref[0],
        "validation_sha256":sha(EVIDENCE/"validation-summary.json"),"freeze_sha256":sha(LOCK),"primary":primary})
    return success

if __name__=="__main__":publish()
