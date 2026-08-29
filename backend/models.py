from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel


class Mandate(BaseModel):
    mandate_id: str
    user_id: str
    user_name: str
    bank: str
    amount: float
    subscription_id: str
    due_date: str                      # ISO date
    salary_credit_day: int              # 1-28, estimated day-of-month
    historical_success_days: List[int]  # days-of-month this bank/user combo succeeded before
    payer_reliability: float            # 0-1 latent "true" probability the synthetic payer will ever pay (for simulation only)


class RetryWindowScore(BaseModel):
    candidate_date: str
    score: float
    reasons: List[str]


class AttemptResult(BaseModel):
    attempt_number: int
    date: str
    outcome: str        # "success" | "failed"
    channel: str         # "baseline_same_day" | "predicted_window"
    razorpay_payment_id: Optional[str] = None


class OutreachResult(BaseModel):
    contact_number: int
    date: str
    channel: str          # "sms_hinglish" | "voice_hinglish"
    message: str
    response: str          # "promise_to_pay" | "partial_pay" | "no_response" | "opt_out"
    promised_date: Optional[str] = None
    promised_amount: Optional[float] = None
    cost_inr: float = 0.0


class MandateOutcome(BaseModel):
    mandate: Mandate
    baseline_attempt: AttemptResult
    predicted_attempts: List[AttemptResult]
    outreach: List[OutreachResult]
    final_status: str     # "recovered_by_predicted_retry" | "recovered_by_promise" |
                           # "recovered_partial" | "stopped_unresolved"
    stop_reason: Optional[str] = None
    amount_recovered: float = 0.0
    outreach_cost: float = 0.0


class BatchSummary(BaseModel):
    batch_size: int
    baseline_recovery_rate: float
    predictive_recovery_rate: float
    baseline_amount_recovered: float
    predictive_amount_recovered: float
    total_outreach_cost: float
    net_recovered_after_cost: float
    stopped_unresolved_count: int
    highlighted_correct_stop: Optional[str] = None
