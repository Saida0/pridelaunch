import pytest

from app.services.readiness_service import ReadinessInput, calculate_readiness, can_go_live


def make(**overrides) -> ReadinessInput:
    base = dict(approved_datasets=6, required_datasets=6, uat_passed=45, uat_total=50,
                milestones_signed=3, milestones_due=4, open_critical_defects=0)
    base.update(overrides)
    return ReadinessInput(**base)


# Normal cases
def test_typical_project_scores_92():
    assert calculate_readiness(make()) == 92.0


def test_half_done_project():
    data = make(approved_datasets=3, uat_passed=25, milestones_signed=2, open_critical_defects=2)
    assert calculate_readiness(data) == 51.0


# Boundary cases
def test_everything_complete_scores_100():
    data = make(uat_passed=50, milestones_signed=4)
    assert calculate_readiness(data) == 100.0


def test_nothing_done_scores_zero():
    data = make(approved_datasets=0, uat_passed=0, milestones_signed=0, open_critical_defects=5)
    assert calculate_readiness(data) == 0.0


def test_empty_parts_count_as_complete():
    data = ReadinessInput(0, 0, 0, 0, 0, 0, 0)
    assert calculate_readiness(data) == 100.0


def test_more_than_cap_critical_defects_floor_at_zero():
    assert calculate_readiness(make(open_critical_defects=9)) == calculate_readiness(
        make(open_critical_defects=5))


@pytest.mark.parametrize("score, expected", [(84.9, False), (85.0, True), (85.1, True)])
def test_go_live_gate_at_85(score, expected):
    assert can_go_live(score) is expected


# Invalid inputs
def test_negative_count_rejected():
    with pytest.raises(ValueError, match="must not be negative"):
        calculate_readiness(make(uat_passed=-1))


def test_done_greater_than_total_rejected():
    with pytest.raises(ValueError, match="exceeds its total"):
        calculate_readiness(make(approved_datasets=7))
