"""Container / cloud entrypoint for CohortShield.

- If CLINICAL_DB_PATH already exists, serves it directly.
- If CLINICAL_DATA_DIR is set, runs the full pipeline on that folder first.
- If COHORTSHIELD_DEMO_SEED=1 (default for hosted cloud previews where raw 340 MB CSVs
  are not committed to git), generates a realistic, memory-safe synthetic clinical dataset
  (600 patients, ~10K clinical records) at boot with realistic funnel attrition, multi-unit
  lab normalization, quarantined rejections, and guaranteed k-anonymity + differencing demos.
"""

from __future__ import annotations

import csv
import os
import tempfile
from pathlib import Path
from typing import Any, List

import uvicorn

from src.pipeline import run_pipeline


def _write_csv(path: Path, headers: List[str], rows: List[List[Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def build_hosted_demo_dataset(folder: Path) -> None:
    """Build a realistic 600-patient synthetic clinical dataset (fits comfortably in 512 MB RAM)."""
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

    patients: List[List[Any]] = []
    conditions: List[List[Any]] = []
    medications: List[List[Any]] = []
    observations: List[List[Any]] = []

    races = ["white", "black", "asian", "native"]
    ethnicities = ["nonhispanic", "hispanic"]
    other_conds = [
        ("444814009", "Viral sinusitis (disorder)"),
        ("59621000", "Hypertension"),
        ("15777000", "Prediabetes"),
        ("162864005", "Body mass index 30+ - obesity (finding)"),
    ]
    other_meds = [
        ("314076", "lisinopril 10 MG Oral Tablet"),
        ("308136", "amLODIPine 2.5 MG Oral Tablet"),
        ("314231", "Simvastatin 10 MG Oral Tablet"),
        ("313782", "Acetaminophen 325 MG Oral Tablet"),
        ("310798", "Hydrochlorothiazide 25 MG Oral Tablet"),
    ]

    # 600 clean synthetic patients with realistic clinical attrition:
    # - 140 with Type 2 Diabetes (SNOMED 44054006)
    #   - 3 of those born in 1957 (triggers HTTP 403 BLOCKED_DIFFERENCING on 2-Query Differencing demo!)
    #   - 2 male diabetic patients born in 1945 (triggers HTTP 403 BLOCKED_K_ANONYMITY on Single-Out demo!)
    # - 92 adult (>=18) metformin starters
    # - 38 with HbA1c > 5.7% strictly after earliest metformin START date
    for i in range(600):
        pid = f"10000000-0000-0000-0000-{i:012d}"
        if i in (0, 1):
            birth_year = 1945
            gender = "M"
        elif i in (2, 3, 4):
            birth_year = 1957
            gender = "F" if i % 2 == 0 else "M"
        elif i < 140:
            # Avoid 1945 and 1957 so single-out & differencing counts stay exact (<10)
            y = 1950 + ((i * 7) % 35)
            if y in (1945, 1957):
                y += 1
            birth_year = y
            gender = "M" if i % 2 == 0 else "F"
        else:
            y = 1952 + ((i * 11) % 48)
            if y in (1945, 1957):
                y += 2
            birth_year = y
            gender = "M" if i % 2 == 0 else "F"

        dob = f"{birth_year}-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}"
        dod = f"{2020 + (i % 4)}-06-15" if i % 6 == 0 and birth_year < 1965 else ""

        patients.append([
            pid, dob, dod, f"999-{10 + (i % 89):02d}-{1000 + i:04d}",
            f"S999{i:05d}", f"X{i:08d}X", "Mr." if gender == "M" else "Ms.",
            f"SynthFirst{i}", f"SynthLast{i}", "", "", "M" if i % 3 else "S",
            races[i % len(races)], ethnicities[0 if i % 5 else 1], gender,
            "Boston Massachusetts US", f"{100 + i} Clinical Way", "Boston",
            "Massachusetts", "Suffolk County", "02115", "42.34", "-71.09",
            f"{2500 + i * 12:.2f}", f"{1200 + i * 5:.2f}",
        ])

        # General baseline conditions, medications, and vitals for all patients
        c_code, c_desc = other_conds[i % len(other_conds)]
        conditions.append([f"{2010 + (i % 8)}-04-12", "", pid, f"enc-base-{i}", c_code, c_desc])
        if i % 3 == 0:
            c2_code, c2_desc = other_conds[(i + 1) % len(other_conds)]
            conditions.append([f"{2012 + (i % 6)}-09-03", f"{2013 + (i % 6)}-09-10", pid, f"enc-c2-{i}", c2_code, c2_desc])

        m_code, m_desc = other_meds[i % len(other_meds)]
        medications.append([
            f"{2014 + (i % 6)}-03-10T09:15:00Z", f"{2015 + (i % 6)}-03-10T09:15:00Z",
            pid, f"pay-{i % 10}", f"enc-m-{i}", m_code, m_desc,
            "12.50", "8.00", "6", "75.00", c_code, c_desc,
        ])

        # Routine lab observations (including multi-unit labs that normalize cleanly to 1 unit per LOINC)
        observations.append([
            f"{2017 + (i % 5)}-05-14T10:00:00Z", pid, f"enc-o1-{i}",
            "8302-2", "Body Height", f"{162 + (i % 24):.1f}", "cm", "numeric",
        ])
        observations.append([
            f"{2017 + (i % 5)}-05-14T10:00:00Z", pid, f"enc-o2-{i}",
            "29463-7", "Body Weight", f"{64 + (i % 35):.1f}", "kg", "numeric",
        ])
        # Multi-unit ALT ([iU]/L -> U/L) & eGFR (mL/min -> mL/min/{1.73_m2})
        alt_unit = "[iU]/L" if i % 10 == 0 else "U/L"
        observations.append([
            f"{2018 + (i % 4)}-02-19T08:30:00Z", pid, f"enc-o3-{i}",
            "1742-6", "Alanine aminotransferase", f"{24 + (i % 30):.1f}", alt_unit, "numeric",
        ])
        egfr_unit = "mL/min" if i % 4 == 0 else "mL/min/{1.73_m2}"
        observations.append([
            f"{2018 + (i % 4)}-02-19T08:30:00Z", pid, f"enc-o4-{i}",
            "33914-3", "Estimated Glomerular Filtration Rate", f"{58 + (i % 45):.1f}", egfr_unit, "numeric",
        ])
        observations.append([
            f"{2018 + (i % 4)}-02-19T08:30:00Z", pid, f"enc-o5-{i}",
            "72166-2", "Tobacco smoking status", "Never smoker", "", "text",
        ])

        # Type 2 Diabetes cohort (140 patients: i = 0..139)
        if i < 140:
            conditions.append(["2015-02-10", "", pid, f"enc-dm-{i}", "44054006", "Diabetes"])

            # 92 adult metformin starters (i = 0..91)
            if i < 92:
                medications.append([
                    "2016-06-01T08:00:00Z", "", pid, f"pay-{i % 10}", f"enc-met1-{i}",
                    "860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
                    "14.00", "10.00", "12", "168.00", "44054006", "Diabetes",
                ])
                medications.append([
                    "2017-06-01T08:00:00Z", "2018-06-01T08:00:00Z", pid, f"pay-{i % 10}", f"enc-met2-{i}",
                    "860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
                    "14.00", "10.00", "12", "168.00", "44054006", "Diabetes",
                ])

                # 38 patients with post-metformin HbA1c > 5.7% (i = 0..37)
                if i < 38:
                    if i % 6 == 0:
                        # IFCC mmol/mol -> converts to % (> 5.7%)
                        observations.append([
                            "2016-11-15T11:20:00Z", pid, f"enc-a1c-{i}", "4548-4",
                            "Hemoglobin A1c/Hemoglobin.total in Blood", f"{46 + (i % 15):.1f}", "mmol/mol", "numeric",
                        ])
                    else:
                        observations.append([
                            "2016-11-15T11:20:00Z", pid, f"enc-a1c-{i}", "4548-4",
                            "Hemoglobin A1c/Hemoglobin.total in Blood", f"{6.1 + (i % 25) * 0.1:.1f}", "%", "numeric",
                        ])
                elif i < 65:
                    # Controlled post-metformin HbA1c <= 5.7%
                    observations.append([
                        "2016-11-15T11:20:00Z", pid, f"enc-a1c-{i}", "4548-4",
                        "Hemoglobin A1c/Hemoglobin.total in Blood", f"{5.1 + (i % 6) * 0.1:.1f}", "%", "numeric",
                    ])
                else:
                    # Elevated HbA1c on SAME day as metformin start (tests strict '>' date rule!)
                    observations.append([
                        "2016-06-01T14:00:00Z", pid, f"enc-a1c-same-{i}", "4548-4",
                        "Hemoglobin A1c/Hemoglobin.total in Blood", "6.9", "%", "numeric",
                    ])

    # Inject realistic data-quality rejections (logged cleanly in rejected_records, zero silent drops)
    # 1. Exact duplicate observations (18 rows)
    for d in range(18):
        observations.append(list(observations[d]))
    # 2. Prescriptions with STOP < START (6 rows)
    for s in range(6):
        medications.append([
            "2019-08-20T09:00:00Z", "2019-08-12T09:00:00Z",
            f"10000000-0000-0000-0000-{200 + s:012d}", "pay-1", f"enc-bad-stop-{s}",
            "314076", "lisinopril 10 MG Oral Tablet", "5.00", "0.00", "1", "5.00", "", "",
        ])
    # 3. Wrong lab unit (HbA1c in mg/dL, 3 rows)
    for u in range(3):
        observations.append([
            "2019-03-11T10:00:00Z", f"10000000-0000-0000-0000-{210 + u:012d}", f"enc-bad-u-{u}",
            "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "142.0", "mg/dL", "numeric",
        ])
    # 4. Unknown / orphan patient observations (2 rows)
    for o in range(2):
        observations.append([
            "2019-04-01T10:00:00Z", f"deadbeef-0000-0000-0000-{o:012d}", f"enc-orphan-{o}",
            "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "7.1", "%", "numeric",
        ])

    _write_csv(folder / "patients.csv", p_headers, patients)
    _write_csv(folder / "conditions.csv", c_headers, conditions)
    _write_csv(folder / "medications.csv", m_headers, medications)
    _write_csv(folder / "observations.csv", o_headers, observations)


def main() -> None:
    db_path = Path(os.environ.get("CLINICAL_DB_PATH", "output/clinical.duckdb"))
    data_dir = os.environ.get("CLINICAL_DATA_DIR")
    demo_seed = os.environ.get("COHORTSHIELD_DEMO_SEED", "1") == "1"
    shift_dates = os.environ.get("COHORTSHIELD_SHIFT_DATES", "1") == "1"

    if not db_path.exists():
        if data_dir and Path(data_dir).is_dir():
            run_pipeline(data_dir=data_dir, db_path=db_path, shift_dates=shift_dates)
        elif demo_seed:
            with tempfile.TemporaryDirectory(prefix="cohortshield_demo_") as tmp:
                demo_dir = Path(tmp)
                build_hosted_demo_dataset(demo_dir)
                run_pipeline(
                    data_dir=demo_dir,
                    db_path=db_path,
                    shift_dates=shift_dates,
                    report_path="output/pipeline_report.json",
                )

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("src.api:app", host=host, port=port)


if __name__ == "__main__":
    main()
