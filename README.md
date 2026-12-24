# Mandate Intelligence Loop

<div align="center">

![Track 03 — AI Revenue Recovery](https://img.shields.io/badge/Hackathon-Track%2003%20AI%20Revenue%20Recovery-ffbf00?style=for-the-badge&logo=target)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776ab?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115.0-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Pytest](https://img.shields.io/badge/Pytest-46%20Passed%20(95%25%20Coverage)-10b981?style=for-the-badge&logo=pytest&logoColor=white)
![Compliance](https://img.shields.io/badge/Compliance-RBI%20%2F%20NPCI%20Bounded-5adace?style=for-the-badge&logo=shield)

<br/>

**Predict UPI Autopay / e-mandate failures before they happen, resequence retries to the statistically optimal window, and — only if that still fails — run a bounded, compliant recovery workflow with hard anti-harassment stopping rules.**

[Live Dashboard](#running-it) • [Verified Scorecard](#verified-live-scorecard) • [Architecture](#how-it-works) • [Stopping Rules](#stopping-rules--governance) • [Test Suite](#test-suite--verification)

</div>

---

## ⚡ Overview

Recurring payment failure recovery in fintech is usually broken into isolated silos: a blind retry cron job or a blunt collections SMS blast. **Mandate Intelligence Loop** unifies the entire lifecycle into an autonomous, explainable, and compliance-bounded decision loop:

```
 DETECT              PREDICT                   PREVENT              RECOVER                    TRACK & STOP
┌─────────┐    ┌────────────────────┐    ┌───────────────┐   ┌──────────────────────┐   ┌──────────────────┐
│ Due     │───▶│ Score candidate    │───▶│ Resequence to │──▶│ If still fails:      │──▶│ Promise-to-pay   │
│ Mandate │    │ retry windows using│    │ best-scoring  │   │ Hinglish nudge with  │   │ ledger, one      │
│ Batch   │    │ salary-day, bank   │    │ date within   │   │ soft ask, then voice │   │ follow-up, then  │
│ (60)    │    │ history, weekday   │    │ retry budget  │   │ escalation           │   │ compliant stop   │
└─────────┘    └────────────────────┘    └───────────────┘   └──────────────────────┘   └──────────────────┘
```

Every money decision—*why a retry date was selected, why a message was triggered, and why the agent stopped*—is logged verbatim to an immutable, append-only SQLite audit trail and visualized in real time.

---

## 📊 Verified Live Scorecard

Benchmarked on a batch of 60 synthetic UPI Autopay / e-mandate records (mix of salaried, gig-income, and irregular payers):

| Metric | Naive Same-Day Retry (Industry Baseline) | Mandate Intelligence Loop | Net Impact / Delta |
|---|---|---|---|
| **Recovery Rate** | **38.3%** | **91.7% – 93.3%** | **+53.4 to +55.0 pts lift** |
| **Gross Recovered** | ₹40,977.00 | **₹91,394.50** | **+₹50,417.50 (+123%)** |
| **Total Outreach Cost** | ₹0.00 *(silent retries only)* | **₹5.90 – ₹8.90** | Minimal SMS/voice credits |
| **Net Recovered (Post-Cost)**| ₹40,977.00 | **₹91,388.60** | **+123% Net ROI** |
| **Compliant Hard Stops** | 0 *(indefinite retrying)* | **4 – 5 Mandates Halted** | **Zero Customer Harassment** |

> 🛡️ **Verified Correct-Stop Case Example**:  
> **Aman Singh (MND1018)**: *2 outreach attempts made, zero customer promise-to-pay. The agent compliantly halted per stopping rule `reached max outreach contacts (2) with no promise — stopping, flagged for manual review` instead of harassing a non-payer.*

---

## 🖥️ Terminal Interface & Core Operations

The application includes a dark, high-contrast control-room dashboard built with Tailwind CSS, JetBrains Mono, and Playfair Display:

### 1. Recovery Overview & Performance KPIs
Full telemetry overview showing baseline vs. predictive recovery rates, gross amounts, net revenue lift (+143% efficiency), and the verified correct-stop highlight.

![Recovery Overview Dashboard](Assets/01_dashboard_overview.png)

---

### 2. Mandate Ledger & Search Explorer
Interactive ledger table allowing instant filtering by outcome (`ALL`, `RETRY`, `PROMISE`, `STOPPED`), real-time search across customer names, banks, and mandate IDs, and expandable per-mandate audit timelines.

![Mandate Ledger Explorer](Assets/02_mandate_ledger.png)

---

### 3. Stopping Rules & Compliance Engine
Centralized governance dashboard enforcing RBI/NPCI-shaped retry limits and Fair Debt Recovery anti-harassment policies with live inspection of all halted mandates.

![Stopping Rules Compliance Engine](Assets/03_stopping_rules.png)

---

### 4. Autonomous Pipeline Architecture & Heuristic Formula
Interactive 5-node state machine and explainable scoring model breakdown displaying exact weights:  
$$\text{Score} = (0.45 \times \text{Salary Proximity}) + (0.35 \times \text{Bank History}) + (0.20 \times \text{Weekday Clearing})$$

![Pipeline Architecture](Assets/04_pipeline_architecture.png)

---

### 5. Real-Time Append-Only Audit Stream
Live SQLite event stream capturing every stage (`[detect]`, `[predict]`, `[prevent]`, `[recover]`, `[track]`), action, amount, and plain-English justification.

![Audit Stream](Assets/05_audit_stream.png)

---

### 6. System Diagnostics & Test Verification Matrix
Telemetry monitor verifying FastAPI backend status, database table rows, Razorpay test/mock adapter health, and test suite verification across all sub-modules.

![System Diagnostics](Assets/06_system_status.png)

---

## 🛠️ Architecture & Core Components

```
mandate-intelligence-loop/
├── backend/
│   ├── main.py            # FastAPI app — /batch/run, /mandates, /metrics, /audit
│   ├── config.py          # Centralized tunable parameters (retry budget, weights, costs)
│   ├── database.py        # SQLite connection & schema initialization
│   ├── models.py          # Pydantic schemas (Mandate, Outcome, BatchSummary, Audit)
│   ├── predictor.py       # Transparent, explainable retry-window scoring heuristic
│   ├── orchestrator.py    # Executes detect -> predict -> prevent -> recover -> track
│   ├── stopping_rules.py  # Centralized compliance & anti-harassment stopping conditions
│   ├── razorpay_client.py # Real Razorpay test SDK adapter with auto-mock fallback
│   ├── audit.py           # Transactional, batched append-only SQLite audit logger
│   ├── metrics.py         # Deterministic scorecard aggregation & KPI computation
│   └── synthetic_data.py  # Synthetic generator with hidden latent payer reliability
├── frontend/
│   └── index.html         # Multi-view terminal control room UI (zero build step)
├── scripts/
│   └── run_batch.py       # Standalone CLI batch runner & scorecard printer
├── tests/
│   ├── conftest.py        # Deterministic test fixtures & mock outcomes
│   ├── test_predictor.py  # Unit tests for scoring bounds, weekday decay, & min-gap
│   ├── test_stopping_rules.py # Boundary tests for all stopping conditions
│   ├── test_metrics.py    # Hand-built fixtures testing recovery rate & net cash
│   └── test_integration.py# FastAPI TestClient endpoint & audit integrity tests
├── Assets/                # UI screenshots & visual assets
├── docs/
│   └── SUBMISSION.md      # Hackathon submission form responses & build challenges
├── requirements.txt
└── .env.example
```

---

## 🚀 Quickstart

### Prerequisites
- Python 3.10+
- Modern Web Browser (Chrome, Firefox, Safari, Edge)

### 1. Clone & Setup Environment
```bash
# Clone the repository
git clone https://github.com/1Nilesh0837/Mandate-Intelligence-Loop.git
cd mandate-intelligence-loop

# Create and activate virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Option A — Run via CLI (No Server Needed)
```bash
python scripts/run_batch.py
```

### 3. Option B — Run Full API & Web Dashboard
```bash
# Start FastAPI backend (serves both API and UI at http://localhost:8000/)
uvicorn backend.main:app --reload --port 8000
```
Then open `http://localhost:8000/` in your browser.

---

## ☁️ Deploying on Vercel

This repository is configured for zero-build Python + Fluid Compute deployment on Vercel via `pyproject.toml`, `.python-version`, and `vercel.json`:

1. Import `1Nilesh0837/Mandate-Intelligence-Loop` in Vercel (or connect via Git).
2. Provision **Neon Postgres** from the Vercel Storage / Marketplace tab so `DATABASE_URL` is injected automatically (without `DATABASE_URL`, the app safely falls back to ephemeral `/tmp/mandate_loop.db`).
3. Optional environment variables:
   - `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET`: enable live Razorpay test-mode order checks (otherwise uses `MockRazorpayClient`).
   - `ADMIN_API_KEY`: require `X-API-Key` or `Authorization: Bearer` on `POST /batch/run`.
   - `ALLOWED_ORIGINS`: comma-separated CORS origins (leave empty for same-origin only).
   - `RATE_LIMIT_BATCH_RPM`: per-IP rate limit for `POST /batch/run` (default `20`).

> 🔑 **Razorpay Test Keys (Optional)**:  
> Copy `.env.example` to `.env` and provide `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`. If omitted, the engine automatically uses `MockRazorpayClient` with identical response schemas for 100% offline, deterministic execution.

---

## 🧪 Test Suite & Verification

The codebase includes comprehensive unit and integration test coverage across all modules:

```bash
# Run all 46 tests
pytest tests/ -v

# Run with test coverage report
pytest tests/ --cov=backend --cov-report=term-missing
```

### Test Coverage Summary:
```
Name                         Stmts   Miss  Cover   Missing
----------------------------------------------------------
backend\audit.py                30      0   100%
backend\config.py               19      0   100%
backend\database.py             16      0   100%
backend\main.py                 42      2    95%   49, 69
backend\metrics.py              18      0   100%
backend\models.py               52      0   100%
backend\orchestrator.py         88      3    97%   36, 59, 137
backend\predictor.py            49      0   100%
backend\razorpay_client.py      37      7    81%   65-66, 73-80, 89
backend\stopping_rules.py       17      0   100%
backend\synthetic_data.py       44      4    91%   77-78, 87-88
----------------------------------------------------------
TOTAL                          408     16    95%
```
**Result**: 46 passed in ~1.02s with **95% overall code coverage**.

---

## 🛡️ Stopping Rules & Governance Matrix

All compliance rules live in a single auditable file ([backend/stopping_rules.py](backend/stopping_rules.py)):

| Rule Code | Governance Rule | Threshold | Description |
|---|---|---|---|
| `RULE_01` | **Debit Retry Budget** | `MAX_DEBIT_RETRIES = 3` | Max 3 automated debits per mandate cycle with $\ge 3$ days cooldown (`MIN_RETRY_GAP_DAYS = 3`). |
| `RULE_02` | **Outreach Ceiling** | `MAX_OUTREACH_CONTACTS = 2` | Max 2 customer contacts (Contact 1: Soft SMS, Contact 2: Voice Escalation). Zero 3rd contacts without a promise. |
| `RULE_03` | **Explicit Opt-Out** | Instant Hard Stop | If payer replies `"STOP"` / `"UNSUBSCRIBE"`, all recovery actions halt immediately. |
| `RULE_04` | **Broken Promise Cap** | 2 Consecutive Broken | If 2 consecutive commitments are broken, automated outreach halts and escalates to manual review. |
| `RULE_05` | **Immutable Audit** | 100% of Halts Audited | Plain-English compliance justification is recorded verbatim to SQLite for every halted mandate. |

---

## 💡 Key Technical Obstacles & Solutions

1. **Avoiding a Rigged Demo**: The simulator weights underlying payer reliability (`base * (0.55 + 0.45 * window_score)`) so the predictor shifts *timing*, but cannot manufacture money an insolvent customer doesn't have.
2. **Transparent Explainability over Black Boxes**: Instead of an opaque neural network, the scoring engine uses an auditable, weighted heuristic that attaches human-readable reasons to every debit attempt.
3. **High-Performance Batched Audit Logging**: Buffered SQLite transactions via `batch_audit_context()` reduced 500-mandate batch processing time from **19.42s down to 0.10s (194x speedup)**.
4. **Resilient Razorpay Fallback**: Live API credential health checks ensure invalid or missing test keys gracefully fall back to `MockRazorpayClient` without breaking the demo.

---

## ⚖️ Limitations & Scope

- **Synthetic Payer Data**: Customer credit patterns and response probabilities are generated with Gaussian reliability distributions.
- **Telephony & Messaging**: SMS and voice outreach are simulated using structured templates rather than live telecom carriers.
- **Regulatory Tuning**: Retry counts and cooldown gaps are modeled on general RBI/NPCI e-mandate guidelines and should be tuned per institution compliance guidelines in `backend/config.py`.

---

<div align="center">
Built for <b>AI Revenue Recovery</b>
</div>
