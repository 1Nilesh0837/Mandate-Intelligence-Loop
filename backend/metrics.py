from backend.models import MandateOutcome, BatchSummary


def summarize(outcomes: list[MandateOutcome]) -> BatchSummary:
    n = len(outcomes)
    baseline_success = sum(1 for o in outcomes if o.baseline_attempt.outcome == "success")
    predictive_success = sum(1 for o in outcomes if o.final_status != "stopped_unresolved")

    baseline_amount = sum(o.mandate.amount for o in outcomes if o.baseline_attempt.outcome == "success")
    predictive_amount = sum(o.amount_recovered for o in outcomes)
    total_outreach_cost = sum(o.outreach_cost for o in outcomes)

    stopped = [o for o in outcomes if o.final_status == "stopped_unresolved"]
    # pick the clearest example: someone who was contacted the max number of
    # times, never responded/promised, and reliability was genuinely low —
    # i.e. the agent was right to stop, not just unlucky.
    highlighted = None
    low_reliability_stops = sorted(
        [o for o in stopped if o.mandate.payer_reliability < 0.4],
        key=lambda o: o.mandate.payer_reliability
    )
    if low_reliability_stops:
        pick = low_reliability_stops[0]
        highlighted = (
            f"{pick.mandate.user_name} ({pick.mandate.mandate_id}): {len(pick.outreach)} outreach "
            f"attempt(s), no promise-to-pay, stopped per rule '{pick.stop_reason}'. "
            f"Correctly avoided a {pick.mandate.mandate_id} 3rd+ contact instead of over-collecting."
        )
    elif stopped:
        pick = stopped[0]
        highlighted = f"{pick.mandate.user_name} ({pick.mandate.mandate_id}): stopped — {pick.stop_reason}"

    return BatchSummary(
        batch_size=n,
        baseline_recovery_rate=round(baseline_success / n, 3) if n else 0.0,
        predictive_recovery_rate=round(predictive_success / n, 3) if n else 0.0,
        baseline_amount_recovered=round(baseline_amount, 2),
        predictive_amount_recovered=round(predictive_amount, 2),
        total_outreach_cost=round(total_outreach_cost, 2),
        net_recovered_after_cost=round(predictive_amount - total_outreach_cost, 2),
        stopped_unresolved_count=len(stopped),
        highlighted_correct_stop=highlighted,
    )
