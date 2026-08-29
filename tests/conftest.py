"""Shared test fixtures for mandate-intelligence-loop tests."""
import pytest
from datetime import date

from backend.models import (
    Mandate, AttemptResult, OutreachResult, MandateOutcome,
)


@pytest.fixture
def sample_mandate() -> Mandate:
    """A mid-reliability salaried payer for deterministic unit tests."""
    return Mandate(
        mandate_id="MND_TEST_001",
        user_id="USR_TEST_001",
        user_name="Test Sharma",
        bank="HDFC",
        amount=999.0,
        subscription_id="SUB_TEST_001",
        due_date="2026-08-01",
        salary_credit_day=1,
        historical_success_days=[1, 2, 3],
        payer_reliability=0.7,
    )


@pytest.fixture
def low_reliability_mandate() -> Mandate:
    """A near-zero reliability payer — should always end as stopped_unresolved."""
    return Mandate(
        mandate_id="MND_TEST_LOWREL",
        user_id="USR_TEST_002",
        user_name="Unreliable Gupta",
        bank="PNB",
        amount=499.0,
        subscription_id="SUB_TEST_002",
        due_date="2026-08-01",
        salary_credit_day=5,
        historical_success_days=[15, 22],
        payer_reliability=0.02,
    )


def make_outcome(
    mandate: Mandate,
    baseline_success: bool,
    final_status: str,
    amount_recovered: float = 0.0,
    outreach_cost: float = 0.0,
    stop_reason: str | None = None,
    outreach_count: int = 0,
) -> MandateOutcome:
    """Build a MandateOutcome with minimal boilerplate for metrics tests."""
    baseline = AttemptResult(
        attempt_number=1,
        date=mandate.due_date,
        outcome="success" if baseline_success else "failed",
        channel="baseline_same_day",
    )
    predicted = [AttemptResult(
        attempt_number=1,
        date=mandate.due_date,
        outcome="success" if final_status == "recovered_by_predicted_retry" else "failed",
        channel="predicted_window",
    )]
    outreach = [
        OutreachResult(
            contact_number=i + 1,
            date=mandate.due_date,
            channel="sms_hinglish",
            message="test",
            response="no_response",
            cost_inr=0.20,
        )
        for i in range(outreach_count)
    ]
    return MandateOutcome(
        mandate=mandate,
        baseline_attempt=baseline,
        predicted_attempts=predicted,
        outreach=outreach,
        final_status=final_status,
        stop_reason=stop_reason,
        amount_recovered=amount_recovered,
        outreach_cost=outreach_cost,
    )
