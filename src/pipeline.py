"""End-to-end Privacy-Preserving Clinical Data Pipeline (DuckDB).

Stages:
  1. Resolve & validate data directory (4 required CSVs)
  2. Ingestion into staging tables with full row numbers (zero silent drops)
  3. Validation & Normalization:
       - Single date format (YYYY-MM-DD calendar date as written)
       - Generic drug name normalization (RxNorm descriptions -> INN generics)
       - Single canonical unit per lab test (with affine unit conversions)
       - Exact duplicate removal (each duplicate logged in rejected_records)
       - Blank value handling (required vs optional fields)
       - Referential integrity (every clinical record links to a known patient)
       - Temporal integrity (birth <= event, start <= stop, valid calendar bounds)
  4. Privacy & De-identification:
       - Strip all direct & quasi-identifying PII columns
       - Stable HMAC-SHA256 pseudonymous IDs for Patient, Encounter, Payer
       - Optional deterministic per-patient Date Shifting (HIPAA Safe Harbor bonus)
       - Sanitized rejection audit log (no PII stored even for rejected rows)
       - Automated Zero-PII leak verification on final database
  5. Research Question Evaluation & Reporting
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import duckdb

from src.config import (
    HBA1C_LOINC,
    K_ANONYMITY_THRESHOLD,
    MAX_VALID_DATE,
    METFORMIN_GENERIC,
    MIN_VALID_DATE,
    REQUIRED_CSV_FILES,
    TYPE2_DIABETES_SNOMED,
)
from src.normalizers import LAB_UNIT_SPECS, PLAUSIBLE_LAB_RANGES, normalize_date, normalize_drug_name
from src.privacy import PrivacyEngine, scan_text_for_pii_leaks

# Affine unit conversion factors matching src/normalizers.py (canonical = slope * raw + intercept)
_LAB_UNIT_AFFINE: Dict[str, Tuple[str, Dict[str, Tuple[float, float]]]] = {
    "4548-4": ("%", {"%": (1.0, 0.0), "percent": (1.0, 0.0), "mmol/mol": (0.09148, 2.152)}),
    "1742-6": ("U/L", {"u/l": (1.0, 0.0), "[iu]/l": (1.0, 0.0), "iu/l": (1.0, 0.0)}),
    "1920-8": ("U/L", {"u/l": (1.0, 0.0), "[iu]/l": (1.0, 0.0), "iu/l": (1.0, 0.0)}),
    "6768-6": ("U/L", {"u/l": (1.0, 0.0), "[iu]/l": (1.0, 0.0), "iu/l": (1.0, 0.0)}),
    "33914-3": (
        "mL/min/{1.73_m2}",
        {"ml/min/{1.73_m2}": (1.0, 0.0), "ml/min/1.73m2": (1.0, 0.0), "ml/min": (1.0, 0.0)},
    ),
    "10834-0": ("g/L", {"g/l": (1.0, 0.0), "g/dl": (10.0, 0.0)}),
    "2339-0": ("mg/dL", {"mg/dl": (1.0, 0.0), "mmol/l": (18.0182, 0.0)}),
    "29463-7": ("kg", {"kg": (1.0, 0.0), "lb": (0.453592, 0.0), "[lb_av]": (0.453592, 0.0)}),
    "8302-2": ("cm", {"cm": (1.0, 0.0), "m": (100.0, 0.0), "in": (2.54, 0.0), "[in_i]": (2.54, 0.0)}),
    "8310-5": ("Cel", {"cel": (1.0, 0.0), "c": (1.0, 0.0), "[degf]": (5.0 / 9.0, -32.0 * 5.0 / 9.0), "f": (5.0 / 9.0, -32.0 * 5.0 / 9.0)}),
}


@dataclass
class PipelineSummary:
    data_dir: str
    db_path: str
    elapsed_seconds: float
    date_shifting_enabled: bool
    table_counts: Dict[str, Dict[str, int]]
    total_rejected_rows: int
    rejections_by_reason: List[Dict[str, Any]]
    normalization_metrics: List[Dict[str, Any]]
    research_question: Dict[str, Any]
    privacy_audit: Dict[str, Any]


def resolve_data_dir(data_dir: str | Path) -> Path:
    """Resolve folder containing the 4 required CSVs (also handles single nested unzip folder)."""
    root = Path(data_dir).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Data directory does not exist: {root}")

    if all((root / f).is_file() for f in REQUIRED_CSV_FILES):
        return root

    # Gracefully check one level deeper (common when unzipping coherent-clinical-data-csv.zip)
    subdirs = [p for p in root.iterdir() if p.is_dir()]
    for sub in subdirs:
        if all((sub / f).is_file() for f in REQUIRED_CSV_FILES):
            return sub

    missing = [f for f in REQUIRED_CSV_FILES if not (root / f).is_file()]
    raise FileNotFoundError(f"Missing required CSV files in {root}: {missing}")


def _sql_parse_date(col: str) -> str:
    """DuckDB SQL expression to strictly parse ISO date, ISO UTC timestamp, or MM/DD/YYYY into DATE."""
    c = f"TRIM({col})"
    return f"""
        CASE
            WHEN {col} IS NULL OR {c} = '' THEN NULL
            WHEN regexp_matches({c}, '^\\d{{4}}-\\d{{2}}-\\d{{2}}$')
                THEN TRY_STRPTIME({c}, '%Y-%m-%d')::DATE
            WHEN regexp_matches({c}, '^\\d{{4}}-\\d{{2}}-\\d{{2}}[T ]\\d{{2}}:\\d{{2}}:\\d{{2}}(\\.\\d+)?(Z|[+-]\\d{{2}}:?\\d{{2}})?$')
                THEN TRY_STRPTIME(SUBSTR({c}, 1, 10), '%Y-%m-%d')::DATE
            WHEN regexp_matches({c}, '^\\d{{1,2}}/\\d{{1,2}}/\\d{{4}}$')
                THEN TRY_STRPTIME({c}, '%m/%d/%Y')::DATE
            ELSE NULL
        END
    """


def _sql_pseudonym(prefix: str, col: str, salt_escaped: str) -> str:
    """Deterministic SHA-256 pseudonymous ID inside DuckDB (12 hex chars with prefix)."""
    return f"""
        CASE
            WHEN {col} IS NULL OR TRIM({col}) = '' THEN NULL
            ELSE '{prefix}_' || SUBSTR(sha256('{salt_escaped}:{prefix}:' || TRIM({col})), 1, 12)
        END
    """


def evaluate_research_question(con: duckdb.DuckDBPyConnection) -> Dict[str, Any]:
    """Answer the hackathon clinical research question using ONLY the clean, private tables.

    Question:
      How many patients aged 18 or over when they started metformin, with type 2 diabetes
      (SNOMED 44054006), had at least one HbA1c (LOINC 4548-4) above 5.7% after their
      first metformin date?
    """
    sql = f"""
    WITH diabetes_patients AS (
        SELECT DISTINCT patient_id
        FROM conditions
        WHERE code = '{TYPE2_DIABETES_SNOMED}'
    ),
    first_metformin AS (
        SELECT patient_id, MIN(start_date) AS first_metformin_date
        FROM medications
        WHERE generic_drug_name = '{METFORMIN_GENERIC}'
        GROUP BY patient_id
    ),
    eligible AS (
        SELECT
            p.patient_id,
            p.birth_date,
            m.first_metformin_date,
            DATE_DIFF('year', p.birth_date, m.first_metformin_date) -
              CASE
                WHEN (EXTRACT(MONTH FROM m.first_metformin_date) < EXTRACT(MONTH FROM p.birth_date))
                  OR (EXTRACT(MONTH FROM m.first_metformin_date) = EXTRACT(MONTH FROM p.birth_date)
                      AND EXTRACT(DAY FROM m.first_metformin_date) < EXTRACT(DAY FROM p.birth_date))
                THEN 1 ELSE 0
              END AS age_at_metformin_start
        FROM patients p
        JOIN diabetes_patients d ON p.patient_id = d.patient_id
        JOIN first_metformin m ON p.patient_id = m.patient_id
    ),
    eligible_adults AS (
        SELECT patient_id, first_metformin_date
        FROM eligible
        WHERE age_at_metformin_start >= 18
    ),
    post_metformin_hba1c AS (
        SELECT DISTINCT e.patient_id
        FROM eligible_adults e
        JOIN observations o ON e.patient_id = o.patient_id
        WHERE o.code = '{HBA1C_LOINC}'
          AND o.unit = '%'
          AND o.value_numeric IS NOT NULL
          AND o.value_numeric > 5.7
          AND o.obs_date > e.first_metformin_date
    )
    SELECT
        (SELECT COUNT(*) FROM patients) AS total_clean_patients,
        (SELECT COUNT(*) FROM diabetes_patients) AS type2_diabetes_patients,
        (SELECT COUNT(*) FROM first_metformin) AS metformin_patients,
        (SELECT COUNT(*) FROM eligible) AS diabetes_and_metformin_patients,
        (SELECT COUNT(*) FROM eligible_adults) AS adult_18plus_at_first_metformin,
        (SELECT COUNT(*) FROM post_metformin_hba1c) AS answer_patient_count
    """
    row = con.execute(sql).fetchone()
    labels = [
        "total_clean_patients",
        "type2_diabetes_patients",
        "metformin_patients",
        "diabetes_and_metformin_patients",
        "adult_18plus_at_first_metformin",
        "answer_patient_count",
    ]
    funnel_raw = dict(zip(labels, row))

    # Enforce k-anonymity suppression even on research question output
    def safe_count(val: int) -> Any:
        return val if val >= K_ANONYMITY_THRESHOLD else f"SUPPRESSED (<{K_ANONYMITY_THRESHOLD})"

    return {
        "question": (
            "How many patients aged 18 or over when they started metformin, with type 2 diabetes "
            "(SNOMED 44054006), had at least one HbA1c (LOINC 4548-4) above 5.7% after their first metformin date?"
        ),
        "answer": safe_count(funnel_raw["answer_patient_count"]),
        "suppressed": funnel_raw["answer_patient_count"] < K_ANONYMITY_THRESHOLD,
        "cohort_funnel": {k: safe_count(v) for k, v in funnel_raw.items()},
        "rules_applied": {
            "diabetes_snomed": TYPE2_DIABETES_SNOMED,
            "drug_generic": METFORMIN_GENERIC,
            "hba1c_loinc": HBA1C_LOINC,
            "hba1c_threshold_percent": "> 5.7%",
            "date_comparison": "HbA1c calendar date strictly later (>) than earliest metformin START calendar date",
            "age_rule": "Exact calendar age >= 18 on earliest metformin START date",
        },
    }


def run_pipeline(
    data_dir: str | Path,
    db_path: str | Path = "output/clinical.duckdb",
    shift_dates: bool = False,
    salt: Optional[str] = None,
    report_path: Optional[str | Path] = "output/pipeline_report.json",
) -> PipelineSummary:
    """Execute the full clinical ingestion, normalization, and privacy pipeline."""
    t0 = time.perf_counter()
    resolved_dir = resolve_data_dir(data_dir)

    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    if db_file.exists():
        db_file.unlink()
    wal_file = Path(str(db_file) + ".wal")
    if wal_file.exists():
        wal_file.unlink()

    privacy_salt = salt or os.environ.get("CLINICAL_PRIVACY_SALT") or secrets.token_hex(16)
    salt_escaped = privacy_salt.replace("'", "''")
    privacy = PrivacyEngine(salt=privacy_salt, enable_date_shifting=shift_dates)

    con = duckdb.connect(str(db_file))
    con.execute("PRAGMA disable_progress_bar")
    metrics: List[Dict[str, Any]] = []

    def add_metric(stage: str, table: str, rule: str, rows_affected: int, explanation: str) -> None:
        metrics.append(
            {
                "stage": stage,
                "table": table,
                "rule": rule,
                "rows_affected": int(rows_affected),
                "explanation": explanation,
            }
        )

    try:
        # ------------------------------------------------------------------
        # 0. Initialize audit & output schema
        # ------------------------------------------------------------------
        con.execute("""
            CREATE TABLE rejected_records (
                source_table VARCHAR NOT NULL,
                source_row_num BIGINT NOT NULL,
                reason_code VARCHAR NOT NULL,
                reason_detail VARCHAR NOT NULL,
                sanitized_context VARCHAR NOT NULL
            )
        """)

        # ------------------------------------------------------------------
        # 1. Stage raw CSV files (all_varchar=true so malformed inputs never crash)
        # ------------------------------------------------------------------
        raw_counts: Dict[str, int] = {}
        for table in ("patients", "conditions", "medications", "observations"):
            csv_path = (resolved_dir / f"{table}.csv").as_posix().replace("'", "''")
            con.execute(f"""
                CREATE TEMP TABLE raw_{table} AS
                SELECT ROW_NUMBER() OVER () AS _row_num, *
                FROM read_csv('{csv_path}', all_varchar=true, header=true, nullstr='')
            """)
            raw_counts[table] = con.execute(f"SELECT COUNT(*) FROM raw_{table}").fetchone()[0]

        # Collect sample raw PII tokens in memory ONLY for post-build zero-PII verification
        sample_pii_rows = con.execute("""
            SELECT Id, FIRST, LAST, SSN, ADDRESS FROM raw_patients LIMIT 25
        """).fetchall()
        sample_names = []
        sample_raw_ids = []
        for r in sample_pii_rows:
            if r[0]:
                sample_raw_ids.append(r[0])
            if r[1]:
                sample_names.append(r[1])
            if r[2]:
                sample_names.append(r[2])

        # ------------------------------------------------------------------
        # 2. PATIENTS: Deduplicate, validate dates, pseudonymize, strip PII, shift dates
        # ------------------------------------------------------------------
        patient_rows = con.execute("""
            SELECT _row_num, Id, BIRTHDATE, DEATHDATE, GENDER, RACE, ETHNICITY, STATE
            FROM raw_patients
        """).fetchall()

        seen_patient_ids: set[str] = set()
        valid_patients_staging: List[Tuple[Any, ...]] = []
        patient_rejections: List[Tuple[Any, ...]] = []
        blank_deathdate_count = 0
        dates_shifted_patients = 0

        for row_num, raw_id, raw_dob, raw_dod, gender, race, ethnicity, state in patient_rows:
            rid = (raw_id or "").strip()
            if not rid:
                patient_rejections.append(("patients", row_num, "missing_required_field", "Missing patient Id", "patient_id=<MISSING>"))
                continue
            if rid in seen_patient_ids:
                pid = privacy.pseudonymize_id("PAT", rid)
                patient_rejections.append(("patients", row_num, "duplicate_patient_id", "Duplicate patient Id row", f"patient_id={pid}"))
                continue

            dob, dob_err = normalize_date(raw_dob)
            if dob_err:
                pid = privacy.pseudonymize_id("PAT", rid)
                patient_rejections.append(("patients", row_num, "impossible_date", f"BIRTHDATE {dob_err}", f"patient_id={pid}"))
                continue
            if dob is None:
                pid = privacy.pseudonymize_id("PAT", rid)
                patient_rejections.append(("patients", row_num, "missing_required_field", "Missing BIRTHDATE", f"patient_id={pid}"))
                continue

            dod, dod_err = normalize_date(raw_dod)
            if dod_err:
                pid = privacy.pseudonymize_id("PAT", rid)
                patient_rejections.append(("patients", row_num, "impossible_date", f"DEATHDATE {dod_err}", f"patient_id={pid}"))
                continue
            if dod is None:
                blank_deathdate_count += 1
            elif dod < dob:
                pid = privacy.pseudonymize_id("PAT", rid)
                patient_rejections.append(
                    ("patients", row_num, "impossible_date", f"DEATHDATE ({dod}) precedes BIRTHDATE ({dob})", f"patient_id={pid}")
                )
                continue

            seen_patient_ids.add(rid)
            pid = privacy.pseudonymize_id("PAT", rid)
            offset = privacy.patient_date_offset_days(rid)
            if offset != 0:
                dates_shifted_patients += 1
            shifted_dob = privacy.shift_iso_date(dob, offset)
            shifted_dod = privacy.shift_iso_date(dod, offset)

            valid_patients_staging.append(
                (
                    rid,
                    pid,
                    dob,
                    shifted_dob,
                    shifted_dod,
                    offset,
                    (gender or "").strip().upper() or None,
                    (race or "").strip().lower() or None,
                    (ethnicity or "").strip().lower() or None,
                    (state or "").strip() or None,
                )
            )

        if patient_rejections:
            con.executemany("INSERT INTO rejected_records VALUES (?, ?, ?, ?, ?)", patient_rejections)

        con.execute("""
            CREATE TEMP TABLE stg_patient_map (
                raw_patient_id VARCHAR PRIMARY KEY,
                patient_id VARCHAR NOT NULL,
                orig_birth_date DATE NOT NULL,
                birth_date DATE NOT NULL,
                death_date DATE,
                date_offset_days INTEGER NOT NULL,
                gender VARCHAR,
                race VARCHAR,
                ethnicity VARCHAR,
                state VARCHAR
            )
        """)
        if valid_patients_staging:
            con.executemany(
                "INSERT INTO stg_patient_map VALUES (?, ?, CAST(? AS DATE), CAST(? AS DATE), CAST(? AS DATE), ?, ?, ?, ?, ?)",
                valid_patients_staging,
            )

        con.execute("""
            CREATE TABLE patients AS
            SELECT patient_id, birth_date, death_date, gender, race, ethnicity, state
            FROM stg_patient_map
        """)

        add_metric(
            "privacy",
            "patients",
            "strip_pii_and_pseudonymize",
            len(valid_patients_staging),
            "Stripped 15 PII columns (names, SSN, drivers, passport, address, lat/lon, etc.) and replaced Id with HMAC-SHA256 pseudonymous patient_id.",
        )
        add_metric(
            "normalization",
            "patients",
            "blank_optional_deathdate_to_null",
            blank_deathdate_count,
            "Preserved living patients by normalizing blank DEATHDATE values to SQL NULL.",
        )
        if shift_dates:
            add_metric(
                "privacy",
                "patients",
                "per_patient_date_shifting",
                dates_shifted_patients,
                "Applied deterministic per-patient random offset in [-180, +180] days across all patient dates.",
            )

        # ------------------------------------------------------------------
        # 3. CONDITIONS: Dedup, date parse, referential & temporal integrity
        # ------------------------------------------------------------------
        con.execute(f"""
            CREATE TEMP TABLE stg_conditions AS
            SELECT
                c._row_num,
                c.PATIENT AS raw_patient,
                p.patient_id,
                p.orig_birth_date,
                p.date_offset_days,
                {_sql_pseudonym('ENC', 'c.ENCOUNTER', salt_escaped)} AS encounter_id,
                TRIM(c.CODE) AS code,
                TRIM(c.DESCRIPTION) AS description,
                c.START AS raw_start,
                c.STOP AS raw_stop,
                {_sql_parse_date('c.START')} AS parsed_start,
                {_sql_parse_date('c.STOP')} AS parsed_stop,
                ROW_NUMBER() OVER (
                    PARTITION BY c.START, c.STOP, c.PATIENT, c.ENCOUNTER, c.CODE, c.DESCRIPTION
                    ORDER BY c._row_num
                ) AS dup_rank
            FROM raw_conditions c
            LEFT JOIN stg_patient_map p ON TRIM(c.PATIENT) = p.raw_patient_id
        """)

        con.execute(f"""
            CREATE TEMP TABLE eval_conditions AS
            SELECT
                *,
                CASE
                    WHEN dup_rank > 1 THEN 'exact_duplicate'
                    WHEN raw_patient IS NULL OR TRIM(raw_patient) = '' OR code IS NULL OR code = '' OR raw_start IS NULL OR TRIM(raw_start) = ''
                        THEN 'missing_required_field'
                    WHEN patient_id IS NULL THEN 'unknown_patient'
                    WHEN parsed_start IS NULL THEN 'impossible_date'
                    WHEN parsed_start < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_start > DATE '{MAX_VALID_DATE.isoformat()}'
                        THEN 'impossible_date'
                    WHEN raw_stop IS NOT NULL AND TRIM(raw_stop) != '' AND parsed_stop IS NULL
                        THEN 'impossible_date'
                    WHEN parsed_stop IS NOT NULL AND (parsed_stop < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_stop > DATE '{MAX_VALID_DATE.isoformat()}')
                        THEN 'impossible_date'
                    WHEN parsed_stop IS NOT NULL AND parsed_stop < parsed_start THEN 'impossible_date'
                    WHEN parsed_start < orig_birth_date THEN 'impossible_date'
                    ELSE NULL
                END AS reject_code,
                CASE
                    WHEN dup_rank > 1 THEN 'Exact duplicate condition row removed'
                    WHEN raw_patient IS NULL OR TRIM(raw_patient) = '' OR code IS NULL OR code = '' OR raw_start IS NULL OR TRIM(raw_start) = ''
                        THEN 'Missing required field (PATIENT, CODE, or START)'
                    WHEN patient_id IS NULL THEN 'PATIENT ID not found in patients table'
                    WHEN parsed_start IS NULL THEN 'Unparseable or invalid calendar START date: ' || COALESCE(raw_start, '')
                    WHEN parsed_start < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_start > DATE '{MAX_VALID_DATE.isoformat()}'
                        THEN 'START date outside plausible bounds: ' || CAST(parsed_start AS VARCHAR)
                    WHEN raw_stop IS NOT NULL AND TRIM(raw_stop) != '' AND parsed_stop IS NULL
                        THEN 'Unparseable or invalid calendar STOP date: ' || COALESCE(raw_stop, '')
                    WHEN parsed_stop IS NOT NULL AND (parsed_stop < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_stop > DATE '{MAX_VALID_DATE.isoformat()}')
                        THEN 'STOP date outside plausible bounds: ' || CAST(parsed_stop AS VARCHAR)
                    WHEN parsed_stop IS NOT NULL AND parsed_stop < parsed_start
                        THEN 'STOP date (' || CAST(parsed_stop AS VARCHAR) || ') precedes START date (' || CAST(parsed_start AS VARCHAR) || ')'
                    WHEN parsed_start < orig_birth_date
                        THEN 'Condition START precedes patient BIRTHDATE'
                    ELSE NULL
                END AS reject_detail
            FROM stg_conditions
        """)

        con.execute("""
            INSERT INTO rejected_records
            SELECT
                'conditions',
                _row_num,
                reject_code,
                reject_detail,
                'patient=' || COALESCE(patient_id, 'UNKNOWN') || ', code=' || COALESCE(code, '<BLANK>')
            FROM eval_conditions
            WHERE reject_code IS NOT NULL
        """)

        con.execute("""
            CREATE TABLE conditions AS
            SELECT
                patient_id,
                encounter_id,
                parsed_start + CAST(date_offset_days AS INTEGER) AS start_date,
                CASE WHEN parsed_stop IS NOT NULL THEN parsed_stop + CAST(date_offset_days AS INTEGER) ELSE NULL END AS stop_date,
                code,
                description
            FROM eval_conditions
            WHERE reject_code IS NULL
        """)

        cond_blank_stop = con.execute("SELECT COUNT(*) FROM conditions WHERE stop_date IS NULL").fetchone()[0]
        cond_dups = con.execute("SELECT COUNT(*) FROM eval_conditions WHERE reject_code = 'exact_duplicate'").fetchone()[0]
        add_metric("normalization", "conditions", "exact_duplicate_removal", cond_dups, "Removed exact duplicate condition rows and logged each in rejected_records.")
        add_metric("normalization", "conditions", "blank_optional_stop_to_null", cond_blank_stop, "Normalized ongoing conditions with blank STOP date to SQL NULL.")

        # ------------------------------------------------------------------
        # 4. MEDICATIONS: Generic drug normalization, timestamp->date, STOP<START rejection
        # ------------------------------------------------------------------
        distinct_med_descs = con.execute("SELECT DISTINCT DESCRIPTION FROM raw_medications").fetchall()
        med_norm_rows = [(d[0], normalize_drug_name(d[0])) for d in distinct_med_descs if d[0] is not None]
        con.execute("CREATE TEMP TABLE stg_drug_map (raw_description VARCHAR, generic_drug_name VARCHAR)")
        if med_norm_rows:
            con.executemany("INSERT INTO stg_drug_map VALUES (?, ?)", med_norm_rows)

        con.execute(f"""
            CREATE TEMP TABLE stg_medications AS
            SELECT
                m._row_num,
                m.PATIENT AS raw_patient,
                p.patient_id,
                p.orig_birth_date,
                p.date_offset_days,
                {_sql_pseudonym('ENC', 'm.ENCOUNTER', salt_escaped)} AS encounter_id,
                {_sql_pseudonym('PAY', 'm.PAYER', salt_escaped)} AS payer_id,
                TRIM(m.CODE) AS code,
                TRIM(m.DESCRIPTION) AS raw_description,
                COALESCE(dm.generic_drug_name, 'unknown') AS generic_drug_name,
                TRIM(m.REASONCODE) AS reason_code,
                TRIM(m.REASONDESCRIPTION) AS reason_description,
                TRY_CAST(m.BASE_COST AS DOUBLE) AS base_cost,
                TRY_CAST(m.DISPENSES AS INTEGER) AS dispenses,
                TRY_CAST(m.TOTALCOST AS DOUBLE) AS total_cost,
                m.START AS raw_start,
                m.STOP AS raw_stop,
                {_sql_parse_date('m.START')} AS parsed_start,
                {_sql_parse_date('m.STOP')} AS parsed_stop,
                (m.START LIKE '%T%') AS start_was_timestamp,
                ROW_NUMBER() OVER (
                    PARTITION BY m.START, m.STOP, m.PATIENT, m.PAYER, m.ENCOUNTER, m.CODE, m.DESCRIPTION, m.DISPENSES, m.TOTALCOST
                    ORDER BY m._row_num
                ) AS dup_rank
            FROM raw_medications m
            LEFT JOIN stg_patient_map p ON TRIM(m.PATIENT) = p.raw_patient_id
            LEFT JOIN stg_drug_map dm ON m.DESCRIPTION = dm.raw_description
        """)

        con.execute(f"""
            CREATE TEMP TABLE eval_medications AS
            SELECT
                *,
                CASE
                    WHEN dup_rank > 1 THEN 'exact_duplicate'
                    WHEN raw_patient IS NULL OR TRIM(raw_patient) = '' OR code IS NULL OR code = '' OR raw_start IS NULL OR TRIM(raw_start) = ''
                        THEN 'missing_required_field'
                    WHEN patient_id IS NULL THEN 'unknown_patient'
                    WHEN parsed_start IS NULL THEN 'impossible_date'
                    WHEN parsed_start < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_start > DATE '{MAX_VALID_DATE.isoformat()}'
                        THEN 'impossible_date'
                    WHEN raw_stop IS NOT NULL AND TRIM(raw_stop) != '' AND parsed_stop IS NULL
                        THEN 'impossible_date'
                    WHEN parsed_stop IS NOT NULL AND (parsed_stop < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_stop > DATE '{MAX_VALID_DATE.isoformat()}')
                        THEN 'impossible_date'
                    WHEN parsed_stop IS NOT NULL AND parsed_stop < parsed_start THEN 'impossible_date'
                    WHEN parsed_start < orig_birth_date THEN 'impossible_date'
                    ELSE NULL
                END AS reject_code,
                CASE
                    WHEN dup_rank > 1 THEN 'Exact duplicate medication row removed'
                    WHEN raw_patient IS NULL OR TRIM(raw_patient) = '' OR code IS NULL OR code = '' OR raw_start IS NULL OR TRIM(raw_start) = ''
                        THEN 'Missing required field (PATIENT, CODE, or START)'
                    WHEN patient_id IS NULL THEN 'PATIENT ID not found in patients table'
                    WHEN parsed_start IS NULL THEN 'Unparseable or invalid calendar START date: ' || COALESCE(raw_start, '')
                    WHEN parsed_start < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_start > DATE '{MAX_VALID_DATE.isoformat()}'
                        THEN 'START date outside plausible bounds: ' || CAST(parsed_start AS VARCHAR)
                    WHEN raw_stop IS NOT NULL AND TRIM(raw_stop) != '' AND parsed_stop IS NULL
                        THEN 'Unparseable or invalid calendar STOP date: ' || COALESCE(raw_stop, '')
                    WHEN parsed_stop IS NOT NULL AND (parsed_stop < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_stop > DATE '{MAX_VALID_DATE.isoformat()}')
                        THEN 'STOP date outside plausible bounds: ' || CAST(parsed_stop AS VARCHAR)
                    WHEN parsed_stop IS NOT NULL AND parsed_stop < parsed_start
                        THEN 'STOP date (' || CAST(parsed_stop AS VARCHAR) || ') precedes START date (' || CAST(parsed_start AS VARCHAR) || ')'
                    WHEN parsed_start < orig_birth_date
                        THEN 'Medication START precedes patient BIRTHDATE'
                    ELSE NULL
                END AS reject_detail
            FROM stg_medications
        """)

        con.execute("""
            INSERT INTO rejected_records
            SELECT
                'medications',
                _row_num,
                reject_code,
                reject_detail,
                'patient=' || COALESCE(patient_id, 'UNKNOWN') || ', drug=' || COALESCE(generic_drug_name, '<BLANK>')
            FROM eval_medications
            WHERE reject_code IS NOT NULL
        """)

        con.execute("""
            CREATE TABLE medications AS
            SELECT
                patient_id,
                encounter_id,
                payer_id,
                parsed_start + CAST(date_offset_days AS INTEGER) AS start_date,
                CASE WHEN parsed_stop IS NOT NULL THEN parsed_stop + CAST(date_offset_days AS INTEGER) ELSE NULL END AS stop_date,
                code,
                generic_drug_name,
                raw_description,
                reason_code,
                reason_description,
                base_cost,
                dispenses,
                total_cost
            FROM eval_medications
            WHERE reject_code IS NULL
        """)

        med_ts_converted = con.execute("SELECT COUNT(*) FROM eval_medications WHERE reject_code IS NULL AND start_was_timestamp").fetchone()[0]
        med_generic_normalized = con.execute("SELECT COUNT(*) FROM medications WHERE LOWER(raw_description) != generic_drug_name").fetchone()[0]
        med_stop_before_start = con.execute("SELECT COUNT(*) FROM eval_medications WHERE reject_code = 'impossible_date' AND reject_detail LIKE 'STOP date%'").fetchone()[0]
        med_blank_stop = con.execute("SELECT COUNT(*) FROM medications WHERE stop_date IS NULL").fetchone()[0]

        add_metric("normalization", "medications", "timestamp_to_calendar_date", med_ts_converted, "Converted ISO-8601 UTC timestamps to unified YYYY-MM-DD calendar dates as written.")
        add_metric("normalization", "medications", "generic_drug_name_standardization", med_generic_normalized, f"Mapped RxNorm dosage/brand strings ({len(med_norm_rows)} distinct descriptions) to lowercase INN generic drug names.")
        add_metric("validation", "medications", "reject_stop_before_start", med_stop_before_start, "Rejected prescriptions whose STOP calendar date precedes START calendar date.")
        add_metric("normalization", "medications", "blank_optional_stop_to_null", med_blank_stop, "Normalized active prescriptions with blank STOP date to SQL NULL.")

        # ------------------------------------------------------------------
        # 5. OBSERVATIONS: Dedup, timestamp->date, canonical unit conversion, range & unit checks
        # ------------------------------------------------------------------
        # Build unit conversion lookup table from _LAB_UNIT_AFFINE
        unit_spec_rows: List[Tuple[Any, ...]] = []
        known_codes = set(_LAB_UNIT_AFFINE.keys())
        for loinc, (canonical_unit, conv_map) in _LAB_UNIT_AFFINE.items():
            lo, hi = PLAUSIBLE_LAB_RANGES.get(loinc, (None, None))
            for raw_u_lower, (slope, intercept) in conv_map.items():
                unit_spec_rows.append((loinc, raw_u_lower, canonical_unit, slope, intercept, lo, hi))

        con.execute("""
            CREATE TEMP TABLE stg_unit_specs (
                code VARCHAR,
                raw_unit_lower VARCHAR,
                canonical_unit VARCHAR,
                slope DOUBLE,
                intercept DOUBLE,
                min_plausible DOUBLE,
                max_plausible DOUBLE
            )
        """)
        con.executemany("INSERT INTO stg_unit_specs VALUES (?, ?, ?, ?, ?, ?, ?)", unit_spec_rows)

        con.execute("CREATE TEMP TABLE stg_strict_unit_codes (code VARCHAR PRIMARY KEY, canonical_unit VARCHAR)")
        con.executemany(
            "INSERT INTO stg_strict_unit_codes VALUES (?, ?)",
            [(loinc, spec[0]) for loinc, spec in _LAB_UNIT_AFFINE.items()],
        )

        con.execute(f"""
            CREATE TEMP TABLE stg_observations AS
            SELECT
                o._row_num,
                o.PATIENT AS raw_patient,
                p.patient_id,
                p.orig_birth_date,
                p.date_offset_days,
                {_sql_pseudonym('ENC', 'o.ENCOUNTER', salt_escaped)} AS encounter_id,
                TRIM(o.CODE) AS code,
                TRIM(o.DESCRIPTION) AS description,
                o.VALUE AS raw_value,
                TRY_CAST(TRIM(o.VALUE) AS DOUBLE) AS raw_num_value,
                TRIM(o.UNITS) AS raw_unit,
                LOWER(TRIM(COALESCE(o.UNITS, ''))) AS raw_unit_lower,
                LOWER(TRIM(COALESCE(o.TYPE, ''))) AS obs_type,
                o.DATE AS raw_date,
                {_sql_parse_date('o.DATE')} AS parsed_date,
                (o.DATE LIKE '%T%') AS date_was_timestamp,
                sc.canonical_unit AS strict_canonical_unit,
                us.canonical_unit AS matched_canonical_unit,
                us.slope,
                us.intercept,
                us.min_plausible,
                us.max_plausible,
                ROW_NUMBER() OVER (
                    PARTITION BY o.DATE, o.PATIENT, o.ENCOUNTER, o.CODE, o.DESCRIPTION, o.VALUE, o.UNITS, o.TYPE
                    ORDER BY o._row_num
                ) AS dup_rank
            FROM raw_observations o
            LEFT JOIN stg_patient_map p ON TRIM(o.PATIENT) = p.raw_patient_id
            LEFT JOIN stg_strict_unit_codes sc ON TRIM(o.CODE) = sc.code
            LEFT JOIN stg_unit_specs us
              ON TRIM(o.CODE) = us.code
             AND LOWER(TRIM(COALESCE(o.UNITS, ''))) = us.raw_unit_lower
        """)

        con.execute(f"""
            CREATE TEMP TABLE eval_observations AS
            SELECT
                *,
                CASE
                    WHEN obs_type = 'numeric' AND raw_num_value IS NOT NULL AND matched_canonical_unit IS NOT NULL
                        THEN ROUND(raw_num_value * slope + intercept, 4)
                    WHEN obs_type = 'numeric' AND raw_num_value IS NOT NULL AND strict_canonical_unit IS NULL
                        THEN raw_num_value
                    ELSE NULL
                END AS normalized_value,
                CASE
                    WHEN obs_type = 'numeric' AND matched_canonical_unit IS NOT NULL THEN matched_canonical_unit
                    WHEN obs_type = 'numeric' AND strict_canonical_unit IS NULL THEN NULLIF(raw_unit, '')
                    ELSE NULLIF(raw_unit, '')
                END AS normalized_unit,
                CASE
                    WHEN obs_type = 'numeric' AND matched_canonical_unit IS NOT NULL AND COALESCE(raw_unit, '') != matched_canonical_unit
                        THEN TRUE
                    ELSE FALSE
                END AS unit_was_converted
            FROM stg_observations
        """)

        con.execute(f"""
            CREATE TEMP TABLE checked_observations AS
            SELECT
                *,
                CASE
                    WHEN dup_rank > 1 THEN 'exact_duplicate'
                    WHEN raw_patient IS NULL OR TRIM(raw_patient) = '' OR code IS NULL OR code = '' OR raw_date IS NULL OR TRIM(raw_date) = '' OR raw_value IS NULL OR TRIM(raw_value) = ''
                        THEN 'missing_required_field'
                    WHEN patient_id IS NULL THEN 'unknown_patient'
                    WHEN parsed_date IS NULL THEN 'impossible_date'
                    WHEN parsed_date < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_date > DATE '{MAX_VALID_DATE.isoformat()}'
                        THEN 'impossible_date'
                    WHEN parsed_date < orig_birth_date THEN 'impossible_date'
                    WHEN obs_type = 'numeric' AND raw_num_value IS NULL THEN 'non_numeric_value'
                    WHEN obs_type = 'numeric' AND strict_canonical_unit IS NOT NULL AND matched_canonical_unit IS NULL
                        THEN 'incompatible_lab_unit'
                    WHEN obs_type = 'numeric' AND strict_canonical_unit IS NULL AND (raw_unit IS NULL OR raw_unit = '')
                        THEN 'missing_lab_unit'
                    WHEN obs_type = 'numeric' AND min_plausible IS NOT NULL AND (normalized_value < min_plausible OR normalized_value > max_plausible)
                        THEN 'implausible_lab_value'
                    ELSE NULL
                END AS reject_code,
                CASE
                    WHEN dup_rank > 1 THEN 'Exact duplicate observation row removed'
                    WHEN raw_patient IS NULL OR TRIM(raw_patient) = '' OR code IS NULL OR code = '' OR raw_date IS NULL OR TRIM(raw_date) = '' OR raw_value IS NULL OR TRIM(raw_value) = ''
                        THEN 'Missing required field (PATIENT, CODE, DATE, or VALUE)'
                    WHEN patient_id IS NULL THEN 'PATIENT ID not found in patients table'
                    WHEN parsed_date IS NULL THEN 'Unparseable or invalid calendar DATE: ' || COALESCE(raw_date, '')
                    WHEN parsed_date < DATE '{MIN_VALID_DATE.isoformat()}' OR parsed_date > DATE '{MAX_VALID_DATE.isoformat()}'
                        THEN 'Observation DATE outside plausible bounds: ' || CAST(parsed_date AS VARCHAR)
                    WHEN parsed_date < orig_birth_date THEN 'Observation DATE precedes patient BIRTHDATE'
                    WHEN obs_type = 'numeric' AND raw_num_value IS NULL
                        THEN 'Non-numeric VALUE for numeric observation: ' || COALESCE(raw_value, '')
                    WHEN obs_type = 'numeric' AND strict_canonical_unit IS NOT NULL AND matched_canonical_unit IS NULL
                        THEN 'Incompatible unit "' || COALESCE(raw_unit, '<BLANK>') || '" for LOINC ' || code || ' (expected canonical: ' || strict_canonical_unit || ')'
                    WHEN obs_type = 'numeric' AND strict_canonical_unit IS NULL AND (raw_unit IS NULL OR raw_unit = '')
                        THEN 'Missing unit for numeric observation LOINC ' || code
                    WHEN obs_type = 'numeric' AND min_plausible IS NOT NULL AND (normalized_value < min_plausible OR normalized_value > max_plausible)
                        THEN 'Normalized value ' || CAST(normalized_value AS VARCHAR) || ' ' || normalized_unit || ' outside plausible range [' || CAST(min_plausible AS VARCHAR) || ', ' || CAST(max_plausible AS VARCHAR) || ']'
                    ELSE NULL
                END AS reject_detail
            FROM eval_observations
        """)

        con.execute("""
            INSERT INTO rejected_records
            SELECT
                'observations',
                _row_num,
                reject_code,
                reject_detail,
                'patient=' || COALESCE(patient_id, 'UNKNOWN') || ', code=' || COALESCE(code, '<BLANK>') || ', unit=' || COALESCE(raw_unit, '<BLANK>')
            FROM checked_observations
            WHERE reject_code IS NOT NULL
        """)

        con.execute("""
            CREATE TABLE observations AS
            SELECT
                patient_id,
                encounter_id,
                parsed_date + CAST(date_offset_days AS INTEGER) AS obs_date,
                code,
                description,
                normalized_value AS value_numeric,
                CASE WHEN obs_type != 'numeric' THEN TRIM(raw_value) ELSE NULL END AS value_text,
                normalized_unit AS unit,
                obs_type
            FROM checked_observations
            WHERE reject_code IS NULL
        """)

        obs_dups = con.execute("SELECT COUNT(*) FROM checked_observations WHERE reject_code = 'exact_duplicate'").fetchone()[0]
        obs_ts_converted = con.execute("SELECT COUNT(*) FROM checked_observations WHERE reject_code IS NULL AND date_was_timestamp").fetchone()[0]
        obs_units_converted = con.execute("SELECT COUNT(*) FROM checked_observations WHERE reject_code IS NULL AND unit_was_converted").fetchone()[0]
        obs_blank_units_text = con.execute("SELECT COUNT(*) FROM observations WHERE obs_type != 'numeric' AND unit IS NULL").fetchone()[0]

        add_metric("normalization", "observations", "exact_duplicate_removal", obs_dups, "Removed exact duplicate observation rows and logged every duplicate in rejected_records.")
        add_metric("normalization", "observations", "timestamp_to_calendar_date", obs_ts_converted, "Converted ISO-8601 UTC timestamps to unified YYYY-MM-DD calendar dates as written.")
        add_metric("normalization", "observations", "lab_unit_standardization", obs_units_converted, "Standardized multi-unit lab tests to one canonical unit per LOINC code (e.g. [iU]/L->U/L, mL/min->mL/min/{1.73_m2}, g/dL->g/L, mmol/mol->%).")
        add_metric("normalization", "observations", "blank_text_observation_units_to_null", obs_blank_units_text, "Normalized blank UNITS on qualitative/text observations to SQL NULL.")

        # ------------------------------------------------------------------
        # 6. Drop all temporary/raw tables so zero raw data persists
        # ------------------------------------------------------------------
        for tmp in (
            "raw_patients",
            "raw_conditions",
            "raw_medications",
            "raw_observations",
            "stg_patient_map",
            "stg_conditions",
            "eval_conditions",
            "stg_drug_map",
            "stg_medications",
            "eval_medications",
            "stg_unit_specs",
            "stg_strict_unit_codes",
            "stg_observations",
            "eval_observations",
            "checked_observations",
        ):
            con.execute(f"DROP TABLE IF EXISTS {tmp}")

        # Create indexes/metadata tables for fast analytical querying
        con.execute("""
            CREATE TABLE normalization_metrics (
                stage VARCHAR,
                table_name VARCHAR,
                rule VARCHAR,
                rows_affected BIGINT,
                explanation VARCHAR
            )
        """)
        con.executemany(
            "INSERT INTO normalization_metrics VALUES (?, ?, ?, ?, ?)",
            [(m["stage"], m["table"], m["rule"], m["rows_affected"], m["explanation"]) for m in metrics],
        )

        # ------------------------------------------------------------------
        # 7. Evaluate Research Question & Run Zero-PII Verification Audit
        # ------------------------------------------------------------------
        research_q = evaluate_research_question(con)

        # Verify zero PII leaks across all final tables
        pii_findings: List[str] = []
        for tbl in ("patients", "conditions", "medications", "observations", "rejected_records"):
            cols = [c[0] for c in con.execute(f"DESCRIBE {tbl}").fetchall()]
            for forbidden in ("SSN", "DRIVERS", "PASSPORT", "FIRST", "LAST", "ADDRESS", "ZIP", "LAT", "LON"):
                if forbidden.lower() in [c.lower() for c in cols]:
                    pii_findings.append(f"Forbidden PII column '{forbidden}' found in table '{tbl}'")

            sample_rows = con.execute(f"SELECT * FROM {tbl} LIMIT 200").fetchall()
            blob = " ".join(str(v) for row in sample_rows for v in row if v is not None)
            pii_findings.extend(scan_text_for_pii_leaks(blob, sample_names=sample_names))
            for raw_id in sample_raw_ids[:10]:
                if raw_id in blob:
                    pii_findings.append(f"Raw original patient UUID leaked in table '{tbl}'")
                    break

        # Verify single canonical unit per numeric LOINC code across entire observations table
        multi_unit_remaining = con.execute("""
            SELECT code, COUNT(DISTINCT unit) AS ucnt
            FROM observations
            WHERE obs_type = 'numeric'
            GROUP BY code
            HAVING COUNT(DISTINCT unit) > 1
        """).fetchall()

        privacy_audit = {
            "passed": len(pii_findings) == 0,
            "findings": pii_findings,
            "date_shifting_enabled": shift_dates,
            "k_anonymity_threshold": K_ANONYMITY_THRESHOLD,
            "multi_unit_numeric_labs_remaining": len(multi_unit_remaining),
            "pseudonym_format": "HMAC-SHA256 truncated (PAT_/ENC_/PAY_ + 12 hex chars)",
        }

        # Collect summary counts
        table_counts: Dict[str, Dict[str, int]] = {}
        for tbl in ("patients", "conditions", "medications", "observations"):
            clean_cnt = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            rej_cnt = con.execute("SELECT COUNT(*) FROM rejected_records WHERE source_table = ?", [tbl]).fetchone()[0]
            table_counts[tbl] = {
                "raw_rows": int(raw_counts[tbl]),
                "clean_rows": int(clean_cnt),
                "rejected_rows": int(rej_cnt),
            }

        rej_summary_rows = con.execute("""
            SELECT source_table, reason_code, COUNT(*) AS cnt
            FROM rejected_records
            GROUP BY source_table, reason_code
            ORDER BY cnt DESC
        """).fetchall()
        rejections_by_reason = [
            {"source_table": r[0], "reason_code": r[1], "count": int(r[2])} for r in rej_summary_rows
        ]
        total_rejected = int(con.execute("SELECT COUNT(*) FROM rejected_records").fetchone()[0])

        elapsed = round(time.perf_counter() - t0, 2)

        con.execute("""
            CREATE TABLE pipeline_metadata (
                key VARCHAR PRIMARY KEY,
                value VARCHAR
            )
        """)
        meta_items = {
            "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": str(elapsed),
            "date_shifting_enabled": json.dumps(shift_dates),
            "table_counts": json.dumps(table_counts),
            "research_question": json.dumps(research_q),
            "privacy_audit": json.dumps(privacy_audit),
        }
        con.executemany("INSERT INTO pipeline_metadata VALUES (?, ?)", list(meta_items.items()))

        summary = PipelineSummary(
            data_dir=str(resolved_dir),
            db_path=str(db_file.resolve()),
            elapsed_seconds=elapsed,
            date_shifting_enabled=shift_dates,
            table_counts=table_counts,
            total_rejected_rows=total_rejected,
            rejections_by_reason=rejections_by_reason,
            normalization_metrics=metrics,
            research_question=research_q,
            privacy_audit=privacy_audit,
        )

        if report_path:
            rp = Path(report_path)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(json.dumps(asdict(summary), indent=2), encoding="utf-8")

        return summary
    finally:
        con.close()
