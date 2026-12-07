"""DUT-specific, validated operations for the final study."""

from dataclasses import dataclass
from random import Random

from .stimulus import DATA_OPS, Operation, parse_operations

MAX_LENGTH = 24
FIFO_WEIGHTS = dict(write=5, read=4, read_write=2, reset=1)
UART_DATA = frozenset({"byte", "bad_stop", "abort"})
UART_WEIGHTS = dict(byte=9, bad_stop=3, abort=2, stall=2, ready=2, reset=1, idle=1)


@dataclass(frozen=True)
class UartOp:
    op: str
    data: int | None = None

    def to_json(self):
        return {"op": self.op} if self.data is None else {"op": self.op, "data": self.data}


def validate(dut: str, raw: object) -> tuple:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_LENGTH:
        raise ValueError(f"expected an operation array containing 1–{MAX_LENGTH} items")
    if dut == "fifo":
        return parse_operations(raw)
    result = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or not isinstance(item.get("op"), str) or item["op"] not in UART_WEIGHTS:
            raise ValueError(f"operation {index}: unsupported UART operation")
        op = item["op"]
        fields = {"op", "data"} if op in UART_DATA else {"op"}
        if item.keys() != fields:
            raise ValueError(f"operation {index}: unexpected or missing fields")
        data = item.get("data")
        if op in UART_DATA and (type(data) is not int or not 0 <= data <= 255):
            raise ValueError(f"operation {index}: expected integer data in [0, 255]")
        result.append(UartOp(op, data))
    return tuple(result)


def new_operation(dut: str, op: str, rng: Random):
    factory, data_ops = (Operation, DATA_OPS) if dut == "fifo" else (UartOp, UART_DATA)
    return factory(op, rng.randrange(256) if op in data_ops else None)


def random_sequence(dut: str, rng: Random, length: int) -> tuple:
    weights = FIFO_WEIGHTS if dut == "fifo" else UART_WEIGHTS
    return tuple(new_operation(dut, op, rng) for op in rng.choices(tuple(weights), weights.values(), k=length))


def mutate_uart(parent: tuple, rng: Random) -> tuple[tuple, str]:
    operations = list(parent)
    writable = [i for i, op in enumerate(parent) if op.data is not None]
    operators = ["replace", "reset"]
    if len(parent) > 1:
        operators.append("delete")
    if len(parent) < MAX_LENGTH:
        operators.append("insert")
    if len(set(parent)) > 1:
        operators.append("reorder")
    if writable:
        operators.append("data")
    name = rng.choice(operators)
    index = rng.randrange(len(parent))
    if name == "replace":
        op = rng.choice([op for op in UART_WEIGHTS if op != parent[index].op])
        operations[index] = new_operation("uart", op, rng)
    elif name == "reset":
        operations[index] = UartOp("idle" if parent[index].op == "reset" else "reset")
    elif name == "delete":
        del operations[index]
    elif name == "insert":
        operations.insert(rng.randrange(len(parent) + 1), new_operation("uart", rng.choice(tuple(UART_WEIGHTS)), rng))
    elif name == "reorder":
        other = rng.choice([i for i in range(len(parent)) if parent[i] != parent[index]])
        operations[index], operations[other] = operations[other], operations[index]
    else:
        index = rng.choice(writable)
        op = parent[index]
        operations[index] = UartOp(op.op, (op.data + rng.randrange(1, 256)) % 256)
    return tuple(operations), name
