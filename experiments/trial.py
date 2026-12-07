"""Online random or coverage-guided sequence generation for the FIFO harness."""

from dataclasses import dataclass
from random import Random
from time import perf_counter

from verification.coverage import GOALS
from verification.stimulus import Sequence, ensure_unique_names, parse_operations

from .mutation import mutate
from .random_inputs import generate_sequence


@dataclass(frozen=True)
class TrialPlan:
    method: str
    seed: int
    count: int = 64
    warmup: int = 12
    length: int = 16
    max_length: int = 24

    def __post_init__(self):
        if self.method not in ("random", "guided"):
            raise ValueError(f"unknown trial method: {self.method}")
        if not 1 <= self.warmup <= self.count:
            raise ValueError("warmup must be between one and the test budget")
        if not 1 <= self.length <= self.max_length:
            raise ValueError("initial length must be within the mutation limit")


class SeedPool:
    def __init__(self):
        self.covered: set[str] = set()
        self.sequences: list[Sequence] = []

    def retain(self, sequence: Sequence, coverage: set[str], *, passed: bool) -> set[str]:
        if coverage - GOALS.keys():
            raise ValueError("coverage contains an unknown bin")
        novel = coverage - self.covered
        if not passed or not novel:
            return set()
        self.covered.update(novel)
        self.sequences.append(sequence)
        return novel


@dataclass(frozen=True)
class Candidate:
    sequence: Sequence
    origin: str
    parent: str | None = None
    operator: str | None = None


class Trial:
    def __init__(self, plan: TrialPlan, supplied_seeds: tuple[Sequence, ...] = ()):
        if supplied_seeds and (plan.method != "guided" or len(supplied_seeds) > plan.warmup):
            raise ValueError("supplied seeds must fit in a guided trial's warmup")
        ensure_unique_names(supplied_seeds)
        if any(
            not 1 <= len(sequence.operations) <= plan.max_length or sequence.name.startswith("case-")
            for sequence in supplied_seeds
        ):
            raise ValueError("supplied seeds must fit the length limit and use a name other than case-NNN")
        self.plan = plan
        self.supplied_seeds = supplied_seeds
        self.rng = Random(plan.seed)
        self.pool = SeedPool()
        self.covered: set[str] = set()
        self.first_hits: dict[str, dict] = {}
        self.first_failure: dict | None = None
        self.started = perf_counter()

    def candidate(self, number: int) -> Candidate:
        seed = self.rng.getrandbits(64)
        name = f"case-{number:03d}"
        if number <= len(self.supplied_seeds):
            candidate = Candidate(self.supplied_seeds[number - 1], "supplied")
        elif number <= self.plan.warmup:
            candidate = Candidate(generate_sequence(seed, self.plan.length, name), "warmup")
        elif self.plan.method == "guided" and self.pool.sequences:
            rng = Random(seed)
            parent = rng.choice(self.pool.sequences)
            operations, operator = mutate(parent.operations, rng, self.plan.max_length)
            candidate = Candidate(Sequence(name, operations, seed), "mutation", parent.name, operator)
        else:
            candidate = Candidate(generate_sequence(seed, self.plan.length, name), "random")

        sequence = candidate.sequence
        parse_operations([op.to_json() for op in sequence.operations])
        return candidate

    def observe(self, number: int, candidate: Candidate, result: dict) -> dict:
        covered = set(result["coverage_bins"])
        passed = result["status"] == "pass"
        pool_bins = set()
        if self.plan.method == "guided":
            pool_bins = self.pool.retain(candidate.sequence, covered, passed=passed)
        novel = covered - self.covered
        self.covered.update(novel)
        elapsed = perf_counter() - self.started
        event = {"test": number, "sequence": candidate.sequence.name, "elapsed_seconds": elapsed}
        for bin_name in sorted(novel):
            self.first_hits[bin_name] = event
        if not passed and self.first_failure is None:
            self.first_failure = event

        return {
            "test": number, "origin": candidate.origin, "parent": candidate.parent,
            "mutation": candidate.operator, "elapsed_seconds": elapsed,
            "new_bins": sorted(novel), "coverage_after": len(self.covered),
            "new_pool_bins": sorted(pool_bins), "pool_size": len(self.pool.sequences),
        }
