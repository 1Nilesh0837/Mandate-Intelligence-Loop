"""Integration test: spin up the FastAPI app, POST /batch/run, verify response shape
and audit trail integrity."""
import pytest
from httpx import ASGITransport, AsyncClient

from backend.main import app


@pytest.fixture
def client():
    """Synchronous test client using httpx."""
    from starlette.testclient import TestClient
    return TestClient(app)


class TestBatchRunEndpoint:
    def test_batch_run_returns_200(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        assert resp.status_code == 200

    def test_response_has_expected_shape(self, client):
        resp = client.post("/batch/run?force_regenerate=true")
        data = resp.json()

        # top-level keys
        assert "summary" in data
        assert "mandates" in data

        # summary shape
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
            # Every trail entry should reference the correct mandate
            for entry in trail:
                assert entry["mandate_id"] == mid


class TestOtherEndpoints:
    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_mandates_before_batch_returns_404(self, client):
        """GET /mandates before any batch run should return 404, not crash."""
        # Clear the cache by importing and resetting
        from backend import main
        main._last_run_cache["outcomes"] = []
        main._last_run_cache["summary"] = None

        resp = client.get("/mandates")
        assert resp.status_code == 404

    def test_metrics_before_batch_returns_404(self, client):
        from backend import main
        main._last_run_cache["outcomes"] = []
        main._last_run_cache["summary"] = None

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
