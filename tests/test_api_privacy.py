"""Tests for Query API, k-anonymity < 10 refusal, Differencing Firewall, and all attack scenarios."""

from pathlib import Path

from fastapi.testclient import TestClient

from src.api import create_app
from src.attacks import _build_synthetic_attack_dataset, run_all_attacks
from src.pipeline import run_pipeline


def test_run_all_attacks_suite_passes():
    report = run_all_attacks()
    assert report["all_passed"] is True
    assert report["passed_count"] == report["total_scenarios"] == 6


def test_query_api_enforces_k_anonymity_and_differencing_firewall(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _build_synthetic_attack_dataset(data_dir)
    db_path = tmp_path / "clean.duckdb"
    run_pipeline(data_dir, db_path=db_path, shift_dates=False, salt="api-test-salt-1", report_path=None)

    app = create_app(db_path=db_path)
    client = TestClient(app)

    # 1. Valid cohort query (>= 10) succeeds and returns only aggregate count
    r1 = client.post(
        "/api/query/cohort",
        json={
            "session_id": "researcher-1",
            "diagnosis_code": "44054006",
            "drug_name": "metformin",
            "lab_code": "4548-4",
            "lab_operator": ">",
            "lab_value": 5.7,
            "lab_after_first_drug": True,
            "min_age_at_first_drug": 18,
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["allowed"] is True
    assert body1["patient_count"] == 15
    assert "patients" not in body1  # never leaks individual rows

    # 2. Single-out query (< 10) is refused with 403 and hides exact count
    r2 = client.post(
        "/api/query/cohort",
        json={
            "session_id": "researcher-1",
            "diagnosis_code": "44054006",
            "min_birth_year": 1951,
            "max_birth_year": 1951,
        },
    )
    assert r2.status_code == 403
    assert r2.json()["decision_code"] == "BLOCKED_K_ANONYMITY"
    assert r2.json()["patient_count"] is None

    # 3. Differencing attack (15 vs 14 -> isolates 1 person) blocked with 403
    r3 = client.post(
        "/api/query/cohort",
        json={
            "session_id": "researcher-1",
            "diagnosis_code": "44054006",
            "exclude_birth_year": 1951,
        },
    )
    assert r3.status_code == 403
    assert r3.json()["decision_code"] == "BLOCKED_DIFFERENCING"
    assert r3.json()["patient_count"] is None

    # 4. Audit log recorded all 3 attempts without exposing patient IDs
    audit = client.get("/api/audit-log").json()
    assert len(audit["events"]) == 3
    assert audit["events"][0]["decision_code"] == "BLOCKED_DIFFERENCING"
