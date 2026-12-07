"""Generate one validated FIFO seed through a local llama.cpp chat endpoint."""

import argparse
import json
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from verification.runner import run_trial
from verification.stimulus import Sequence, parse_operations, read_sequences, write_json, write_sequences

from .trial import TrialPlan

MIN_LENGTH = 8
MAX_LENGTH = 16
TARGET_BINS = ("simultaneous_while_full", "write_burst_then_read_burst")
PROMPT = """Generate one test for a four-entry, eight-bit synchronous FIFO.
The test starts empty. Each object drives one rising clock edge.
Use {"op":"write","data":17} to write, {"op":"read"} to read,
{"op":"read_write","data":17} to request both on one edge, and {"op":"reset"} to clear the FIFO.
Data is an integer 0 to 255. Reads at empty and writes at full are ignored. If both enables
are asserted while full, only the read succeeds. While empty, only the write succeeds.
At intermediate occupancy both succeed.
Target these two coverage bins, which have not been exercised in this test:
- simultaneous_while_full: fill all four entries, then request read_write on the next edge.
- write_burst_then_read_burst: include two consecutive admitted standalone writes
  immediately followed by two consecutive admitted standalone reads.
Use at least two distinct data values. Return only a JSON object with one key, "operations",
whose value is a list of 8 to 16 operation objects. No markdown or explanations.
"""


def operation_schema(op_types, takes_data):
    fields = {"op": {"enum": op_types}}
    if takes_data:
        fields["data"] = {"type": "integer", "minimum": 0, "maximum": 255}
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "operations": {
            "type": "array", "minItems": MIN_LENGTH, "maxItems": MAX_LENGTH,
            "items": {"oneOf": [operation_schema(["read", "reset"], False),
                                operation_schema(["write", "read_write"], True)]},
        },
    },
    "required": ["operations"],
    "additionalProperties": False,
}


def validate_reply(content: str) -> Sequence:
    raw = json.loads(content)
    if not isinstance(raw, dict) or raw.keys() != {"operations"}:
        raise ValueError("expected a JSON object with one operations field")
    operations = parse_operations(raw["operations"])
    if not MIN_LENGTH <= len(operations) <= MAX_LENGTH:
        raise ValueError(f"expected {MIN_LENGTH} to {MAX_LENGTH} operations")
    return Sequence("llm-001", operations)


def request_seed(endpoint, model, output, seed):
    address = urlsplit(endpoint)
    if (address.scheme != "http" or address.hostname not in {"127.0.0.1", "localhost", "::1"}
            or address.username is not None or address.path != "/v1/chat/completions"
            or address.query or address.fragment):
        raise ValueError("use a loopback HTTP endpoint at /v1/chat/completions")

    output.mkdir(parents=True)
    (output / "prompt.txt").write_text(PROMPT, encoding="utf-8")
    request = {
        "model": model, "messages": [{"role": "user", "content": PROMPT}], "seed": seed,
        "temperature": 0, "max_tokens": 600, "stream": False,
        "response_format": {"type": "json_schema", "schema": RESPONSE_SCHEMA},
    }
    write_json(output / "request.json", request)
    metadata = {"requested_model": model, "endpoint": endpoint, "target_bins": TARGET_BINS}
    started = perf_counter()
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(Request(endpoint, data=json.dumps(request).encode(),
                                 headers={"Content-Type": "application/json"}), timeout=60) as response:
            result = json.load(response)
        metadata["response_seconds"] = perf_counter() - started
        write_json(output / "response.json", result)
        choice = result["choices"][0]
        metadata.update(
            model=result["model"], finish_reason=choice["finish_reason"], usage=result.get("usage"),
            provider_cost_usd=0,
        )
        content = choice["message"]["content"]
        (output / "response.txt").write_text(content, encoding="utf-8")
        sequence = validate_reply(content)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        metadata.setdefault("response_seconds", perf_counter() - started)
        metadata["accepted"] = False
        metadata["error"] = str(error)
        write_json(output / "validation.json", metadata)
        raise
    metadata.update(accepted=True, operations=len(sequence.operations))
    write_json(output / "validation.json", metadata)
    write_sequences(output / "generated.json", (sequence,))
    return sequence


def simulate_seed(sequence, output, seed):
    plan = TrialPlan("guided", seed, count=6, warmup=1)
    report = run_trial(plan, output, supplied_seeds=(sequence,))
    supplied = report["sequence_results"][0]
    demonstration = {
        "seed": sequence.name, "status": supplied["status"], "coverage_bins": supplied["coverage_bins"],
        "targets_reached": sorted(set(TARGET_BINS) & set(supplied["coverage_bins"])),
        "retained": bool(supplied["new_pool_bins"]),
        "descendants_executed": sum(row["parent"] == sequence.name for row in report["sequence_results"]),
        "trial_status": report["status"], "trial_coverage": report["coverage"]["reached"],
    }
    write_json(output / "llm-seed-result.json", demonstration)
    return demonstration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=689)
    saved_or_endpoint = parser.add_mutually_exclusive_group(required=True)
    saved_or_endpoint.add_argument("--endpoint", help="local /v1/chat/completions URL")
    saved_or_endpoint.add_argument("--replay", type=Path, help="saved generated.json to replay offline")
    parser.add_argument("--model", help="the local server model alias")
    args = parser.parse_args()

    if args.endpoint:
        if not args.model:
            parser.error("--model is required with --endpoint")
        sequence = request_seed(args.endpoint, args.model, args.out, args.seed)
        results = args.out / "rtl"
    else:
        sequence, = read_sequences(args.replay)
        sequence = validate_reply(json.dumps({"operations": [op.to_json() for op in sequence.operations]}))
        results = args.out
    result = simulate_seed(sequence, results, args.seed)
    print(json.dumps(result, indent=2))
    return int(result["trial_status"] != "pass" or not result["retained"])


if __name__ == "__main__":
    raise SystemExit(main())
