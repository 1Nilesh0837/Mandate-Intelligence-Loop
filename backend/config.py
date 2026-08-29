"""
Central place for every tunable knob in the system.

Nothing that affects a money decision should be a magic number buried in a
function — it belongs here, named, so it's auditable and easy to defend in a
demo Q&A.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# --- Batch / determinism -----------------------------------------------
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "60"))
RANDOM_SEED = int(os.getenv("RANDOM_SEED", "42"))

# --- Razorpay -------------------------------------------------------------
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
USE_REAL_RAZORPAY = bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET)

# --- Retry / stopping rules (see backend/stopping_rules.py) --------------
# Placeholder values modeled on the general shape of e-mandate retry norms.
# NOT a substitute for a real compliance review — flagged in README.
MAX_DEBIT_RETRIES = 3           # max automated debit attempts per mandate cycle
MIN_RETRY_GAP_DAYS = 3          # minimum days between two debit attempts
MAX_OUTREACH_CONTACTS = 2       # max human-facing nudges (SMS/voice) per cycle
MIN_OUTREACH_GAP_DAYS = 2       # minimum days between two outreach contacts
PROMISE_GRACE_DAYS = 2          # days after a promise-to-pay date before follow-up

# --- Scoring weights for the retry-window predictor -----------------------
# All weights sum to 1.0 so the resulting score is directly readable as a
# 0-1 "probability of success" in the audit trail.
WEIGHT_SALARY_PROXIMITY = 0.45
WEIGHT_BANK_HISTORY = 0.35
WEIGHT_WEEKDAY = 0.20

# --- Outreach cost assumptions (for the ₹-recovered-vs-cost scorecard) ----
COST_PER_SMS = 0.20          # INR
COST_PER_VOICE_CALL = 1.50   # INR

DB_PATH = os.getenv("DB_PATH", "mandate_loop.db")
