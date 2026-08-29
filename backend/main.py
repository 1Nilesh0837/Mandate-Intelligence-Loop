from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from backend import audit
from backend.audit import batch_audit_context
from backend.metrics import summarize
from backend.orchestrator import run_mandate
from backend.synthetic_data import load_or_generate

app = FastAPI(title="Mandate Intelligence Loop", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_last_run_cache: dict = {"outcomes": [], "summary": None}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/batch/run")
def batch_run(force_regenerate: bool = False):
    mandates = load_or_generate(force=force_regenerate)
    if force_regenerate:
        audit.clear()

    with batch_audit_context():
        outcomes = [run_mandate(m) for m in mandates]
    summary = summarize(outcomes)

    _last_run_cache["outcomes"] = outcomes
    _last_run_cache["summary"] = summary

    return {
        "summary": summary.model_dump(),
        "mandates": [o.model_dump() for o in outcomes],
    }


@app.get("/mandates")
def list_mandates():
    if not _last_run_cache["outcomes"]:
        raise HTTPException(404, "No batch has been run yet. POST /batch/run first.")
    return [o.model_dump() for o in _last_run_cache["outcomes"]]


@app.get("/mandates/{mandate_id}")
def get_mandate(mandate_id: str):
    for o in _last_run_cache["outcomes"]:
        if o.mandate.mandate_id == mandate_id:
            return o.model_dump()
    raise HTTPException(404, f"Mandate {mandate_id} not found in last batch run.")


@app.get("/audit")
def get_audit(mandate_id: str = None):
    return audit.get_trail(mandate_id)


@app.get("/metrics")
def get_metrics():
    if not _last_run_cache["summary"]:
        raise HTTPException(404, "No batch has been run yet. POST /batch/run first.")
    return _last_run_cache["summary"].model_dump()
