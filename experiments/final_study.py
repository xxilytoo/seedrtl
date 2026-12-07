"""Run the frozen wall-clock study or replay saved real RTL tests."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from subprocess import check_output
from time import perf_counter

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

from verification.config import RTL_PARAMETERS
from verification.stimulus import write_json
from verification.study_inputs import MAX_LENGTH, validate

from .study_model import verify_endpoint

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = {
    "fifo": ("sfifo", RTL_PARAMETERS, "rtl/reference/sfifo.v", "rtl/faults/sfifo_early_full.v"),
    "uart": ("uart_rx", {"DATA_WIDTH": 8}, "rtl/reference/uart/uart_rx.v", "rtl/faults/uart/uart_rx_no_frame_error.v"),
}
ARMS = ("random", "guided", "initial", "feedback")


def run(plan, output):
    output = output.resolve()
    output.mkdir(parents=True)
    write_json(output / "plan.json", plan)
    top, parameters, reference, variant = VARIANTS[plan["dut"]]
    path = reference if plan["variant"] == "reference" else variant
    runner = get_runner("icarus")
    started = perf_counter()
    runner.build(
        sources=[ROOT / path], hdl_toplevel=top, parameters=parameters,
        build_dir=output / "build", timescale=("1ns", "1ps"), log_file=output / "build.log",
    )
    xml = runner.test(
        hdl_toplevel=top, test_module="verification.cocotb_study", build_dir=output / "build",
        test_dir=ROOT, results_xml=str(output / "cocotb.xml"), seed=0,
        extra_env={"SEEDRTL_STUDY_DIR": str(output)}, log_file=output / "simulator.log",
    )
    if get_results(xml) != (1, 0):
        raise RuntimeError(f"cocotb failed. See {output / 'simulator.log'}")
    if "sequences" in plan:
        return json.loads((output / "replay.json").read_text())
    data = json.loads((output / "result.json").read_text())
    data["host_elapsed_seconds"] = perf_counter() - started
    write_json(output / "result.json", data)
    return data


def execute_study(config, output, subset):
    if (not config["duts"] or set(config["duts"]) - VARIANTS.keys() or not config["seeds"]
            or not config["arms"] or set(config["arms"]) - set(ARMS)):
        raise ValueError("choose known DUTs and arms and at least one seed")
    if not 1 <= config["length"] <= MAX_LENGTH or config["warmup"] < config["llm_initial_seeds"] or config["budget_seconds"] <= 0:
        raise ValueError("invalid study length, warmup, or wall budget")
    verify_endpoint(config["endpoint"])
    output.mkdir(parents=True)
    write_json(output / "manifest.json", {
        "configuration": config, "variant_subset": subset, "maximum_operations": MAX_LENGTH,
        "started_local": datetime.now().astimezone().isoformat(),
        "commit": check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
    })
    rows = []
    for dut in config["duts"]:
        for variant in ("reference", "fault") if subset == "both" else (subset,):
            for index, seed in enumerate(config["seeds"]):
                arms = config["arms"][index % len(config["arms"]):] + config["arms"][:index % len(config["arms"])]
                for arm in arms:
                    plan = {**config, "dut": dut, "variant": variant, "arm": arm, "seed": seed}
                    run_path = Path(dut) / variant / f"{seed}-{arm}"
                    data = run(plan, output / run_path)
                    print(f"{dut:4} {variant:9} {seed} {arm:8} {data['tests']:5} tests "
                          f"{len(data['bins']):2}/{data['coverage_total']} bins "
                          f"{len(data['model_calls'])} calls fault={bool(data['first_failure'])}", flush=True)
                    rows.append({"dut": dut, "variant": variant, "seed": seed, "arm": arm, "path": str(run_path)})
                    write_json(output / "runs.json", rows)
                    if variant == "reference" and data["first_failure"]:
                        raise RuntimeError(f"Reference checker mismatch in {run_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    study = commands.add_parser("run")
    study.add_argument("--config", type=Path, default=ROOT / "config/final_study.json")
    study.add_argument("--out", type=Path, required=True)
    study.add_argument("--dut", choices=VARIANTS)
    study.add_argument("--variant", choices=("both", "reference", "fault"), default="both")
    study.add_argument("--seed", type=int, action="append")
    study.add_argument("--budget", type=float)
    replay_cmd = commands.add_parser("replay")
    replay_cmd.add_argument("--dut", required=True, choices=VARIANTS)
    replay_cmd.add_argument("--variant", choices=("reference", "fault"), default="reference")
    replay_cmd.add_argument("--input", type=Path, required=True)
    replay_cmd.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        config = json.loads(args.config.read_text())
        if args.dut:
            config["duts"] = [args.dut]
        if args.seed:
            config["seeds"] = args.seed
        if args.budget is not None:
            config["budget_seconds"] = args.budget
        execute_study(config, args.out, args.variant)
        return 0

    raw = json.loads(args.input.read_text())
    cases = raw["sequences"] if isinstance(raw, dict) else [raw]
    for case in cases:
        validate(args.dut, case)
    report = run({"dut": args.dut, "variant": args.variant, "sequences": cases}, args.out)
    print(json.dumps([{"bins": row["bins"], "failure": row["failure"]} for row in report], indent=2))
    return int(any(row["failure"] for row in report))


if __name__ == "__main__":
    raise SystemExit(main())
