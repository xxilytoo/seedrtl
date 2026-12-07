# SeedRTL · Day 1

SeedRTL runs structured FIFO stimuli against real RTL, checks the interface with an independent Python model, and exports per-sequence functional coverage. The test path is shared by directed tests, unguided random generation, and saved-input replay.

## Setup

The verified environment was Apple Silicon macOS 26.6.2, Python 3.12.10, Icarus Verilog 13.0, cocotb 2.0.1, pytest 8.4.2, and Git 2.51.0. All Python dependencies are pinned in [requirements.txt](requirements.txt). Icarus compiles this standalone Verilog module directly and cocotb drives the resulting simulation through VPI.

Install Icarus Verilog 13.0 and make sure both `iverilog` and `vvp` are on `PATH`. On macOS, Homebrew provides Icarus. Check the installed release with `iverilog -V`. Use Python 3.12 to reproduce the pinned environment and the random generator.

```sh
brew install icarus-verilog
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
iverilog -V
vvp -V
```

See the [Icarus formula](https://formulae.brew.sh/formula/icarus-verilog) and [cocotb 2.0.1 simulator support](https://docs.cocotb.org/en/v2.0.1/simulator_support.html#icarus-verilog).

## Reference design

The reference is Dan Gisselquist's `sfifo` from [ZipCPU/wb2axip](https://github.com/ZipCPU/wb2axip), pinned to commit `2e8d3bc2d26ddc33d1881022a2b9d3f0c16b9b`. The [upstream RTL](https://github.com/ZipCPU/wb2axip/blob/2e8d3bc2d26ddc33d1881022a2b9d3f0c16b9b/rtl/sfifo.v) header grants this file to the public domain, and the [upstream README](https://github.com/ZipCPU/wb2axip/blob/2e8d3bc2d26ddc33d1881022a2b9d3f0c16b9b/README.md#licensing) lists Apache-2.0 for the repository. The vendored [reference](rtl/reference/sfifo.v) is byte-for-byte identical to upstream. Its SHA-256 is `76a653781f1ecca1c1da92c4e5105ecd5d0f832b13cbfd31300ec88d9947e0c1`.

The FIFO was selected for its small, dependency-free RTL, explicit controls, configurable depth, and upstream [formal test configuration](https://github.com/ZipCPU/wb2axip/blob/2e8d3bc2d26ddc33d1881022a2b9d3f0c16b9b/bench/formal/sfifo.sby). Day 1 uses the cocotb simulation tests in this repository.

| Parameter | Value |
| --- | --- |
| `BW` | 8 bits |
| `LGFLEN` | 2, for a depth of 4 entries |
| `OPT_ASYNC_READ` | 1, combinational head output |
| `OPT_WRITE_ON_FULL` | 0, no replacement write while full |
| `OPT_READ_ON_EMPTY` | 0, no bypass read while empty |

### Interface behavior

| Behavior | Selected configuration |
| --- | --- |
| Clock and reset | Operations sample on the rising edge of `i_clk`. `i_reset` is active high and synchronous. It resets occupancy, pointers and the empty flag. The harness drives both enables low during reset. |
| Write | `i_wr` and a low pre-edge `o_full` enqueue `i_data`. A write request while full is dropped. |
| Read | `i_rd` and a low pre-edge `o_empty` dequeue the word on `o_data` before the edge. A read request while empty is dropped. |
| Simultaneous requests | The enables are evaluated against the pre-edge flags. At intermediate occupancy both succeed and occupancy holds. At empty only the write succeeds. At full only the read succeeds. |
| Data timing | While the FIFO contains a valid word, `o_data` continuously shows the current head. After a read edge it shows the next head once the RTL settles. While empty it can contain an unknown or stale value. |
| Flags and fill | `o_fill` and registered empty state update after the rising edge. Combinational `o_full` follows updated `o_fill`. With these parameters neither flag is overridden by the operation enables. |
| Reset and storage | Reset invalidates all buffered words by clearing control state. There is no RAM clear. |

The [fault variant](rtl/faults/sfifo_early_full.v) retains the same module and interface in a separate file. It asserts full at occupancy three in a four-entry FIFO. Each run compiles exactly one of the two sources.

## Reproduce Day 1

Run from this directory. The output path for each invocation must be new so that an earlier run's logs cannot be overwritten. The CLI exits with `0` for a passing run, `1` for a FIFO checker mismatch, and `2` for an invalid input or an infrastructure error.

```sh
.venv/bin/python -m pytest -q tests

.venv/bin/python -m experiments.run_fifo replay tests/sequences/basic.json \
  --out results/local/basic

.venv/bin/python -m experiments.run_fifo replay tests/sequences/boundaries.json \
  --out results/local/boundary-reference

.venv/bin/python -m experiments.run_fifo replay tests/sequences/basic.json \
  tests/sequences/boundaries.json tests/sequences/reset.json tests/sequences/mixed.json \
  --out results/local/directed

.venv/bin/python -m experiments.run_fifo random --seed 689 --count 12 --length 48 \
  --out results/local/random
.venv/bin/python -m experiments.run_fifo random --seed 689 --count 12 --length 48 \
  --out results/local/random-repeat
cmp results/local/random/inputs.json results/local/random-repeat/inputs.json
cmp results/local/random/coverage.json results/local/random-repeat/coverage.json
cmp results/local/random/trace.jsonl results/local/random-repeat/trace.jsonl

# Each fault command is expected to exit 1.
.venv/bin/python -m experiments.run_fifo replay tests/sequences/boundaries.json \
  --variant early_full --out results/local/fault
.venv/bin/python -m experiments.run_fifo replay results/local/fault/failure-001.json \
  --variant early_full --out results/local/fault-replay
cmp results/local/boundary-reference/inputs.json results/local/fault/inputs.json
cmp results/local/fault/trace.jsonl results/local/fault-replay/trace.jsonl
```

### Stimulus and checking

One operation takes one 10 ns clock cycle. A standalone sequence is a nonempty JSON array. `write` and `read_write` require integer data in 0–255. `read` and `reset` take only the `op` field. `read_write` drives both enables on the same edge.

```json
[
  {"op": "write", "data": 10},
  {"op": "read_write", "data": 20},
  {"op": "read"},
  {"op": "reset"}
]
```

The runner also accepts its saved `inputs.json` bundles and the individual bundles it writes on failure. The random generator derives a child seed for each sequence and draws operations and data independently of FIFO state or coverage. It saves the exact sequences before launching the simulator. The outer run summary saves the campaign seed and each input bundle saves its sequence seeds.

For each sequence, cocotb performs a checked initialization reset before applying the input. A `deque` model computes expected admissions, data order, occupancy and flags using inputs alone. The harness samples settled outputs before the rising edge and after the edge's scheduled updates. It checks flags and fill at both points, and checks the head whenever the model has a valid word. That covers the pre-edge read data and the post-edge next head. Initialization checks only the post-edge state. A mismatch ends the current sequence, saves its replay, and allows later sequences in the same run to start from a fresh reset.

### Coverage and run files

Coverage bins describe the clocked scenario as predicted by the FIFO interface contract. The host unions the per-sequence sets and records their first sequence in execution order. Bins can be hit on the same cycle as a checker mismatch. The burst bin requires contiguous accepted standalone writes followed by contiguous accepted standalone reads. Explicit resets can count toward empty/full transitions. Automatic initialization is excluded from coverage. Same-edge bypass while empty and replacement writes while full are disabled by the selected parameters and have no success bins.

| File | Contents |
| --- | --- |
| `inputs.json` | Saved sequences, including the child seed when generated |
| `trace.jsonl` | One trace record per rising edge with expected and actual port values, operation index and cycle |
| `summary.json` | Run and sequence counts, requested and executed operations, seeds, coverage, checker failures, HDL time and wall time |
| `coverage.json`, `coverage.md` | Machine-readable bins and human-readable first-hit table |
| `simulator.log`, `cocotb.xml` | Native cocotb output and test status |
| `failure-NNN.json` | Complete replayable sequence for a checker failure |

The zero-based operation index excludes the automatic reset. The one-based simulation cycle counts every rising edge, including initialization resets, across the whole run. Simulation time includes clocked resets. Wall time includes input generation or loading, compilation, simulator startup and execution, and coverage export.

The [Day 1 implementation summary](results/day1/day1.md), [exact commands and exit statuses](results/day1/commands.log), and [first-hit coverage table](results/day1/directed/coverage.md) are included with the checked-in runs.

## Phase 3_2 pilot

The [pilot results](results/p3_2/README.md) compare unguided random testing with coverage-guided mutation on the same FIFO, checker, and 14 functional bins. Both arms run the same 12 initial inputs for a paired seed, then generate their own candidates inside one Icarus session per trial. Guided trials retain a passing input only if it adds a bin to the passing corpus. This rule bounds the pool by the number of bins. The checker records mismatches independently and saves the full failing sequence for replay.

After the warmup, the random arm samples a fresh sequence at the configured length. The guided arm selects a retained input uniformly and changes a data value, inserts or deletes an operation, replaces an operation, swaps two distinct operations, or adds or changes a reset. Mutations use the configured length limit and the same JSON validator as random stimuli. Both arms run the same number of tests even after coverage saturates. In a fault trial, the guided arm falls back to random generation if no candidate has yet passed and entered the pool.

Run the paired pilot and make the plot in a fresh output directory.

```sh
.venv/bin/python -m pip install -r requirements-plot.txt
.venv/bin/python -m experiments.pilot --out results/local/pilot \
  --seeds 689 690 691 --count 64 --warmup 12 --length 16 --max-length 24
.venv/bin/python -m experiments.plot_pilot results/local/pilot/pilot.json \
  --out results/local/pilot/coverage_comparison.png
```

Each trial's `inputs.json` is replayable and its `corpus.json` contains the retained seeds. The summary records cumulative coverage, the parent and mutation for each generated input, the test index and time of each first hit, the first checker mismatch and per-case replay paths. The in-simulator timer includes stimulus generation, checking, and feedback. The total wall timer also includes build and simulator startup. [Saved pilot data](results/p3_2/pilot/pilot.csv) lists three selected bins and both timers.

### Local LLM seed demonstration

The optional demonstration uses public Qwen2.5-1.5B-Instruct weights, quantized as Q4_K_M, with llama.cpp b13032. The saved model reply is validated against the same FIFO input format plus an eight-to-sixteen-operation length check. The guided trial starts with that one supplied seed, keeps it if it passes and adds coverage, and then selects from the same pool as the non-learning fuzzer. This is a single-seed demonstration.

The model snapshot is `91cad51170dc346986eccefdc2dd33a9da36ead9`. The GGUF SHA-256 is `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. The tested Apple Silicon llama.cpp archive SHA-256 is `bd78aa4350c940dbc9b9819acbef32737b8b6b4f6c5364d798f96355828e8cac`. The model and executable can be installed separately. [Qwen snapshot](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) · [llama.cpp b13032](https://github.com/ggml-org/llama.cpp/releases/tag/b13032)

Start the local server in one terminal. The example uses CPU inference, one slot, and a loopback address.

```sh
llama-server --model /path/to/qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --alias Qwen2.5-1.5B-Instruct-Q4_K_M --host 127.0.0.1 --port 18089 \
  --ctx-size 2048 --parallel 1 --n-gpu-layers 0 --threads 4 --no-ui
```

In a second terminal, generate a seed and simulate it, or replay the checked-in model output offline.

```sh
.venv/bin/python -m experiments.llm_seed \
  --endpoint http://127.0.0.1:18089/v1/chat/completions \
  --model Qwen2.5-1.5B-Instruct-Q4_K_M --seed 689 --out results/local/llm-live

.venv/bin/python -m experiments.llm_seed \
  --replay results/p3_2/llm/generated.json --seed 689 --out results/local/llm-replay
```

The saved run includes the [prompt](results/p3_2/llm/prompt.txt), [request settings](results/p3_2/llm/request.json), [raw response](results/p3_2/llm/response.json), [validation and usage](results/p3_2/llm/validation.json), [replayable input](results/p3_2/llm/generated.json), and [RTL and seed-pool result](results/p3_2/llm/rtl/llm-seed-result.json).

## Final live study

The final runner uses Icarus and cocotb for all four arms on each controller. The FIFO retains its original RTL and deque checker. The UART extension uses the receiver module from Alex Forencich's MIT-licensed verilog-uart at revision `1b867e53af738e4a8bc7c839ca2f1c07f40382dc`. The file SHA-256 is `e686104e5ff2d25fa1504e8d08259cef508f2ec9c9e8cfa63364f3fcb39b9f5c`. The source, license, and one-line fault variant are saved separately. [Upstream receiver](https://github.com/alexforencich/verilog-uart/blob/1b867e53af738e4a8bc7c839ca2f1c07f40382dc/rtl/uart_rx.v)

The UART driver sends fixed 8N1 frames at eight clocks per bit. Input operations are `byte`, `bad_stop`, and `abort` with eight-bit data, plus `stall`, `ready`, `idle`, and `reset`. The checker uses the frame and output-buffer contract to predict accepted bytes, order, framing and overrun pulses, and the pending byte under backpressure. The upstream behavior at overrun is a pulse and replacement of the pending byte. Directed bad-stop input confirms that suppressing the pulse is observable. The UART configuration does not exercise parity, variable baud rate, or analog timing.

Run all Python tests and the two directed RTL suites.

```sh
.venv/bin/python -m pytest -q tests
.venv/bin/python -m experiments.final_study replay --dut fifo \
  --input tests/sequences/final/fifo-multistep.json --out results/local/fifo-final
.venv/bin/python -m experiments.final_study replay --dut uart \
  --input tests/sequences/final/uart-directed.json --out results/local/uart-final

# These commands are expected to exit with status 1 and report the injected mismatch.
.venv/bin/python -m experiments.final_study replay --dut fifo --variant fault \
  --input tests/sequences/final/fifo-multistep.json --out results/local/fifo-seeded-fault
.venv/bin/python -m experiments.final_study replay --dut uart --variant fault \
  --input tests/sequences/final/uart-directed.json --out results/local/uart-seeded-fault
```

The [frozen configuration](config/final_study.json) records the four methods, five paired seeds, and 16-second online budget. The second pilot used eight seconds with seed 799. The main budget leaves time for an initial model request and simulation while keeping the fast FIFO runs tractable. Each trial starts timing inside cocotb before its first candidate or model request. Model prompt construction, requests, parsing, validation, checking, and coverage feedback are charged to this clock. Simulator compilation and local model startup occur before it and are reported separately or logged. Operations are bounded at 24 per sequence. Each arm begins with 12 starting positions. Live model seeds replace up to two of those initial positions, and random inputs fill unused positions. The feedback arm may request one more sequence after 0.65 s without a gain in visible goals and with five seconds or more remaining. Fault trials stop at the first mismatch or the same deadline. A reference sequence completing after the deadline is flagged and excluded from the measurements.

Start the pinned local model using the command in the P3_2 section. Optionally set `SEEDRTL_LOCAL_LLM_KEY` if the loopback server requires an API key. Then run the campaign and audit the raw logs before generating the figures.

```sh
.venv/bin/python -m experiments.final_study run --config config/final_study.json \
  --out results/local/final-study
.venv/bin/python -m experiments.analyze_study results/local/final-study
```

The campaign is sequential. The `--dut`, `--variant`, and repeatable `--seed` options allow smaller reproduction subsets. The full analysis expects the complete paired design. The result directory contains per-trial compressed test logs, first-hit inputs, saved failure mismatch records, model request and response records, and aggregate CSV tables. The live wall-clock measurements depend on the machine. Saved inputs and checker results can be replayed offline.

```sh
.venv/bin/python -m experiments.demo --dut fifo --out results/local/demo-fifo
.venv/bin/python -m experiments.demo --dut uart --out results/local/demo-uart
# Add --live, with llama-server running, to ask the model for a new seed.
```

The demo prints the actual generated random input, its validated mutation, and a model seed labeled live or replay. It validates each input and uses Icarus to check it. The three-case demonstration illustrates provenance and execution. The controlled campaign provides the method comparison.

The [final evidence summary](results/final/README.md) links the measured results, all five figures, exact verification commands, and the study's limitations.
