"""
Generates a synthetic batch of e-mandate/UPI Autopay debit records.

Every record carries a hidden `payer_reliability` (0-1) that the predictor and
orchestrator never see directly — it only drives how the *simulated* payment
gateway and *simulated* payer respond. This is what lets us report an honest
recovery-rate comparison instead of a rigged demo.
"""
import json
import logging
import os
import random
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import List

from backend import config
from backend.models import Mandate

logger = logging.getLogger(__name__)

BANKS = ["HDFC", "ICICI", "SBI", "Axis", "Kotak", "IDFC First", "Yes Bank", "PNB"]
FIRST_NAMES = [
    "Rohan", "Priya", "Aman", "Sneha", "Vikram", "Ananya", "Karan", "Isha",
    "Farhan", "Divya", "Nikhil", "Pooja", "Arjun", "Meera", "Tanvi", "Sahil",
]
LAST_NAMES = [
    "Sharma", "Verma", "Iyer", "Khan", "Gupta", "Nair", "Reddy", "Mehta",
    "Singh", "Chatterjee", "Rao", "Kapoor",
]


def _resolve_data_path() -> Path:
    repo_path = Path(__file__).resolve().parent.parent / "data" / "synthetic_mandates.json"
    if config.IS_VERCEL or not os.access(repo_path.parent, os.W_OK):
        return Path(tempfile.gettempdir()) / "synthetic_mandates.json"
    return repo_path


DATA_PATH = _resolve_data_path()


def _random_name(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"


def _historical_success_days(rng: random.Random, salary_day: int, reliability: float) -> List[int]:
    """Days-of-month where past debits succeeded, clustered near salary_day for
    reliable payers and scattered for unreliable ones — this is the pattern the
    predictor is meant to discover, not something it's told directly."""
    n = rng.randint(2, 6)
    days = []
    for _ in range(n):
        if rng.random() < reliability:
            offset = rng.randint(-2, 4)
            days.append(max(1, min(28, salary_day + offset)))
        else:
            days.append(rng.randint(1, 28))
    return sorted(set(days))


def generate_batch(n: int = config.BATCH_SIZE, seed: int = config.RANDOM_SEED) -> List[Mandate]:
    rng = random.Random(seed)
    today = date.today()
    mandates = []

    for i in range(n):
        salary_day = rng.choice([1, 1, 1, 5, 7, 10, 28, 30])
        reliability = min(1.0, max(0.0, rng.gauss(0.68, 0.25)))

        due_date = today + timedelta(days=rng.randint(0, 10))
        mandate = Mandate(
            mandate_id=f"MND{1000 + i}",
            user_id=f"USR{2000 + i}",
            user_name=_random_name(rng),
            bank=rng.choice(BANKS),
            amount=round(rng.choice([199, 299, 499, 999, 1499, 2499, 4999]) * 1.0, 2),
            subscription_id=f"SUB{3000 + i}",
            due_date=due_date.isoformat(),
            salary_credit_day=salary_day,
            historical_success_days=_historical_success_days(rng, salary_day, reliability),
            payer_reliability=round(reliability, 3),
        )
        mandates.append(mandate)

    return mandates


def load_or_generate(
    force: bool = False,
    batch_size: int | None = None,
    seed: int | None = None,
) -> List[Mandate]:
    target_n = batch_size if batch_size is not None else config.BATCH_SIZE
    target_seed = seed if seed is not None else config.RANDOM_SEED
    data_path = _resolve_data_path()

    if not force and seed is None and data_path.exists():
        try:
            raw = json.loads(data_path.read_text(encoding="utf-8"))
            if isinstance(raw, list) and len(raw) == target_n:
                return [Mandate(**r) for r in raw]
        except Exception as exc:
            logger.warning("Failed to load cached synthetic data (%s); regenerating.", type(exc).__name__)

    mandates = generate_batch(n=target_n, seed=target_seed)
    try:
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_text(
            json.dumps([m.model_dump() for m in mandates], indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Could not persist synthetic cache to %s: %s", data_path, exc)
    return mandates


if __name__ == "__main__":
    batch = load_or_generate(force=True)
    print(f"Generated {len(batch)} synthetic mandates -> {_resolve_data_path()}")
