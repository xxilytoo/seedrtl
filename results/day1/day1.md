# SeedRTL Day 1 implementation summary

The four-entry, eight-bit ZipCPU `sfifo` ran in Icarus Verilog 13.0 with cocotb 2.0.1 and Python 3.12.10. It was selected for its standalone Verilog, configurable depth, documented ports, and upstream formal checks. The [README](../../README.md) records the pinned revision, license, and clock-level behavior. The upstream reference file matched the vendored bytes.

The runner validates and saves JSON inputs, resets the FIFO at the beginning of each sequence, and drives the real RTL through cocotb. The deque scoreboard checks data ordering and the head word, fill count, and flags against pre-edge and post-edge samples. Directed scenarios exercised ordinary transfers, pointer wraparound while retaining order, blocked boundary requests, reset with and without stored data, and simultaneous requests at empty, full, and intermediate occupancy.

| Executed check | Result | Exit status | Stimulus operations | Simulated time | Functional coverage |
| --- | --- | --- | --- | --- | --- |
| Python-only pytest suite | 22 passed | 0 | — | — | — |
| Reference basic | Passed | 0 | 4 of 4 | 50 ns | 5/14 |
| Reference boundary test | Passed | 0 | 15 of 15 | 160 ns | 10/14 |
| Reference directed suite | All 4 sequences passed | 0 | 33 of 33 | 370 ns | 14/14 |
| Reference random, seed 689 | All 12 sequences passed | 0 | 576 of 576 | 5,880 ns | 14/14 |
| Reference random, seed 689 repeated | All 12 sequences passed | 0 | 576 of 576 | 5,880 ns | 14/14 |
| Early-full variant, same boundary input | Expected checker failure | 1 | 4 of 15 | 50 ns | 3/14 |
| Early-full variant, saved failure replay | Same checker failure | 1 | 4 of 15 | 50 ns | 3/14 |

The random runs took 0.154 s and 0.161 s end to end. Their saved inputs, functional coverage JSON and cycle traces matched byte for byte. The directed and random reference runs recorded zero checker failures. The [directed first-hit table](directed/coverage.md) and [random first-hit table](random/coverage.md) identify the first sequence for every goal. [Exact commands, exit statuses and comparison results](commands.log) are saved with the runs.

The fault variant asserted `o_full=1` immediately after the third write, at occupancy 3. The four-entry scoreboard expected `o_full=0`. The mismatch was at zero-based operation index 3, simulation cycle 5, just after the rising edge at 45 ns. The [reference boundary run](boundary-reference/simulator.log) passed the same input. The [fault log](fault/simulator.log), [saved failing input](fault/failure-001.json), and [replay log](fault-replay/simulator.log) record the failure and its reproduction.

Icarus was initially absent, and the default sandbox could not resolve the upstream hosts. Workspace-local downloads supplied Icarus and the pinned Python wheels. The Icarus 13.0 Apple Silicon Homebrew bottle was checked against its published SHA-256 before use. The isolated venv passed `pip check`.

All Day 1 acceptance criteria were met. For Day 2, the reusable runner, validated sequence format, per-sequence coverage sets, timing data, and replay files are ready to use with a mutator. With seed 689, the random campaign already covered all 14 Day 1 bins by its third sequence. The FIFO bins are therefore suitable for harness validation and the current data provide little room to distinguish stimulus generators on coverage. Coverage-guided mutation, LLM integration, and UART are later work.
