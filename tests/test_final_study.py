import json
from random import Random

import pytest

from experiments.study_model import parse_model_response, request_payload
from verification.model import FifoModel
from verification.study_fifo import FifoStudyCoverage
from verification.study_inputs import MAX_LENGTH, UartOp, mutate_uart, validate
from verification.study_uart import UartOracle


def test_uart_oracle_preserves_stalled_data_on_bad_stop_and_replaces_on_overrun():
    model = UartOracle()
    assert model.apply(UartOp("stall")) == ([], [], None)
    assert model.apply(UartOp("byte", 55)) == ([], [], 55)
    assert model.apply(UartOp("bad_stop", 8)) == ([], ["frame"], 55)
    assert model.apply(UartOp("byte", 31)) == ([], ["overrun"], 31)
    assert model.apply(UartOp("ready")) == ([31], [], None)


@pytest.mark.parametrize("json_op", [
    {"op": "stall", "data": 1}, {"op": "write", "data": 4}, {"op": "byte"},
    {"op": "byte", "data": 256}, {"op": "byte", "data": True},
])
def test_uart_adapter_rejects_unsupported_stimulus(json_op):
    with pytest.raises(ValueError):
        validate("uart", [json_op])


def test_uart_mutation_respects_schema_and_bounds():
    parent = (UartOp("byte", 2), UartOp("stall"), UartOp("bad_stop", 142))
    for seed in range(100):
        candidate, _ = mutate_uart(parent, Random(seed))
        assert candidate != parent and 1 <= len(candidate) <= MAX_LENGTH
        assert validate("uart", [op.to_json() for op in candidate]) == candidate


def test_model_validation_distinguishes_valid_invalid_and_duplicate_inputs():
    sample = [{"op": "write", "data": 4}, {"op": "read"}]
    duplicate = json.dumps({"sequences": [sample, sample, [{"op": "read", "data": 4}]]})
    (parsed,), decisions = parse_model_response("fifo", duplicate, 3, set())
    assert [entry["status"] for entry in decisions] == ["valid", "duplicate", "invalid"]
    assert parse_model_response("fifo", json.dumps({"sequences": [sample]}), 1, {parsed})[0] == []


def test_only_selected_goals_reach_feedback_prompt():
    request = request_payload("fifo", ("six_exchanges",), "Model", 42, 1)
    prompt = request["messages"][0]["content"]
    assert "six_exchanges" in prompt and "edge_values_after_full_reset" not in prompt
    assert request["seed"] == 42


def test_extended_fifo_reset_and_extreme_refill_are_temporal():
    model = FifoModel()
    coverage = FifoStudyCoverage()
    inputs = [
        *({"op": "write", "data": 99} for _ in range(4)),
        {"op": "reset"},
        *({"op": "write", "data": value} for value in (0, 255, 0, 255)),
    ]
    for operation in validate("fifo", inputs):
        coverage.observe(model.apply(operation))
    assert {"full_reset_refill", "edge_values_after_full_reset"} <= coverage.bins
    assert "fill_drain_refill" not in coverage.bins
