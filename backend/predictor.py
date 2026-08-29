"""
Transparent, explainable scoring for candidate debit-retry dates.

Deliberately NOT a black-box ML model: the hackathon bar is "every money
action explainable, bounded and gated." A hand-tuned, weighted heuristic lets
every score come with a plain-English reason, logged to the audit trail.
Swapping this for a trained model later only requires keeping the same
`score_candidate_date(...) -> RetryWindowScore` interface.
"""
from datetime import date, timedelta
from typing import List

from backend import config
from backend.models import Mandate, RetryWindowScore


# --- Bank-level historical success-rate table -----------------------------
# Static synthetic priors standing in for "we'd learn this from real
# settlement data." Kept explicit and inspectable rather than hidden in a
# model file.
BANK_SUCCESS_RATE = {
    "HDFC": 0.82, "ICICI": 0.80, "SBI": 0.71, "Axis": 0.78,
    "Kotak": 0.76, "IDFC First": 0.74, "Yes Bank": 0.69, "PNB": 0.66,
}


def _weekday_score(d: date) -> float:
    # Weekday debits clear faster/more reliably than weekend ones in practice;
    # Monday is penalized slightly (payday-adjacent congestion at banks).
    weekday = d.weekday()  # 0=Mon .. 6=Sun
    if weekday in (5, 6):
        return 0.35
    if weekday == 0:
        return 0.75
    return 1.0


def _salary_proximity_score(candidate: date, salary_day: int) -> float:
    # Score peaks 1-4 days after salary credit, decays with distance.
    delta = candidate.day - salary_day
    if delta < 0:
        delta += 28  # wrap toward next cycle
    if 1 <= delta <= 4:
        return 1.0
    if delta == 0:
        return 0.7  # same-day debit risks racing the credit
    return max(0.1, 1.0 - 0.08 * abs(delta - 2))


def score_candidate_date(mandate: Mandate, candidate: date) -> RetryWindowScore:
    reasons = []

    salary_score = _salary_proximity_score(candidate, mandate.salary_credit_day)
    reasons.append(
        f"{candidate.day - mandate.salary_credit_day if candidate.day >= mandate.salary_credit_day else candidate.day - mandate.salary_credit_day + 28} "
        f"day(s) after estimated salary credit (day {mandate.salary_credit_day})"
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

    return RetryWindowScore(candidate_date=candidate.isoformat(), score=round(total, 3), reasons=reasons)


def best_retry_windows(mandate: Mandate, search_days: int = 10, top_n: int = None) -> List[RetryWindowScore]:
    """Score every candidate day in [due_date, due_date + search_days] and
    return them best-first. top_n defaults to MAX_DEBIT_RETRIES so callers get
    exactly the retry budget they're allowed to use."""
    top_n = top_n or config.MAX_DEBIT_RETRIES
    due = date.fromisoformat(mandate.due_date)
    candidates = [due + timedelta(days=i) for i in range(search_days + 1)]
    scored = [score_candidate_date(mandate, c) for c in candidates]
    scored.sort(key=lambda s: s.score, reverse=True)

    # enforce MIN_RETRY_GAP_DAYS between selected windows so we don't cluster
    # all retries on adjacent, correlated-outcome days
    selected: List[RetryWindowScore] = []
    for s in scored:
        d = date.fromisoformat(s.candidate_date)
        if all(abs((d - date.fromisoformat(x.candidate_date)).days) >= config.MIN_RETRY_GAP_DAYS for x in selected):
            selected.append(s)
        if len(selected) == top_n:
            break

    # keep chronological order for execution
    selected.sort(key=lambda s: s.candidate_date)
    return selected
