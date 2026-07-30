"""Smoke tests for the FastAPI routes in main.py."""
from fastapi.testclient import TestClient

from wages_compass.main import app

client = TestClient(app)


def test_root_serves_html():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_gauges_endpoint_returns_five_charts():
    resp = client.get("/api/gauges", params={"hourly_pay": 18.0, "dark_mode": "light"})
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {
        "turnover",
        "shrinkage",
        "revenue_per_employee",
        "turnover_cost",
        "op_income_per_employee",
    }


def test_gauges_endpoint_rejects_out_of_range_pay():
    resp = client.get("/api/gauges", params={"hourly_pay": 1000.0})
    assert resp.status_code == 422


def test_analyze_endpoint_happy_path():
    payload = {
        "industry": "Retail",
        "headcount": 250,
        "avg_annual_comp": 32000.0,
        "turnover_rate": 0.55,
    }
    resp = client.post("/api/analyze", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["headcount"] == 250
    assert len(body["scenarios"]) == 5
    assert len(body["recommendations"]) == 3
    assert "breakdown" in body["charts"]
    assert "scatter" in body["charts"]


def test_analyze_endpoint_defaults_turnover_when_omitted():
    payload = {"industry": "Retail", "headcount": 100, "avg_annual_comp": 40000.0}
    resp = client.post("/api/analyze", json=payload)
    assert resp.status_code == 200
    assert resp.json()["turnover_rate_pct"] > 0


def test_experiment_crud_flow():
    create_payload = {
        "label": "test experiment",
        "industry": "Retail",
        "headcount": 100,
        "baseline_comp": 35000.0,
        "baseline_rate": 0.5,
        "baseline_cost": 500000.0,
        "target_comp": 38000.0,
        "target_rate": 0.4,
        "projected_savings": 100000.0,
        "projected_net": 50000.0,
    }
    created = client.post("/api/experiments", json=create_payload)
    assert created.status_code == 200
    exp_id = created.json()["id"]

    fetched = client.get(f"/api/experiments/{exp_id}")
    assert fetched.status_code == 200
    assert fetched.json()["experiment"]["label"] == "test experiment"

    checkin = client.post(
        f"/api/experiments/{exp_id}/checkins",
        json={
            "current_comp": 36000.0,
            "current_separations": 40,
            "current_headcount": 100,
            "notes": "mid-rollout check-in",
        },
    )
    assert checkin.status_code == 200

    fetched_again = client.get(f"/api/experiments/{exp_id}")
    assert len(fetched_again.json()["checkins"]) == 1


def test_get_missing_experiment_returns_404():
    resp = client.get("/api/experiments/does-not-exist")
    assert resp.status_code == 404


def test_security_headers_present():
    resp = client.get("/")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "SAMEORIGIN"
