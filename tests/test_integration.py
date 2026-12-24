"""Integration tests: FastAPI endpoints, persistence, security headers, and audit integrity."""
import pytest

from backend import main
from backend.main import app


@pytest.fixture
def client():
    from starlette.testclient import TestClient
    with TestClient(app) as tc:
        yield tc


class TestBatchRunEndpoint:
    def test_batch_run_returns_200(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        assert resp.status_code == 200

    def test_response_has_expected_shape(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        data = resp.json()

        assert "batch_id" in data
        assert "summary" in data
        assert "mandates" in data

        s = data["summary"]
        for key in [
            "batch_size", "baseline_recovery_rate", "predictive_recovery_rate",
            "baseline_amount_recovered", "predictive_amount_recovered",
            "total_outreach_cost", "net_recovered_after_cost",
            "stopped_unresolved_count",
        ]:
            assert key in s, f"Missing summary key: {key}"

        assert isinstance(s["batch_size"], int)
        assert 0.0 <= s["baseline_recovery_rate"] <= 1.0
        assert 0.0 <= s["predictive_recovery_rate"] <= 1.0

    def test_mandates_match_batch_size(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        data = resp.json()
        assert len(data["mandates"]) == data["summary"]["batch_size"]

    def test_each_mandate_has_required_fields(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        data = resp.json()
        for m in data["mandates"]:
            assert "mandate" in m
            assert "baseline_attempt" in m
            assert "predicted_attempts" in m
            assert "final_status" in m
            assert "amount_recovered" in m
            assert m["mandate"]["mandate_id"] is not None

    def test_audit_trail_exists_for_every_mandate(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        data = resp.json()
        for m in data["mandates"]:
            mid = m["mandate"]["mandate_id"]
            audit_resp = client.get(f"/audit?mandate_id={mid}")
            assert audit_resp.status_code == 200
            trail = audit_resp.json()
            assert len(trail) > 0, f"No audit entries for {mid}"
            for entry in trail:
                assert entry["mandate_id"] == mid

    def test_cold_start_reads_persisted_batch_from_db(self, client):
        batch = client.post("/batch/run?force_regenerate=true&batch_size=12")
        assert batch.status_code == 200
        first_id = batch.json()["mandates"][0]["mandate"]["mandate_id"]

        # Simulate a cold serverless instance with empty in-memory cache
        main._last_run_cache["batch_id"] = None
        main._last_run_cache["outcomes"] = []
        main._last_run_cache["summary"] = None

        mandates_resp = client.get("/mandates")
        metrics_resp = client.get("/metrics")
        single_resp = client.get(f"/mandates/{first_id}")

        assert mandates_resp.status_code == 200
        assert len(mandates_resp.json()) == 12
        assert metrics_resp.status_code == 200
        assert metrics_resp.json()["batch_size"] == 12
        assert single_resp.status_code == 200
        assert single_resp.json()["mandate"]["mandate_id"] == first_id


class TestOtherEndpoints:
    def test_dashboard_served_at_root(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
        assert "MANDATE_RECOVERY_TERMINAL" in resp.text

    def test_favicon_served(self, client):
        resp = client.get("/favicon.ico")
        assert resp.status_code == 200
        assert "svg" in resp.headers["content-type"]

    def test_tailwind_css_served(self, client):
        resp = client.get("/assets/tailwind.css")
        assert resp.status_code == 200
        assert "text/css" in resp.headers["content-type"]
        assert "surface-container-lowest" in resp.text

    def test_health_and_security_headers(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"]["healthy"] is True
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["x-frame-options"] == "DENY"
        assert "x-request-id" in resp.headers

    def test_system_status_endpoint(self, client):
        client.post("/batch/run?force_regenerate=true&batch_size=10")
        resp = client.get("/system/status")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["stats"]["batch_runs_count"] == 1
        assert body["stats"]["audit_log_rows"] > 0

    def test_mandates_before_batch_returns_404(self, client):
        resp = client.get("/mandates")
        assert resp.status_code == 404

    def test_metrics_before_batch_returns_404(self, client):
        resp = client.get("/metrics")
        assert resp.status_code == 404

    def test_get_single_mandate_after_batch(self, client):
        batch = client.post("/batch/run?force_regenerate=true")
        first_id = batch.json()["mandates"][0]["mandate"]["mandate_id"]
        resp = client.get(f"/mandates/{first_id}")
        assert resp.status_code == 200
        assert resp.json()["mandate"]["mandate_id"] == first_id

    def test_get_unknown_mandate_returns_404(self, client):
        client.post("/batch/run?force_regenerate=true")
        resp = client.get("/mandates/NONEXISTENT")
        assert resp.status_code == 404

    def test_batch_size_validation(self, client):
        resp = client.post("/batch/run?batch_size=9999")
        assert resp.status_code == 422
