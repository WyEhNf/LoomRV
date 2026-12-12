# LoomRV: An Out-of-Order RISC-V Core and Its Heterogeneous Cluster

The LoomRV Core is a **four-wide fetch, dual-issue, out-of-order RV32IM processor** written in Verilog. Across six benchmarks it achieves a geometric mean of **1.12 retired instructions per cycle** using a single 32-bit external memory port.

The [default build](#quick-start) runs a single Core. A separate [heterogeneous cluster experiment](#heterogeneous-cluster) pairs one Core with four single-issue small cores to improve batch throughput while preserving foreground response time.

<p align="center">
  <img src="docs/images/loomrv-core.svg" width="760" alt="LoomRV Core with a fetch and rename path, integer and multiply/divide units, in-order retirement, and separate instruction and data caches">
</p>

## Quick start

Use a checkout path without spaces. On Linux, install Python 3.10+, GNU Make, a C++17 compiler, and binutils. Place the executable course AppImage in the repository root as `cpu2026-tools-x86_64.AppImage`, or configure native tools in [`config.mk`](config.mk). Simulation uses Verilator. Synthesis and timing analysis also require Yosys, ABC, OpenSTA, and the ASAP7 libraries.

From the repository root, initialize the test programs and run a smoke test.

```sh
git submodule update --init testcases
make test Case=correctness_add_to_100
```

The test target builds the simulator automatically. To run the full evaluation, allow enough cycles for the long-running `correctness_pi` test.

```sh
make test LATENCY=10 MAX_CYCLES=1000000000
make perf LATENCY=10
make synth
```

`make build` produces `build/sim`. Plain `make` also copies the simulator to `./code` for the course judge. Synthesis writes its results to `build/synth/opt/` by default.

[Native Linux toolchain](tools/build_pinned_course_tools_linux.sh) · [Windows setup](docs/windows_test_environment.md) · [Course requirements](docs/final_project_requirements.md)

## Core architecture

The [`student_top` module](rtl/course/student_top.v) sets the default widths and capacities. The [Core](rtl/cpu_core.v) connects the front end, out-of-order back end, and private caches to one 32-bit AXI4-Lite memory port. The build uses [`verilog/filelist.f`](verilog/filelist.f).

### Four-wide fetch, two-wide decode

The [front end](rtl/frontend/rv32_fetch_frontend.v) reads up to four instructions from a 16-byte cache line. The first branch predicted taken ends the fetch group. A 16-entry queue buffers surplus instructions from longer groups to keep both decode lanes busy when the next group is short.

A small [instruction-line filter](rtl/cache/rv32_instruction_line_filter.v) serves repeated fetches without accessing the main instruction cache. When the queue is empty and decode is ready, a valid response bypasses the queue and saves one cycle.

### Parallel execution and recovery

Register renaming removes false dependencies. The [integer reservation station](rtl/backend/rv32_reservation_station.v) issues up to two ready operations per cycle, oldest first. Results wake dependent instructions. The [reorder buffer](rtl/backend/rv32_rob.v) retires up to two instructions in program order and stops at the first ineligible entry.

- **Banking** lets four consecutive instruction addresses query separate predictor banks in parallel. Even and odd reorder-buffer slots occupy different banks, so adjacent entries can be allocated or retired together.
- **Generation tags** protect reused slots. On a misprediction, fetch advances its epoch and rejects old replies. The back end discards younger instructions and restores register mappings. A late result can update a reorder-buffer or load/store queue entry only if the slot is live and its generation matches.

### Early addresses and byte-wise forwarding

A load can compute its address at dispatch when its base register is ready. Once all older store addresses are known, the [load/store queue](rtl/backend/rv32_lsq.v) selects the most recent preceding store for each requested byte and waits for its data. A fully covered load completes without a cache read. Otherwise, the data cache supplies the missing bytes.

## Single-core results

We measured retired instructions per cycle (IPC) on six unmodified benchmarks with a ten-cycle external memory latency. RTL and zero-delay gate simulations passed all 19 correctness tests and all six benchmarks with identical cycle counts.

| Benchmark | Workload | IPC |
| --- | --- | ---: |
| `median` | Three-sample median | 0.93 |
| `multiply` | Shift-and-add multiplication | 1.24 |
| `qsort` | Quicksort partitioning | 0.98 |
| `rsort` | Radix sort | 1.28 |
| `towers` | Recursion and list updates | 1.12 |
| `vvadd` | Elementwise vector addition | 1.21 |

The mapped Core occupies **32,672 µm²** including SRAM. OpenSTA estimates **537 MHz** with ideal clocks and no routing parasitics. The default `CLOCK_PERIOD_NS=1.0` sets the ABC mapping target. Using the upstream 2.0 ns target gives an estimate of 476 MHz for the same RTL.

[Full measurements](reports/course_D1000_F537_2026-11-26.md) · [Verified snapshot](versions/course_D1000_F537/README.md) · [Synthesis and timing assumptions](docs/sram_pin_drivers_2026-11-26.md)

### Which resources matter most?

In single-feature ablations, reducing result bandwidth caused the largest loss. When two results arrive together, a single completion port delays one of them. If the delayed result belongs to the oldest instruction, retirement stalls.

| Change from the matched baseline | Change in geometric-mean IPC |
| --- | ---: |
| Remove one of two completion ports | −23.3% |
| Remove one of two integer issue lanes | −19.9% |
| Remove the instruction-line filter | −15.3% |
| Disable early load-address generation | −6.3% |
| Halve the fetch queue from 16 to 8 entries | Less than 0.01% |

Halving the fetch queue barely changed IPC. The cluster therefore uses an eight-entry queue on the Core and keeps both integer issue lanes and both completion ports.

## Heterogeneous cluster

The five-core design fits within the mapped area of two standard Core instances and their interconnect. In addition to shortening the Core's fetch queue, we halved the private data cache capacity on two of the four small cores. A fifth small core would exceed the budget even with the smallest configurations we evaluated.

<p align="center">
  <img src="docs/images/loomrv-cluster.svg" width="860" alt="One LoomRV Core and four single-issue small cores with private data caches, a job sequencer, and one shared AXI4-Lite memory arbiter">
</p>

The Core starts the foreground job first. The arbiter gives that job priority on the shared memory port. An offline scheduler uses measured runtimes on each core type to assign independent jobs and minimize the predicted finish time of the last job.

We compared the cluster with the fastest dual-core system that met the same area budget and foreground latency limit. Both systems ran at 300 MHz with the same offline scheduling method. Each benchmark took a turn as the foreground job. We timed each batch from launch to the last visible result, including hardware dispatch and memory stalls but excluding offline planning.

| Workload | Throughput vs. dual-core baseline |
| --- | ---: |
| 24 jobs, four copies of each benchmark | **+38.1%** |
| 6 jobs, one copy of each benchmark | **−31.3%** |

In the 24-job batches, the foreground job took at most one extra cycle compared with an isolated Core, within the 10% slowdown limit. In the six-job batch with `rsort` in the foreground, `qsort` finished last on a small core. The dual-core system could run both long sorts on separate Core instances.

The cluster results come from a separate RTL experiment. The cluster top and scheduling harness are outside this checkout. The commands above reproduce the single-core evaluation.

## Further reading

- [Design documentation](docs/README.md) and [Chinese documentation index](docs/zh-CN/README.md)
- [Core configurations](configs/) and [verified versions](versions/)
- [Optimization history](reports/CPU_optimization_500MHz_2026-11-26.md) and [archived experiments](history/README.md)
