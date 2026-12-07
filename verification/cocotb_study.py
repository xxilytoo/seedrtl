"""Execute the final live trials and save compact per-test evidence."""

import gzip
import json
import os
from collections import deque
from pathlib import Path
from random import Random
from time import perf_counter

import cocotb

from experiments.mutation import mutate
from experiments.study_model import GOALS_BY_DUT, VISIBLE, call_model

from .stimulus import write_json
from .study_fifo import run_fifo_case
from .study_inputs import MAX_LENGTH, mutate_uart, random_sequence, validate
from .study_uart import run_uart_case

EXECUTE = {"fifo": run_fifo_case, "uart": run_uart_case}


async def replay(dut, plan, output):
    design = plan["dut"]
    reports = []
    for raw in plan["sequences"]:
        operations = validate(design, raw)
        bins, failure = await EXECUTE[design](dut, operations)
        reports.append({"operations": raw, "bins": sorted(bins), "failure": failure})
    write_json(output / "replay.json", reports)


async def measure(dut, plan, output):
    design, arm = plan["dut"], plan["arm"]
    started = perf_counter()
    deadline = started + plan["budget_seconds"]
    seed_stream = Random(plan["seed"])
    pool, union, passing_bins, seen = [], set(), set(), set()
    first_hits, calls, useful, first_failure = {}, [], [], None
    llm_pending = deque()
    feedback_attempted = False
    last_visible_change = started
    executed = 0
    out_of_budget = 0

    def generate(targets, stage, count):
        prompts, call = call_model(
            design, targets, plan["model"], plan["endpoint"], plan["seed"], count,
            min(plan["call_timeout"], deadline - perf_counter()), seen,
        )
        call["stage"] = stage
        call["completed_seconds"] = perf_counter() - started
        calls.append(call)
        llm_pending.extend((sequence, stage) for sequence in prompts)

    if arm in ("initial", "feedback"):
        generate(VISIBLE[design], "llm_initial", plan["llm_initial_seeds"])
        last_visible_change = perf_counter()

    with gzip.open(output / "tests.jsonl.gz", "wt", encoding="utf-8", compresslevel=1) as raw_log:
        while perf_counter() < deadline:
            missing = tuple(goal for goal in VISIBLE[design] if goal not in union)
            if (arm == "feedback" and not feedback_attempted and executed >= plan["warmup"] and missing
                    and perf_counter() - last_visible_change >= plan["stall_seconds"]
                    and deadline - perf_counter() >= plan["feedback_min_remaining"]):
                feedback_attempted = True
                generate(missing, "llm_feedback", 1)
                if perf_counter() >= deadline:
                    break

            rng = Random(seed_stream.getrandbits(64))
            origin, parent, mutation = "random", None, None
            if llm_pending:
                operations, origin = llm_pending.popleft()
                if operations in seen:
                    continue
            elif arm != "random" and executed >= plan["warmup"] and pool:
                parent, basis = rng.choice(pool)
                if design == "fifo":
                    operations, mutation = mutate(basis, rng, MAX_LENGTH)
                else:
                    operations, mutation = mutate_uart(basis, rng)
                origin = "mutation"
            else:
                operations = random_sequence(design, rng, plan["length"])
                if executed < plan["warmup"]:
                    origin = "warmup"

            encoded = [op.to_json() for op in operations]
            operations = validate(design, encoded)
            seen.add(operations)
            bins, failure = await EXECUTE[design](dut, operations)
            number = executed + 1
            event = {
                "test": number, "origin": origin, "parent": parent, "mutation": mutation,
                "operations": encoded, "bins": sorted(bins), "failure": failure,
            }
            elapsed = perf_counter() - started
            event["seconds"] = elapsed
            if elapsed > plan["budget_seconds"]:
                event["within_budget"] = False
                raw_log.write(json.dumps(event, separators=(",", ":")) + "\n")
                out_of_budget += 1
                break

            executed += 1
            novel = bins - union
            union.update(novel)
            if novel.intersection(VISIBLE[design]):
                last_visible_change = perf_counter()
            for name in sorted(novel):
                first_hits[name] = event
            pool_bins = bins - passing_bins
            if arm != "random" and not failure and pool_bins:
                pool.append((number, operations))
                passing_bins.update(pool_bins)
                useful.append(event)
            if failure and first_failure is None:
                first_failure = event
            event["coverage_after"] = len(union)
            raw_log.write(json.dumps(event, separators=(",", ":")) + "\n")
            if failure:
                break  # Stop at the first detection, including an unexpected reference failure.

    report = {
        "elapsed_seconds": perf_counter() - started, "tests": executed, "over_budget_tests": out_of_budget,
        "bins": sorted(union), "coverage_total": len(GOALS_BY_DUT[design]), "first_hits": first_hits,
        "first_failure": first_failure, "retained": len(useful), "useful": useful, "model_calls": calls,
    }
    write_json(output / "result.json", report)


@cocotb.test()
async def final_study(dut):
    path = Path(os.environ["SEEDRTL_STUDY_DIR"])
    plan = json.loads((path / "plan.json").read_text(encoding="utf-8"))
    if "sequences" in plan:
        await replay(dut, plan, path)
    else:
        await measure(dut, plan, path)
