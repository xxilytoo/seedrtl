"""Run the same validator and RTL checker on a random, guided, and LLM seed."""

import argparse
import gzip
import json
from pathlib import Path
from random import Random

from verification.stimulus import write_json
from verification.study_inputs import MAX_LENGTH, mutate_uart, random_sequence, validate

from .final_study import ROOT, VARIANTS, run
from .mutation import mutate
from .study_model import VISIBLE, call_model, verify_endpoint


def recorded_seed(directory, dut):
    runs = json.loads((directory / "runs.json").read_text())
    fallback = None
    valid_coverage_free = None
    for run_info in runs:
        if run_info["dut"] != dut or run_info["variant"] != "reference":
            continue
        result = json.loads((directory / run_info["path"] / "result.json").read_text())
        for name in VISIBLE[dut]:
            hit = result["first_hits"].get(name)
            if hit and hit["origin"].startswith("llm_"):
                return hit["operations"], f"{run_info['path']} first hit of {name}"
        for event in result["useful"]:
            if event["origin"].startswith("llm_") and fallback is None:
                fallback = (event["operations"], str(run_info["path"]))
        if valid_coverage_free is None and result["model_calls"]:
            with gzip.open(directory / run_info["path"] / "tests.jsonl.gz", "rt", encoding="utf-8") as log:
                for line in log:
                    event = json.loads(line)
                    if (event["origin"].startswith("llm_") and event.get("within_budget", True)
                            and event["failure"] is None):
                        valid_coverage_free = (event["operations"], f"{run_info['path']} test {event['test']}")
                        break
    if fallback:
        return fallback
    if valid_coverage_free:
        return valid_coverage_free
    raise RuntimeError("no passing model output in the recorded study results")


def describe(operations):
    return " → ".join(op.op if op.data is None else f"{op.op}({op.data})" for op in operations)


def verify_case(design, label, operations, output):
    raw = [op.to_json() for op in operations]
    validated = validate(design, raw)
    print(f"{label} · {len(validated)} validated operations", flush=True)
    print(f"  {describe(validated)}", flush=True)
    (result,) = run({"dut": design, "variant": "reference", "sequences": [raw]}, output / label)
    if result["failure"]:
        raise RuntimeError(f"Reference RTL mismatch for {label}: {result['failure']}")
    print(f"  RTL and independent checker PASS · {len(result['bins'])} bins", flush=True)
    print(f"  {', '.join(result['bins'])}", flush=True)
    return set(result["bins"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--dut", choices=VARIANTS, default="fifo")
    parser.add_argument("--seed", type=int, default=689)
    parser.add_argument("--source", type=Path, default=ROOT / "results/final/main")
    parser.add_argument("--live", action="store_true", help="call the local model instead of using a saved reply")
    parser.add_argument("--config", type=Path, default=ROOT / "config/final_study.json")
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    rng = Random(args.seed)
    random = random_sequence(args.dut, rng, 16)
    random_bins = verify_case(args.dut, "random", random, args.out)
    assert random_bins  # A passing, coverage-adding input earns its place in an empty pool.
    if args.dut == "fifo":
        child, operator = mutate(random, rng, MAX_LENGTH)
    else:
        child, operator = mutate_uart(random, rng)
    print(f"Guided mutation · {operator} applied to the retained random input", flush=True)
    guided_bins = verify_case(args.dut, "guided", child, args.out)

    if args.live:
        config = json.loads(args.config.read_text())
        verify_endpoint(config["endpoint"])
        seeds, call = call_model(
            args.dut, VISIBLE[args.dut], config["model"], config["endpoint"],
            args.seed, 1, config["call_timeout"], set(),
        )
        write_json(args.out / "model-call.json", call)
        if not seeds:
            raise RuntimeError("the live model returned no valid seed; see model-call.json")
        supplied = seeds[0]
        provenance = f"Live model call · {call['total_seconds']:.3f} s"
    else:
        encoded, trace = recorded_seed(args.source, args.dut)
        supplied = validate(args.dut, encoded)
        provenance = f"Replay of a genuine model output · {trace}"
    print(provenance, flush=True)
    supplied_bins = verify_case(args.dut, "llm", supplied, args.out)
    print(f"LLM seed bins absent from these two comparison cases · "
          f"{', '.join(sorted(supplied_bins - random_bins - guided_bins)) or 'none'}", flush=True)


if __name__ == "__main__":
    main()
