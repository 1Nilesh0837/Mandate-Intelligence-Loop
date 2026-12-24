"""
Transparent, explainable scoring for candidate debit-retry dates.

Deliberately NOT a black-box ML model: every score comes with plain-English
reasons logged verbatim to the immutable audit trail.
"""
import calendar
from datetime import date, timedelta
from typing import List

from backend import config
from backend.models import Mandate, RetryWindowScore


BANK_SUCCESS_RATE = {
    "HDFC": 0.82, "ICICI": 0.80, "SBI": 0.71, "Axis": 0.78,
    "Kotak": 0.76, "IDFC First": 0.74, "Yes Bank": 0.69, "PNB": 0.66,
}


def _weekday_score(d: date) -> float:
    weekday = d.weekday()  # 0=Mon .. 6=Sun
    if weekday in (5, 6):
        return 0.35
    if weekday == 0:
        return 0.75
    return 1.0


def _days_since_salary(candidate: date, salary_day: int) -> int:
    """Non-negative calendar days elapsed since the most recent salary credit day."""
    clamped_current_day = min(max(1, salary_day), calendar.monthrange(candidate.year, candidate.month)[1])
    current_cycle_salary = date(candidate.year, candidate.month, clamped_current_day)
    if candidate >= current_cycle_salary:
        return (candidate - current_cycle_salary).days

    prev_month_end = candidate.replace(day=1) - timedelta(days=1)
    clamped_prev_day = min(
        max(1, salary_day),
        calendar.monthrange(prev_month_end.year, prev_month_end.month)[1],
    )
    prev_cycle_salary = date(prev_month_end.year, prev_month_end.month, clamped_prev_day)
    return max(0, (candidate - prev_cycle_salary).days)


def _salary_proximity_score(candidate: date, salary_day: int) -> float:
    delta = _days_since_salary(candidate, salary_day)
    if 1 <= delta <= 4:
        return 1.0
    if delta == 0:
        return 0.7  # same-day debit risks racing the credit
    return max(0.1, 1.0 - 0.08 * abs(delta - 2))


def score_candidate_date(mandate: Mandate, candidate: date) -> RetryWindowScore:
    reasons = []

    days_after_salary = _days_since_salary(candidate, mandate.salary_credit_day)
    salary_score = _salary_proximity_score(candidate, mandate.salary_credit_day)
    reasons.append(
        f"{days_after_salary} day(s) after estimated salary credit (day {mandate.salary_credit_day})"
    )

    bank_rate = BANK_SUCCESS_RATE.get(mandate.bank, 0.70)
    hist_hits = sum(1 for d in mandate.historical_success_days if abs(d - candidate.day) <= 2)
    hist_boost = min(0.25, hist_hits * 0.08)
    bank_score = min(1.0, bank_rate + hist_boost)
    reasons.append(
        f"{mandate.bank} baseline success rate {bank_rate:.0%}"
        + (f", +{hist_boost:.0%} for {hist_hits} similar past success day(s)" if hist_hits else "")
    )

    wd_score = _weekday_score(candidate)
    reasons.append(f"{candidate.strftime('%A')} clearing pattern")

    total = (
        config.WEIGHT_SALARY_PROXIMITY * salary_score
        + config.WEIGHT_BANK_HISTORY * bank_score
        + config.WEIGHT_WEEKDAY * wd_score
    )
    bounded = max(0.0, min(1.0, round(total, 3)))

    return RetryWindowScore(candidate_date=candidate.isoformat(), score=bounded, reasons=reasons)


def best_retry_windows(mandate: Mandate, search_days: int = 10, top_n: int = None) -> List[RetryWindowScore]:
    """Score candidate days in [due_date, due_date + search_days] and return best-first
    with MIN_RETRY_GAP_DAYS separation, ordered chronologically for execution."""
    top_n = top_n or config.MAX_DEBIT_RETRIES
    due = date.fromisoformat(mandate.due_date)
    candidates = [due + timedelta(days=i) for i in range(search_days + 1)]
    scored = [score_candidate_date(mandate, c) for c in candidates]
    scored.sort(key=lambda s: s.score, reverse=True)

    selected: List[RetryWindowScore] = []
    for s in scored:
        d = date.fromisoformat(s.candidate_date)
        if all(abs((d - date.fromisoformat(x.candidate_date)).days) >= config.MIN_RETRY_GAP_DAYS for x in selected):
            selected.append(s)
        if len(selected) == top_n:
            break

    selected.sort(key=lambda s: s.candidate_date)
    return selected
