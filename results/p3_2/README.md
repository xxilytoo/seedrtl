# Phase 3_2 FIFO pilot evidence

The implementation and experiments ran on December 6, 2026, Eastern time, after the December 4 checkpoint. Pilot code is recorded in commit `1e2b6ef`. The [settings](pilot/settings.json) store the exact tested revision and start time in UTC. The [root README](../../README.md) provides commands for the paired pilot, plot, local LLM generation, and offline replay.

## Random and guided pilot

Each method executed 64 sequences per seed on each of two RTL variants. Both arms shared their first 12 inputs and used the same Icarus Verilog 13.0, cocotb 2.0.1, reference checker and 14 coverage bins. Random inputs were 16 operations long. Guided mutations were allowed to change sequence length up to 24 operations. The budget was test count, so the actual operation counts can differ. The order of the arms alternated across pairs.

| Seed | First test reaching 14/14 on reference, both arms | Reference wall time (random / guided) | Guided seeds retained on reference | First fault test, both arms | Fault-triggering inputs (random / guided) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 689 | 5 | 0.179 s / 0.199 s | 3 | 1 | 48 / 11 |
| 690 | 6 | 0.183 s / 0.186 s | 5 | 1 | 46 / 15 |
| 691 | 4 | 0.183 s / 0.178 s | 4 | 1 | 50 / 15 |

The six reference runs produced zero checker failures. Both methods reached full coverage during the shared starting inputs in every pair. Guided mutation added no further bins under this plan. The six fault trials detected the same injected early-full defect on test 1 and saved each triggering input. The counts above are triggers for one fault. A fault input exits its sequence at the first mismatch and can count toward scenario coverage through that point. The guided pool retains only passing inputs.

For each sequence the data include the exact test, result, test index, and wall time from the start of the online loop. The per-run wall time includes Icarus build and startup. The [CSV](pilot/pilot.csv) lists first-hit times for reaching full, requesting simultaneous read/write while full, and a write burst followed by a read burst. The [raw JSON](pilot/pilot.json) includes coverage curves for every trial and paths to its simulator and checker output. See also the [coverage plot](coverage_comparison.png) and [console log](pilot.log).

## LLM seed

Local inference returned a valid eight-operation JSON sequence. It took 2.486 s and used 256 input tokens and 108 output tokens. There was no provider charge. The supplied seed passed the reference checker, covered 8 of 14 bins, hit the simultaneous request at full, and did not hit the standalone write/read burst goal. The seed entered the guided pool and was used as the parent of five simulated mutations. All six sequences passed and reached 10 bins together. Offline replay reproduced the inputs, admission, coverage, and cycle traces. [Validation and usage](llm/validation.json) · [Seed and targets](llm/rtl/llm-seed-result.json) · [Simulator log](llm/rtl/simulator.log)

## Verification and setup issues

The [verification log](verification.log) records 45 passing Python tests, the directed and random reference regressions, and the expected early-full failure at cycle 5. Repeating the 12 pilot runs reproduced inputs, seed pools, coverage, and RTL traces. The retained test artifacts and optional model are exercised through separate commands.

An initial Python-library smoke run failed to import the cocotb test module because the subprocess started outside the repository. Running cocotb from the repository root fixed the import and produced identical replay traces. The default execution sandbox also blocked the local model server from binding to loopback. A temporary loopback server with the required permission ran the demonstration and was stopped after the result. [Import failure](debug/initial-import-failure.log) · [Loopback failure](debug/initial-loopback-bind-failure.log)
