"""Unguided random FIFO stimulus with one local PRNG per sequence."""

import random

from verification.config import MAX_DATA
from verification.stimulus import DATA_OPS, Operation, Sequence


def generate_sequence(seed: int, length: int, name: str = "random") -> Sequence:
    if length < 1:
        raise ValueError("sequence length must be positive")
    rng = random.Random(seed)
    operations = []
    for op in rng.choices(("write", "read", "read_write", "reset"), (5, 4, 2, 1), k=length):
        data = rng.randrange(MAX_DATA + 1) if op in DATA_OPS else None
        operations.append(Operation(op, data))
    return Sequence(name, tuple(operations), seed)


def generate_campaign(seed: int, count: int, length: int) -> tuple[Sequence, ...]:
    if count < 1:
        raise ValueError("sequence count must be positive")
    seeds = random.Random(seed)
    return tuple(
        generate_sequence(seeds.getrandbits(64), length, f"random-{index:03d}")
        for index in range(1, count + 1)
    )
