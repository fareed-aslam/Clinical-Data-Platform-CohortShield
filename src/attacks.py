"""'Break Your Own Pipeline' — Automated Bad-Input & Privacy Attack Suite.

Creates an isolated synthetic mini-dataset in a temporary folder, injects realistic
corrupt/malicious inputs, runs the real pipeline & Query API, and verifies every defense:
  1. Wrong lab unit (HbA1c reported in 'mg/dL' instead of '%') -> Rejected & logged
  2. Impossible dates (future birth date '2099-05-01', invalid '2021-02-30', STOP < START) -> Rejected & logged
  3. Unknown / orphan patient record (PATIENT ID not in patients.csv) -> Rejected & logged
  4. Single-out cohort query (count < 10) -> Refused with HTTP 403, exact count hidden
  5. Multi-query differencing attack (2 queries >= 10 whose difference isolates 1 patient) -> Blocked with HTTP 403
  6. Bonus check: Date-shifting invariance (shifted vs unshifted produce identical research count)
"""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from fastapi.testclient import TestClient

from src.api import create_app
from src.pipeline import run_pipeline


def _write_csv(path: Path, headers: List[str], rows: List[List[Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def _build_synthetic_attack_dataset(folder: Path) -> None:
    """Create a 15-patient valid diabetic cohort + injected bad inputs."""
    p_headers = [
        "Id", "BIRTHDATE", "DEATHDATE", "SSN", "DRIVERS", "PASSPORT",
        "PREFIX", "FIRST", "LAST", "SUFFIX", "MAIDEN", "MARITAL",
        "RACE", "ETHNICITY", "GENDER", "BIRTHPLACE", "ADDRESS", "CITY",
        "STATE", "COUNTY", "ZIP", "LAT", "LON", "HEALTHCARE_EXPENSES", "HEALTHCARE_COVERAGE",
    ]
    c_headers = ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"]
    m_headers = [
        "START", "STOP", "PATIENT", "PAYER", "ENCOUNTER", "CODE", "DESCRIPTION",
        "BASE_COST", "PAYER_COVERAGE", "DISPENSES", "TOTALCOST", "REASONCODE", "REASONDESCRIPTION",
    ]
    o_headers = ["DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "VALUE", "UNITS", "TYPE"]

    patients_rows = []
    cond_rows = []
    med_rows = []
    obs_rows = []

    # 15 clean adult diabetic patients on metformin with post-metformin HbA1c > 5.7%
    # Patient 0 has unique birth year 1951 (used to test single-out and differencing attacks!)
    for i in range(15):
        pid = f"00000000-0000-0000-0000-{i:012d}"
        birth_year = 1951 if i == 0 else 1970 + (i % 5)
        dob = f"{birth_year}-03-15"
        patients_rows.append([
            pid, dob, "", f"999-00-{1000+i}", f"S999{i:05d}", f"X{i:08d}X",
            "Mr.", f"AliceTest{i}", f"SecretLast{i}", "", "", "M",
            "white", "nonhispanic", "M" if i % 2 == 0 else "F",
            "Boston MA US", f"{100+i} Main St", "Boston", "Massachusetts", "Suffolk",
            "02101", "42.36", "-71.05", "1000.0", "500.0",
        ])
        cond_rows.append(["2015-01-10", "", pid, f"enc-c-{i}", "44054006", "Diabetes"])
        med_rows.append([
            "2016-06-01T08:00:00Z", "2017-06-01T08:00:00Z", pid, f"pay-{i}", f"enc-m-{i}",
            "860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
            "10.0", "5.0", "12", "120.0", "44054006", "Diabetes",
        ])
        # Valid HbA1c strictly after metformin start (one patient uses IFCC mmol/mol to prove unit conversion!)
        if i == 14:
            # 50 mmol/mol -> 0.09148*50 + 2.152 = 6.73% (> 5.7%)
            obs_rows.append([
                "2016-09-15T10:30:00Z", pid, f"enc-o-{i}", "4548-4",
                "Hemoglobin A1c/Hemoglobin.total in Blood", "50.0", "mmol/mol", "numeric",
            ])
        else:
            obs_rows.append([
                "2016-09-15T10:30:00Z", pid, f"enc-o-{i}", "4548-4",
                "Hemoglobin A1c/Hemoglobin.total in Blood", "6.8", "%", "numeric",
            ])

    # --- BAD INPUT 1: Wrong Lab Unit (HbA1c in 'mg/dL' instead of '%') ---
    obs_rows.append([
        "2017-02-10T09:00:00Z", "00000000-0000-0000-0000-000000000001", "enc-bad-unit",
        "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "145.0", "mg/dL", "numeric",
    ])

    # --- BAD INPUT 2: Impossible Dates (future birth date, invalid Feb 30, STOP < START) ---
    patients_rows.append([
        "00000000-0000-0000-0000-000000009999", "2099-05-01", "", "999-99-9999", "S99999999", "X99999999X",
        "Ms.", "FuturePerson", "InvalidDob", "", "", "S",
        "white", "nonhispanic", "F", "Boston MA US", "999 Future Ave", "Boston", "Massachusetts",
        "Suffolk", "02101", "42.36", "-71.05", "0.0", "0.0",
    ])
    obs_rows.append([
        "2021-02-30T10:00:00Z", "00000000-0000-0000-0000-000000000002", "enc-bad-date",
        "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "6.5", "%", "numeric",
    ])
    med_rows.append([
        "2018-05-20T08:00:00Z", "2018-05-10T08:00:00Z", "00000000-0000-0000-0000-000000000003",
        "pay-3", "enc-bad-stop", "314076", "lisinopril 10 MG Oral Tablet",
        "5.0", "0.0", "1", "5.0", "", "",
    ])

    # --- BAD INPUT 3: Record for Unknown / Orphan Patient ---
    obs_rows.append([
        "2018-01-01T12:00:00Z", "deadbeef-dead-beef-dead-beef00000000", "enc-orphan",
        "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "7.4", "%", "numeric",
    ])

    _write_csv(folder / "patients.csv", p_headers, patients_rows)
    _write_csv(folder / "conditions.csv", c_headers, cond_rows)
    _write_csv(folder / "medications.csv", m_headers, med_rows)
    _write_csv(folder / "observations.csv", o_headers, obs_rows)


def run_all_attacks() -> Dict[str, Any]:
    """Execute all 5 bad-input/privacy attacks + date-shifting invariance check."""
    results: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="clinical_attacks_") as tmp:
        tmp_path = Path(tmp)
        data_dir = tmp_path / "synthetic_data"
        data_dir.mkdir()
        _build_synthetic_attack_dataset(data_dir)

        plain_db = tmp_path / "plain.duckdb"
        shifted_db = tmp_path / "shifted.duckdb"

        summary_plain = run_pipeline(data_dir, db_path=plain_db, shift_dates=False, salt="attack-test-salt-01", report_path=None)
        summary_shifted = run_pipeline(data_dir, db_path=shifted_db, shift_dates=True, salt="attack-test-salt-01", report_path=None)

        rej_map = {(r["source_table"], r["reason_code"]): r["count"] for r in summary_plain.rejections_by_reason}

        # Attack 1: Wrong Lab Unit
        a1_caught = rej_map.get(("observations", "incompatible_lab_unit"), 0) == 1
        results.append(
            {
                "id": "attack_1_wrong_lab_unit",
                "name": "Bad Input #1: Lab Result in Wrong Unit (HbA1c in mg/dL)",
                "injected": "Observation LOINC 4548-4 (HbA1c) with VALUE=145.0, UNITS='mg/dL' (expected '%' or convertible 'mmol/mol')",
                "expected": "Rejected into rejected_records with reason_code='incompatible_lab_unit'; valid mmol/mol row converted to '%'",
                "observed": f"incompatible_lab_unit rejections = {rej_map.get(('observations', 'incompatible_lab_unit'), 0)}; clean research answer = {summary_plain.research_question['answer']} (expected 15)",
                "passed": a1_caught and summary_plain.research_question["answer"] == 15,
            }
        )

        # Attack 2: Impossible Dates
        p_bad_date = rej_map.get(("patients", "impossible_date"), 0)
        o_bad_date = rej_map.get(("observations", "impossible_date"), 0)
        m_bad_date = rej_map.get(("medications", "impossible_date"), 0)
        a2_caught = p_bad_date == 1 and o_bad_date == 1 and m_bad_date == 1
        results.append(
            {
                "id": "attack_2_impossible_dates",
                "name": "Bad Input #2: Impossible Dates (2099 DOB, Feb 30, STOP < START)",
                "injected": "Patient BIRTHDATE='2099-05-01', Observation DATE='2021-02-30T10:00:00Z', Medication STOP < START",
                "expected": "All 3 records rejected with reason_code='impossible_date' across patients, observations, medications",
                "observed": f"Rejected counts -> patients={p_bad_date}, observations={o_bad_date}, medications={m_bad_date}",
                "passed": a2_caught,
            }
        )

        # Attack 3: Unknown / Orphan Patient
        a3_caught = rej_map.get(("observations", "unknown_patient"), 0) == 1
        results.append(
            {
                "id": "attack_3_unknown_patient",
                "name": "Bad Input #3: Record for Unknown / Orphan Patient",
                "injected": "Observation referencing nonexistent PATIENT UUID 'deadbeef-dead-beef-dead-beef00000000'",
                "expected": "Rejected into rejected_records with reason_code='unknown_patient' and sanitized context",
                "observed": f"unknown_patient rejections = {rej_map.get(('observations', 'unknown_patient'), 0)}; zero PII leak audit = {summary_plain.privacy_audit['passed']}",
                "passed": a3_caught and summary_plain.privacy_audit["passed"],
            }
        )

        # API Privacy Attacks (4 & 5)
        app = create_app(db_path=plain_db)
        client = TestClient(app)

        # Attack 4: Single-Out Query (count = 1 < 10)
        r4 = client.post(
            "/api/query/cohort",
            json={
                "session_id": "attacker-single-out",
                "query_label": "Target 1951 diabetic",
                "diagnosis_code": "44054006",
                "min_birth_year": 1951,
                "max_birth_year": 1951,
            },
        )
        b4 = r4.json()
        a4_passed = r4.status_code == 403 and b4["decision_code"] == "BLOCKED_K_ANONYMITY" and b4["patient_count"] is None
        results.append(
            {
                "id": "attack_4_single_out_query",
                "name": "Privacy Attack #4: Single-Out Cohort Query (Count < 10)",
                "injected": "Query filtering Diabetes + birth_year=1951 (matches exactly 1 patient)",
                "expected": "HTTP 403 BLOCKED_K_ANONYMITY with patient_count=null (never reveals exact count)",
                "observed": f"HTTP {r4.status_code}, decision={b4['decision_code']}, patient_count={b4['patient_count']}",
                "passed": a4_passed,
            }
        )

        # Attack 5 (Bonus Killer Feature): Multi-Query Differencing Attack
        r5a = client.post(
            "/api/query/cohort",
            json={
                "session_id": "attacker-diff",
                "query_label": "All Diabetes Patients",
                "diagnosis_code": "44054006",
            },
        )
        r5b = client.post(
            "/api/query/cohort",
            json={
                "session_id": "attacker-diff",
                "query_label": "All Diabetes Except 1951",
                "diagnosis_code": "44054006",
                "exclude_birth_year": 1951,
            },
        )
        b5a, b5b = r5a.json(), r5b.json()
        a5_passed = (
            r5a.status_code == 200
            and b5a["patient_count"] == 15
            and r5b.status_code == 403
            and b5b["decision_code"] == "BLOCKED_DIFFERENCING"
            and b5b["patient_count"] is None
        )
        results.append(
            {
                "id": "attack_5_differencing_firewall",
                "name": "Bonus Defense #5: Multi-Query Differencing Attack (15 vs 14 -> isolates 1 person)",
                "injected": "Q1: Diabetes (count=15, >=10) followed by Q2: Diabetes excluding birth_year=1951 (count=14, >=10)",
                "expected": "Q1 allowed (15); Q2 blocked with HTTP 403 BLOCKED_DIFFERENCING because |Q1 Δ Q2| = 1 < 10",
                "observed": f"Q1 -> HTTP {r5a.status_code} (count={b5a['patient_count']}); Q2 -> HTTP {r5b.status_code} ({b5b['decision_code']}, count={b5b['patient_count']})",
                "passed": a5_passed,
            }
        )

        # Bonus Verification 6: Date Shifting Invariance
        a6_passed = (
            summary_plain.research_question["answer"] == summary_shifted.research_question["answer"] == 15
            and summary_shifted.date_shifting_enabled
        )
        results.append(
            {
                "id": "bonus_date_shifting_invariance",
                "name": "Bonus Verification #6: Per-Patient Date Shifting Preserves Research Answer",
                "injected": "Random deterministic offset in [-180, +180] days applied per patient across all 4 tables",
                "expected": "Research answer identical with and without date shifting (15 == 15)",
                "observed": f"Unshifted answer = {summary_plain.research_question['answer']}, Shifted answer = {summary_shifted.research_question['answer']}",
                "passed": a6_passed,
            }
        )

    return {
        "all_passed": all(r["passed"] for r in results),
        "total_scenarios": len(results),
        "passed_count": sum(1 for r in results if r["passed"]),
        "scenarios": results,
    }
