from collections import Counter
from random import Random

import pytest

from experiments.mutation import MUTATIONS, mutate
from experiments.trial import SeedPool, Trial, TrialPlan
from verification.coverage import GOALS
from verification.stimulus import Operation, Sequence, parse_operations

PARENT = (Operation("write", 0), Operation("read"), Operation("reset"), Operation("read_write", 255))
PASS = {"status": "pass", "coverage_bins": ["write_accepted"]}


@pytest.mark.parametrize("operator", MUTATIONS)
def test_each_mutator_changes_a_sequence_and_preserves_schema(operator):
    output, selected = mutate(PARENT, Random(23), 8, operator)
    assert selected == operator and output != PARENT
    assert (output, selected) == mutate(PARENT, Random(23), 8, operator)
    assert parse_operations([op.to_json() for op in output]) == output
    if operator == "insert":
        assert len(output) == len(PARENT) + 1
    elif operator == "delete":
        assert len(output) == len(PARENT) - 1
    elif operator == "reorder":
        assert Counter(output) == Counter(PARENT)


@pytest.mark.parametrize("parent,limit", [((Operation("read"),), 1), (PARENT, len(PARENT)), (PARENT, 8)])
def test_mutation_respects_size_limits(parent, limit):
    for seed in range(100):
        output, _ = mutate(parent, Random(seed), limit)
        assert 1 <= len(output) <= limit
        assert output != parent


def test_pool_retains_only_passing_sequences_with_new_bins():
    pool = SeedPool()
    first = Sequence("first", PARENT)
    second = Sequence("second", PARENT)
    assert not pool.retain(first, {"write_accepted"}, passed=False)
    assert pool.retain(first, {"write_accepted"}, passed=True) == {"write_accepted"}
    assert not pool.retain(second, {"write_accepted"}, passed=True)
    assert pool.retain(second, {"write_accepted", "read_accepted"}, passed=True) == {"read_accepted"}
    assert pool.sequences == [first, second]
    for index, goal in enumerate(GOALS):
        pool.retain(Sequence(f"goal-{index}", PARENT), {goal}, passed=True)
    assert len(pool.sequences) == len(GOALS)
    assert pool.covered == set(GOALS)


def test_online_trial_reproduces_candidates_and_uses_pool():
    def run():
        trial = Trial(TrialPlan("guided", 689, count=8, warmup=2))
        candidates = []
        for number in range(1, 9):
            candidate = trial.candidate(number)
            trial.observe(number, candidate, PASS)
            candidates.append(candidate)
        assert trial.first_hits["write_accepted"]["test"] == 1
        return candidates

    candidates = run()
    assert candidates == run()
    assert all(c.origin == "mutation" and c.parent == "case-001" for c in candidates[2:])
    assert all(c.sequence.name != c.parent for c in candidates)


def test_random_arm_shares_warmup_and_never_uses_a_pool():
    random = Trial(TrialPlan("random", 689, count=3, warmup=2))
    guided = Trial(TrialPlan("guided", 689, count=3, warmup=2))
    for number in (1, 2):
        a, b = random.candidate(number), guided.candidate(number)
        assert a == b
        random.observe(number, a, PASS)
        guided.observe(number, b, PASS)
    assert random.candidate(3).origin == "random"
    assert not random.pool.sequences


def test_failed_candidate_records_coverage_and_failure_but_not_corpus():
    trial = Trial(TrialPlan("guided", 691, count=2, warmup=1))
    candidate = trial.candidate(1)
    result = trial.observe(1, candidate, {"status": "fail", "coverage_bins": ["full_reached"]})
    assert result["coverage_after"] == 1 and result["pool_size"] == 0
    assert trial.first_failure["test"] == 1
    assert trial.candidate(2).origin == "random"


def test_supplied_seed_enters_and_feeds_the_same_pool():
    supplied = Sequence("llm-001", PARENT)
    trial = Trial(TrialPlan("guided", 689, count=2, warmup=1), (supplied,))
    first = trial.candidate(1)
    assert first.sequence == supplied
    trial.observe(1, first, PASS)
    assert trial.candidate(2).parent == supplied.name
