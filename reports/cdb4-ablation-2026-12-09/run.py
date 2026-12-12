"""Detached Tier3 A/B experiment with raw functional, cycle and PPA evidence."""

from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import os
import re
import struct
import sys
import traceback

from prepare import ROOT, SOURCE, prepare, replace


BASELINE_ARCHIVE = ROOT.parent / "backend-ablation-2026-12-09"
spec = spec_from_file_location("course_ablation", BASELINE_ARCHIVE / "run_experiment.py")
course = module_from_spec(spec)
spec.loader.exec_module(course)
course.ARCHIVE = ROOT
course.SOURCE = SOURCE
course.SCRATCH = Path("F:/CPU2026CourseRuns/cdb4-ablation-2026-12-09")

PROFILES = (
    {"id": "02-shared", "kind": "baseline", "overrides": {"CDB_WIDTH": 2}},
    {"id": "04-dedicated", "kind": "comparison", "overrides": {"CDB_WIDTH": 4}},
)
SUMMARY = ROOT / "report.md"
STATUS = ROOT / "status.json"


def status(stage, **data):
    course.save(STATUS, {"stage": stage, "pid": os.getpid(), "updated_at": course.stamp(), **data})
    print(stage, data, flush=True)


def sim_env():
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(course.KIT / "bin"), str(course.KIT / "lib"), env["PATH"]])
    return env


def check_source_ports():
    rtl = SOURCE / "rtl"
    logdir = ROOT / "unit"
    logdir.mkdir(exist_ok=True)
    original = course.REPO / "tb/unit/rv32_completion_direct_tb.v"
    bench = original.read_text(encoding="utf-8")
    bench = replace(bench, "parameter integer SOURCES = 6", "parameter integer SOURCES = 6,\n"
                    "    parameter bit DEDICATED_PORTS = 0")
    bench = replace(bench, ".SOURCES(SOURCES),", ".SOURCES(SOURCES), .DEDICATED_PORTS(DEDICATED_PORTS),")
    bench = replace(bench, "prf_valid !== (out_valid & out_rd)",
                    "prf_valid !== (out_valid & out_rd & (DEDICATED_PORTS ? ready : {BE_WIDTH{1'b1}}))")
    bench = replace(bench, "                    if (!eligible(out_source)",
                    """                    if (DEDICATED_PORTS && out_source != l)
                        $fatal(1, "Dedicated output selected the wrong source");
                    if (!eligible(out_source)""")
    bench = replace(bench, "            seen = 0; eligible_count = 0; granted_count = 0;",
                    """            if (DEDICATED_PORTS && !reset && !flush && (&valid) && (&ready) && (&live) && !live_filter) begin
                if (!(&out_valid) || !(&accepted))
                    $fatal(1, "Four live producers did not complete together");
            end
            seen = 0; eligible_count = 0; granted_count = 0;""")
    bench_path = logdir / "rv32_completion_direct_tb.v"
    bench_path.write_text(bench, encoding="utf-8")
    out = course.SCRATCH / "unit"
    out.mkdir(parents=True, exist_ok=True)
    env = sim_env()
    for width, dedicated in ((2, 0), (4, 1)):
        image = out / f"cdb{width}.vvp"
        flags = {"BE_WIDTH": width, "CDB_WIDTH": width, "SOURCES": 4, "DEDICATED_PORTS": dedicated}
        args = [str(course.KIT / "bin/iverilog.exe"), "-g2012", "-I", str(rtl), "-s", "rv32_completion_direct_tb"]
        args += [f"-Prv32_completion_direct_tb.{key}={value}" for key, value in flags.items()]
        args += ["-o", str(image), *(str(rtl / p) for p in (
            "common/rv32_frequency_inversion.v", "common/rv32_frequency_negative_subtree.v",
            "common/rv32_frequency_polarity_tree.v",
            "common/rv32_frequency_control_tree.v", "common/rv32_frequency_event_select.v",
            "backend/rv32_completion_candidate_class.v", "backend/rv32_completion_packet_fold.v",
            "backend/rv32_completion_network.v")), str(bench_path)]
        build = course.capture(args, SOURCE, logdir / f"cdb{width}-build.log", env, 120)
        course.save(logdir / f"cdb{width}-build.json", build)
        if build["exit_code"] != 0:
            raise RuntimeError(f"CDB{width} unit compilation failed")
        log = logdir / f"cdb{width}.log"
        run = course.capture([str(course.KIT / "bin/vvp.exe"), "-N", str(image)], SOURCE, log, env, 120)
        course.save(logdir / f"cdb{width}.json", run)
        if run["exit_code"] != 0 or "PASS: direct CDB" not in log.read_text():
            raise RuntimeError(f"CDB{width} directed port check failed")


def build_mixed_case():
    """Unrolled integer work, line-strided loads and one multiply per group."""
    def addi(rd, rs, imm):
        return ((imm & 0xfff) << 20) | (rs << 15) | (rd << 7) | 0x13

    def op(rd, a, b, funct7=0):
        return (funct7 << 25) | (b << 20) | (a << 15) | (rd << 7) | 0x33

    def lw(rd, offset):
        return (offset << 20) | (10 << 15) | (2 << 12) | (rd << 7) | 3

    groups, loads = 20, 10
    data_base = 0x8000
    code = [addi(r, 0, v) for r, v in ((1, 7), (2, 9), (20, 0), (21, 0), (23, 0), (24, 0))]
    code.append(data_base | (10 << 7) | 0x37)
    values = []
    for group in range(groups):
        code.append(op(12, 1, 2, funct7=1))
        code.extend(addi(0, 0, 0) for _ in range(group % 13))
        for j in range(loads):
            index = group * loads + j
            value = index + 3
            values.append(value)
            code.extend((lw(13, 16 * (index % 128)), addi(20, 20, 1),
                         addi(21, 21, 3), op(23, 23, 13)))
            if index == 127:
                code.append(addi(10, 10, 2047))
                code.append(addi(10, 10, 1))
        code.append(op(24, 24, 12))
    code.extend((op(25, 20, 21), op(25, 25, 23), op(25, 25, 24),
                 0x80000fb7, (25 << 20) | (31 << 15) | (2 << 12) | 0x23, 0x6f))
    expected = sum(values) + groups * 63 + groups * loads * 4
    data = bytearray(data_base + (len(values) - 1) * 16 + 4)
    for index, instruction in enumerate(code):
        struct.pack_into("<I", data, index * 4, instruction)
    for index, value in enumerate(values):
        struct.pack_into("<I", data, data_base + index * 16, value)
    directed = SOURCE / "directed/cdb_mix"
    directed.mkdir(exist_ok=True)
    (directed / "program.bin").write_bytes(data)
    (directed / "expected.txt").write_text(f"{expected}\n", encoding="ascii")
    course.DIRECTED["cdb_mix"] = expected


base_simulate_copy = course.simulate_copy


def instrumented_inputs(profile, target):
    inputs = base_simulate_copy(profile, target)
    backend = SOURCE / "rtl/backend/rv32_backend_joint.v"
    rtl = backend.read_text(encoding="utf-8")
    rtl = replace(rtl, "    integer cdb_ready_lane;",
                  """    integer cdb_ready_lane;
    wire [3:0] ablation_cdb_requests /*verilator public_flat_rd*/ =
        4'($countones(completion.direct_eligible));
    wire [3:0] ablation_cdb_delivered /*verilator public_flat_rd*/ =
        4'($countones(cdb_valid & cdb_ready));
    wire ablation_cdb_recovery /*verilator public_flat_rd*/ = branch_pending;
    generate if(DEDICATED_COMPLETION) begin:g_ablation_check
        for(genvar src=0;src<COMPLETION_LANES;src=src+1) begin:g_port
            always @(posedge clk_i) if(!reset_i && cdb_ready[src] && cdb_valid[src]) begin
                assert(completion_source_masks[src*PRODUCERS +: PRODUCERS] == (PRODUCERS'(1) << src))
                    else $fatal(1,"Dedicated CDB routed the wrong producer");
                if(!branch_pending) begin
                    assert(rob_completion_valid[src] &&
                        rob_completion_tag[src*TAG_WIDTH +: TAG_WIDTH] == cdb_tag[src*TAG_WIDTH +: TAG_WIDTH])
                        else $fatal(1,"CDB result did not reach its ROB port");
                end else if(src<CDB_WIDTH-1) begin
                    assert(rob_completion_valid[src+1] &&
                        rob_completion_tag[(src+1)*TAG_WIDTH +: TAG_WIDTH] == cdb_tag[src*TAG_WIDTH +: TAG_WIDTH])
                        else $fatal(1,"CDB result displaced by branch recovery");
                end
                if(cdb_rd_we[src])
                    assert(prf_write_valid[src] && prf_write_phys[src*PAW +: PAW] == cdb_phys[src*PAW +: PAW] &&
                        prf_write_data[src*32 +: 32] == cdb_value[src*32 +: 32])
                        else $fatal(1,"CDB result did not reach its PRF port");
            end
        end
    end endgenerate""")
    path = target / backend.name
    path.write_text(rtl, encoding="utf-8")
    inputs = [str(path) if Path(entry) == backend else entry for entry in inputs]

    driver = target / "sim_observed.cpp"
    cpp = driver.read_text(encoding="utf-8")
    cpp = replace(cpp, "#include <cstdint>", "#include <cstdint>\n#include <cstdlib>")
    cpp = replace(cpp, "        auto tick = [&]() {",
                  """        uint64_t cdb_requested[5] = {}, cdb_delivered[5] = {};
        uint64_t blocked = 0, recovery_cycles = 0;
        auto tick = [&]() {""")
    root = "top.rootp->student_top__DOT__core__DOT__g_ooo_backend__DOT__backend__DOT__"
    cpp = replace(cpp, "            memory.step(top, latency);",
                  f"""            if (!top.reset) {{
                const auto requests = {root}ablation_cdb_requests;
                const auto deliveries = {root}ablation_cdb_delivered;
                const bool recovering = {root}ablation_cdb_recovery;
                if (requests > 4 || deliveries > requests)
                    throw std::runtime_error("Invalid CDB counter sample");
                ++cdb_requested[requests];
                ++cdb_delivered[deliveries];
                blocked += requests - deliveries;
                recovery_cycles += recovering;
            }}
            memory.step(top, latency);""")
    cpp = replace(cpp, "        top.final();", r'''        std::cout << "CDB {\"requested\":[";
        for (unsigned i = 0; i < 5; ++i) std::cout << (i ? "," : "") << cdb_requested[i];
        std::cout << "],\"delivered\":[";
        for (unsigned i = 0; i < 5; ++i) std::cout << (i ? "," : "") << cdb_delivered[i];
        std::cout << "],\"blocked_packets\":" << blocked << ",\"recovery_cycles\":" << recovery_cycles << "}\n";
        const bool success = !oj && memory.done && memory.result == expected;
        std::cout << (success ? "PASS" : "FAIL") << " cycles=" << memory.cycle
                  << " result=" << memory.result << " expected=" << expected << std::endl;
        std::cerr.flush();
        std::_Exit(success ? 0 : 1);''')
    trailing = cpp.index("        if (argc == 6) trace.close();", cpp.index("std::_Exit(success"))
    catch = cpp.index("    } catch (const std::exception &error)", trailing)
    driver.write_text(cpp[:trailing] + cpp[catch:], encoding="utf-8")
    return inputs


course.simulate_copy = instrumented_inputs


def evaluate(profile):
    course.simulate(profile)
    raw = ROOT / "raw" / profile["id"]
    result = course.read(raw / "result.json")
    if result["status"] != "PASS":
        raise RuntimeError(f"{profile['id']} failed: {result['status']}")
    original = BASELINE_ARCHIVE / "raw/00-base"
    for case in result["cases"]:
        if case["group"] == "perf" and case["dynamic_instructions"] != case["counters"]["instret"]:
            raise RuntimeError(f"{profile['id']} incorrect retirement count for {case['case']}")
        if profile["id"] == "02-shared" and case["case"] != "cdb_mix":
            old = course.read(original / f"{case['case']}.json")
            if case["counters"] != old["counters"]:
                raise RuntimeError(f"Two-port control differs from frozen baseline: {case['case']}")
        log = (raw / case["log"]).read_text(encoding="utf-8", errors="replace")
        counters = json.loads(re.search(r"(?m)^CDB (\{.+\})", log)[1])
        if sum(counters["requested"]) != case["cycles"] or sum(counters["delivered"]) != case["cycles"]:
            raise RuntimeError(f"Inconsistent CDB histogram for {case['case']}")
        case["cdb"] = counters
        course.save(raw / f"{case['case']}.json", case)
    course.save(raw / "result.json", result)
    return result


def write_report(results, ppa=None):
    base, wide = results
    ref = {row["case"]: row for row in base["cases"]}
    rows = [
        "# Tier3 四路专用完成口消融",
        "",
        "对照为两路公共写回口。实验配置给 ALU 0、ALU 1、MDU、LSQ 各一个专用口，PRF 和 ROB 完成入口均为四路。",
        "两组使用双路后端分派、整数发射和退休。恢复时最后一路让给分支，四路组此时会暂缓 LSQ 的普通完成。",
        "测试使用归档的 Tier3 快照、10 周期外存延迟及同一工具链。逐拍计数采样在时钟沿之前，完成数按 valid 与 ready 握手统计。",
        "",
        "| 用例 | 两路周期 | 四路周期 | 四路周期变化 | 两路请求 >2 的拍数 | 四路实际交付 3/4 份的拍数 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in wide["cases"]:
        if row["group"] != "perf" and row["case"] != "cdb_mix":
            continue
        prev = ref[row["case"]]
        change = row["cycles"] / prev["cycles"] - 1
        requests = sum(prev["cdb"]["requested"][3:])
        delivered = row["cdb"]["delivered"]
        rows.append(f"| {row['case']} | {prev['cycles']:,} | {row['cycles']:,} | {change:+.3%} | "
                    f"{requests:,} | {delivered[3]:,} / {delivered[4]:,} |")
    geomean_delta = wide["geomean_ipc"] / base["geomean_ipc"] - 1
    rows += [
        "",
        f"六项正式基准的几何平均 IPC 为 {base['geomean_ipc']:.6f} 和 {wide['geomean_ipc']:.6f}，变化 {geomean_delta:+.3%}。",
        f"两组各通过 {len(base['cases'])} 项测试。两路对照的原归档用例性能计数逐项一致。cdb_mix 是独立定向用例。",
        "",
        "## 综合与静态时序",
        "",
    ]
    if ppa is None:
        rows.append("功能与周期结果已复核。综合与 STA 正在后台运行。")
    else:
        rows.extend(("时序采用 ASAP7 RVT TT、1.0 ns 映射目标及原 Tier3 的时序约束。频率来自综合网表 STA。",
                     "",
                     "| 配置 | 含 SRAM 面积 μm² | 估计最高频率 MHz |",
                     "| --- | ---: | ---: |"))
        for profile, result in zip(PROFILES, ppa):
            if result["exit_code"] == 0:
                rows.append(f"| {profile['id']} | {result['area_um2']:,.2f} | {result['fmax_mhz']:.2f} |")
            else:
                rows.append(f"| {profile['id']}（失败，见原始日志） | — | — |")
        if all(row["exit_code"] == 0 for row in ppa):
            b, w = ppa
            area_delta = w["area_um2"] / b["area_um2"] - 1
            fmax_delta = w["fmax_mhz"] / b["fmax_mhz"] - 1
            rate_delta = wide["geomean_ipc"] * w["fmax_mhz"] / (base["geomean_ipc"] * b["fmax_mhz"]) - 1
            rows.extend(("", f"四路的面积变化为 {area_delta:+.2%}，估计频率变化为 {fmax_delta:+.2%}。",
                         f"以固定外存周期模型的 IPC 乘 STA 估计频率换算，执行速率变化为 {rate_delta:+.2%}。"))
    rows += [
        "",
        "[两路原始结果](raw/02-shared/result.json) · [四路原始结果](raw/04-dedicated/result.json) · [RTL 差异](variant.patch)",
    ]
    SUMMARY.write_text("\n".join(rows) + "\n", encoding="utf-8")


def ppa(profile):
    course.synthesize(profile)
    return course.read(ROOT / "raw" / profile["id"] / "ppa/result.json")


def main():
    status("prepare")
    prepare()
    build_mixed_case()
    status("unit")
    check_source_ports()
    status("simulation", unit="both passed")
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(evaluate, PROFILES))
    write_report(results)
    status("ppa", simulation="both passed")
    with ThreadPoolExecutor(max_workers=2) as workers:
        metrics = list(workers.map(ppa, PROFILES))
    write_report(results, metrics)
    passed = all(result["exit_code"] == 0 for result in metrics)
    status("complete" if passed else "ppa_failed")
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        status("failed", error=str(error))
        traceback.print_exc()
        sys.exit(1)
