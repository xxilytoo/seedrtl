"""Functional bins attributed to clocked stimulus under the FIFO contract."""

from collections import deque

from .model import Step
from .stimulus import DATA_OPS

GOALS = {
    "write_accepted": "Successful write",
    "read_accepted": "Successful read",
    "empty_to_nonempty": "Empty to nonempty",
    "nonempty_to_empty": "Nonempty to empty",
    "full_reached": "Full reached",
    "full_to_not_full": "Full to not full",
    "read_while_empty": "Read attempt while empty",
    "write_while_full": "Write attempt while full",
    "reset_while_empty": "Explicit reset while empty",
    "reset_with_data": "Explicit reset while containing data",
    "write_burst_then_read_burst": "At least two accepted writes then two accepted reads",
    "simultaneous_both_accepted": "Simultaneous read and write, both accepted",
    "simultaneous_while_empty": "Simultaneous request while empty, write accepted",
    "simultaneous_while_full": "Simultaneous request while full, read accepted",
}


class Coverage:
    def __init__(self):
        self.bins: set[str] = set()
        self.recent: deque[str | None] = deque(maxlen=4)

    def observe(self, step: Step):
        before, after = step.before, step.after
        op = step.op.op
        read = step.read is not None
        if op == "write" and step.wrote:
            self.recent.append("write")
        elif op == "read" and read:
            self.recent.append("read")
        else:
            self.recent.append(None)

        hits = {
            "write_accepted": step.wrote,
            "read_accepted": read,
            "empty_to_nonempty": before.empty and not after.empty,
            "nonempty_to_empty": not before.empty and after.empty,
            "full_reached": not before.full and after.full,
            "full_to_not_full": before.full and not after.full,
            "read_while_empty": before.empty and op in {"read", "read_write"},
            "write_while_full": before.full and op in DATA_OPS,
            "reset_while_empty": op == "reset" and before.empty,
            "reset_with_data": op == "reset" and not before.empty,
            "write_burst_then_read_burst": tuple(self.recent) == ("write", "write", "read", "read"),
            "simultaneous_both_accepted": op == "read_write" and read and step.wrote,
            "simultaneous_while_empty": op == "read_write" and before.empty,
            "simultaneous_while_full": op == "read_write" and before.full,
        }
        self.bins.update(bin_name for bin_name, hit in hits.items() if hit)
