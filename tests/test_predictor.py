"""Tests for backend/predictor.py — retry-window scoring and selection."""
from datetime import date

from backend import config
from backend.models import Mandate
from backend.predictor import (
    score_candidate_date,
    best_retry_windows,
    _weekday_score,
    _salary_proximity_score,
    _days_since_salary,
)


def test_score_is_between_0_and_1(sample_mandate):
    """Every score produced by the heuristic must be in [0, 1]."""
    for day_offset in range(15):
        d = date(2026, 8, 1 + day_offset)
        score = score_candidate_date(sample_mandate, d)
        assert 0.0 <= score.score <= 1.0, f"Score {score.score} out of bounds on {d}"


def test_score_has_reasons(sample_mandate):
    d = date(2026, 8, 3)
    score = score_candidate_date(sample_mandate, d)
    assert len(score.reasons) >= 2


def test_weekday_scores_higher_than_weekend():
    tuesday = date(2026, 8, 4)
    saturday = date(2026, 8, 1)
    assert _weekday_score(tuesday) > _weekday_score(saturday)


def test_weekend_score_is_low():
    saturday = date(2026, 8, 1)
    sunday = date(2026, 8, 2)
    assert _weekday_score(saturday) == 0.35
    assert _weekday_score(sunday) == 0.35


def test_monday_penalized_vs_midweek():
    monday = date(2026, 8, 3)
    wednesday = date(2026, 8, 5)
    assert _weekday_score(monday) < _weekday_score(wednesday)


def test_salary_proximity_peaks_1_to_4_days_after():
    for delta in range(1, 5):
        score = _salary_proximity_score(date(2026, 8, 1 + delta), salary_day=1)
        assert score == 1.0


def test_salary_same_day_penalized():
    assert _salary_proximity_score(date(2026, 8, 1), salary_day=1) < 1.0


def test_salary_far_away_scores_low():
    far = _salary_proximity_score(date(2026, 8, 16), salary_day=1)
    near = _salary_proximity_score(date(2026, 8, 3), salary_day=1)
    assert near > far


def test_salary_day_30_across_february_never_negative():
    """Day-30 salary credit across Feb (28 days) must produce positive elapsed days."""
    march_1 = date(2026, 3, 1)
    assert _days_since_salary(march_1, salary_day=30) == 1
    m = Mandate(
        mandate_id="MND_SAL30",
        user_id="USR_X",
        user_name="Test User",
        bank="HDFC",
        amount=500.0,
        subscription_id="SUB_X",
        due_date="2026-03-01",
        salary_credit_day=30,
        historical_success_days=[1, 2],
        payer_reliability=0.7,
    )
    score = score_candidate_date(m, march_1)
    assert not score.reasons[0].startswith("-")


def test_selected_windows_respect_min_gap(sample_mandate):
    windows = best_retry_windows(sample_mandate)
    dates = [date.fromisoformat(w.candidate_date) for w in windows]
    for i in range(len(dates)):
        for j in range(i + 1, len(dates)):
            gap = abs((dates[i] - dates[j]).days)
            assert gap >= config.MIN_RETRY_GAP_DAYS


def test_selected_windows_count_respects_max_retries(sample_mandate):
    windows = best_retry_windows(sample_mandate)
    assert len(windows) <= config.MAX_DEBIT_RETRIES


def test_selected_windows_chronological(sample_mandate):
    windows = best_retry_windows(sample_mandate)
    dates = [w.candidate_date for w in windows]
    assert dates == sorted(dates)


def test_unknown_bank_gets_default_rate():
    m = Mandate(
        mandate_id="MND_UNKNOWN_BANK",
        user_id="USR_X",
        user_name="Test User",
        bank="Unknown Cooperative Bank",
        amount=500.0,
        subscription_id="SUB_X",
        due_date="2026-08-01",
        salary_credit_day=1,
        historical_success_days=[],
        payer_reliability=0.5,
    )
    score = score_candidate_date(m, date(2026, 8, 3))
    assert 0.0 <= score.score <= 1.0
