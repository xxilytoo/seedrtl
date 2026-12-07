"""Frame-level UART receive oracle and cocotb adapter."""

from dataclasses import dataclass

from cocotb.triggers import ReadOnly, Timer

from .study_inputs import UartOp

GOALS_UART = {
    "receive": "Receive a correctly framed byte.",
    "consecutive_frames": "Receive two consecutive good frames with ready asserted.",
    "frame_error": "Receive a frame with a low stop bit.",
    "overrun": "Receive a good frame while an earlier byte is buffered and ready is low.",
    "abort_busy": "Assert reset during a partially transmitted frame.",
    "recover_bad_stop": "Receive a good frame immediately after a bad stop bit.",
    "recover_abort": "Receive a good frame immediately after aborting a partial frame.",
    "stall_then_ready": "Release backpressure with a byte pending.",
    "overrun_then_ready": "While stalled, receive two bytes and then accept the replacement byte.",
    "stall_bad_overrun_drain": "Stall, send a good byte, send a bad stop frame, send a good byte, then release ready.",
    "bad_abort_consecutive": "Send a bad stop frame, abort a frame, then receive two consecutive good frames.",
    "alternating_bit_burst": "Receive the three consecutive bytes 0x55, 0xAA, and 0x55 with ready asserted.",
}
VISIBLE_UART = ("overrun_then_ready", "stall_bad_overrun_drain", "bad_abort_consecutive")


@dataclass
class UartOracle:
    ready: bool = True
    pending: int | None = None

    def apply(self, operation):
        """Expected AXI transfers, error pulses, and pending output at the operation boundary."""
        received = []
        errors = []
        if operation.op == "stall":
            self.ready = False
        elif operation.op == "ready":
            self.ready = True
            if self.pending is not None:
                received.append(self.pending)
                self.pending = None
        elif operation.op in ("reset", "abort"):
            self.pending = None
        elif operation.op == "bad_stop":
            errors.append("frame")
        elif operation.op == "byte":
            if self.ready:
                received.append(operation.data)
            else:
                if self.pending is not None:
                    errors.append("overrun")
                self.pending = operation.data
        return received, errors, self.pending


class UartDriver:
    def __init__(self, dut):
        self.dut = dut
        self.ready = 1
        self.cycles = 0
        dut.clk.value = 0
        dut.rst.value = 0
        dut.rxd.value = 1
        dut.prescale.value = 1
        dut.m_axis_tready.value = self.ready

    async def execute(self, op):
        got, errors = [], []
        busy_seen = False

        async def drive(bit, clocks, reset=False):
            nonlocal busy_seen
            self.dut.rxd.value = bit
            self.dut.rst.value = int(reset)
            self.dut.m_axis_tready.value = self.ready
            for _ in range(clocks):
                self.dut.clk.value = 0
                await Timer(5, unit="ns")
                if not reset and self.ready and int(self.dut.m_axis_tvalid.value):
                    got.append(int(self.dut.m_axis_tdata.value))
                self.dut.clk.value = 1
                await ReadOnly()
                if int(self.dut.frame_error.value):
                    errors.append("frame")
                if int(self.dut.overrun_error.value):
                    errors.append("overrun")
                busy_seen |= bool(self.dut.busy.value)
                self.cycles += 1
                await Timer(5, unit="ns")

        if op.op in ("byte", "bad_stop", "abort"):
            await drive(0, 8)
            for bit in range(3 if op.op == "abort" else 8):
                await drive((op.data >> bit) & 1, 8)
            if op.op == "abort":
                await drive(1, 2, reset=True)
                await drive(1, 10)
            elif op.op == "bad_stop":
                await drive(0, 6)
                await drive(1, 12)
            else:
                await drive(1, 8)
        elif op.op == "reset":
            await drive(1, 2, reset=True)
            await drive(1, 2)
        else:
            if op.op in ("stall", "ready"):
                self.ready = int(op.op == "ready")
            await drive(1, 8)

        pending = int(self.dut.m_axis_tdata.value) if int(self.dut.m_axis_tvalid.value) else None
        return got, errors, pending, busy_seen


def cover_uart(history, bins, op, observed, before):
    received, errors, _, busy = observed
    past = [previous.op for previous, _ in history[-4:]]
    history.append((op, bool(received)))
    if received and op.op == "byte":
        bins.add("receive")
        if len(history) > 1 and history[-2][0].op == "byte" and history[-2][1]:
            bins.add("consecutive_frames")
        if past[-1:] == ["bad_stop"]:
            bins.add("recover_bad_stop")
        if past[-1:] == ["abort"]:
            bins.add("recover_abort")
        if past[-3:] == ["bad_stop", "abort", "byte"] and history[-2][1]:
            bins.add("bad_abort_consecutive")
        if len(history) >= 3 and all(x.op == "byte" and accepted for x, accepted in history[-3:]):
            if [x.data for x, _ in history[-3:]] == [85, 170, 85]:
                bins.add("alternating_bit_burst")
    if "frame" in errors:
        bins.add("frame_error")
    if "overrun" in errors:
        bins.add("overrun")
    if op.op == "abort" and busy:
        bins.add("abort_busy")
    if op.op == "ready" and received and before is not None:
        bins.add("stall_then_ready")
        if past[-3:] == ["stall", "byte", "byte"]:
            bins.add("overrun_then_ready")
        if past == ["stall", "byte", "bad_stop", "byte"]:
            bins.add("stall_bad_overrun_drain")


async def run_uart_case(dut, operations):
    oracle = UartOracle()
    driver = UartDriver(dut)
    bins = set()
    history = []
    for index, op in enumerate((UartOp("reset"), *operations), start=-1):
        before = oracle.pending
        expected = oracle.apply(op)
        got = await driver.execute(op)
        if got[:3] != expected or (op.op in ("byte", "bad_stop", "abort") and not got[3]):
            return bins, {
                "operation_index": index, "cycle": driver.cycles,
                "expected": {"received": expected[0], "errors": expected[1], "pending": expected[2]},
                "actual": {"received": got[0], "errors": got[1], "pending": got[2], "busy_seen": got[3]},
            }
        if index >= 0:
            cover_uart(history, bins, op, got, before)
    return bins, None
