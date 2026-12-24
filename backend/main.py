"""
FastAPI entrypoint for Mandate Intelligence Loop.

Production guarantees:
- Lifespan-managed DB initialization (Neon Postgres or SQLite fallback)
- Persistent batch runs so GET endpoints survive cold starts across instances
- Concurrency-safe batch audit buffering via ContextVar
- Security headers, request IDs, sliding-window rate limiting, and sanitized errors
- Serves the terminal dashboard directly at `/` (same-origin API calls)
"""
from __future__ import annotations

import hmac
import json
import logging
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from backend import audit, config, database
from backend.audit import batch_audit_context
from backend.metrics import summarize
from backend.models import BatchSummary, MandateOutcome
from backend.orchestrator import run_mandate
from backend.razorpay_client import get_client, get_client_status
from backend.synthetic_data import load_or_generate

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("mandate_loop")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "index.html"
FRONTEND_CSS = FRONTEND_DIR / "tailwind.css"

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="8" fill="#0f1412"/>'
    '<rect x="4" y="4" width="56" height="56" rx="6" fill="none" stroke="#ffbf00" stroke-width="3"/>'
    '<path d="M18 22l12 10-12 10M34 42h12" stroke="#5adace" stroke-width="4" '
    'stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    '</svg>'
)

_last_run_cache: dict = {"batch_id": None, "outcomes": [], "summary": None}
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    database.ensure_initialized()
    db_health = database.check_health()
    logger.info(
        "startup environment=%s db_backend=%s durable=%s",
        config.ENVIRONMENT,
        db_health.get("backend"),
        db_health.get("durable"),
    )
    yield


app = FastAPI(
    title="Mandate Intelligence Loop",
    version="1.0.0",
    lifespan=lifespan,
)

if config.ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.ALLOWED_ORIGINS,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-API-Key"],
    )


@app.middleware("http")
async def security_and_observability_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled error request_id=%s path=%s", request_id, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": request_id},
            headers={"X-Request-Id": request_id},
        )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

    if request.url.path not in ("/", "/favicon.ico", "/assets/tailwind.css"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request) -> None:
    now = time.monotonic()
    ip = _client_ip(request)
    bucket = _rate_buckets[ip]
    cutoff = now - 60.0
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= config.RATE_LIMIT_BATCH_RPM:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for batch execution. Please retry in a minute.",
        )
    bucket.append(now)


def _enforce_admin_key(request: Request) -> None:
    if not config.ADMIN_API_KEY:
        return
    provided = request.headers.get("X-API-Key", "")
    if not provided:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    if not provided or not hmac.compare_digest(provided, config.ADMIN_API_KEY):
        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing API key.")


def _load_latest_batch() -> tuple[str | None, list[MandateOutcome], BatchSummary | None]:
    if _last_run_cache["outcomes"] and _last_run_cache["summary"]:
        return (
            _last_run_cache["batch_id"],
            _last_run_cache["outcomes"],
            _last_run_cache["summary"],
        )

    record = database.get_latest_batch_run()
    if not record:
        return None, [], None

    summary = BatchSummary.model_validate_json(record["summary_json"])
    raw_outcomes = json.loads(record["outcomes_json"])
    outcomes = [MandateOutcome.model_validate(item) for item in raw_outcomes]

    _last_run_cache["batch_id"] = record["batch_id"]
    _last_run_cache["outcomes"] = outcomes
    _last_run_cache["summary"] = summary
    return record["batch_id"], outcomes, summary


@app.get("/", include_in_schema=False)
def serve_dashboard():
    if not FRONTEND_INDEX.exists():
        raise HTTPException(404, "Dashboard UI bundle not found.")
    return FileResponse(
        FRONTEND_INDEX,
        media_type="text/html",
        headers={"Cache-Control": "public, max-age=0, must-revalidate"},
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(
        content=_FAVICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/assets/tailwind.css", include_in_schema=False)
def serve_tailwind_css():
    if not FRONTEND_CSS.exists():
        raise HTTPException(404, "Compiled stylesheet not found.")
    return FileResponse(
        FRONTEND_CSS,
        media_type="text/css",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/health")
def health():
    db_health = database.check_health()
    rzp_status = get_client_status()
    return {
        "status": "ok" if db_health.get("healthy") else "degraded",
        "version": app.version,
        "environment": config.ENVIRONMENT,
        "database": db_health,
        "razorpay": rzp_status,
    }


@app.get("/system/status")
def system_status():
    db_health = database.check_health()
    stats = database.get_stats()
    rzp_status = get_client_status()
    return {
        "status": "ok" if db_health.get("healthy") else "degraded",
        "version": app.version,
        "environment": config.ENVIRONMENT,
        "database": db_health,
        "stats": stats,
        "razorpay": rzp_status,
        "config": {
            "batch_size": config.BATCH_SIZE,
            "max_debit_retries": config.MAX_DEBIT_RETRIES,
            "min_retry_gap_days": config.MIN_RETRY_GAP_DAYS,
            "max_outreach_contacts": config.MAX_OUTREACH_CONTACTS,
            "min_outreach_gap_days": config.MIN_OUTREACH_GAP_DAYS,
            "promise_grace_days": config.PROMISE_GRACE_DAYS,
            "weights": {
                "salary_proximity": config.WEIGHT_SALARY_PROXIMITY,
                "bank_history": config.WEIGHT_BANK_HISTORY,
                "weekday": config.WEIGHT_WEEKDAY,
            },
        },
    }


@app.post("/batch/run")
def batch_run(
    request: Request,
    force_regenerate: bool = False,
    batch_size: int = Query(default=config.BATCH_SIZE, ge=1, le=500),
    seed: int | None = Query(default=None, ge=0, le=2_147_483_647),
):
    _enforce_admin_key(request)
    _enforce_rate_limit(request)

    active_seed = seed if seed is not None else config.RANDOM_SEED
    mandates = load_or_generate(force=force_regenerate, batch_size=batch_size, seed=active_seed)
    batch_id = f"batch_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:6]}"
    client = get_client(seed=active_seed)

    with batch_audit_context(batch_id=batch_id):
        outcomes = [run_mandate(m, client=client) for m in mandates]
    summary = summarize(outcomes)

    serialized_outcomes = [o.model_dump() for o in outcomes]
    serialized_summary = summary.model_dump()

    database.save_batch_run(
        batch_id=batch_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        batch_size=summary.batch_size,
        summary_json=json.dumps(serialized_summary),
        outcomes_json=json.dumps(serialized_outcomes),
    )

    _last_run_cache["batch_id"] = batch_id
    _last_run_cache["outcomes"] = outcomes
    _last_run_cache["summary"] = summary

    return {
        "batch_id": batch_id,
        "summary": serialized_summary,
        "mandates": serialized_outcomes,
    }


@app.get("/mandates")
def list_mandates():
    _, outcomes, _ = _load_latest_batch()
    if not outcomes:
        raise HTTPException(404, "No batch has been run yet. POST /batch/run first.")
    return [o.model_dump() for o in outcomes]


@app.get("/mandates/{mandate_id}")
def get_mandate(mandate_id: str):
    _, outcomes, _ = _load_latest_batch()
    for o in outcomes:
        if o.mandate.mandate_id == mandate_id:
            return o.model_dump()
    raise HTTPException(404, f"Mandate {mandate_id} not found in last batch run.")


@app.get("/audit")
def get_audit(
    mandate_id: str | None = None,
    batch_id: str | None = None,
    stage: str | None = None,
    limit: int = Query(default=1000, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
):
    resolved_batch = batch_id
    if resolved_batch is None:
        resolved_batch = _last_run_cache.get("batch_id") or database.get_latest_batch_id()
    return audit.get_trail(
        mandate_id=mandate_id,
        batch_id=resolved_batch,
        stage=stage,
        limit=limit,
        offset=offset,
    )


@app.get("/metrics")
def get_metrics():
    _, _, summary = _load_latest_batch()
    if not summary:
        raise HTTPException(404, "No batch has been run yet. POST /batch/run first.")
    return summary.model_dump()
