"""JSON validation and replay shared by every source of FIFO stimulus."""

import json
from dataclasses import dataclass
from pathlib import Path

from .config import MAX_DATA

OPS = frozenset({"read", "write", "read_write", "reset"})
DATA_OPS = frozenset({"write", "read_write"})


@dataclass(frozen=True)
class Operation:
    op: str
    data: int | None = None

    def __post_init__(self):
        if not isinstance(self.op, str) or self.op not in OPS:
            raise ValueError(f"invalid operation {self.op!r}")
        if self.op in DATA_OPS:
            if type(self.data) is not int or not 0 <= self.data <= MAX_DATA:
                raise ValueError(f"{self.op} data must be an integer in [0, {MAX_DATA}]")
        elif self.data is not None:
            raise ValueError(f"{self.op} does not take data")

    def to_json(self):
        if self.data is None:
            return {"op": self.op}
        return {"op": self.op, "data": self.data}


@dataclass(frozen=True)
class Sequence:
    name: str
    operations: tuple[Operation, ...]
    seed: int | None = None

    def to_json(self):
        return {
            "name": self.name,
            "seed": self.seed,
            "operations": [op.to_json() for op in self.operations],
        }


def parse_operations(raw: object) -> tuple[Operation, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("operations must be a nonempty JSON array")
    operations = []
    for index, item in enumerate(raw):
        try:
            if not isinstance(item, dict) or "op" not in item:
                raise ValueError("expected an object with an op field")
            operation = Operation(item["op"], item.get("data"))
            if item.keys() != operation.to_json().keys():
                raise ValueError(f"expected fields {', '.join(operation.to_json())}")
        except ValueError as error:
            raise ValueError(f"operation index {index}: {error}") from error
        operations.append(operation)
    return tuple(operations)


def read_sequences(path: Path) -> tuple[Sequence, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return (Sequence(path.stem, parse_operations(raw)),)
    if not isinstance(raw, dict) or raw.keys() != {"sequences"}:
        raise ValueError("expected an operation array or an object with a sequences array")
    if not isinstance(raw["sequences"], list) or not raw["sequences"]:
        raise ValueError("sequences must be a nonempty JSON array")

    sequences = []
    for record in raw["sequences"]:
        if not isinstance(record, dict) or record.keys() != {"name", "seed", "operations"}:
            raise ValueError("sequence records require name, seed, and operations")
        name, seed = record["name"], record["seed"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError("sequence name must be a nonempty string")
        if seed is not None and type(seed) is not int:
            raise ValueError(f"{name}: seed must be an integer or null")
        try:
            sequences.append(Sequence(name, parse_operations(record["operations"]), seed))
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
    ensure_unique_names(sequences)
    return tuple(sequences)


def ensure_unique_names(sequences):
    if len({sequence.name for sequence in sequences}) != len(sequences):
        raise ValueError("sequence names must be unique within a run")


def write_json(path: Path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_sequences(path: Path, sequences):
    write_json(path, {"sequences": [sequence.to_json() for sequence in sequences]})
