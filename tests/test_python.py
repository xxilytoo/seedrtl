import json

import pytest

from experiments.random_inputs import generate_campaign, generate_sequence
from verification.coverage import Coverage
from verification.model import FifoModel
from verification.stimulus import Operation, parse_operations, read_sequences, write_sequences


def test_valid_schema():
    assert parse_operations(
        [{"op": "reset"}, {"op": "write", "data": 0}, {"op": "read_write", "data": 255}, {"op": "read"}]
    ) == (Operation("reset"), Operation("write", 0), Operation("read_write", 255), Operation("read"))


@pytest.mark.parametrize(
    "raw",
    [
        None, [], [{"op": "peek"}], [{"op": []}], [{"op": "write"}],
        [{"op": "write", "data": True}], [{"op": "write", "data": 3.0}],
        [{"op": "write", "data": -1}], [{"op": "read_write", "data": 256}],
        [{"op": "read", "data": None}], [{"op": "reset", "extra": 0}], ["read"],
    ],
)
def test_reject_invalid_operations(raw):
    with pytest.raises(ValueError, match="operations must be|operation index 0"):
        parse_operations(raw)


def test_random_generation_is_reproducible_and_varied():
    campaign = generate_campaign(689, 12, 48)
    assert campaign == generate_campaign(689, 12, 48)
    assert campaign != generate_campaign(690, 12, 48)
    assert len(campaign) == 12 and all(len(sequence.operations) == 48 for sequence in campaign)
    assert len({sequence.seed for sequence in campaign}) == 12
    operations = [op for sequence in campaign for op in sequence.operations]
    assert {op.op for op in operations} == {"write", "read", "read_write", "reset"}
    assert len({op.data for op in operations if op.data is not None}) > 100
    assert generate_sequence(campaign[0].seed, 48, campaign[0].name) == campaign[0]


@pytest.mark.parametrize("count,length", [(0, 1), (1, 0)])
def test_random_configuration_must_be_positive(count, length):
    with pytest.raises(ValueError, match="must be positive"):
        generate_campaign(689, count, length)


def test_serialization_and_replay(tmp_path):
    original = generate_campaign(689, 2, 8)
    path = tmp_path / "input.json"
    write_sequences(path, original)
    encoded = path.read_bytes()
    replay = read_sequences(path)
    assert replay == original
    write_sequences(path, replay)
    assert path.read_bytes() == encoded

    path.write_text(json.dumps([{"op": "read_write", "data": 11}]), encoding="utf-8")
    (sequence,) = read_sequences(path)
    assert sequence.name == "input"
    assert sequence.operations == (Operation("read_write", 11),)


def test_replay_rejects_duplicate_sequence_names(tmp_path):
    (sequence,) = generate_campaign(689, 1, 8)
    path = tmp_path / "input.json"
    write_sequences(path, (sequence, sequence))
    with pytest.raises(ValueError, match="sequence names must be unique"):
        read_sequences(path)


def test_model_order_and_empty_full_admission():
    fifo = FifoModel(depth=2)
    assert fifo.apply(Operation("read")).read is None
    first = fifo.apply(Operation("read_write", 0))
    assert first.read is None and first.wrote and first.after.head == 0
    both = fifo.apply(Operation("read_write", 40))
    assert both.read == 0 and both.wrote and both.after.head == 40
    assert fifo.apply(Operation("write", 60)).after.full
    assert not fifo.apply(Operation("write", 99)).wrote
    at_full = fifo.apply(Operation("read_write", 98))
    assert at_full.read == 40 and not at_full.wrote and at_full.after.head == 60
    assert fifo.apply(Operation("read")).read == 60
    assert fifo.state().empty


def test_model_reset_invalidates_all_words():
    fifo = FifoModel()
    fifo.apply(Operation("write", 123))
    reset = fifo.apply(Operation("reset"))
    assert reset.before.head == 123 and reset.after.empty
    assert reset.after.head is None and fifo.apply(Operation("read")).read is None


def test_coverage_tracks_unique_bins_and_bursts():
    tracker = Coverage()
    fifo = FifoModel(depth=2)

    def observe(*operations):
        for op in operations:
            tracker.observe(fifo.apply(op))

    observe(Operation("reset"), Operation("read"))
    assert tracker.bins == {"reset_while_empty", "read_while_empty"}

    observe(Operation("write", 1), Operation("write", 2), Operation("read"), Operation("read"))
    assert tracker.bins == {
        "reset_while_empty", "read_while_empty", "write_accepted", "read_accepted",
        "empty_to_nonempty", "nonempty_to_empty", "full_reached", "full_to_not_full",
        "write_burst_then_read_burst",
    }
    before = tracker.bins.copy()
    observe(Operation("read"), Operation("reset"))
    assert tracker.bins == before


def test_reset_breaks_burst_and_simultaneous_bins_follow_admission():
    tracker = Coverage()
    fifo = FifoModel(depth=2)
    for op in (
        Operation("write", 1), Operation("write", 2), Operation("reset"),
        Operation("read"), Operation("read"), Operation("read_write", 3),
        Operation("read_write", 4), Operation("write", 5), Operation("read_write", 6),
    ):
        tracker.observe(fifo.apply(op))

    assert "write_burst_then_read_burst" not in tracker.bins
    assert {
        "reset_with_data", "simultaneous_while_empty", "simultaneous_both_accepted",
        "simultaneous_while_full", "write_while_full",
    } <= tracker.bins
