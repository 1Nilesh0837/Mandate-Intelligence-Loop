"""
Standalone CLI: generates the synthetic batch, runs the full detect->predict
->prevent->recover->track loop on every mandate, and prints an honest
scorecard. No server needed — good for a quick terminal demo or CI check.

Usage:
    python scripts/run_batch.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import audit
from backend.audit import batch_audit_context
from backend.metrics import summarize
from backend.orchestrator import run_mandate
from backend.synthetic_data import load_or_generate


def main():
    audit.clear()
    mandates = load_or_generate(force=True)
    print(f"Loaded {len(mandates)} synthetic mandates.\n")

    with batch_audit_context():
        outcomes = [run_mandate(m) for m in mandates]
    summary = summarize(outcomes)

    print("=" * 60)
    print("SCORECARD")
    print("=" * 60)
    print(f"Batch size:                     {summary.batch_size}")
    print(f"Baseline recovery rate:         {summary.baseline_recovery_rate:.1%}")
    print(f"Predictive-loop recovery rate:  {summary.predictive_recovery_rate:.1%}")
    print(f"Lift:                           +{(summary.predictive_recovery_rate - summary.baseline_recovery_rate):.1%} pts")
    print(f"Baseline amount recovered:      Rs.{summary.baseline_amount_recovered:,.2f}")
    print(f"Predictive amount recovered:    Rs.{summary.predictive_amount_recovered:,.2f}")
    print(f"Total outreach cost:            Rs.{summary.total_outreach_cost:,.2f}")
    print(f"Net recovered after cost:       Rs.{summary.net_recovered_after_cost:,.2f}")
    print(f"Stopped unresolved (agent gave up compliantly): {summary.stopped_unresolved_count}")
    print()
    print("Highlighted correct-stop case:")
    print(f"  {summary.highlighted_correct_stop}")
    print("=" * 60)
    print(f"\nFull audit trail: {len(audit.get_trail())} entries logged to SQLite "
          f"(mandate_loop.db). Query per-mandate via GET /audit?mandate_id=...")


if __name__ == "__main__":
    main()
