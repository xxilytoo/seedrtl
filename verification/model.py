"""Interface-level FIFO oracle based on a deque of valid words."""

from collections import deque
from dataclasses import dataclass

from .config import DEPTH
from .stimulus import DATA_OPS, Operation


@dataclass(frozen=True)
class State:
    occupancy: int
    depth: int
    head: int | None

    @property
    def empty(self):
        return self.occupancy == 0

    @property
    def full(self):
        return self.occupancy == self.depth

    def ports(self):
        return {
            "o_empty": int(self.empty),
            "o_full": int(self.full),
            "o_fill": self.occupancy,
            "o_data": self.head,
        }


@dataclass(frozen=True)
class Step:
    op: Operation
    before: State
    after: State
    read: int | None
    wrote: bool


class FifoModel:
    def __init__(self, depth: int = DEPTH):
        if depth < 1:
            raise ValueError("FIFO depth must be positive")
        self.depth = depth
        self.values: deque[int] = deque()

    def state(self) -> State:
        return State(len(self.values), self.depth, self.values[0] if self.values else None)

    def apply(self, operation: Operation) -> Step:
        before = self.state()
        read = None
        wrote = False
        if operation.op == "reset":
            self.values.clear()
        else:
            if operation.op in {"read", "read_write"} and not before.empty:
                read = self.values.popleft()
            # Both admissions use the pre-clock occupancy, even with both enables high.
            if operation.op in DATA_OPS and not before.full:
                assert operation.data is not None
                self.values.append(operation.data)
                wrote = True
        return Step(operation, before, self.state(), read, wrote)
