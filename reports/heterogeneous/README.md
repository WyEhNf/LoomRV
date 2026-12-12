# Tier 3 and Tier 1 experiments

The [final report](RESULTS.md) and [release audit](release-audit.json) identify the selected system as one Tier 3 and four Tier 1 cores. With a known 24-job batch and offline assignment, measured throughput exceeded the fastest qualifying homogeneous control by 38.07%. The same dual-big control finished the six-job and short-heavy batches sooner.

The [research plan](../../docs/project_reports/heterogeneous-research-plan.tex) specifies the use case, hypotheses, experimental controls, and decision rule. The [primary protocol](../../experiments/heterogeneous/protocol.json) defines the fixed batch and held-out cases. The [search plan](../../experiments/heterogeneous/search-plan.json) records parameter choices, selection rules, and supplementary workload mixes.

## Reading the evidence

| Directory | Contents |
|---|---|
| `solo` | Each record has a pass flag and measured cycles for one binary on an isolated core. The original Big and Little profiles each passed 19 correctness tests and six benchmarks. |
| `models` | Verilator build inputs and hashes for an entire multicore top. |
| `runs` | Each successful record includes the manifest, image hashes, simulator hash, total cycles, foreground job ID, per-job results and completion times, and per-core active and bus-wait cycles. |
| `cooperative` | Shared-memory fixtures with reference outputs, measured on the actual multicore RTL. The reported word count must equal the expected output length. |
| `ppa` | Complete mapped area, including SRAM, and static timing when available. An input manifest alone means the run has no accepted physical result yet. |

The unsuffixed cluster topologies support private job windows and static lists. Use these and the 36 ordered two-core pairs as diagnostic evidence. Configurations whose tags end in `-shared` also support cross-core communication. For the final comparisons verify the model hashes, the shared apertures, the runtime block allocator and the full-top netlist. Earlier and later simulator hashes under the same topology label can describe different feature sets.

The first 24-job calibration batch with `rsort` in the foreground took 679,113 cycles on two default big cores, 763,086 on one big plus two default little cores and 600,461 on one big plus three default little cores. These are private-window pilot results for one workload. They do not establish an area-qualified winner or an optimal little-core count.

## Commands

From the repository root, the following commands compile and test a complete shared topology on the project Windows toolchain. The scripts use the external build directory configured by `VERILOGCPU_HET_BUILD`. The default on the measurement host is set in `build_model.py`.

```powershell
python experiments/heterogeneous/build_cluster.py Big Little --shared
python experiments/heterogeneous/run_cluster.py Big Little --shared --suite smoke
python experiments/heterogeneous/cooperative.py Big Little --kernel handoff
python experiments/heterogeneous/cooperative.py Big Little --kernel median --policy dynamic --chunks 8
python experiments/heterogeneous/discover.py Big,Big Big,Little,Little,Little --shared --seeds 101 --fronts rsort multiply vvadd
```

All jobs in the primary batch are ready at launch. The benchmark is complete on the last correct result. The simulation separately checks that all external transactions have drained. A rate-aware fixed manifest may use precomputed costs. Its timing covers hardware execution from release and does not measure an online software scheduling algorithm.

## Further measurements

* [Width bound](width-bound.json) independently replays every course binary through its exit instruction. A single unmodified `rsort` needs 195,719 architectural instructions. Its cold Tier 1 has just one dispatch lane, so even an optimistic 195,718-cycle bound exceeds the 10% foreground limit of 168,452.9 cycles. More identical small cores cannot speed up that single thread. The result also applies to the small-core cache and queue variants that retain single dispatch. Use whole-batch RTL runs to measure their actual throughput.
* [Interconnect checks](checks) exercise stalled signals, return routing, the two independent write channels in either order, owner FIFO saturation/wrap and simultaneous push/pop. Separate seeded scoreboards check round-robin and foreground-priority policies. The mixed-result cluster test also checks six different nonzero program exit values under backpressure.
* [Bandwidth diagnostics](bandwidth) replay each private-job lane in isolation on a full cluster instance with its other cores parked. All lanes start at the same epoch with independent ten-cycle RAMs. This comparison is valid only for private job windows and static scheduling.
* [Cooperative results](cooperative) include same-binary scalar execution on either core, equal and calibrated proportional partitions, and cyclic, weighted or dynamically acquired equal-sized blocks. Each output is checked against its golden value in external memory by the designated job's completion. Each study index lists measured cycles, actual worker IDs, seeds, counts and policies. Seed 131 is reserved for calibrating rates.
* [Calibration and paired run tables](tables) are rebuilt by `python experiments/heterogeneous/summarize.py`. A missing hardware measurement cannot qualify a candidate. The worst foreground is shown even when other cases are incomplete.
* [Partitioned synthesis](partition) maps each specialized shared tile into real standard cells and SRAM, maps the actual interconnect and sequencer, links the complete structural netlist, validates its hierarchy and leaf area, and runs full-chip OpenSTA. Compare only systems measured with the same synthesis method. The [flat synthesis](ppa) results remain separate.

The [selection record](selection-freeze.json) fixes the hardware and policies chosen after calibration. The [validation tool](../../experiments/heterogeneous/validate_selection.py) checks hashes before replaying the reserved evaluation cases.

To inspect the research design independently of the implementation, read the [five-page research plan](../../output/pdf/VerilogCPU-Heterogeneous-Research-Plan.pdf). The [interim record](STATUS.md) distinguishes calibration measurements from physical qualification.

## Frozen evaluation

Use `coverage_table.py` to review the hardware and mapping coverage before freezing the selection. The freeze records the 19 correctness images and six performance images for each selected profile, the RTL simulator and mapped netlist identities, the calibration timings, and the planning inputs. Every distinct reserved manifest must subsequently execute on the selected RTL in the scope of that freeze. Identical reruns may share evidence within the same frozen system and workload composition. The published comparison always identifies the number of distinct manifests.

After `validate_selection.py validate` completes, `summarize.py --phase validation` exports the individual observations. Use `export_system.py` for the selected system to check and package its synthesizable source and actual elaborated parameters, then run `final_results.py` to write the paired results and scope of the conclusion. A prospective freeze and its complete validation cannot be replaced by calibration data.
