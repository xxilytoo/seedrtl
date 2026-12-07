"""Mutate validated FIFO sequences without accessing the DUT or checker."""

from random import Random

from verification.config import MAX_DATA
from verification.stimulus import DATA_OPS, Operation

MUTATIONS = ("data", "insert", "delete", "replace", "reorder", "reset")
OPERATIONS = ("read", "write", "read_write", "reset")


def random_operation(op: str, rng: Random) -> Operation:
    return Operation(op, rng.randrange(MAX_DATA + 1) if op in DATA_OPS else None)


def mutate(
    parent: tuple[Operation, ...], rng: Random, max_length: int, operator: str | None = None,
) -> tuple[tuple[Operation, ...], str]:
    if not 1 <= len(parent) <= max_length:
        raise ValueError("parent length must be within the mutation limit")

    operations = list(parent)
    data_positions = [index for index, operation in enumerate(parent) if operation.op in DATA_OPS]
    eligible = ["replace", "reset"]
    if data_positions:
        eligible.append("data")
    if len(parent) < max_length:
        eligible.append("insert")
    if len(parent) > 1:
        eligible.append("delete")
    if len(set(parent)) > 1:
        eligible.append("reorder")

    if operator is None:
        operator = rng.choice(eligible)
    elif operator not in eligible:
        raise ValueError(f"mutation {operator!r} is unavailable for this sequence")

    if operator == "data":
        index = rng.choice(data_positions)
        old = operations[index]
        assert old.data is not None
        data = (old.data + rng.randint(1, MAX_DATA)) % (MAX_DATA + 1)
        operations[index] = Operation(old.op, data)
    elif operator == "insert":
        operations.insert(rng.randrange(len(operations) + 1), random_operation(rng.choice(("read", "write")), rng))
    elif operator == "delete":
        del operations[rng.randrange(len(operations))]
    elif operator == "replace":
        index = rng.randrange(len(operations))
        other_types = tuple(op for op in OPERATIONS if op != operations[index].op)
        operations[index] = random_operation(rng.choice(other_types), rng)
    elif operator == "reorder":
        first = rng.randrange(len(operations))
        second = rng.choice([i for i, operation in enumerate(operations) if operation != operations[first]])
        operations[first], operations[second] = operations[second], operations[first]
    elif len(operations) < max_length and rng.randrange(2) == 0:
        operations.insert(rng.randrange(len(operations) + 1), Operation("reset"))
    else:
        index = rng.randrange(len(operations))
        operations[index] = Operation("read" if operations[index].op == "reset" else "reset")
    return tuple(operations), operator
