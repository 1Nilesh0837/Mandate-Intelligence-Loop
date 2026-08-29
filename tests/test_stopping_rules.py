"""Tests for backend/stopping_rules.py — every stop condition tested at its boundary."""
import pytest

from backend import config
from backend.stopping_rules import (
    debit_retry_budget_exhausted,
    outreach_budget_exhausted,
    should_stop_after_outreach,
    should_stop_after_broken_promise,
)


# ── debit_retry_budget_exhausted ─────────────────────────────────────────

def test_debit_budget_not_exhausted_below_max():
    """Below the limit → should NOT be exhausted."""
    for i in range(1, config.MAX_DEBIT_RETRIES):
        assert debit_retry_budget_exhausted(i) is False, f"attempt {i} should not exhaust budget"


def test_debit_budget_exhausted_at_max():
    """Exactly at the limit → SHOULD be exhausted (no off-by-one)."""
    assert debit_retry_budget_exhausted(config.MAX_DEBIT_RETRIES) is True


def test_debit_budget_exhausted_above_max():
    """Above the limit → obviously exhausted."""
    assert debit_retry_budget_exhausted(config.MAX_DEBIT_RETRIES + 1) is True


# ── outreach_budget_exhausted ────────────────────────────────────────────

def test_outreach_budget_not_exhausted_below_max():
    for i in range(1, config.MAX_OUTREACH_CONTACTS):
        assert outreach_budget_exhausted(i) is False


def test_outreach_budget_exhausted_at_max():
    assert outreach_budget_exhausted(config.MAX_OUTREACH_CONTACTS) is True


def test_outreach_budget_exhausted_above_max():
    assert outreach_budget_exhausted(config.MAX_OUTREACH_CONTACTS + 1) is True


# ── should_stop_after_outreach ───────────────────────────────────────────

def test_opt_out_triggers_immediate_hard_stop():
    """User opted out → hard stop regardless of contacts_made."""
    should_stop, reason = should_stop_after_outreach(contacts_made=1, last_response="opt_out")
    assert should_stop is True
    assert reason is not None
    assert "opt" in reason.lower()


def test_promise_to_pay_does_not_stop():
    should_stop, reason = should_stop_after_outreach(contacts_made=1, last_response="promise_to_pay")
    assert should_stop is False
    assert reason is None


def test_partial_pay_does_not_stop():
    should_stop, reason = should_stop_after_outreach(contacts_made=1, last_response="partial_pay")
    assert should_stop is False
    assert reason is None


def test_no_response_at_max_contacts_stops():
    """No response after exhausting all contacts → hard stop."""
    should_stop, reason = should_stop_after_outreach(
        contacts_made=config.MAX_OUTREACH_CONTACTS, last_response="no_response"
    )
    assert should_stop is True
    assert reason is not None


def test_no_response_below_max_does_not_stop():
    """No response but still have contacts left → don't stop yet."""
    should_stop, reason = should_stop_after_outreach(
        contacts_made=config.MAX_OUTREACH_CONTACTS - 1, last_response="no_response"
    )
    assert should_stop is False


# ── should_stop_after_broken_promise ─────────────────────────────────────

def test_one_broken_promise_continues():
    should_stop, reason = should_stop_after_broken_promise(broken_promise_count=1)
    assert should_stop is False


def test_two_broken_promises_stops():
    """Two consecutive broken promises → stop automated outreach."""
    should_stop, reason = should_stop_after_broken_promise(broken_promise_count=2)
    assert should_stop is True
    assert reason is not None
    assert "broken" in reason.lower()


def test_three_broken_promises_still_stops():
    should_stop, reason = should_stop_after_broken_promise(broken_promise_count=3)
    assert should_stop is True
