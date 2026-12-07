"""Run paired test-count pilot trials on the same FIFO and coverage plan."""

import argparse
import csv
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from verification.runner import ROOT, VARIANTS, run_trial
from verification.stimulus import read_sequences, write_json

from .trial import TrialPlan

SELECTED_BINS = ("full_reached", "simultaneous_while_full", "write_burst_then_read_burst")


def run_pilot(output, seeds, variants, count, warmup, length, max_length):
    if len(set(seeds)) != len(seeds) or len(set(variants)) != len(variants):
        raise ValueError("seeds and variants must each be unique")
    template = TrialPlan("random", seeds[0], count, warmup, length, max_length)
    output.mkdir(parents=True)
    settings = asdict(template)
    del settings["method"], settings["seed"]
    write_json(output / "settings.json", {
        **settings,
        "seeds": seeds,
        "variants": variants,
        "code_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
        ).strip(),
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "budget_unit": "sequences",
        "selected_bins": SELECTED_BINS,
    })

    runs = []
    for variant in variants:
        for index, seed in enumerate(seeds):
            methods = ("random", "guided") if index % 2 == 0 else ("guided", "random")
            reports = {}
            for method in methods:
                run_dir = Path(variant) / f"{seed}-{method}"
                plan = TrialPlan(method, seed, count, warmup, length, max_length)
                report = run_trial(plan, output / run_dir, variant=variant)
                reports[method] = report
                trial = report["trial"]
                first_hits = trial["first_hits"]
                curve = [sequence["coverage_after"] for sequence in report["sequence_results"]]
                final_coverage = report["coverage"]["reached"]
                assert curve[-1] == final_coverage
                runs.append({
                    "variant": variant, "seed": seed, "method": method, "tests": report["sequence_count"],
                    "operations": report["operations_executed"], "coverage_bins": final_coverage,
                    "coverage_total": report["coverage"]["total"],
                    "test_at_full_coverage": next(
                        (i for i, value in enumerate(curve, 1) if value == report["coverage"]["total"]), None,
                    ),
                    "retained_seeds": trial["retained_seeds"],
                    "checker_failures": len(report["checker_failures"]),
                    "fault_detected": variant != "reference" and bool(report["checker_failures"]),
                    "first_failure_test": trial["first_failure"]["test"] if trial["first_failure"] else None,
                    "trial_seconds": trial["trial_seconds"], "wall_seconds": report["overall_execution_seconds"],
                    "selected_first_hits": {name: first_hits.get(name) for name in SELECTED_BINS},
                    "coverage_curve": curve,
                    "run_dir": str(run_dir),
                })
                print(f"{variant} seed {seed} {method}: {final_coverage}/{report['coverage']['total']} bins, "
                      f"{len(report['checker_failures'])} checker failures, {trial['retained_seeds']} retained",
                      flush=True)

            first, second = [read_sequences(output / row["run_dir"] / "inputs.json") for row in runs[-2:]]
            if first[:warmup] != second[:warmup]:
                raise RuntimeError("paired methods received different warmup stimuli")
            if variant == "reference" and any(report["checker_failures"] for report in reports.values()):
                raise RuntimeError("unexpected mismatch on reference RTL, see the saved traces")

    write_json(output / "pilot.json", runs)
    excluded = {"selected_first_hits", "coverage_curve"}
    columns = [key for key in runs[0] if key not in excluded]
    for name in SELECTED_BINS:
        columns.extend((f"{name}_test", f"{name}_seconds"))
    with (output / "pilot.csv").open("w", newline="", encoding="utf-8") as handle:
        csv_writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        csv_writer.writeheader()
        for row in runs:
            selected = {}
            for name, hit in row["selected_first_hits"].items():
                selected[f"{name}_test"] = hit["test"] if hit else None
                selected[f"{name}_seconds"] = hit["elapsed_seconds"] if hit else None
            csv_writer.writerow({**row, **selected})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[689, 690, 691])
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS))
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--warmup", type=int, default=12)
    parser.add_argument("--length", type=int, default=16)
    parser.add_argument("--max-length", type=int, default=24)
    args = parser.parse_args()
    run_pilot(args.out, args.seeds, args.variants, args.count, args.warmup, args.length, args.max_length)


if __name__ == "__main__":
    main()
