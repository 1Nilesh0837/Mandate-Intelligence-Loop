"""Tests for backend/metrics.py — deterministic, hand-built fixtures, not random batches."""
import pytest

from backend.models import Mandate, MandateOutcome, BatchSummary
from backend.metrics import summarize
from tests.conftest import make_outcome


def _m(mandate_id: str, reliability: float = 0.7) -> Mandate:
    """Shorthand to create a Mandate with just the fields metrics cares about."""
    return Mandate(
        mandate_id=mandate_id,
        user_id="USR_X",
        user_name="Test User",
        bank="HDFC",
        amount=1000.0,
        subscription_id="SUB_X",
        due_date="2026-08-01",
        salary_credit_day=1,
        historical_success_days=[1, 2],
        payer_reliability=reliability,
    )


class TestBaselineRecoveryRate:
    def test_all_baseline_success(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=1000),
            make_outcome(_m("MND_B"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=1000),
        ]
        s = summarize(outcomes)
        assert s.baseline_recovery_rate == 1.0

    def test_no_baseline_success(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=False, final_status="stopped_unresolved", stop_reason="no promise"),
            make_outcome(_m("MND_B"), baseline_success=False, final_status="stopped_unresolved", stop_reason="no promise"),
        ]
        s = summarize(outcomes)
        assert s.baseline_recovery_rate == 0.0

    def test_partial_baseline(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=1000),
            make_outcome(_m("MND_B"), baseline_success=False, final_status="stopped_unresolved", stop_reason="no promise"),
            make_outcome(_m("MND_C"), baseline_success=False, final_status="recovered_by_promise", amount_recovered=1000),
            make_outcome(_m("MND_D"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=1000),
        ]
        s = summarize(outcomes)
        assert s.baseline_recovery_rate == 0.5  # 2 of 4


class TestPredictiveRecoveryRate:
    def test_all_recovered(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=False, final_status="recovered_by_predicted_retry", amount_recovered=1000),
            make_outcome(_m("MND_B"), baseline_success=False, final_status="recovered_by_promise", amount_recovered=1000),
        ]
        s = summarize(outcomes)
        assert s.predictive_recovery_rate == 1.0

    def test_all_stopped(self):
        outcomes = [
            make_outcome(_m("MND_A", reliability=0.1), baseline_success=False, final_status="stopped_unresolved", stop_reason="budget"),
            make_outcome(_m("MND_B", reliability=0.1), baseline_success=False, final_status="stopped_unresolved", stop_reason="budget"),
        ]
        s = summarize(outcomes)
        assert s.predictive_recovery_rate == 0.0

    def test_mixed(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=1000),
            make_outcome(_m("MND_B"), baseline_success=False, final_status="stopped_unresolved", stop_reason="budget"),
            make_outcome(_m("MND_C"), baseline_success=False, final_status="recovered_partial", amount_recovered=500),
        ]
        s = summarize(outcomes)
        # 2 out of 3 not stopped = 0.667
        assert abs(s.predictive_recovery_rate - 0.667) < 0.01


class TestAmounts:
    def test_amounts_sum_correctly(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=500),
            make_outcome(_m("MND_B"), baseline_success=False, final_status="recovered_by_promise", amount_recovered=300, outreach_cost=1.70),
        ]
        s = summarize(outcomes)
        assert s.baseline_amount_recovered == 1000.0  # mandate A baseline success → 1000 (mandate amount)
        assert s.predictive_amount_recovered == 800.0  # 500 + 300
        assert s.total_outreach_cost == 1.70
        assert s.net_recovered_after_cost == 800.0 - 1.70

    def test_empty_batch(self):
        s = summarize([])
        assert s.batch_size == 0
        assert s.baseline_recovery_rate == 0.0
        assert s.predictive_recovery_rate == 0.0


class TestHighlightedStop:
    def test_picks_lowest_reliability_stop(self):
        outcomes = [
            make_outcome(
                _m("MND_HIGH", reliability=0.3),
                baseline_success=False,
                final_status="stopped_unresolved",
                stop_reason="no promise",
                outreach_count=2,
            ),
            make_outcome(
                _m("MND_LOW", reliability=0.1),
                baseline_success=False,
                final_status="stopped_unresolved",
                stop_reason="no promise",
                outreach_count=2,
            ),
        ]
        s = summarize(outcomes)
        assert "MND_LOW" in s.highlighted_correct_stop

    def test_no_stops_means_no_highlight(self):
        outcomes = [
            make_outcome(_m("MND_A"), baseline_success=True, final_status="recovered_by_predicted_retry", amount_recovered=1000),
        ]
        s = summarize(outcomes)
        assert s.highlighted_correct_stop is None
