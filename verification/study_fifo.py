"""FIFO final-study checker and multistep coverage over the Day 1 model."""

from .cocotb_fifo import clock_operation, compare_ports
from .coverage import Coverage, GOALS
from .model import FifoModel
from .stimulus import Operation

EXTENDED = {
    "full_reset_refill": "Fill to four, reset while full, then perform four consecutive standalone writes.",
    "blocked_write_drain": "Attempt a standalone write at full, then drain with four consecutive standalone reads.",
    "six_exchanges": "Perform six consecutive read_write operations, each accepting both requests.",
    "fill_drain_refill": "Starting empty, perform four standalone writes, four standalone reads, then four standalone writes.",
    "edge_values_after_full_reset": "Reset while full, then write 0, 255, 0, and 255 on consecutive edges.",
}
GOALS_FIFO = {**GOALS, **EXTENDED}
VISIBLE_FIFO = tuple(EXTENDED)[:-1]


class FifoStudyCoverage:
    def __init__(self):
        self.basic = Coverage()
        self.history = []
        self.extended: set[str] = set()

    def observe(self, step):
        self.basic.observe(step)
        self.history.append(step)
        tail = self.history[-12:]
        ops = [s.op.op for s in tail]

        if ops[-5:] == ["reset", *["write"] * 4] and tail[-5].before.full:
            self.extended.add("full_reset_refill")
            if [s.op.data for s in tail[-4:]] == [0, 255, 0, 255]:
                self.extended.add("edge_values_after_full_reset")
        if ops[-5:] == ["write", *["read"] * 4] and tail[-5].before.full:
            self.extended.add("blocked_write_drain")
        if ops[-6:] == ["read_write"] * 6 and all(s.wrote and s.read is not None for s in tail[-6:]):
            self.extended.add("six_exchanges")
        if ops == [*["write"] * 4, *["read"] * 4, *["write"] * 4] and tail[0].before.empty:
            self.extended.add("fill_drain_refill")

    @property
    def bins(self):
        return self.basic.bins | self.extended


async def run_fifo_case(dut, operations):
    model = FifoModel()
    coverage = FifoStudyCoverage()
    for index, operation in enumerate((Operation("reset"), *operations), start=-1):
        before, after = await clock_operation(dut, operation)
        step = model.apply(operation)
        errors = compare_ports("after_edge", step.after.ports(), after)
        if index >= 0:
            errors += compare_ports("before_edge", step.before.ports(), before)
        if errors:
            return coverage.bins, {"operation_index": index, "errors": errors, "after_edge": after}
        if index >= 0:
            coverage.observe(step)
    return coverage.bins, None
