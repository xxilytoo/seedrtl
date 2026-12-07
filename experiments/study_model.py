"""Live local model calls, frozen hardware prompts, and shared input validation."""

import json
import os
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from verification.study_fifo import GOALS_FIFO, VISIBLE_FIFO
from verification.study_inputs import MAX_LENGTH, UART_DATA, UART_WEIGHTS, validate
from verification.study_uart import GOALS_UART, VISIBLE_UART
from verification.stimulus import DATA_OPS, OPS

PROMPT_VERSION = "seedrtl-final-v1"
INTERFACES = {
    "fifo": """Four-entry synchronous FIFO. Each object is one clock edge. Start empty.
Use write with 8-bit data, read, read_write with data, or reset. On read_write at full only
the read succeeds; at empty only the write succeeds; otherwise both succeed. Separate reads
or writes are ignored at their empty/full boundaries. Reset discards buffered data.""",
    "uart": """UART receiver, fixed 8N1 and 8 clocks per bit. Start ready with no buffered byte.
byte with 8-bit data sends a good frame. bad_stop with data sends a frame with a low stop bit.
abort with data sends part of a frame then resets the receiver. stall lowers output ready;
ready raises it, releasing any pending byte. idle adds a short gap; reset clears receive state.
A second good byte while stalled replaces the buffered byte and raises overrun. A bad_stop
signals a framing error while preserving any stalled byte.""",
}
GOALS_BY_DUT = {"fifo": GOALS_FIFO, "uart": GOALS_UART}
VISIBLE = {"fifo": VISIBLE_FIFO, "uart": VISIBLE_UART}


def shape(op_types, with_data):
    properties = {"op": {"enum": sorted(op_types)}}
    if with_data:
        properties["data"] = {"type": "integer", "minimum": 0, "maximum": 255}
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def request_payload(dut, targets, model, seed, count):
    ops, data_ops = (OPS, DATA_OPS) if dut == "fifo" else (set(UART_WEIGHTS), UART_DATA)
    pattern = {"oneOf": [shape(set(ops) - data_ops, False), shape(data_ops, True)]}
    sequence = {"type": "array", "items": pattern, "minItems": 1, "maxItems": MAX_LENGTH}
    schema = {
        "type": "object", "properties": {
            "sequences": {"type": "array", "minItems": 1, "maxItems": count, "items": sequence},
        }, "required": ["sequences"], "additionalProperties": False,
    }
    goals = "\n".join(f"- {goal}: {GOALS_BY_DUT[dut][goal]}" for goal in targets)
    prompt = (f"{INTERFACES[dut]}\n\nTesting goals still of interest:\n{goals}\n\n"
              f"Generate up to {count} distinct test sequences, around 8–14 operations each. "
              "Each test starts from reset. Combine goals when possible. Return only a JSON "
              'object {"sequences":[[{"op":"..."}]]}, with no additional fields or explanations.')
    return {
        "model": model, "messages": [{"role": "user", "content": prompt}], "seed": seed,
        "temperature": 0.2, "max_tokens": 630 if count > 1 else 380, "stream": False,
        "response_format": {"type": "json_schema", "schema": schema},
    }


def parse_model_response(dut, content, count, prior):
    decoded = json.loads(content)
    if (not isinstance(decoded, dict) or decoded.keys() != {"sequences"}
            or not isinstance(decoded["sequences"], list) or not 1 <= len(decoded["sequences"]) <= count):
        raise ValueError("expected one sequences array within the requested seed count")
    accepted = []
    decisions = []
    seen = set()
    for raw in decoded["sequences"]:
        try:
            parsed = validate(dut, raw)
            if parsed in prior or parsed in seen:
                decisions.append({"status": "duplicate", "operations": raw})
            else:
                accepted.append(parsed)
                seen.add(parsed)
                decisions.append({"status": "valid", "operations": raw})
        except ValueError as error:
            decisions.append({"status": "invalid", "operations": raw, "error": str(error)})
    return accepted, decisions


def verify_endpoint(endpoint):
    url = urlsplit(endpoint)
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.username is not None or url.path != "/v1/chat/completions" or url.query or url.fragment):
        raise ValueError("use a localhost HTTP chat completions endpoint")


def call_model(dut, targets, model, endpoint, seed, count, timeout, prior):
    started = perf_counter()
    payload = request_payload(dut, targets, model, seed, count)
    record = {"prompt_version": PROMPT_VERSION, "targets": targets, "request": payload, "decisions": []}
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("SEEDRTL_LOCAL_LLM_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    accepted = []
    started_request = perf_counter()
    try:
        req = Request(endpoint, data=json.dumps(payload).encode(), headers=headers)
        with build_opener(ProxyHandler({})).open(req, timeout=max(0.05, timeout - (perf_counter() - started))) as response:
            raw = json.load(response)
        record.update(response=raw, provider_charge_usd=0, inference_seconds=perf_counter() - started_request)
        accepted, decisions = parse_model_response(dut, raw["choices"][0]["message"]["content"], count, prior)
        record["decisions"] = decisions
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        record["error"] = str(error)
    record["total_seconds"] = perf_counter() - started
    return accepted, record
