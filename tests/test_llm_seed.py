import json

import pytest

from experiments.llm_seed import validate_reply
from verification.stimulus import Operation


def test_llm_envelope_converts_to_fifo_sequence():
    sequence = validate_reply(json.dumps({"operations": [{"op": "read"}] * 8}))
    assert sequence.name == "llm-001" and sequence.operations == (Operation("read"),) * 8


@pytest.mark.parametrize("content", [
    "not JSON",
    "[]",
    '{"operations":[],"note":"extra"}',
    '{"operations":[{"op":"read"}]}',
    json.dumps({"operations": [{"op": "read"}] * 17}),
    json.dumps({"operations": [{"op": "peek"}] * 8}),
    json.dumps({"operations": [{"op": "write", "data": 256}] * 8}),
    json.dumps({"operations": [{"op": "write", "data": True}] * 8}),
])
def test_llm_validation_rejects_bad_json_operations_values_and_length(content):
    with pytest.raises(ValueError):
        validate_reply(content)
