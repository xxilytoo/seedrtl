"""Run or replay SeedRTL Day 1 tests with Icarus Verilog."""

import argparse
import subprocess
from pathlib import Path
from time import perf_counter
from xml.etree.ElementTree import ParseError

from verification.runner import VARIANTS, run_sequences
from verification.stimulus import read_sequences

from .random_inputs import generate_campaign


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    replay = commands.add_parser("replay", help="simulate saved sequence files in the given order")
    replay.add_argument("inputs", nargs="+", type=Path)

    random = commands.add_parser("random", help="generate, save and simulate unguided random input")
    random.add_argument("--seed", type=int, required=True)
    random.add_argument("--count", type=int, required=True)
    random.add_argument("--length", type=int, required=True)

    for command in (replay, random):
        command.add_argument("--variant", choices=VARIANTS, default="reference")
        command.add_argument("--out", required=True, type=Path, help="new output directory")

    args = parser.parse_args()
    started_at = perf_counter()
    try:
        if args.command == "random":
            sequences = generate_campaign(args.seed, args.count, args.length)
            seed = args.seed
        else:
            sequences = tuple(sequence for path in args.inputs for sequence in read_sequences(path))
            seed = None
        report = run_sequences(
            sequences, args.out, variant=args.variant, random_seed=seed, started_at=started_at,
        )
    except (OSError, RuntimeError, ValueError, ParseError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"seedrtl: {error}\n")

    coverage = report["coverage"]
    print(
        f"{report['status'].upper()} {args.variant}: {report['sequence_count']} sequence(s), "
        f"{report['operations_executed']}/{report['operations_requested']} operations, "
        f"{coverage['reached']}/{coverage['total']} bins, "
        f"{report['simulation_time_ns']} ns simulated, "
        f"{report['overall_execution_seconds']:.3f} s elapsed, "
        f"{len(report['checker_failures'])} checker failure(s)"
    )
    for failure in report["checker_failures"]:
        for mismatch in failure["mismatches"]:
            print(
                f"  {failure['sequence']} index {failure['operation_index']} cycle {failure['cycle']}: "
                f"{mismatch['stage']} {mismatch['port']} expected {mismatch['expected']}, "
                f"actual {mismatch['actual']}. Replay {args.out / failure['replay_file']}"
            )
    print(f"Results in {args.out}")
    return int(bool(report["checker_failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
