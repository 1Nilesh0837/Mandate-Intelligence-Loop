"""
Drives a single mandate through: baseline attempt (for comparison) ->
predicted-window retries -> bounded Hinglish outreach -> promise-to-pay
tracking -> compliant stop.

Every branch calls backend.audit.log(...) with a plain-English reason.
"""
import random
import zlib
from datetime import date, timedelta

from backend import audit, config, stopping_rules
from backend.models import Mandate, AttemptResult, OutreachResult, MandateOutcome
from backend.predictor import best_retry_windows
from backend.razorpay_client import MockRazorpayClient, get_client

HINGLISH_TEMPLATES = {
    1: "Hi {name}, aapka payment of Rs.{amount} {bank} se process nahi ho paya. "
       "Hum ise {date} ko dobara try karenge — agar koi issue hai to reply karke bataiye.",
    2: "{name} ji, aapka {sub} subscription ka payment abhi tak pending hai. "
       "Kya aap ek chhoti si tareekh de sakte hain jab tak payment ho jayega? "
       "Reply 'PROMISE <date>' ya call back par baat karein.",
}


def _is_debit_success(result: dict, client) -> bool:
    if isinstance(client, MockRazorpayClient):
        return result.get("status") == "captured"
    return result.get("status") != "failed" and result.get("error_code") is None


def _run_baseline(mandate: Mandate, client) -> AttemptResult:
    """What would have happened with naive same-day-only retry — the comparison baseline."""
    due = date.fromisoformat(mandate.due_date)
    result = client.attempt_debit(mandate, due, window_score=None)
    outcome = "success" if _is_debit_success(result, client) else "failed"

    audit.log(
        mandate.mandate_id,
        "baseline",
        "attempt_debit",
        f"naive same-day retry on due date {due.isoformat()}",
        amount=mandate.amount,
        extra={"result": result},
    )

    return AttemptResult(
        attempt_number=1,
        date=due.isoformat(),
        outcome=outcome,
        channel="baseline_same_day",
        razorpay_payment_id=result.get("id"),
    )


def _run_predicted_retries(mandate: Mandate, client) -> list[AttemptResult]:
    windows = best_retry_windows(mandate)
    audit.log(
        mandate.mandate_id,
        "predict",
        "select_retry_windows",
        f"scored {config.MAX_DEBIT_RETRIES} candidate windows within retry budget; "
        f"selected {[w.candidate_date for w in windows]}",
        extra={"windows": [w.model_dump() for w in windows]},
    )

    attempts = []
    for i, w in enumerate(windows, start=1):
        d = date.fromisoformat(w.candidate_date)
        result = client.attempt_debit(mandate, d, window_score=w.score)
        outcome = "success" if _is_debit_success(result, client) else "failed"

        audit.log(
            mandate.mandate_id,
            "prevent",
            "attempt_debit",
            f"attempt {i}/{len(windows)} on {d.isoformat()} (score {w.score}): " + "; ".join(w.reasons),
            amount=mandate.amount,
            extra={"result": result},
        )

        attempts.append(
            AttemptResult(
                attempt_number=i,
                date=d.isoformat(),
                outcome=outcome,
                channel="predicted_window",
                razorpay_payment_id=result.get("id"),
            )
        )
        if outcome == "success":
            break
        if stopping_rules.debit_retry_budget_exhausted(i):
            audit.log(
                mandate.mandate_id,
                "prevent",
                "stop_debit_retries",
                f"reached max debit retries ({config.MAX_DEBIT_RETRIES}) without success",
            )
            break
    return attempts


def _simulate_payer_response(mandate: Mandate, contact_number: int) -> str:
    """Deterministic simulation across processes (uses CRC32 rather than salted hash())."""
    seed = zlib.crc32(mandate.mandate_id.encode("utf-8")) + contact_number
    rng = random.Random(seed)
    r = mandate.payer_reliability
    roll = rng.random()
    if roll < r * 0.6:
        return "promise_to_pay"
    elif roll < r * 0.75:
        return "partial_pay"
    elif roll < r * 0.75 + (1 - r) * 0.15:
        return "opt_out"
    return "no_response"


def _run_outreach(mandate: Mandate, client) -> tuple[list[OutreachResult], str, str | None]:
    """Returns (outreach_list, final_status, stop_reason)."""
    outreach: list[OutreachResult] = []
    today = date.today()

    for contact_number in range(1, config.MAX_OUTREACH_CONTACTS + 1):
        channel = "sms_hinglish" if contact_number == 1 else "voice_hinglish"
        template = HINGLISH_TEMPLATES[min(contact_number, 2)]
        message = template.format(
            name=mandate.user_name.split()[0],
            amount=mandate.amount,
            bank=mandate.bank,
            date=(today + timedelta(days=2)).isoformat(),
            sub=mandate.subscription_id,
        )

        client.send_outreach(mandate, channel, message)
        response = _simulate_payer_response(mandate, contact_number)
        cost = config.COST_PER_SMS if channel == "sms_hinglish" else config.COST_PER_VOICE_CALL

        promised_date = (today + timedelta(days=3)).isoformat() if response == "promise_to_pay" else None
        promised_amount = (
            mandate.amount
            if response == "promise_to_pay"
            else (round(mandate.amount * 0.5, 2) if response == "partial_pay" else None)
        )

        result = OutreachResult(
            contact_number=contact_number,
            date=today.isoformat(),
            channel=channel,
            message=message,
            response=response,
            promised_date=promised_date,
            promised_amount=promised_amount,
            cost_inr=cost,
        )
        outreach.append(result)

        audit.log(
            mandate.mandate_id,
            "recover",
            f"outreach_contact_{contact_number}",
            f"sent {channel} nudge, payer response: {response}"
            + (f", promised {promised_date}" if promised_date else ""),
            amount=promised_amount,
            extra={"cost_inr": cost},
        )

        if response in ("promise_to_pay", "partial_pay"):
            status = "recovered_by_promise" if response == "promise_to_pay" else "recovered_partial"
            audit.log(
                mandate.mandate_id,
                "track",
                "promise_logged",
                f"promise-to-pay ledger updated: {response} for {promised_date or 'n/a'}",
            )
            return outreach, status, None

        should_stop, reason = stopping_rules.should_stop_after_outreach(contact_number, response)
        if should_stop:
            audit.log(mandate.mandate_id, "track", "hard_stop", reason)
            return outreach, "stopped_unresolved", reason

    reason = "exhausted outreach budget with no response"
    audit.log(mandate.mandate_id, "track", "hard_stop", reason)
    return outreach, "stopped_unresolved", reason


def run_mandate(mandate: Mandate, client=None) -> MandateOutcome:
    active_client = client if client is not None else get_client()

    audit.log(
        mandate.mandate_id,
        "detect",
        "mandate_due",
        f"mandate {mandate.mandate_id} for {mandate.user_name} due {mandate.due_date}, "
        f"amount Rs.{mandate.amount}",
    )

    baseline = _run_baseline(mandate, active_client)
    predicted_attempts = _run_predicted_retries(mandate, active_client)

    if predicted_attempts and predicted_attempts[-1].outcome == "success":
        audit.log(
            mandate.mandate_id,
            "track",
            "resolved",
            "recovered via predicted retry window — no outreach needed",
        )
        return MandateOutcome(
            mandate=mandate,
            baseline_attempt=baseline,
            predicted_attempts=predicted_attempts,
            outreach=[],
            final_status="recovered_by_predicted_retry",
            amount_recovered=mandate.amount,
            outreach_cost=0.0,
        )

    outreach, status, stop_reason = _run_outreach(mandate, active_client)
    outreach_cost = sum(o.cost_inr for o in outreach)
    if status == "recovered_by_promise":
        amount_recovered = mandate.amount
    elif status == "recovered_partial":
        amount_recovered = next((o.promised_amount for o in outreach if o.promised_amount), 0.0)
    else:
        amount_recovered = 0.0

    return MandateOutcome(
        mandate=mandate,
        baseline_attempt=baseline,
        predicted_attempts=predicted_attempts,
        outreach=outreach,
        final_status=status,
        stop_reason=stop_reason,
        amount_recovered=amount_recovered,
        outreach_cost=outreach_cost,
    )
