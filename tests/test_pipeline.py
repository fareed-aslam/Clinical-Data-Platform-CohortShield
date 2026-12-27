"""End-to-end tests for ingestion, normalization, zero-PII privacy, and date-shifting invariance."""

from pathlib import Path

import duckdb

from src.attacks import _build_synthetic_attack_dataset
from src.pipeline import run_pipeline


def test_pipeline_rejections_and_accounting(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _build_synthetic_attack_dataset(data_dir)

    db_path = tmp_path / "clean.duckdb"
    summary = run_pipeline(data_dir, db_path=db_path, shift_dates=False, salt="test-salt-1234", report_path=None)

    # Zero silent drops: raw == clean + rejected for every table
    for tbl, counts in summary.table_counts.items():
        assert counts["raw_rows"] == counts["clean_rows"] + counts["rejected_rows"], f"Mismatch in {tbl}"

    # Verify exact expected clean counts and rejections
    assert summary.table_counts["patients"]["clean_rows"] == 15
    assert summary.table_counts["patients"]["rejected_rows"] == 1  # future 2099 DOB
    assert summary.table_counts["medications"]["rejected_rows"] == 1  # STOP < START
    assert summary.table_counts["observations"]["rejected_rows"] == 3  # wrong unit, Feb 30, orphan patient

    # Research question answer includes the mmol/mol converted HbA1c patient -> 15
    assert summary.research_question["answer"] == 15
    assert summary.privacy_audit["passed"] is True
    assert summary.privacy_audit["multi_unit_numeric_labs_remaining"] == 0

    # Double-check zero PII in final DuckDB tables (including rejected_records!)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        for tbl in ("patients", "conditions", "medications", "observations", "rejected_records"):
            rows = con.execute(f"SELECT * FROM {tbl}").fetchall()
            blob = " ".join(str(v) for r in rows for v in r if v is not None)
            assert "AliceTest" not in blob
            assert "SecretLast" not in blob
            assert "999-00-" not in blob
            assert "deadbeef-dead-beef" not in blob
    finally:
        con.close()


def test_date_shifting_preserves_exact_research_answer(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _build_synthetic_attack_dataset(data_dir)

    db_plain = tmp_path / "plain.duckdb"
    db_shifted = tmp_path / "shifted.duckdb"

    s_plain = run_pipeline(data_dir, db_path=db_plain, shift_dates=False, salt="shift-salt-99", report_path=None)
    s_shifted = run_pipeline(data_dir, db_path=db_shifted, shift_dates=True, salt="shift-salt-99", report_path=None)

    assert s_plain.research_question["answer"] == s_shifted.research_question["answer"] == 15

    # Verify birth dates were actually shifted in shifted DB
    c1 = duckdb.connect(str(db_plain), read_only=True)
    c2 = duckdb.connect(str(db_shifted), read_only=True)
    try:
        d1 = dict(c1.execute("SELECT patient_id, birth_date FROM patients").fetchall())
        d2 = dict(c2.execute("SELECT patient_id, birth_date FROM patients").fetchall())
        assert d1.keys() == d2.keys()
        assert any(d1[k] != d2[k] for k in d1), "Dates should be shifted when shift_dates=True"
    finally:
        c1.close()
        c2.close()
