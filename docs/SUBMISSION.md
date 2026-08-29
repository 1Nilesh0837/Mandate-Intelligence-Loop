# Submission form — drafted answers

Fill in the bracketed placeholders (repo URL, video link, team info) before submitting.
Everything else is ready to paste.

---

### Project Name / Title
**Mandate Intelligence Loop**

---

### Project Objectives — What does it solve?

Recurring-payment revenue loss (UPI Autopay / e-mandate / subscription debit
failures) rarely fails in one clean step — a debit degrades, gets retried
blindly, and either silently succeeds later or silently churns the customer.
Most tools today only cover one link of that chain: a retry cron job, or a
collections SMS blast, never both, and rarely with a record of *why* an
action was taken or *when it should stop*.

Mandate Intelligence Loop closes the full loop end-to-end on a batch of
e-mandate debits:

1. **Detect** — flags a mandate as due/at-risk.
2. **Predict** — scores candidate retry dates using an explainable, weighted
   heuristic (proximity to the payer's estimated salary-credit day, the
   issuing bank's historical clearing behaviour, weekday clearing patterns),
   rather than a black-box model, so every score has a plain-English reason.
3. **Prevent** — resequences the automated debit retry to the
   highest-scoring window instead of a naive same-day retry, within a
   bounded retry budget.
4. **Recover** — if automated retries still fail, runs a bounded,
   Hinglish-language outreach sequence (SMS → voice escalation) that
   solicits a promise-to-pay or partial payment.
5. **Track** — logs promises to a ledger, follows up once, and then applies
   a compliant hard stop — no indefinite retrying, no harassment.

Every decision at every stage is written to an append-only audit trail
(stage, action, reason, amount) queryable per-mandate, directly answering the
hackathon's bar of "every money action explainable, bounded and gated."

On a batch of 60 synthetic mandates, the loop is benchmarked against a naive
same-day-retry baseline and reports honest, non-cherry-picked numbers:
- **Baseline (naive same-day retry)**: 38.3% recovery (₹40,977)
- **Predictive loop**: 91.7% – 93.3% recovery (+53.4 to +55.0 pts lift)
- **₹89,345 – ₹91,644 recovered** with only **₹5.90 – ₹8.90 outreach cost**
- **4–5 mandates correctly stopped** — with one named example logged: agent gave up after 2 outreach contacts with no promise, per the stopping rule, instead of harassing a non-payer.

---

### GitHub Repository URL
https://github.com/1Nilesh0837/Mandate-Intelligence-Loop

---

### 5-min Pitch Video Link
`[ADD YOUR VIDEO LINK HERE]`

*Suggested structure for the video (5 min):*
1. 0:00–0:40 — the problem: revenue loss is a multi-step failure, most tools solve one step.
2. 0:40–1:30 — live demo: run the batch, show the scorecard (baseline vs predictive recovery rate, ₹ recovered).
3. 1:30–2:30 — click into one mandate's audit trail: show the retry-window reasoning, the outreach message, the promise-to-pay.
4. 2:30–3:15 — click into the **correctly-stopped case**: show the stopping rule and why it fired. This is the moment that proves "bounded and gated," not just "aggressive."
5. 3:15–4:00 — architecture walkthrough (predictor is a transparent heuristic, not a black box; Razorpay test-mode wrapper with mock fallback).
6. 4:00–5:00 — what's next / honest limitations (synthetic data, simulated telephony, retry limits flagged as placeholders pending real compliance review).

---

### Build Challenges & Technical Obstacles — What issues did you face while building, and how did you solve them?

**1. Avoiding a rigged demo.**
The first version of the payment-success simulator let the "predicted
window" score single-handedly rescue even a payer with near-zero underlying
reliability, producing a meaningless 100% recovery rate and zero stopped
cases — impressive-looking but dishonest. We fixed this by making the
simulated success probability dominated by the payer's hidden reliability
(`base * (0.55 + 0.45 * window_score)`), so the predictor can meaningfully
shift *when* a marginal payer succeeds, but can't manufacture money a
genuinely non-paying synthetic user doesn't have. That's what makes the
final scorecard (recovery-rate lift + a real stopped-case count) trustworthy
rather than cherry-picked.

**2. Keeping the scoring model explainable instead of a black box.**
Given the hackathon's bar of "every money action explainable," we
deliberately did not train an opaque ML classifier for retry-window
selection. Instead we built a transparent, weighted heuristic
(`backend/predictor.py`) where every score ships with the plain-English
reasons behind it (salary-day proximity, bank historical success rate,
weekday pattern), logged verbatim to the audit trail. The tradeoff is lower
theoretical ceiling than a learned model — acceptable for a system whose
core requirement is defensibility of every decision, not maximum accuracy.

**3. Compliant stopping without hardcoding "give up after N tries."**
Retry/outreach limits needed to be centralized and inspectable rather than
scattered as magic numbers through the orchestration code, since that's
exactly what a reviewer or compliance officer would need to audit first. We
isolated every stop condition into `backend/stopping_rules.py`
(`debit_retry_budget_exhausted`, `outreach_budget_exhausted`,
`should_stop_after_outreach`, `should_stop_after_broken_promise`), each
returning a human-readable reason string that gets written straight into the
audit log.

**4. Demoing without depending on live Razorpay test credentials.**
Judges evaluating the repo won't have our Razorpay test keys, and the
sandboxed dev environment doesn't have network access to Razorpay's API
either. We built `backend/razorpay_client.py` so the same interface
(`attempt_debit`, `send_outreach`) is served by a real Razorpay test-mode SDK
call when `RAZORPAY_KEY_ID`/`SECRET` are present in the environment, and
transparently falls back to `MockRazorpayClient` — which mirrors the same
response shape — when they aren't or if test credentials are invalid.

**5. Performance Bottlenecks on SQLite Audit Trail Writes.**
With 350+ audit rows per 60-mandate batch (and 2,900+ rows on 500-mandate stress tests),
doing synchronous per-row database commits caused noticeable latency (19.4s for 500 mandates).
We implemented a transaction-scoped `batch_audit_context()` in `backend/audit.py` that buffers
events in-memory and flushes in a single SQLite transaction, yielding a **194x speedup** (0.10s
for 500 mandates) while keeping full auditability.

**6. Vibrant, high-contrast control-room UI with interactive audit timeline.**
Rather than a basic table, we designed a rich futuristic control-room interface
with glowing status pills, automated KPI lift progress bars, and an expandable
multi-stage timeline showing the exact journey of every rupee from Detect to Track & Stop.
