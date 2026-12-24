"""
Central place for every tunable knob in the system.

Nothing that affects a money decision should be a magic number buried in a
function — it belongs here, named, so it's auditable and easy to defend in a
production compliance review.
"""
import os
from dotenv import load_dotenv

load_dotenv()


def _parse_int(name: str, default: int, min_val: int | None = None, max_val: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        val = default
    else:
        try:
            val = int(raw)
        except ValueError:
            val = default
    if min_val is not None:
        val = max(min_val, val)
    if max_val is not None:
        val = min(max_val, val)
    return val


def _parse_origins(raw: str) -> list[str]:
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


# --- Runtime / environment ------------------------------------------------
IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
ENVIRONMENT = os.getenv("VERCEL_ENV") or os.getenv("ENVIRONMENT") or "development"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

# --- Batch / determinism --------------------------------------------------
BATCH_SIZE = _parse_int("BATCH_SIZE", 60, min_val=1, max_val=500)
RANDOM_SEED = _parse_int("RANDOM_SEED", 42, min_val=0)

# --- Razorpay -------------------------------------------------------------
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
USE_REAL_RAZORPAY = bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET)

# --- Database -------------------------------------------------------------
DATABASE_URL = (
    os.getenv("DATABASE_URL_POOLED")
    or os.getenv("DATABASE_URL")
    or os.getenv("POSTGRES_URL")
    or ""
).strip()
DB_PATH = os.getenv("DB_PATH", "mandate_loop.db").strip() or "mandate_loop.db"

# --- Security / API controls ----------------------------------------------
ALLOWED_ORIGINS = _parse_origins(os.getenv("ALLOWED_ORIGINS", ""))
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "").strip()
RATE_LIMIT_BATCH_RPM = _parse_int("RATE_LIMIT_BATCH_RPM", 20, min_val=1, max_val=1000)

# --- Retry / stopping rules (see backend/stopping_rules.py) ---------------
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

# --- Outreach cost assumptions (for the INR-recovered-vs-cost scorecard) --
COST_PER_SMS = 0.20          # INR
COST_PER_VOICE_CALL = 1.50   # INR
