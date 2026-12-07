"""Icarus/cocotb driver for validated sequences from any generator or replay."""

import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

from experiments.trial import Trial, TrialPlan

from .config import CLOCK_PERIOD_NS, RTL_PARAMETERS
from .coverage import GOALS
from .stimulus import Sequence, ensure_unique_names, write_json, write_sequences

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = {
    "reference": ROOT / "rtl/reference/sfifo.v",
    "early_full": ROOT / "rtl/faults/sfifo_early_full.v",
}


def summarize_coverage(sequence_results):
    first = {}
    for result in sequence_results:
        for bin_name in result["coverage_bins"]:
            first.setdefault(bin_name, result["sequence"])
    return {
        "reached": len(first),
        "total": len(GOALS),
        "bins": [
            {"bin": key, "goal": goal, "reached": key in first, "first_sequence": first.get(key)}
            for key, goal in GOALS.items()
        ],
    }


def coverage_markdown(coverage):
    lines = [
        "# FIFO functional coverage",
        "",
        f"**{coverage['reached']}/{coverage['total']} bins reached.**",
        "",
        "| Goal | Reached | First sequence |",
        "| --- | --- | --- |",
    ]
    for row in coverage["bins"]:
        name = row["first_sequence"] or "—"
        name = name.replace("|", "\\|").replace("\n", " ").replace("\r", " ")
        lines.append(f"| {row['goal']} | {'Yes' if row['reached'] else 'No'} | {name} |")
    return "\n".join(lines) + "\n"


def run_sequences(
    sequences: tuple[Sequence, ...],
    output: Path,
    *,
    variant: str = "reference",
    random_seed: int | None = None,
    started_at: float | None = None,
):
    if started_at is None:
        started_at = perf_counter()
    if not sequences or any(not sequence.operations for sequence in sequences):
        raise ValueError("a simulation run needs one or more nonempty sequences")
    ensure_unique_names(sequences)
    output = prepare_output(output, variant)
    write_sequences(output / "inputs.json", sequences)
    return simulate(output, variant, len(sequences), random_seed, started_at)


def run_trial(
    plan: TrialPlan,
    output: Path,
    *,
    variant: str = "reference",
    supplied_seeds: tuple[Sequence, ...] = (),
):
    started_at = perf_counter()
    Trial(plan, supplied_seeds)  # Reject an invalid plan or supplied input before starting Icarus.
    output = prepare_output(output, variant)
    write_json(output / "trial-plan.json", asdict(plan))
    if supplied_seeds:
        write_sequences(output / "supplied-seeds.json", supplied_seeds)
    return simulate(output, variant, plan.count, plan.seed, started_at)


def prepare_output(output, variant):
    if variant not in VARIANTS:
        raise ValueError(f"unknown RTL variant: {variant}")
    output = output.resolve()
    output.mkdir(parents=True)
    return output


def simulate(output, variant, count, random_seed, started_at):
    build_dir = output / "build"
    runner = get_runner("icarus")
    runner.build(
        sources=[VARIANTS[variant]], hdl_toplevel="sfifo", parameters=RTL_PARAMETERS,
        build_dir=build_dir, timescale=("1ns", "1ps"), log_file=output / "build.log",
    )
    try:
        results_xml = runner.test(
            hdl_toplevel="sfifo", test_module="verification.cocotb_fifo",
            build_dir=build_dir, test_dir=ROOT, results_xml=str(output / "cocotb.xml"),
            extra_env={"SEEDRTL_RUN_DIR": str(output)}, log_file=output / "simulator.log",
            seed=0,
        )
    except SystemExit as error:
        raise RuntimeError(f"Icarus/cocotb exited with status {error.code}. See {output}") from error

    test_count, failed_tests = get_results(results_xml)
    simulation = json.loads((output / "simulation.json").read_text(encoding="utf-8"))
    sequence_results = simulation["sequence_results"]
    failures = simulation["checker_failures"]
    if test_count != 1 or failed_tests != bool(failures) or len(sequence_results) != count:
        raise RuntimeError(f"Unexpected cocotb result. See {output}")

    coverage = summarize_coverage(sequence_results)
    write_json(output / "coverage.json", coverage)
    (output / "coverage.md").write_text(coverage_markdown(coverage), encoding="utf-8")

    report = {
        "variant": variant,
        "simulator": "Icarus Verilog",
        "rtl_parameters": RTL_PARAMETERS,
        "clock_period_ns": CLOCK_PERIOD_NS,
        "random_seed": random_seed,
        "sequence_count": count,
        "operations_requested": sum(result["operations_requested"] for result in sequence_results),
        "operations_executed": sum(result["operations_executed"] for result in sequence_results),
        **simulation,
        "coverage": coverage,
        "cocotb_tests": test_count,
        "cocotb_failed_tests": failed_tests,
        "status": "fail" if failures else "pass",
        "overall_execution_seconds": round(perf_counter() - started_at, 6),
    }
    write_json(output / "summary.json", report)
    return report
