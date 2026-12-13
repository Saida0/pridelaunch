"""Go-live readiness scoring for implementation projects (FR-16, BR-03)."""

from dataclasses import dataclass

GO_LIVE_MIN_SCORE = 85
CRITICAL_DEFECT_CAP = 5


@dataclass(frozen=True)
class ReadinessInput:
    approved_datasets: int
    required_datasets: int
    uat_passed: int
    uat_total: int
    milestones_signed: int
    milestones_due: int
    open_critical_defects: int


def calculate_readiness(data: ReadinessInput) -> float:
    _check_counts(data)
    migration = _ratio(data.approved_datasets, data.required_datasets)
    uat = _ratio(data.uat_passed, data.uat_total)
    milestones = _ratio(data.milestones_signed, data.milestones_due)
    defects = 1 - min(1, data.open_critical_defects / CRITICAL_DEFECT_CAP)
    return round(40 * migration + 30 * uat + 20 * milestones + 10 * defects, 1)


def can_go_live(score: float) -> bool:
    return score >= GO_LIVE_MIN_SCORE


def _ratio(done: int, total: int) -> float:
    return 1.0 if total == 0 else done / total


def _check_counts(d: ReadinessInput) -> None:
    for name, value in vars(d).items():
        if value < 0:
            raise ValueError(f"{name} must not be negative")
    pairs = [(d.approved_datasets, d.required_datasets), (d.uat_passed, d.uat_total),
             (d.milestones_signed, d.milestones_due)]
    if any(done > total for done, total in pairs):
        raise ValueError("a done count exceeds its total")
