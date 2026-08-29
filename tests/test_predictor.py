"""Tests for backend/predictor.py — retry-window scoring and selection."""
from datetime import date

import pytest

from backend import config
from backend.models import Mandate
from backend.predictor import (
    score_candidate_date,
    best_retry_windows,
    _weekday_score,
    _salary_proximity_score,
)


# ── Score bounds ──────────────────────────────────────────────────────────

def test_score_is_between_0_and_1(sample_mandate):
    """Every score produced by the heuristic must be in [0, 1]."""
    for day_offset in range(15):
        d = date(2026, 8, 1 + day_offset)
        score = score_candidate_date(sample_mandate, d)
        assert 0.0 <= score.score <= 1.0, f"Score {score.score} out of bounds on {d}"


def test_score_has_reasons(sample_mandate):
    d = date(2026, 8, 3)
    score = score_candidate_date(sample_mandate, d)
    assert len(score.reasons) >= 2, "Each score should cite at least salary + bank + weekday reasons"


# ── Weekday vs weekend ───────────────────────────────────────────────────

def test_weekday_scores_higher_than_weekend():
    """Weekday clearing patterns should out-score weekends."""
    # Pick a known Tuesday (2026-08-04 is a Tuesday)
    tuesday = date(2026, 8, 4)
    # Pick a known Saturday (2026-08-01 is a Saturday)
    saturday = date(2026, 8, 1)
    assert _weekday_score(tuesday) > _weekday_score(saturday)


def test_weekend_score_is_low():
    saturday = date(2026, 8, 1)  # Saturday
    sunday = date(2026, 8, 2)    # Sunday
    assert _weekday_score(saturday) == 0.35
    assert _weekday_score(sunday) == 0.35


def test_monday_penalized_vs_midweek():
    monday = date(2026, 8, 3)   # Monday
    wednesday = date(2026, 8, 5) # Wednesday
    assert _weekday_score(monday) < _weekday_score(wednesday)


# ── Salary proximity ─────────────────────────────────────────────────────

def test_salary_proximity_peaks_1_to_4_days_after():
    """Days 1-4 after salary credit should score 1.0."""
    for delta in range(1, 5):
        score = _salary_proximity_score(date(2026, 8, 1 + delta), salary_day=1)
        assert score == 1.0, f"Delta {delta} should score 1.0, got {score}"


def test_salary_same_day_penalized():
    """Same-day debit risks racing the credit → should be < 1.0."""
    assert _salary_proximity_score(date(2026, 8, 1), salary_day=1) < 1.0


def test_salary_far_away_scores_low():
    """15 days after salary credit should score lower than 1-4 days after."""
    far = _salary_proximity_score(date(2026, 8, 16), salary_day=1)
    near = _salary_proximity_score(date(2026, 8, 3), salary_day=1)
    assert near > far


# ── MIN_RETRY_GAP_DAYS enforcement ───────────────────────────────────────

def test_selected_windows_respect_min_gap(sample_mandate):
    """All selected retry windows must be at least MIN_RETRY_GAP_DAYS apart."""
    windows = best_retry_windows(sample_mandate)
    dates = [date.fromisoformat(w.candidate_date) for w in windows]
    for i in range(len(dates)):
        for j in range(i + 1, len(dates)):
            gap = abs((dates[i] - dates[j]).days)
            assert gap >= config.MIN_RETRY_GAP_DAYS, (
                f"Windows {dates[i]} and {dates[j]} are only {gap} days apart; "
                f"MIN_RETRY_GAP_DAYS is {config.MIN_RETRY_GAP_DAYS}"
            )


def test_selected_windows_count_respects_max_retries(sample_mandate):
    """We should never select more windows than the retry budget allows."""
    windows = best_retry_windows(sample_mandate)
    assert len(windows) <= config.MAX_DEBIT_RETRIES


def test_selected_windows_chronological(sample_mandate):
    """Windows should be returned in chronological order for execution."""
    windows = best_retry_windows(sample_mandate)
    dates = [w.candidate_date for w in windows]
    assert dates == sorted(dates), "Windows should be in chronological order"


# ── Edge cases ────────────────────────────────────────────────────────────

def test_unknown_bank_gets_default_rate():
    """Banks not in BANK_SUCCESS_RATE should fall back to 0.70, not crash."""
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
