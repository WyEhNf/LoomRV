# Tier3 后端消融实验

实验日期为 2026 年 12 月 9 日。基线使用工作树的 `student_top` 默认参数，Git 基准为 `0d0227b88676`。工作树包含尚未提交的改动，实验身份以源文件和测试镜像的 SHA-256 清单为准。

计划 29 个配置，已记录 29 个。29 个通过统一仿真门槛，11 个完成课程综合和 OpenSTA。统一测试共 638/638 次通过。

- [参数矩阵](backend-ablation-2026-12-09/matrix.json) · [快照清单](backend-ablation-2026-12-09/manifest.json) · [汇总 CSV](backend-ablation-2026-12-09/summary.csv)
- [原始记录](backend-ablation-2026-12-09/raw/) · [测量脚本](backend-ablation-2026-12-09/run_experiment.py) · [工具版本](backend-ablation-2026-12-09/tool-versions.txt)

仓库收录配置、脚本、逐项结果和关键路径。完整工作目录、临时网表和清理日志保留在原测量环境。

## 实验口径

- **存在性消融**。以共同基线为参照，每次关闭一项机制，使用保留功能的原有路径。**参数消融**。保持机制启用，每次改变一个参数，各档位都对照同一基线。
- 所有配置使用同一批测试镜像、课程驱动和外存延迟参数 10。周期从解除复位到退出写响应握手。每个性能用例的 IPC 用基准元数据的动态指令数除以总周期，汇总取六项几何平均。
- 统一功能门槛包含 6 个课程正确性程序和 10 个定向程序。定向程序覆盖同拍重命名、物理号复用、分支恢复与回绕、错误路径 Store、JALR、字节转发和连续乘法。每次运行检查退出返回值和周期计数，六个性能程序还逐项核对了实际退休数与基准指令数。
- 观察代码只暴露性能计数器，综合使用未插入观察标记的冻结 RTL。ROB、RS、LSQ 满载分别按各自容量计数。后端停顿指译码队列有有效输出而后端所有接收路均未准备好。各计数可能重叠。
- 物理测量采用课程 `opt` 流程、ASAP7 RVT TT、1.0 ns 的 ABC 目标、同一驱动单元和 5 fF 负载。面积包含 SRAM，频率为 OpenSTA 的综合网表估计。未测物理指标用横线表示。

## 基线

| 程序 | 基准指令数 | 周期 | IPC |
| --- | --- | --- | --- |
| median | 6,961 | 7,518 | 0.925911 |
| multiply | 21,722 | 17,506 | 1.240832 |
| qsort | 139,900 | 143,280 | 0.976410 |
| rsort | 195,719 | 153,139 | 1.278048 |
| towers | 5,278 | 4,719 | 1.118457 |
| vvadd | 4,524 | 3,725 | 1.214497 |

基线 IPC 几何平均为 **1.117497**。

## 一、存在性消融

![关闭各机制后的 IPC 变化](backend-ablation-2026-12-09/feature-ablations.svg)

| 配置 | 关闭的机制 | 参数覆盖 | 结果 | IPC 几何平均 | 相对基线 |
| --- | --- | --- | --- | --- | --- |
| [03-rename-pool-off](backend-ablation-2026-12-09/raw/03-rename-pool-off/profile.json) | 重命名空闲号预选池 | `RENAME_REGISTERED_FREE_POOL=0` | 通过 | 1.117504 | +0.00% |
| [20-early-load-off](backend-ablation-2026-12-09/raw/20-early-load-off/profile.json) | Load 提前算地址 | `EARLY_LOAD_ADDRESS=0` | 通过 | 1.046835 | -6.32% |
| [21-load-wake-off](backend-ablation-2026-12-09/raw/21-load-wake-off/profile.json) | Load 返回直接唤醒 | `LOAD_WAKE_BYPASS=0` | 通过 | 1.111773 | -0.51% |
| [22-load-completion-off](backend-ablation-2026-12-09/raw/22-load-completion-off/profile.json) | Load 完成旁路 | `LOAD_COMPLETION_BYPASS=0` | 通过 | 1.092376 | -2.25% |
| [24-recovery-staged](backend-ablation-2026-12-09/raw/24-recovery-staged/profile.json) | 直接应用分支恢复 | `RECOVERY_DIRECT_APPLY=0` | 通过 | 1.100037 | -1.56% |
| [25-store-prefix-off](backend-ablation-2026-12-09/raw/25-store-prefix-off/profile.json) | Store 次席提前授权 | `ROB_STORE_PREFIX_ADMISSION=0` | 通过 | 1.076261 | -3.69% |
| [26-axi-fifo-off](backend-ablation-2026-12-09/raw/26-axi-fifo-off/profile.json) | AXI 响应 FIFO | `AXI_RESPONSE_FIFO_DEPTH=0` | 通过 | 1.117497 | +0.00% |

早算地址、直接唤醒和完成旁路作用在同一条 Load 的不同位置。恢复对照保持提前改道，由后端改用分阶段应用恢复。AXI 响应 FIFO 关闭后走原有响应出口。

## 二、参数消融

![各参数档位的 IPC 变化](backend-ablation-2026-12-09/parameter-sweeps.svg)

各容量按档位排序，粗体为基线。译码队列基线的四项由双路后端推导。参数图中的每个面板单独设置纵轴范围。

| 资源 | 档位 | 配置 | IPC 几何平均 | IPC 变化 | 面积 μm² | Fmax MHz | 仿真 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 译码队列 | 2 | [01-decode-2](backend-ablation-2026-12-09/raw/01-decode-2/profile.json) | 0.865879 | -22.52% | 32,500.45 | 534.17 | 通过 |
| 译码队列 | **4** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| 译码队列 | 8 | [02-decode-8](backend-ablation-2026-12-09/raw/02-decode-8/profile.json) | 1.117457 | -0.00% | 33,070.52 | 527.29 | 通过 |
| 物理寄存器 | 36 | [04-prf-36](backend-ablation-2026-12-09/raw/04-prf-36/profile.json) | 1.055513 | -5.55% | — | — | 通过 |
| 物理寄存器 | 40 | [05-prf-40](backend-ablation-2026-12-09/raw/05-prf-40/profile.json) | 1.083209 | -3.07% | — | — | 通过 |
| 物理寄存器 | 48 | [06-prf-48](backend-ablation-2026-12-09/raw/06-prf-48/profile.json) | 1.110201 | -0.65% | — | — | 通过 |
| 物理寄存器 | **56** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| 物理寄存器 | 64 | [07-prf-64](backend-ablation-2026-12-09/raw/07-prf-64/profile.json) | 1.117504 | +0.00% | — | — | 通过 |
| ROB | 8 | [08-rob-8](backend-ablation-2026-12-09/raw/08-rob-8/profile.json) | 0.865543 | -22.55% | — | — | 通过 |
| ROB | 16 | [09-rob-16](backend-ablation-2026-12-09/raw/09-rob-16/profile.json) | 1.022903 | -8.46% | 30,708.00 | 543.24 | 通过 |
| ROB | **32** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| ROB | 64 | [10-rob-64](backend-ablation-2026-12-09/raw/10-rob-64/profile.json) | 1.139557 | +1.97% | 36,490.82 | 529.47 | 通过 |
| 整数保留站 | 4 | [11-rs-4](backend-ablation-2026-12-09/raw/11-rs-4/profile.json) | 1.036312 | -7.26% | 31,481.88 | 542.09 | 通过 |
| 整数保留站 | 6 | [12-rs-6](backend-ablation-2026-12-09/raw/12-rs-6/profile.json) | 1.094418 | -2.07% | — | — | 通过 |
| 整数保留站 | **8** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| 整数保留站 | 16 | [13-rs-16](backend-ablation-2026-12-09/raw/13-rs-16/profile.json) | 1.125559 | +0.72% | 35,097.53 | 502.70 | 通过 |
| 整数发射宽度 | 1 | [14-int-1](backend-ablation-2026-12-09/raw/14-int-1/profile.json) | 0.895026 | -19.91% | — | — | 通过 |
| 整数发射宽度 | **2** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| LSQ | 4 | [15-lsq-4](backend-ablation-2026-12-09/raw/15-lsq-4/profile.json) | 0.943926 | -15.53% | — | — | 通过 |
| LSQ | 8 | [16-lsq-8](backend-ablation-2026-12-09/raw/16-lsq-8/profile.json) | 1.065332 | -4.67% | 30,759.28 | 525.40 | 通过 |
| LSQ | **16** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| LSQ | 32 | [17-lsq-32](backend-ablation-2026-12-09/raw/17-lsq-32/profile.json) | 1.116748 | -0.07% | — | — | 通过 |
| D-Cache MSHR | 2 | [18-dmshr-2](backend-ablation-2026-12-09/raw/18-dmshr-2/profile.json) | 1.064236 | -4.77% | — | — | 通过 |
| D-Cache MSHR | **4** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| D-Cache MSHR | 8 | [19-dmshr-8](backend-ablation-2026-12-09/raw/19-dmshr-8/profile.json) | 1.109895 | -0.68% | — | — | 通过 |
| 公共完成宽度 | 1 | [23-cdb-1](backend-ablation-2026-12-09/raw/23-cdb-1/profile.json) | 0.856963 | -23.31% | — | — | 通过 |
| 公共完成宽度 | **2** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| AXI 响应 FIFO | **2** | [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 1.117497 | +0.00% | 32,675.76 | 549.65 | 通过 |
| AXI 响应 FIFO | 4 | [27-axi-fifo-4](backend-ablation-2026-12-09/raw/27-axi-fifo-4/profile.json) | 1.117497 | +0.00% | — | — | 通过 |
| AXI 响应 FIFO | 8 | [28-axi-fifo-8](backend-ablation-2026-12-09/raw/28-axi-fifo-8/profile.json) | 1.117497 | +0.00% | — | — | 通过 |

整数发射宽度对照保留双路重命名和退休。CDB 宽度对照保留双路发射。AXI 深度扫描保留 FIFO。

## 三、逐程序周期

| 配置 | median | multiply | qsort | rsort | towers | vvadd | IPC 几何平均 | IPC 变化 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 7,518 | 17,506 | 143,280 | 153,139 | 4,719 | 3,725 | 1.117497 | +0.00% |
| [01-decode-2](backend-ablation-2026-12-09/raw/01-decode-2/profile.json) | 9,218 | 24,670 | 184,354 | 209,122 | 5,706 | 4,689 | 0.865879 | -22.52% |
| [02-decode-8](backend-ablation-2026-12-09/raw/02-decode-8/profile.json) | 7,518 | 17,506 | 143,280 | 153,139 | 4,720 | 3,725 | 1.117457 | -0.00% |
| [03-rename-pool-off](backend-ablation-2026-12-09/raw/03-rename-pool-off/profile.json) | 7,518 | 17,506 | 143,280 | 153,133 | 4,719 | 3,725 | 1.117504 | +0.00% |
| [04-prf-36](backend-ablation-2026-12-09/raw/04-prf-36/profile.json) | 7,615 | 17,585 | 145,118 | 205,918 | 4,796 | 3,725 | 1.055513 | -5.55% |
| [05-prf-40](backend-ablation-2026-12-09/raw/05-prf-40/profile.json) | 7,518 | 17,529 | 143,603 | 181,772 | 4,776 | 3,725 | 1.083209 | -3.07% |
| [06-prf-48](backend-ablation-2026-12-09/raw/06-prf-48/profile.json) | 7,518 | 17,506 | 143,280 | 159,277 | 4,719 | 3,725 | 1.110201 | -0.65% |
| [07-prf-64](backend-ablation-2026-12-09/raw/07-prf-64/profile.json) | 7,518 | 17,506 | 143,280 | 153,133 | 4,719 | 3,725 | 1.117504 | +0.00% |
| [08-rob-8](backend-ablation-2026-12-09/raw/08-rob-8/profile.json) | 9,074 | 19,963 | 169,832 | 213,412 | 5,717 | 6,264 | 0.865543 | -22.55% |
| [09-rob-16](backend-ablation-2026-12-09/raw/09-rob-16/profile.json) | 7,951 | 17,785 | 151,113 | 166,603 | 4,925 | 4,922 | 1.022903 | -8.46% |
| [10-rob-64](backend-ablation-2026-12-09/raw/10-rob-64/profile.json) | 7,345 | 17,447 | 141,031 | 145,808 | 4,735 | 3,618 | 1.139557 | +1.97% |
| [11-rs-4](backend-ablation-2026-12-09/raw/11-rs-4/profile.json) | 7,787 | 17,643 | 151,152 | 172,233 | 4,757 | 4,691 | 1.036312 | -7.26% |
| [12-rs-6](backend-ablation-2026-12-09/raw/12-rs-6/profile.json) | 7,574 | 17,510 | 143,875 | 157,277 | 4,729 | 4,054 | 1.094418 | -2.07% |
| [13-rs-16](backend-ablation-2026-12-09/raw/13-rs-16/profile.json) | 7,539 | 17,505 | 143,225 | 149,150 | 4,820 | 3,578 | 1.125559 | +0.72% |
| [14-int-1](backend-ablation-2026-12-09/raw/14-int-1/profile.json) | 8,963 | 24,543 | 170,265 | 209,484 | 5,437 | 4,508 | 0.895026 | -19.91% |
| [15-lsq-4](backend-ablation-2026-12-09/raw/15-lsq-4/profile.json) | 8,244 | 17,676 | 151,862 | 186,579 | 6,195 | 5,464 | 0.943926 | -15.53% |
| [16-lsq-8](backend-ablation-2026-12-09/raw/16-lsq-8/profile.json) | 7,533 | 17,521 | 143,379 | 156,094 | 5,133 | 4,460 | 1.065332 | -4.67% |
| [17-lsq-32](backend-ablation-2026-12-09/raw/17-lsq-32/profile.json) | 7,518 | 17,506 | 143,280 | 153,139 | 4,738 | 3,725 | 1.116748 | -0.07% |
| [18-dmshr-2](backend-ablation-2026-12-09/raw/18-dmshr-2/profile.json) | 8,047 | 17,535 | 143,384 | 153,430 | 4,719 | 4,645 | 1.064236 | -4.77% |
| [19-dmshr-8](backend-ablation-2026-12-09/raw/19-dmshr-8/profile.json) | 7,518 | 17,584 | 143,262 | 153,139 | 4,719 | 3,864 | 1.109895 | -0.68% |
| [20-early-load-off](backend-ablation-2026-12-09/raw/20-early-load-off/profile.json) | 8,152 | 17,594 | 159,580 | 158,300 | 4,860 | 4,266 | 1.046835 | -6.32% |
| [21-load-wake-off](backend-ablation-2026-12-09/raw/21-load-wake-off/profile.json) | 7,644 | 17,506 | 144,730 | 152,186 | 4,816 | 3,688 | 1.111773 | -0.51% |
| [22-load-completion-off](backend-ablation-2026-12-09/raw/22-load-completion-off/profile.json) | 7,792 | 17,566 | 146,449 | 156,388 | 4,765 | 3,895 | 1.092376 | -2.25% |
| [23-cdb-1](backend-ablation-2026-12-09/raw/23-cdb-1/profile.json) | 9,281 | 24,864 | 173,036 | 215,626 | 5,960 | 4,864 | 0.856963 | -23.31% |
| [24-recovery-staged](backend-ablation-2026-12-09/raw/24-recovery-staged/profile.json) | 7,853 | 17,623 | 149,633 | 153,138 | 4,737 | 3,714 | 1.100037 | -1.56% |
| [25-store-prefix-off](backend-ablation-2026-12-09/raw/25-store-prefix-off/profile.json) | 7,588 | 17,431 | 144,714 | 160,309 | 5,565 | 3,725 | 1.076261 | -3.69% |
| [26-axi-fifo-off](backend-ablation-2026-12-09/raw/26-axi-fifo-off/profile.json) | 7,518 | 17,506 | 143,280 | 153,139 | 4,719 | 3,725 | 1.117497 | +0.00% |
| [27-axi-fifo-4](backend-ablation-2026-12-09/raw/27-axi-fifo-4/profile.json) | 7,518 | 17,506 | 143,280 | 153,139 | 4,719 | 3,725 | 1.117497 | +0.00% |
| [28-axi-fifo-8](backend-ablation-2026-12-09/raw/28-axi-fifo-8/profile.json) | 7,518 | 17,506 | 143,280 | 153,139 | 4,719 | 3,725 | 1.117497 | +0.00% |

## 四、后端计数

下表将六个程序的计数分别求和。运行周期较长的程序在这张表中权重较大。IPC 几何平均中各程序等权。

| 配置 | 总周期 | 后端停顿 | ROB 满 | RS 满 | LSQ 满 | D-Cache 停顿 | 分支挂起 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 329,887 | 66,515 | 21,637 | 5,688 | 1,178 | 26,021 | 11,442 |
| [01-decode-2](backend-ablation-2026-12-09/raw/01-decode-2/profile.json) | 437,759 | 13,453 | 7,626 | 4,101 | 3 | 21,979 | 11,014 |
| [02-decode-8](backend-ablation-2026-12-09/raw/02-decode-8/profile.json) | 329,888 | 66,515 | 21,637 | 5,688 | 1,178 | 26,021 | 11,442 |
| [03-rename-pool-off](backend-ablation-2026-12-09/raw/03-rename-pool-off/profile.json) | 329,881 | 66,537 | 21,635 | 5,485 | 1,178 | 26,049 | 11,442 |
| [04-prf-36](backend-ablation-2026-12-09/raw/04-prf-36/profile.json) | 384,757 | 104,997 | 1,462 | 979 | 554 | 20,674 | 11,448 |
| [05-prf-40](backend-ablation-2026-12-09/raw/05-prf-40/profile.json) | 358,923 | 79,586 | 1,596 | 7,054 | 600 | 21,788 | 11,430 |
| [06-prf-48](backend-ablation-2026-12-09/raw/06-prf-48/profile.json) | 336,025 | 67,721 | 6,349 | 7,070 | 548 | 24,124 | 11,442 |
| [07-prf-64](backend-ablation-2026-12-09/raw/07-prf-64/profile.json) | 329,881 | 66,537 | 21,635 | 5,485 | 1,178 | 26,049 | 11,442 |
| [08-rob-8](backend-ablation-2026-12-09/raw/08-rob-8/profile.json) | 424,262 | 141,673 | 86,053 | 0 | 0 | 11,661 | 11,189 |
| [09-rob-16](backend-ablation-2026-12-09/raw/09-rob-16/profile.json) | 353,299 | 80,356 | 52,108 | 2,060 | 0 | 23,924 | 11,395 |
| [10-rob-64](backend-ablation-2026-12-09/raw/10-rob-64/profile.json) | 319,984 | 57,111 | 0 | 6,601 | 5,320 | 20,273 | 11,435 |
| [11-rs-4](backend-ablation-2026-12-09/raw/11-rs-4/profile.json) | 358,263 | 105,863 | 30 | 16,652 | 181 | 21,261 | 11,246 |
| [12-rs-6](backend-ablation-2026-12-09/raw/12-rs-6/profile.json) | 335,019 | 74,993 | 18,409 | 8,497 | 715 | 25,941 | 11,327 |
| [13-rs-16](backend-ablation-2026-12-09/raw/13-rs-16/profile.json) | 325,817 | 52,953 | 27,704 | 646 | 1,838 | 25,705 | 11,433 |
| [14-int-1](backend-ablation-2026-12-09/raw/14-int-1/profile.json) | 423,200 | 154,984 | 14,111 | 1,304 | 354 | 22,457 | 11,368 |
| [15-lsq-4](backend-ablation-2026-12-09/raw/15-lsq-4/profile.json) | 376,020 | 120,816 | 26 | 17 | 125,319 | 21,053 | 11,299 |
| [16-lsq-8](backend-ablation-2026-12-09/raw/16-lsq-8/profile.json) | 334,120 | 72,067 | 20,464 | 1,475 | 55,089 | 25,673 | 11,437 |
| [17-lsq-32](backend-ablation-2026-12-09/raw/17-lsq-32/profile.json) | 329,906 | 66,375 | 21,637 | 6,301 | 0 | 26,025 | 11,442 |
| [18-dmshr-2](backend-ablation-2026-12-09/raw/18-dmshr-2/profile.json) | 331,760 | 68,386 | 22,220 | 5,953 | 1,690 | 27,413 | 11,427 |
| [19-dmshr-8](backend-ablation-2026-12-09/raw/19-dmshr-8/profile.json) | 330,086 | 66,725 | 21,465 | 5,659 | 1,178 | 25,909 | 11,439 |
| [20-early-load-off](backend-ablation-2026-12-09/raw/20-early-load-off/profile.json) | 352,752 | 74,942 | 23,243 | 5,944 | 572 | 25,547 | 11,460 |
| [21-load-wake-off](backend-ablation-2026-12-09/raw/21-load-wake-off/profile.json) | 330,570 | 65,468 | 21,075 | 7,298 | 1,205 | 25,333 | 11,403 |
| [22-load-completion-off](backend-ablation-2026-12-09/raw/22-load-completion-off/profile.json) | 336,855 | 72,103 | 23,405 | 6,373 | 1,209 | 26,202 | 11,382 |
| [23-cdb-1](backend-ablation-2026-12-09/raw/23-cdb-1/profile.json) | 433,631 | 162,906 | 17,434 | 22,849 | 784 | 19,784 | 11,735 |
| [24-recovery-staged](backend-ablation-2026-12-09/raw/24-recovery-staged/profile.json) | 336,698 | 77,474 | 21,598 | 5,441 | 1,047 | 26,313 | 22,578 |
| [25-store-prefix-off](backend-ablation-2026-12-09/raw/25-store-prefix-off/profile.json) | 339,332 | 66,070 | 21,632 | 2,738 | 2,808 | 28,102 | 11,478 |
| [26-axi-fifo-off](backend-ablation-2026-12-09/raw/26-axi-fifo-off/profile.json) | 329,887 | 66,515 | 21,637 | 5,688 | 1,178 | 26,021 | 11,442 |
| [27-axi-fifo-4](backend-ablation-2026-12-09/raw/27-axi-fifo-4/profile.json) | 329,887 | 66,515 | 21,637 | 5,688 | 1,178 | 26,021 | 11,442 |
| [28-axi-fifo-8](backend-ablation-2026-12-09/raw/28-axi-fifo-8/profile.json) | 329,887 | 66,515 | 21,637 | 5,688 | 1,178 | 26,021 | 11,442 |

## 五、物理实现

物理样本覆盖完整译码队列曲线及重命名预选、ROB、RS、LSQ、Load 地址与分支恢复的代表点。仿真结果齐全的其他档位用于功能与周期筛查。

| 配置 | 面积 μm² | 面积变化 | 最小周期 ns | Fmax MHz | 频率变化 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 32,675.76 | +0.00% | 1.8193 | 549.65 | +0.00% | 综合与 STA 完成 |
| [01-decode-2](backend-ablation-2026-12-09/raw/01-decode-2/profile.json) | 32,500.45 | -0.54% | 1.8721 | 534.17 | -2.82% | 综合与 STA 完成 |
| [02-decode-8](backend-ablation-2026-12-09/raw/02-decode-8/profile.json) | 33,070.52 | +1.21% | 1.8965 | 527.29 | -4.07% | 综合与 STA 完成 |
| [03-rename-pool-off](backend-ablation-2026-12-09/raw/03-rename-pool-off/profile.json) | 32,623.49 | -0.16% | 1.8779 | 532.50 | -3.12% | 综合与 STA 完成 |
| [09-rob-16](backend-ablation-2026-12-09/raw/09-rob-16/profile.json) | 30,708.00 | -6.02% | 1.8408 | 543.24 | -1.17% | 综合与 STA 完成 |
| [10-rob-64](backend-ablation-2026-12-09/raw/10-rob-64/profile.json) | 36,490.82 | +11.68% | 1.8887 | 529.47 | -3.67% | 综合与 STA 完成 |
| [11-rs-4](backend-ablation-2026-12-09/raw/11-rs-4/profile.json) | 31,481.88 | -3.65% | 1.8447 | 542.09 | -1.38% | 综合与 STA 完成 |
| [13-rs-16](backend-ablation-2026-12-09/raw/13-rs-16/profile.json) | 35,097.53 | +7.41% | 1.9893 | 502.70 | -8.54% | 综合与 STA 完成 |
| [16-lsq-8](backend-ablation-2026-12-09/raw/16-lsq-8/profile.json) | 30,759.28 | -5.87% | 1.9033 | 525.40 | -4.41% | 综合与 STA 完成 |
| [20-early-load-off](backend-ablation-2026-12-09/raw/20-early-load-off/profile.json) | 32,586.07 | -0.27% | 1.8779 | 532.50 | -3.12% | 综合与 STA 完成 |
| [24-recovery-staged](backend-ablation-2026-12-09/raw/24-recovery-staged/profile.json) | 32,721.38 | +0.14% | 1.8613 | 537.25 | -2.26% | 综合与 STA 完成 |

固定外存为 10 拍时，可用 IPC 乘 OpenSTA 估计频率作为指令吞吐的换算值。下表以 M 指令每秒表示，适用于这轮统一的延迟模型。

| 配置 | IPC × Fmax | 相对基线 |
| --- | --- | --- |
| [00-base](backend-ablation-2026-12-09/raw/00-base/profile.json) | 614.23 | +0.00% |
| [01-decode-2](backend-ablation-2026-12-09/raw/01-decode-2/profile.json) | 462.52 | -24.70% |
| [02-decode-8](backend-ablation-2026-12-09/raw/02-decode-8/profile.json) | 589.23 | -4.07% |
| [03-rename-pool-off](backend-ablation-2026-12-09/raw/03-rename-pool-off/profile.json) | 595.07 | -3.12% |
| [09-rob-16](backend-ablation-2026-12-09/raw/09-rob-16/profile.json) | 555.68 | -9.53% |
| [10-rob-64](backend-ablation-2026-12-09/raw/10-rob-64/profile.json) | 603.36 | -1.77% |
| [11-rs-4](backend-ablation-2026-12-09/raw/11-rs-4/profile.json) | 561.77 | -8.54% |
| [13-rs-16](backend-ablation-2026-12-09/raw/13-rs-16/profile.json) | 565.82 | -7.88% |
| [16-lsq-8](backend-ablation-2026-12-09/raw/16-lsq-8/profile.json) | 559.72 | -8.87% |
| [20-early-load-off](backend-ablation-2026-12-09/raw/20-early-load-off/profile.json) | 557.44 | -9.25% |
| [24-recovery-staged](backend-ablation-2026-12-09/raw/24-recovery-staged/profile.json) | 591.00 | -3.78% |

- `00-base` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/00-base/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/00-base/ppa/critical_paths.json)。
- `01-decode-2` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/01-decode-2/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/01-decode-2/ppa/critical_paths.json)。
- `02-decode-8` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/02-decode-8/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/02-decode-8/ppa/critical_paths.json)。
- `03-rename-pool-off` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/03-rename-pool-off/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/03-rename-pool-off/ppa/critical_paths.json)。
- `09-rob-16` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/09-rob-16/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/09-rob-16/ppa/critical_paths.json)。
- `10-rob-64` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/10-rob-64/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/10-rob-64/ppa/critical_paths.json)。
- `11-rs-4` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/11-rs-4/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/11-rs-4/ppa/critical_paths.json)。
- `13-rs-16` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/13-rs-16/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/13-rs-16/ppa/critical_paths.json)。
- `16-lsq-8` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/16-lsq-8/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/16-lsq-8/ppa/critical_paths.json)。
- `20-early-load-off` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/20-early-load-off/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/20-early-load-off/ppa/critical_paths.json)。
- `24-recovery-staged` 的[原始面积和时序报告](backend-ablation-2026-12-09/raw/24-recovery-staged/ppa/report.json)和[关键路径](backend-ablation-2026-12-09/raw/24-recovery-staged/ppa/critical_paths.json)。

## 六、结果分析

### 译码队列的容量边界

从 4 项缩到 2 项，六程序 IPC 几何平均从 1.117497 降到 0.865879，下降 22.52%，六程序合计多用 107,872 拍。当前译码队列关闭空队直通和满队列同拍补入。2 项刚好装得下一组双路译码结果，一次写满后，即使下一拍后端取走两条，输入端仍会按原有占用拒绝新组。扩到 8 项时，只有 towers 多了 1 拍，另外五个程序周期逐项相同。

2 项档的后端停顿反而从 66,515 拍降到 13,453 拍。这个计数只在译码队列有有效输出时记录。输入减少可以让计数下降，同时拖慢程序。这组结果应同时看吞吐、周期和有效输出条件。

译码队列为 2、4、8 项时，面积依次为 32,500.45、32,675.76、33,070.52 μm²，估计频率依次为 534.17、549.65、527.29 MHz。在这三档实测中，4 项相对 8 项保有几乎相同的周期，面积少 394.75 μm²，频率高 22.36 MHz。2 项省下 175.31 μm²，但付出了较大的 IPC 损失。

### 重命名与物理寄存器

关闭空闲号预选池仅使 rsort 减少 6 拍，另外五项周期不变。它把物理号挑选从预选寄存状态切回当前空闲位图路径，在这批程序中的直接周期差很小，是否值得保留需要结合选择电路的物理结果。

容量扫描显示 rsort 对物理号最敏感。36、40、48、56 项分别用 205,918、181,772、159,277、153,139 拍。与基线相比，36 项档的六程序后端停顿从 66,515 拍升到 104,997 拍，同期 ROB 满载从 21,637 拍降到 1,462 拍。两项计数共同表明，缩减物理号会把压力向后端入口前移，ROB 占满的次数随之减少。

PRF 扩到 64 项后，rsort 只再减少 6 拍，另外五项保持基线周期。这批程序的主要容量收益出现在 36 至 56 项之间。该结论基于周期和队列计数，PRF 各档的物理面积与频率尚无对应的综合数据。

关闭预选池后，面积由 32,675.76 减至 32,623.49 μm²，减少 52.27 μm²。估计最高频率由 549.65 降至 532.50 MHz，下降约 3.12%。结合六个程序几乎相同的周期，预选池在本轮实测中的主要收益是时序，代价是一小部分面积。整核 STA 的频率变化用于衡量净效果。

### ROB 容量与压力转移

ROB 为 8 项时，六程序合计满载 86,053 拍，RS 和 LSQ 满载均为 0，IPC 几何平均为 0.865543。扩到 16 项，IPC 升至 1.022903，仍低于 32 项基线。扩到 64 项后，IPC 达到 1.139557，提升 1.97%，其中 rsort 少用 7,331 拍，vvadd 减少 107 拍。towers 则多用 16 拍，表明扩窗的效果依赖程序和时序。

64 项下 ROB 满载计数为 0，但 RS 满载由 5,688 增至 6,601 拍，LSQ 满载由 1,178 增至 5,320 拍。较大的 ROB 允许更多未退休指令进入后端，随之增加调度和访存队列的占用。

16 项 ROB 的综合网表面积为 30,708.00 μm²，估计最高频率为 543.24 MHz。相对 32 项基线，面积减少约 6.02%，频率下降约 1.17%，IPC 下降约 8.46%。缩小 ROB 的主要实测收益是面积，程序周期的损失集中体现在较窄的在途窗口。

64 项 ROB 的面积为 36,490.82 μm²，估计最高频率为 529.47 MHz。IPC 提高约 1.97%，面积增加约 11.68%，频率降低约 3.67%。按相同外存周期模型换算，IPC × Fmax 约降低 1.77%。这一档的面积超过 Tier3 的 36,000 μm² 上限约 490.82 μm²。32 项在这次实验中给出了更高的综合吞吐估计，也保留了面积余量。

### 保留站容量

RS 取 4、6、8、16 项时，IPC 几何平均依次为 1.036312、1.094418、1.117497、1.125559。4 项档中 RS 满载 16,652 拍，且 ROB 满载仅 30 拍，分派先遇到 RS 容量限制。加到 16 项后，RS 满载降到 646 拍，后端停顿也从 66,515 减少到 52,953 拍，IPC 只增加约 0.72%。改善主要来自 rsort 和 vvadd。towers 反而多用 101 拍，说明可以容纳更多未发射指令并不会让每个程序的动态执行时序都更好。

RS 为 4、8、16 项时，面积分别为 31,481.88、32,675.76、35,097.53 μm²，估计最高频率分别为 542.09、549.65、502.70 MHz。由 8 扩到 16 项，面积增加约 7.41%，频率下降约 8.54%，而 IPC 只增加约 0.72%。在固定外存周期数的换算中，16 项的 IPC 收益没有补回频率下降。这个结果支持将 8 项作为本轮性能、面积和频率的共同参照。

### 整数发射宽度

只把整数执行发射宽度从 2 改为 1，保留双路重命名和退休，IPC 几何平均降到 0.895026，下降约 19.9%。这组结果衡量整数执行入口的宽度。乘除法单元和 LSQ 仍保留各自的执行路径。

### LSQ 容量

LSQ 取 4、8、16、32 项时，IPC 几何平均依次为 0.943926、1.065332、1.117497、1.116748。4 项档的 LSQ 满载从 1,178 拍增到 125,319 拍，ROB 满载仅 26 拍。vvadd 从 3,725 增至 5,464 拍，rsort 从 153,139 增至 186,579 拍。8 项相对 4 项已经回收一部分性能，仍使 vvadd 和 towers 分别比基线多用 735、414 拍。

32 项档消除了六个样本中的 LSQ 满载，但只有 towers 的周期改变，多了 19 拍。这个结果也说明，局部满载计数下降是否能转化为整机收益，取决于这些满载是否位于决定程序进度的路径上。

LSQ 从 16 缩至 8 项后，面积降到 30,759.28 μm²，估计频率降到 525.40 MHz。面积减少约 5.87%，IPC 下降约 4.67%。这给出了缩减访存窗口的面积收益，同时表明更小的容量在同一套综合约束下也可能得到更长的最慢路径。

### D-Cache 的未命中并发

MSHR 为 2、4、8 项时，IPC 分别为 1.064236、1.117497、1.109895。2 项的主要损失在 vvadd 和 median。其中 vvadd 的 D-Cache 停顿从 73 拍增至 872 拍，程序由 3,725 增至 4,645 拍。8 项把 vvadd 的缓存停顿计数降到 0，程序却用了 3,864 拍。该计数反映请求端等待，程序周期还受请求顺序、返回时刻及后端依赖链影响。本轮负载下，默认 4 项取得三档中最高的 IPC 几何平均。

### Load 的三条快速路径

EARLY_LOAD_ADDRESS 从 3 改为 0 后，IPC 降至 1.046835，下降约 6.32%。qsort 多用 16,300 拍，vvadd 多用 541 拍。该模式改变分派端的有效地址提前生成、可绕开 AGU 的条件和 LSQ 对新地址的当拍使用，因此这个点衡量的是提前地址策略的整体效果。

LOAD_COMPLETION_BYPASS 从 2 改为 0 时，IPC 为 1.092376，下降约 2.25%。六程序无退休拍数由 112,703 增至 120,574。关闭 LOAD_WAKE_BYPASS 后，IPC 为 1.111773，下降约 0.51%。其中 qsort 多用 1,450 拍，rsort 和 vvadd 分别少用 953 和 37 拍。返回直接唤醒会改变消费者的发射时刻以及与其他结果的竞争顺序，因此整机周期可以随程序而改变。

关闭提前 Load 地址后，面积为 32,586.07 μm²，降约 0.27%。最高频率估计为 532.50 MHz，降约 3.12%，同时 IPC 下降约 6.32%。在同一套综合约束下，省下的面积较小，两个性能指标均下降。

### 公共完成宽度

CDB 从 2 路缩到 1 路后，IPC 几何平均为 0.856963，下降约 23.3%。调度器通过的发射次数合计从 368,782 次变为 368,180 次，差异很小，但程序无退休的时间从 112,703 拍增至 202,405 拍，RS 满载也从 5,688 增至 22,849 拍。按本配置跑相同指令流，结果交付的带宽降低后，完成等待向调度端和按序退休端传导。

### 分支错误恢复

关闭直接应用、保留提前改道后，IPC 几何平均降至 1.100037，约下降 1.56%。qsort 从 143,280 增至 149,633 拍，分支挂起计数从 10,382 增至 20,444。定向 branch、wrap、wrong_store、jalr 用例的分支挂起都从 1 拍增到 2 拍，程序总周期仍分别为 132、142、132、132 拍。额外的后端恢复拍可以和前端重取、缓存等待重叠。在频繁改道的 qsort 上，这部分开销有更多机会暴露到程序总周期。

使用分阶段恢复后，面积为 32,721.38 μm²，估计频率为 537.25 MHz，另有约 1.56% 的 IPC 损失。相对直接恢复，面积增加约 0.14%，估计频率下降约 2.26%。增加恢复阶段可以改变组合路径的边界，也会引入跨拍保存和控制。这里记录的是整核综合与 STA 所体现的净结果。

### Store 次席提前授权

关闭后 IPC 几何平均为 1.076261，下降约 3.69%。towers 的总周期从 4,719 增至 5,565，无退休拍数从 1,301 增至 2,236。rsort 多用 7,170 拍。基线允许较老普通指令能退休时，下一条满足条件的 Store 提前取得授权，让申请与前一条退休重叠。关闭后，部分申请延到 Store 成为队首，频繁写入的程序更容易暴露这段等待。

### AXI 响应 FIFO

关闭 FIFO、深度 2、4、8 四组的六个性能程序周期逐项相同。对应的周期为 7,518、17,506、143,280、153,139、4,719、3,725。定向与功能用例也全部通过。在本轮固定延迟与存储器接收策略下，增加桥内部响应暂存没有体现为周期收益。该组只测了 RTL，桥内响应拥塞下的行为和物理时序代价需要另外的数据支持。

### 汇总

在完成物理测量的配置中，默认 Tier3 的 IPC × Fmax 换算值最高。译码队列从 4 扩到 8 项只改变 1 拍，RS 从 8 扩到 16 项的 IPC 增益也不足以抵消频率损失。ROB 扩到 64 项给出最高 IPC，同时超出面积约束。存在性消融中，提前 Load 地址和 Store 提前授权对本批程序的周期影响最大。

## 七、失败记录与复现

基线额外正确性检查独立于统一门槛。

| 程序 | 结果 | 周期 |
| --- | --- | --- |
| correctness_add_to_100 | 通过 | 447 |
| correctness_array_test1 | 通过 | 433 |
| correctness_array_test2 | 通过 | 466 |
| correctness_basicopt1 | 通过 | 690,965 |
| correctness_bulgarian | 通过 | 171,316 |
| correctness_expr | 通过 | 414 |
| correctness_gcd | 通过 | 427 |
| correctness_hanoi | 通过 | 3,348 |
| correctness_lvalue2 | 通过 | 210 |
| correctness_magic | 通过 | 363,712 |
| correctness_manyarguments | 通过 | 215 |
| correctness_multiarray | 通过 | 1,327 |
| correctness_naive | 通过 | 214 |
| correctness_qsort | 通过 | 897,323 |
| correctness_queens | 通过 | 240,705 |
| correctness_statement_test | 通过 | 1,137 |
| correctness_superloop | 通过 | 341,756 |
| correctness_tak | 通过 | 808,003 |
| correctness_pi | 宿主机 3,600 秒超时，未取得退出响应 | — |

首轮 Windows 默认 Shell 在静态归档命令处失败。切换到兼容的 Bash 后重新构建。原始失败证据留在 `attempt-win-make-default`。

E 盘清理 141 个文件，F 盘清理 139 个文件，共 1,858,465,520 字节。保留了冻结版本、源文件、教程、基准输入和原始测量报告。

在工程根目录用 `python -X utf8 reports/backend-ablation-2026-12-09/run_experiment.py sim <配置编号>` 复跑指定仿真。将 `sim` 换成 `ppa` 可以启动课程综合和 STA。脚本复用已有有效结果，工具和临时目录采用清单中的本机路径。
