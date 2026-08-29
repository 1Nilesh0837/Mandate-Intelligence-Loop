"""
Every rule that can HALT an automated money action or outreach attempt lives
here, in one file, so a reviewer can audit "when does this agent stop" in one
place rather than hunting through orchestration logic.
"""
from backend import config


def debit_retry_budget_exhausted(attempts_made: int) -> bool:
    return attempts_made >= config.MAX_DEBIT_RETRIES


def outreach_budget_exhausted(contacts_made: int) -> bool:
    return contacts_made >= config.MAX_OUTREACH_CONTACTS


def should_stop_after_outreach(contacts_made: int, last_response: str) -> tuple[bool, str | None]:
    """Returns (should_stop, reason). Called after each outreach attempt."""
    if last_response == "opt_out":
        return True, "user explicitly opted out of further contact — hard stop, no exceptions"

    if last_response in ("promise_to_pay", "partial_pay"):
        return False, None  # let the promise-tracking step decide next

    if outreach_budget_exhausted(contacts_made):
        return True, f"reached max outreach contacts ({config.MAX_OUTREACH_CONTACTS}) with no promise — stopping, flagged for manual review"

    return False, None


def should_stop_after_broken_promise(broken_promise_count: int) -> tuple[bool, str | None]:
    if broken_promise_count >= 2:
        return True, "two consecutive broken promises-to-pay — stopping automated outreach, escalating to manual collections"
    return False, None
