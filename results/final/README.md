# SeedRTL final evidence

The study ran December 7, 2026, Eastern time. The frozen simulator and experiment configuration are in commit `5062721`. The main campaign ran 80 trials with five paired seeds, four strategies, and reference and fault RTL for both controllers. It counted 332,747 tests that completed within budget. The separate feasibility pilot used seed 799 and eight seconds per run.

## Findings

| DUT | Reference median normalized coverage AUC | Random | Guided | Initial LLM | Feedback LLM |
| --- | --- | ---: | ---: | ---: | ---: |
| FIFO | Percent of maximum coverage-over-time area | 89.3% | 73.7% | 34.5% | 43.9% |
| UART | Percent of maximum coverage-over-time area | 88.7% | 84.0% | 52.9% | 50.0% |

On FIFO, the feedback arm reached six consecutive exchanges in all five runs. Guided reached it in zero, random in four, and initial LLM seeding in two. The model often constructed the exchange directly. The random arm reached the goal faster among its successful trials. For UART, the 15 executed model seeds covered only the basic receive bin collectively and hit none of the selected temporal targets. Their 303 operations included 255 idles and only seven valid-byte sends. The model's apparent benefit on the FIFO exchange did not pay for inference in the equal-time comparison.

All 40 fault trials detected the assigned variant, and all 40 reference trials had no checker mismatches. The same directed inputs pass the reference and reproduce the early-full or suppressed-framing-error mismatch on their respective fault variants. The original 10% improvement hypothesis was not supported under these settings.

## Data and reproduction

- [Frozen configuration and run timestamp](main/manifest.json)
- [Per-trial statistics](main/trials.csv), [aggregated results](main/analysis.json), and [first-hit data](main/first_hits.csv)
- [Model requests and usage](main/model_calls.csv) and [per-origin operation profiles](main/sequence_profiles.json)
- [Coverage over time](main/figures/coverage_time.png), [final coverage](main/figures/final_coverage.png), [difficult bins](main/figures/difficult_bins.png), [fault detection](main/figures/fault_detection.png), and [model overhead](main/figures/model_overhead.png)
- [Trial index](main/runs.json), [console output](study.log), [raw-log audit](analysis.log), and [final regression and demo commands](verification_commands.log)
- [FIFO recorded demonstration](demo-fifo), [UART recorded demonstration](demo-uart), and [FIFO live demonstration output](demo-fifo-live.log)

Each run folder contains the executed plan, Icarus/cocotb log, compressed JSON lines with each input and output score, and JSON containing first hits, retained seeds, replayable fault evidence, and raw model exchanges. The commands and local model provenance are in the [repository README](../../README.md#final-live-study). The cost comparison covers on-host call latency and records token counts where the endpoint returned them.

## Limits

The design uses one compact quantized model, two pinned controllers, one intentional fault per controller, hand-written bins, and a 16-second budget. The hard goals are controller-specific. UART timing is fixed at eight sampling clocks per bit. Live calls may vary across machines and timings, and the run limit can change how many tests finish. The recorded replay demonstrates the exact saved test inputs. It is separate from the live wall-clock measurements.
