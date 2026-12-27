"""Privacy-Preserving Clinical Query API (FastAPI).

Strict privacy invariants:
  - Never returns individual patient records, raw IDs, names, addresses, or SSNs.
  - Only returns aggregate patient counts when count >= 10 (k-anonymity).
  - Protects against multi-query differencing attacks via DifferencingGuard.
  - Serves an interactive Researcher & Privacy Audit dashboard at '/'.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Literal, Optional

import duckdb
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import K_ANONYMITY_THRESHOLD
from src.differencing_guard import DifferencingGuard
from src.pipeline import evaluate_research_question


class CohortQueryRequest(BaseModel):
    """Aggregate patient cohort count query (zero individual records returned)."""

    session_id: str = Field(default="default-researcher", min_length=1, max_length=64)
    query_label: Optional[str] = Field(default=None, max_length=120)

    # Diagnosis filters
    diagnosis_code: Optional[str] = Field(default=None, description="SNOMED CT code, e.g. '44054006'")
    diagnosis_contains: Optional[str] = Field(default=None, description="Case-insensitive substring in diagnosis description")

    # Medication filters
    drug_name: Optional[str] = Field(default=None, description="Normalized generic drug name, e.g. 'metformin'")
    drug_code: Optional[str] = Field(default=None, description="RxNorm code, e.g. '860975'")

    # Lab / observation filters
    lab_code: Optional[str] = Field(default=None, description="LOINC code, e.g. '4548-4' (HbA1c)")
    lab_operator: Literal[">", ">=", "<", "<=", "="] = Field(default=">")
    lab_value: Optional[float] = Field(default=None, description="Numeric lab threshold in canonical unit")
    lab_after_first_drug: bool = Field(
        default=False,
        description="If true, requires lab observation calendar date strictly after earliest matching drug START date.",
    )

    # Demographics (coarse cohort filters only — no PII)
    min_age_at_first_drug: Optional[int] = Field(default=None, ge=0, le=130)
    max_age_at_first_drug: Optional[int] = Field(default=None, ge=0, le=130)
    min_birth_year: Optional[int] = Field(default=None, ge=1900, le=2026)
    max_birth_year: Optional[int] = Field(default=None, ge=1900, le=2026)
    exclude_birth_year: Optional[int] = Field(default=None, ge=1900, le=2026)
    gender: Optional[Literal["M", "F"]] = Field(default=None)
    race: Optional[str] = Field(default=None)
    ethnicity: Optional[str] = Field(default=None)
    state: Optional[str] = Field(default=None)


class CohortQueryResponse(BaseModel):
    allowed: bool
    decision_code: str
    patient_count: Optional[int]
    k_anonymity_threshold: int
    reason: str
    session_id: str
    session_queries_used: int
    session_budget_limit: int
    filters_applied: Dict[str, Any]


def _query_matching_patient_ids(con: duckdb.DuckDBPyConnection, req: CohortQueryRequest) -> FrozenSet[str]:
    """Execute parameterized DuckDB query returning ONLY internal pseudonymous IDs for server-side counting."""
    ctes: List[str] = []
    cte_params: List[Any] = []
    joins: List[str] = []
    wheres: List[str] = ["1=1"]
    where_params: List[Any] = []

    if req.gender:
        wheres.append("p.gender = ?")
        where_params.append(req.gender.upper())
    if req.race:
        wheres.append("LOWER(p.race) = LOWER(?)")
        where_params.append(req.race.strip())
    if req.ethnicity:
        wheres.append("LOWER(p.ethnicity) = LOWER(?)")
        where_params.append(req.ethnicity.strip())
    if req.state:
        wheres.append("LOWER(p.state) = LOWER(?)")
        where_params.append(req.state.strip())
    if req.min_birth_year is not None:
        wheres.append("EXTRACT(YEAR FROM p.birth_date) >= ?")
        where_params.append(req.min_birth_year)
    if req.max_birth_year is not None:
        wheres.append("EXTRACT(YEAR FROM p.birth_date) <= ?")
        where_params.append(req.max_birth_year)
    if req.exclude_birth_year is not None:
        wheres.append("EXTRACT(YEAR FROM p.birth_date) != ?")
        where_params.append(req.exclude_birth_year)

    # Diagnosis CTE
    if req.diagnosis_code or req.diagnosis_contains:
        diag_conds = []
        if req.diagnosis_code:
            diag_conds.append("code = ?")
            cte_params.append(req.diagnosis_code.strip())
        if req.diagnosis_contains:
            diag_conds.append("LOWER(description) LIKE ?")
            cte_params.append(f"%{req.diagnosis_contains.strip().lower()}%")
        ctes.append(f"diag_match AS (SELECT DISTINCT patient_id FROM conditions WHERE {' AND '.join(diag_conds)})")
        joins.append("JOIN diag_match dm ON p.patient_id = dm.patient_id")

    # Medication CTE (tracks earliest start_date for age-at-start and post-drug lab filters)
    has_drug = bool(req.drug_name or req.drug_code)
    if req.lab_after_first_drug and not has_drug:
        raise HTTPException(status_code=400, detail="lab_after_first_drug=true requires drug_name or drug_code.")
    if (req.min_age_at_first_drug is not None or req.max_age_at_first_drug is not None) and not has_drug:
        raise HTTPException(status_code=400, detail="min/max_age_at_first_drug requires drug_name or drug_code.")

    if has_drug:
        med_conds = []
        if req.drug_name:
            med_conds.append("LOWER(generic_drug_name) = LOWER(?)")
            cte_params.append(req.drug_name.strip())
        if req.drug_code:
            med_conds.append("code = ?")
            cte_params.append(req.drug_code.strip())
        ctes.append(
            f"med_match AS (SELECT patient_id, MIN(start_date) AS first_drug_date "
            f"FROM medications WHERE {' AND '.join(med_conds)} GROUP BY patient_id)"
        )
        joins.append("JOIN med_match mm ON p.patient_id = mm.patient_id")

        age_expr = (
            "DATE_DIFF('year', p.birth_date, mm.first_drug_date) - "
            "CASE WHEN (EXTRACT(MONTH FROM mm.first_drug_date) < EXTRACT(MONTH FROM p.birth_date)) "
            "OR (EXTRACT(MONTH FROM mm.first_drug_date) = EXTRACT(MONTH FROM p.birth_date) "
            "AND EXTRACT(DAY FROM mm.first_drug_date) < EXTRACT(DAY FROM p.birth_date)) "
            "THEN 1 ELSE 0 END"
        )
        if req.min_age_at_first_drug is not None:
            wheres.append(f"({age_expr}) >= ?")
            where_params.append(req.min_age_at_first_drug)
        if req.max_age_at_first_drug is not None:
            wheres.append(f"({age_expr}) <= ?")
            where_params.append(req.max_age_at_first_drug)

    # Lab / Observation filter
    if req.lab_code:
        # Operator is validated via Pydantic Literal[">", ">=", "<", "<=", "="]
        lab_conds = ["o.code = ?"]
        where_params.append(req.lab_code.strip())
        if req.lab_value is not None:
            lab_conds.append(f"o.value_numeric IS NOT NULL AND o.value_numeric {req.lab_operator} ?")
            where_params.append(req.lab_value)
        if req.lab_after_first_drug:
            lab_conds.append("o.obs_date > mm.first_drug_date")
        wheres.append(
            f"EXISTS (SELECT 1 FROM observations o WHERE o.patient_id = p.patient_id AND {' AND '.join(lab_conds)})"
        )

    cte_sql = f"WITH {', '.join(ctes)} " if ctes else ""
    sql = f"{cte_sql}SELECT DISTINCT p.patient_id FROM patients p {' '.join(joins)} WHERE {' AND '.join(wheres)}"
    rows = con.execute(sql, cte_params + where_params).fetchall()
    return frozenset(r[0] for r in rows)


def create_app(db_path: str | Path = "output/clinical.duckdb") -> FastAPI:
    """Create a FastAPI application bound to the cleaned clinical DuckDB database."""
    db_file = Path(db_path)
    guard = DifferencingGuard(k_threshold=K_ANONYMITY_THRESHOLD)

    app = FastAPI(
        title="CohortShield — Mini Clinical Data Platform",
        description="Privacy-preserving clinical data warehouse & cohort count API with k-anonymity and live differencing-attack defense.",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.db_path = db_file
    app.state.guard = guard

    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    def get_conn() -> duckdb.DuckDBPyConnection:
        if not app.state.db_path.exists():
            raise HTTPException(
                status_code=503,
                detail=f"Clinical database not built yet at {app.state.db_path}. Run cli.py --data-dir <folder> first.",
            )
        return duckdb.connect(str(app.state.db_path), read_only=True)

    @app.get("/", include_in_schema=False)
    def serve_dashboard():
        index_html = dist_dir / "index.html"
        if index_html.exists():
            return FileResponse(index_html)
        return {
            "message": "CohortShield API running. Build the React frontend (`cd frontend && npm install && npm run build`) or visit /docs."
        }

    @app.get("/api/health")
    def health() -> Dict[str, Any]:
        con = get_conn()
        try:
            meta = dict(con.execute("SELECT key, value FROM pipeline_metadata").fetchall())
            return {
                "status": "ok",
                "k_anonymity_threshold": K_ANONYMITY_THRESHOLD,
                "date_shifting_enabled": json.loads(meta.get("date_shifting_enabled", "false")),
                "run_timestamp_utc": meta.get("run_timestamp_utc"),
                "elapsed_seconds": float(meta.get("elapsed_seconds", "0")),
                "table_counts": json.loads(meta.get("table_counts", "{}")),
                "privacy_audit": json.loads(meta.get("privacy_audit", "{}")),
            }
        finally:
            con.close()

    @app.get("/api/research-question")
    def research_question() -> Dict[str, Any]:
        con = get_conn()
        try:
            return evaluate_research_question(con)
        finally:
            con.close()

    @app.get("/api/catalog")
    def catalog() -> Dict[str, Any]:
        """Return top aggregate clinical codes (diagnoses, generic drugs, labs) to assist researcher UI."""
        con = get_conn()
        try:
            top_diag = con.execute(f"""
                SELECT code, ANY_VALUE(description) AS description, COUNT(DISTINCT patient_id) AS patients
                FROM conditions
                GROUP BY code
                HAVING COUNT(DISTINCT patient_id) >= {K_ANONYMITY_THRESHOLD}
                ORDER BY patients DESC
                LIMIT 25
            """).fetchall()
            top_drugs = con.execute(f"""
                SELECT generic_drug_name, COUNT(DISTINCT patient_id) AS patients
                FROM medications
                GROUP BY generic_drug_name
                HAVING COUNT(DISTINCT patient_id) >= {K_ANONYMITY_THRESHOLD}
                ORDER BY patients DESC
                LIMIT 25
            """).fetchall()
            top_labs = con.execute(f"""
                SELECT code, ANY_VALUE(description) AS description, ANY_VALUE(unit) AS unit, COUNT(DISTINCT patient_id) AS patients
                FROM observations
                WHERE obs_type = 'numeric'
                GROUP BY code
                HAVING COUNT(DISTINCT patient_id) >= {K_ANONYMITY_THRESHOLD}
                ORDER BY patients DESC
                LIMIT 25
            """).fetchall()
            return {
                "diagnoses": [{"code": r[0], "description": r[1], "patients": int(r[2])} for r in top_diag],
                "drugs": [{"generic_drug_name": r[0], "patients": int(r[1])} for r in top_drugs],
                "labs": [{"code": r[0], "description": r[1], "unit": r[2], "patients": int(r[3])} for r in top_labs],
            }
        finally:
            con.close()

    @app.post("/api/query/cohort", response_model=CohortQueryResponse)
    def query_cohort(req: CohortQueryRequest):
        con = get_conn()
        try:
            matched_ids = _query_matching_patient_ids(con, req)
        finally:
            con.close()

        filters_clean = {
            k: v
            for k, v in req.model_dump().items()
            if k not in ("session_id", "query_label") and v is not None and v is not False
        }
        label = req.query_label or ", ".join(f"{k}={v}" for k, v in filters_clean.items()) or "all_patients"

        decision = app.state.guard.evaluate(
            session_id=req.session_id,
            query_label=label,
            filters=filters_clean,
            matched_patient_ids=matched_ids,
        )

        payload = CohortQueryResponse(
            allowed=decision.allowed,
            decision_code=decision.decision_code,
            patient_count=decision.returned_count,
            k_anonymity_threshold=K_ANONYMITY_THRESHOLD,
            reason=decision.reason,
            session_id=req.session_id,
            session_queries_used=decision.session_queries_used,
            session_budget_limit=decision.session_budget_limit,
            filters_applied=filters_clean,
        )

        if not decision.allowed:
            return JSONResponse(status_code=403, content=payload.model_dump())
        return payload

    @app.post("/api/session/{session_id}/reset")
    def reset_session(session_id: str) -> Dict[str, Any]:
        app.state.guard.reset_session(session_id)
        return {"status": "reset", "session_id": session_id}

    @app.get("/api/metrics")
    def get_metrics() -> Dict[str, Any]:
        con = get_conn()
        try:
            rows = con.execute(
                "SELECT stage, table_name, rule, rows_affected, explanation FROM normalization_metrics"
            ).fetchall()
            return {
                "metrics": [
                    {
                        "stage": r[0],
                        "table": r[1],
                        "rule": r[2],
                        "rows_affected": int(r[3]),
                        "explanation": r[4],
                    }
                    for r in rows
                ]
            }
        finally:
            con.close()

    @app.get("/api/rejections")
    def get_rejections(limit: int = Query(default=50, ge=1, le=500)) -> Dict[str, Any]:
        con = get_conn()
        try:
            summary = con.execute("""
                SELECT source_table, reason_code, COUNT(*) AS cnt
                FROM rejected_records
                GROUP BY source_table, reason_code
                ORDER BY cnt DESC
            """).fetchall()
            samples = con.execute(
                """
                SELECT source_table, source_row_num, reason_code, reason_detail, sanitized_context
                FROM rejected_records
                LIMIT ?
                """,
                [limit],
            ).fetchall()
            return {
                "total_rejected": int(con.execute("SELECT COUNT(*) FROM rejected_records").fetchone()[0]),
                "by_reason": [
                    {"source_table": r[0], "reason_code": r[1], "count": int(r[2])} for r in summary
                ],
                "samples": [
                    {
                        "source_table": r[0],
                        "source_row_num": int(r[1]),
                        "reason_code": r[2],
                        "reason_detail": r[3],
                        "sanitized_context": r[4],
                    }
                    for r in samples
                ],
            }
        finally:
            con.close()

    @app.get("/api/audit-log")
    def get_audit_log(limit: int = Query(default=100, ge=1, le=500)) -> Dict[str, Any]:
        return {"events": app.state.guard.get_audit_log(limit=limit)}

    @app.post("/api/demo/run-attacks")
    def run_demo_attacks() -> Dict[str, Any]:
        """Run all 5 'Break My Pipeline' bad-input & privacy attack scenarios live and return results."""
        from src.attacks import run_all_attacks

        return run_all_attacks()

    return app


# Module-level app for `uvicorn src.api:app`
app = create_app(db_path=os.environ.get("CLINICAL_DB_PATH", "output/clinical.duckdb"))
