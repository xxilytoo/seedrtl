"""Drive real sfifo RTL and record the checker and coverage results."""

import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import ReadOnly, Timer
from cocotb.utils import get_sim_time

from .config import CLOCK_PERIOD_NS
from .coverage import Coverage
from .model import FifoModel
from .stimulus import DATA_OPS, Operation, read_sequences, write_json, write_sequences


def sample_ports(dut):
    ports = {}
    for name in ("o_empty", "o_full", "o_fill", "o_data"):
        value = getattr(dut, name).value
        try:
            ports[name] = int(value)
        except ValueError:
            ports[name] = str(value)
    return ports


async def clock_operation(dut, operation):
    dut.i_clk.value = 0
    dut.i_reset.value = int(operation.op == "reset")
    dut.i_wr.value = int(operation.op in DATA_OPS)
    dut.i_rd.value = int(operation.op in {"read", "read_write"})
    dut.i_data.value = operation.data if operation.data is not None else 0

    await Timer(CLOCK_PERIOD_NS // 2, unit="ns")
    before = sample_ports(dut)
    dut.i_clk.value = 1
    await ReadOnly()
    after = sample_ports(dut)
    await Timer(CLOCK_PERIOD_NS // 2, unit="ns")
    return before, after


def compare_ports(stage, expected, actual):
    return [
        {"stage": stage, "port": port, "expected": value, "actual": actual[port]}
        for port, value in expected.items()
        if value is not None and value != actual[port]
    ]


@cocotb.test()
async def check_fifo_sequences(dut):
    output = Path(os.environ["SEEDRTL_RUN_DIR"])
    plan_file = output / "trial-plan.json"
    trial = None
    if plan_file.exists():
        from experiments.trial import Trial, TrialPlan

        plan = TrialPlan(**json.loads(plan_file.read_text(encoding="utf-8")))
        supplied = output / "supplied-seeds.json"
        trial = Trial(plan, read_sequences(supplied) if supplied.exists() else ())
        sequences = []
        count = plan.count
    else:
        sequences = list(read_sequences(output / "inputs.json"))
        count = len(sequences)
    sequence_results = []
    failures = []
    cycle = 0

    with (output / "trace.jsonl").open("w", encoding="utf-8") as trace:
        for sequence_number in range(1, count + 1):
            if trial is None:
                sequence = sequences[sequence_number - 1]
            else:
                candidate = trial.candidate(sequence_number)
                sequence = candidate.sequence
                sequences.append(sequence)
            model = FifoModel()
            coverage = Coverage()
            executed = 0
            mismatch = None
            start_ns = int(get_sim_time(unit="ns"))

            # The unscored prologue starts each independent sequence with known control state.
            for index, operation in enumerate((Operation("reset"), *sequence.operations), start=-1):
                cycle += 1
                before, after = await clock_operation(dut, operation)
                step = model.apply(operation)
                expected_before = step.before.ports()
                expected_after = step.after.ports()
                errors = []
                if index >= 0:
                    executed += 1
                    coverage.observe(step)
                    errors = compare_ports("before_edge", expected_before, before)
                errors.extend(compare_ports("after_edge", expected_after, after))

                record = {
                    "sequence": sequence.name,
                    "seed": sequence.seed,
                    "operation_index": index if index >= 0 else None,
                    "cycle": cycle,
                    "rising_edge_ns": int(get_sim_time(unit="ns")) - CLOCK_PERIOD_NS // 2,
                    "operation": operation.to_json(),
                    "expected_read_data": step.read,
                    "expected_write_accepted": step.wrote,
                    "expected": {"before_edge": expected_before if index >= 0 else None,
                                 "after_edge": expected_after},
                    "actual": {"before_edge": before, "after_edge": after},
                }
                trace.write(json.dumps(record, separators=(",", ":")) + "\n")

                if errors:
                    replay_file = f"failure-{sequence_number:03d}.json"
                    write_sequences(output / replay_file, (sequence,))
                    mismatch = {
                        **record,
                        "mismatches": errors,
                        "replay_file": replay_file,
                        "test_sequence": sequence.to_json()["operations"],
                    }
                    failures.append(mismatch)
                    dut._log.error(
                        "%s, seed=%s, operation index %s, cycle %d: %s",
                        sequence.name, sequence.seed, record["operation_index"], cycle,
                        "; ".join(
                            f"{error['stage']} {error['port']} expected "
                            f"{error['expected']}, actual {error['actual']}"
                            for error in errors
                        ),
                    )
                    break

            result = {
                "sequence": sequence.name,
                "seed": sequence.seed,
                "operations_requested": len(sequence.operations),
                "operations_executed": executed,
                "simulation_time_ns": int(get_sim_time(unit="ns")) - start_ns,
                "coverage_bins": sorted(coverage.bins),
                "status": "fail" if mismatch else "pass",
            }
            if trial is not None:
                result.update(trial.observe(sequence_number, candidate, result))
            sequence_results.append(result)
            dut._log.info(
                "%s: %s (%d/%d operations, %d bins)", sequence.name,
                sequence_results[-1]["status"], executed, len(sequence.operations), len(coverage.bins),
            )

    simulation = {
        "sequence_results": sequence_results,
        "checker_failures": failures,
        "simulation_time_ns": int(get_sim_time(unit="ns")),
    }
    if trial is not None:
        write_sequences(output / "inputs.json", sequences)
        write_sequences(output / "corpus.json", trial.pool.sequences)
        simulation["trial"] = {
            "method": trial.plan.method,
            "first_hits": trial.first_hits,
            "first_failure": trial.first_failure,
            "retained_seeds": len(trial.pool.sequences),
            "trial_seconds": sequence_results[-1]["elapsed_seconds"],
        }
    write_json(output / "simulation.json", simulation)
    assert not failures, f"{len(failures)} FIFO sequence(s) had checker mismatches"
