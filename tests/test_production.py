"""Production hardening tests: concurrency, auth, rate limiting, Vercel paths, Postgres adapter."""
import sys
import tempfile
import threading
import types
from pathlib import Path

from starlette.testclient import TestClient

from backend import audit, config, database, orchestrator, synthetic_data
from backend.main import app


def test_vercel_paths_use_tmp_dir(monkeypatch):
    monkeypatch.setattr(config, "IS_VERCEL", True)
    monkeypatch.setattr(config, "DB_PATH", "mandate_loop.db")
    monkeypatch.delenv("DB_PATH", raising=False)

    tmp_dir = Path(tempfile.gettempdir())
    assert database.resolve_sqlite_path() == tmp_dir / "mandate_loop.db"
    assert synthetic_data._resolve_data_path() == tmp_dir / "synthetic_mandates.json"


def test_admin_api_key_protection(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_API_KEY", "super-secret-key")
    with TestClient(app) as client:
        denied = client.post("/batch/run")
        assert denied.status_code == 401

        wrong = client.post("/batch/run", headers={"X-API-Key": "wrong"})
        assert wrong.status_code == 401

        allowed = client.post("/batch/run?batch_size=5", headers={"X-API-Key": "super-secret-key"})
        assert allowed.status_code == 200

        bearer = client.post(
            "/batch/run?batch_size=5",
            headers={"Authorization": "Bearer super-secret-key"},
        )
        assert bearer.status_code == 200


def test_rate_limit_enforced_on_batch_run(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_BATCH_RPM", 2)
    with TestClient(app) as client:
        assert client.post("/batch/run?batch_size=3").status_code == 200
        assert client.post("/batch/run?batch_size=3").status_code == 200
        third = client.post("/batch/run?batch_size=3")
        assert third.status_code == 429


def test_concurrent_batch_audit_contexts_do_not_bleed():
    errors = []

    def worker(batch_tag: str, mandate_id: str):
        try:
            with audit.batch_audit_context(batch_id=batch_tag):
                for i in range(5):
                    audit.log(mandate_id, "detect", f"step_{i}", f"reason_{batch_tag}_{i}")
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=("b1", "MND_T1"))
    t2 = threading.Thread(target=worker, args=("b2", "MND_T2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert not errors
    b1_rows = audit.get_trail(batch_id="b1")
    b2_rows = audit.get_trail(batch_id="b2")
    assert len(b1_rows) == 5
    assert len(b2_rows) == 5
    assert all(r["mandate_id"] == "MND_T1" for r in b1_rows)
    assert all(r["mandate_id"] == "MND_T2" for r in b2_rows)


def test_outreach_single_contact_limit_logs_hard_stop(monkeypatch, low_reliability_mandate):
    monkeypatch.setattr(config, "MAX_OUTREACH_CONTACTS", 1)
    monkeypatch.setattr(orchestrator, "_simulate_payer_response", lambda m, c: "no_response")
    outreach, status, reason = orchestrator._run_outreach(
        low_reliability_mandate, orchestrator.get_client(seed=42)
    )
    assert len(outreach) == 1
    assert status == "stopped_unresolved"
    assert reason is not None
    trail = audit.get_trail(mandate_id=low_reliability_mandate.mandate_id)
    assert any(entry["action"] == "hard_stop" for entry in trail)


def test_payer_response_deterministic_across_calls(sample_mandate):
    first = orchestrator._simulate_payer_response(sample_mandate, 1)
    second = orchestrator._simulate_payer_response(sample_mandate, 1)
    assert first == second


def test_run_mandate_loop_without_shared_client_produces_realistic_baseline():
    mandates = synthetic_data.generate_batch(n=30, seed=42)
    outcomes = [orchestrator.run_mandate(m) for m in mandates]
    baseline_successes = sum(1 for o in outcomes if o.baseline_attempt.outcome == "success")
    assert 0 < baseline_successes < len(mandates)


def test_postgres_adapter_translates_placeholders(monkeypatch):
    executed = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def executemany(self, sql, rows):
            executed.append(("many", sql, list(rows)))

    class FakeResult:
        def fetchone(self):
            return {"cnt": 1}

        def fetchall(self):
            return [{"id": 1}]

    class FakeConn:
        def execute(self, sql, params):
            executed.append(("one", sql, params))
            return FakeResult()

        def cursor(self):
            return FakeCursor()

        def commit(self):
            executed.append(("commit",))

        def rollback(self):
            executed.append(("rollback",))

        def close(self):
            executed.append(("close",))

    fake_psycopg = types.ModuleType("psycopg")
    fake_psycopg.connect = lambda *args, **kwargs: FakeConn()
    fake_rows = types.ModuleType("psycopg.rows")
    fake_rows.dict_row = object()

    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.rows", fake_rows)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=require")

    assert database.is_postgres() is True
    with database.get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM audit_log WHERE mandate_id = ?", ("MND1",)).fetchone()
        assert row["cnt"] == 1
        conn.executemany("INSERT INTO audit_log (mandate_id) VALUES (?)", [("MND1",), ("MND2",)])
        conn.commit()

    assert executed[0] == ("one", "SELECT COUNT(*) AS cnt FROM audit_log WHERE mandate_id = %s", ("MND1",))
    assert executed[1] == ("many", "INSERT INTO audit_log (mandate_id) VALUES (%s)", [("MND1",), ("MND2",)])
    assert ("commit",) in executed
    assert ("close",) in executed
