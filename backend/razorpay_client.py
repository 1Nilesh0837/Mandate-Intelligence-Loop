"""
Thin wrapper so the rest of the codebase never imports the razorpay SDK
directly. If real RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET (test-mode keys) are
present in the environment, we hit the real Razorpay test-mode API. If not,
MockRazorpayClient mirrors the same response shape so the loop runs
deterministically without network access or shared keys.
"""
import logging
import random
import time
import zlib
from datetime import date
from typing import Optional

from backend import config

logger = logging.getLogger(__name__)

_cached_real_status: dict = {
    "checked_at": 0.0,
    "healthy": False,
    "client": None,
    "fallback_reason": None,
}
_HEALTH_TTL_SECONDS = 60.0


class MockRazorpayClient:
    """Deterministic simulator standing in for Razorpay test-mode APIs."""

    def __init__(self, seed: int | None = None):
        self._seed = config.RANDOM_SEED if seed is None else seed

    def _call_rng(self, *parts: str) -> random.Random:
        key = ":".join((str(self._seed), *parts))
        return random.Random(zlib.crc32(key.encode("utf-8")))

    def attempt_debit(self, mandate, attempt_date: date, window_score: Optional[float] = None) -> dict:
        base = mandate.payer_reliability
        channel_tag = "baseline" if window_score is None else "predicted"
        rng = self._call_rng("debit", mandate.mandate_id, channel_tag, attempt_date.isoformat())

        if window_score is not None:
            p_success = base * (0.55 + 0.45 * window_score)
        else:
            p_success = base * 0.55

        success = rng.random() < p_success
        pay_hex = f"{rng.getrandbits(56):014x}"
        return {
            "id": f"pay_mock_{pay_hex}",
            "status": "captured" if success else "failed",
            "amount": int(mandate.amount * 100),
            "method": "upi",
            "error_code": None if success else "PAYMENT_DECLINED",
            "error_description": None if success else "Insufficient funds / bank declined",
        }

    def send_outreach(self, mandate, channel: str, message: str) -> dict:
        rng = self._call_rng("outreach", mandate.mandate_id, channel)
        msg_hex = f"{rng.getrandbits(40):010x}"
        return {
            "id": f"msg_mock_{msg_hex}",
            "channel": channel,
            "status": "delivered",
        }


class RealRazorpayClient:
    """Thin adapter over the official razorpay SDK, test-mode keys only."""

    def __init__(self):
        import razorpay
        self.client = razorpay.Client(auth=(config.RAZORPAY_KEY_ID, config.RAZORPAY_KEY_SECRET))

    def attempt_debit(self, mandate, attempt_date: date, window_score: Optional[float] = None) -> dict:
        try:
            order = self.client.order.create({
                "amount": int(mandate.amount * 100),
                "currency": "INR",
                "receipt": f"{mandate.mandate_id}-{attempt_date.isoformat()}",
                "notes": {"mandate_id": mandate.mandate_id, "window_score": str(window_score)},
            })
            return {
                "id": order["id"],
                "status": "created_test_order",
                "amount": order["amount"],
                "error_code": None,
                "error_description": None,
            }
        except Exception as exc:  # pragma: no cover - network/credentials issues
            logger.warning("Razorpay order creation failed for %s: %s", mandate.mandate_id, type(exc).__name__)
            return {
                "id": None,
                "status": "failed",
                "amount": int(mandate.amount * 100),
                "error_code": "RAZORPAY_API_ERROR",
                "error_description": str(exc),
            }

    def send_outreach(self, mandate, channel: str, message: str) -> dict:
        rng_hex = f"{random.getrandbits(40):010x}"
        return {"id": f"msg_{rng_hex}", "channel": channel, "status": "delivered"}


def _check_real_client() -> tuple[Optional[RealRazorpayClient], Optional[str]]:
    now = time.monotonic()
    if now - _cached_real_status["checked_at"] < _HEALTH_TTL_SECONDS:
        return (
            _cached_real_status["client"] if _cached_real_status["healthy"] else None,
            _cached_real_status["fallback_reason"],
        )

    try:
        real = RealRazorpayClient()
        real.client.payment.all({"count": 1})
        _cached_real_status.update(
            checked_at=now, healthy=True, client=real, fallback_reason=None
        )
        return real, None
    except Exception as exc:
        reason = type(exc).__name__
        logger.warning("Razorpay test SDK check failed (%s); falling back to MockRazorpayClient.", reason)
        _cached_real_status.update(
            checked_at=now, healthy=False, client=None, fallback_reason=reason
        )
        return None, reason


def get_client(seed: int | None = None):
    if config.USE_REAL_RAZORPAY:
        real, _ = _check_real_client()
        if real is not None:
            return real
    return MockRazorpayClient(seed=seed)


def get_client_status() -> dict:
    if not config.USE_REAL_RAZORPAY:
        return {
            "mode": "mock",
            "configured": False,
            "healthy": True,
            "fallback_reason": None,
        }
    real, reason = _check_real_client()
    if real is not None:
        return {
            "mode": "razorpay_test",
            "configured": True,
            "healthy": True,
            "fallback_reason": None,
        }
    return {
        "mode": "mock_fallback",
        "configured": True,
        "healthy": False,
        "fallback_reason": reason,
    }
