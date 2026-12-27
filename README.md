# CohortShield — Mini Clinical Data Platform

A privacy-preserving clinical data pipeline, audit store, and aggregate Query API built for **Dumroo Hackathon 2026 (Problem 3 · Healthcare)**.

Transforms raw synthetic patient CSVs (`patients.csv`, `conditions.csv`, `medications.csv`, `observations.csv`) into a normalized, de-identified DuckDB analytical store with **zero silent drops**, **zero PII in any output**, **k-anonymity (refuses counts < 10)**, **HIPAA-style per-patient date shifting**, and a **live multi-query differencing firewall**.

- **Live Deployed Preview:** https://cohortshield.onrender.com/ *(runs a memory-safe 600-patient synthetic clinical cohort since raw 340 MB CSVs are not committed; run locally with `--data-dir` on the Coherent dataset to reproduce the full 1.89M-row benchmark below)*
- **Interactive API Docs (Live):** https://cohortshield.onrender.com/docs
- **Design Doc, Limitations, Multi-Query Analysis & AI Log:** [ONE_PAGER.md](ONE_PAGER.md)

---

## Primary Research Question — Verified Result

> *How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?*

| Inclusion Step | Rule Applied | Patients |
|---|---|---:|
| 1. De-identified patient store | Valid rows from `patients.csv` | **3,539** |
| 2. Type 2 diabetes diagnosis | SNOMED `44054006` (`"Diabetes"`), any date | **382** |
| 3. Adult metformin initiation | Normalized generic `metformin`, exact calendar age `≥ 18` at earliest `START` date | **215** |
| 4. Post-metformin elevated HbA1c | LOINC `4548-4` (`%`) `> 5.7%` on a strictly later calendar date (`obs_date > first_met_date`) | **66** |

- **Final Answer:** **`66` patients**
- **Date-Shifting Invariance:** Verified **`66`** unshifted == **`66`** shifted (`±180 days` per patient across all 4 tables).

---

## Quick Start (One Command on Any Data Folder)

No patient data is committed to this repository. Download and unzip the Coherent dataset (or any folder with the same 4-CSV layout), then run:

### 1. Install Dependencies (Backend + React Frontend)
```bash
# Backend (Python + DuckDB + FastAPI)
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# Frontend (React + TypeScript + Vite + Tailwind)
cd frontend
npm install
npm run build
cd ..
```

### 2. Run Full Pipeline + Verification + Web App
```bash
python cli.py --data-dir "/path/to/coherent-clinical-data-csv" --shift-dates --verify-date-shift --run-attacks --serve
```

For active frontend development with hot reload, run FastAPI on `:8000` and Vite dev server on `:5173` (pre-configured proxy to `/api`):
```bash
cd frontend && npm run dev
```

What this single command executes:
1. **Ingests** all 4 CSVs from `--data-dir` into `output/clinical.duckdb` without hardcoding any patient IDs or answers.
2. **Normalizes** dates (`YYYY-MM-DD`), generic drug names, and lab units, and logs every rejected/removed row into `rejected_records`.
3. **De-identifies** all records (strips 15 PII columns, HMAC-SHA256 pseudonyms, optional `--shift-dates`) and runs an automated **Zero-PII audit**.
4. **Prints** the research question answer, cohort funnel, rejection breakdown, and normalization impact (and saves `output/pipeline_report.json`).
5. **Verifies** date-shifting invariance (`--verify-date-shift`) and runs all 6 bad-input & privacy attacks (`--run-attacks`).
6. **Starts** the FastAPI Query API and dashboard at `http://127.0.0.1:8000` (`--serve`, Swagger UI at `http://127.0.0.1:8000/docs`).

*(Omit `--serve` to run as a standalone batch CLI job.)*

### 3. Run Automated Test Suite
```bash
pytest -v
```
All **21 tests** pass (normalizer unit tests, ETL accounting & zero-PII tests, date-shifting invariance, k-anonymity `< 10` refusal, differencing firewall, and 6-scenario attack harness).

---

## Architecture

```text
Raw CSV Folder (--data-dir)
  patients.csv · conditions.csv · medications.csv · observations.csv
        │
        ▼
  1. Ingestion (DuckDB VARCHAR staging, row numbers tracked)
        │  └─► rejected_records (every invalid/duplicate row logged, PII redacted)
        ▼
  2. Normalization (YYYY-MM-DD calendar dates, INN generic drugs, 1 unit per LOINC)
        │  └─► normalization_metrics (exact rows affected per rule)
        ▼
  3. Privacy Layer (15 PII columns stripped, salted HMAC-SHA256 IDs, ±180d date shift)
        │  └─► Zero-PII post-build scanner (0 SSNs, 0 raw UUIDs, 0 names)
        ▼
  4. Query API (FastAPI — aggregate counts only, never individual records)
        ├─► k-Anonymity Gate (HTTP 403 if count < 10; exact count hidden)
        └─► Live Differencing Firewall (HTTP 403 if |Cohort_new Δ Cohort_prev| < 10)
```

---

## Requirement Coverage & Measured Impact (Coherent Dataset)

### 1. Ingestion & Zero Silent Drops
Every rejected or deduplicated row is written to `rejected_records` with `source_table`, `source_row_num`, `reason_code`, `reason_detail`, and PII-redacted `sanitized_context`. Across all 4 tables, `raw_rows == clean_rows + rejected_rows`:

| Source File | Raw Rows | Clean Rows | Rejected Logged | Rejection Reasons |
|---|---:|---:|---:|---|
| `patients.csv` | 3,539 | 3,539 | 0 | — |
| `conditions.csv` | 35,874 | 35,874 | 0 | — |
| `medications.csv` | 371,210 | 371,140 | 70 | `impossible_date` (`STOP < START`) |
| `observations.csv` | 1,480,409 | 1,479,160 | 1,249 | `exact_duplicate` |
| **Total** | **1,891,032** | **1,889,713** | **1,319** | **0 silent drops** |

### 2. Normalization Rules & Rows Affected
- **Single Date Format (`YYYY-MM-DD`):** Extracted calendar dates directly as written from ISO-8601 UTC timestamps across `371,140` medication rows and `1,479,160` observation rows. Blank optional dates (`DEATHDATE`: `2,000`, `conditions.STOP`: `22,007`, `medications.STOP`: `11,819`) normalized to SQL `NULL`.
- **Generic Drug Names:** Mapped all `164` distinct RxNorm strings (`371,140` rows) to lowercase INN generic names (e.g., `24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet` → `metformin`, `Errin 28 Day Pack` → `norethindrone`).
- **One Unit per Lab Test:** Standardized `14,680` rows across all 5 multi-unit LOINC codes (`[iU]/L → U/L`, `mL/min → mL/min/{1.73_m2}`, `g/dL → g/L`) plus IFCC-to-NGSP HbA1c conversion (`mmol/mol → %`). **Multi-unit numeric labs remaining: `0`.**
- **Referential & Temporal Integrity:** Checked every clinical record against valid `patients`, `event_date >= birth_date`, `stop_date >= start_date`, and plausible calendar bounds.

### 3. Privacy & Optional Bonuses
- **De-identification:** Strips 15 PII/quasi-identifier columns (`SSN`, `DRIVERS`, `PASSPORT`, `PREFIX`, `FIRST`, `LAST`, `SUFFIX`, `MAIDEN`, `BIRTHPLACE`, `ADDRESS`, `CITY`, `COUNTY`, `ZIP`, `LAT`, `LON`) and replaces `Id`/`PATIENT`, `ENCOUNTER`, and `PAYER` with salted HMAC-SHA256 pseudonyms (`PAT_…`, `ENC_…`, `PAY_…`).
- **Bonus 1 — Deterministic Date Shifting (`--shift-dates`):** Shifts every date for a patient by the same deterministic offset in `[-180, +180]` days across all 4 files; age and temporal ordering remain invariant (`66 == 66`).
- **Bonus 2 — Live Multi-Query Differencing Firewall (Feature of Our Own):** Tracks internal (never-exposed) session cohort sets in `src/differencing_guard.py` and blocks follow-up queries with `HTTP 403 BLOCKED_DIFFERENCING` whenever subtracting two allowed queries (`≥ 10`) would isolate `< 10` individuals (`|S_new Δ S_prev| < 10`).

### 4. Break-My-Pipeline Test Suite (6 Automated Scenarios)
Run standalone via `python cli.py --data-dir <folder> --run-attacks` or `pytest -v`:

1. **Wrong Lab Unit:** HbA1c (`4548-4`) in `mg/dL` → rejected (`incompatible_lab_unit`), while valid `mmol/mol` is converted to `%`.
2. **Impossible Dates:** Future DOB (`2099-05-01`), invalid calendar date (`2021-02-30`), and `STOP < START` → all 3 rejected (`impossible_date`).
3. **Unknown Patient:** Observation referencing nonexistent patient UUID → rejected (`unknown_patient`) with zero PII leaked.
4. **Single-Out Query (`< 10`):** Targeting 1 diabetic patient by birth year → `HTTP 403 BLOCKED_K_ANONYMITY`, count hidden (`null`).
5. **Multi-Query Differencing Attack:** Q1 (`count=15`) followed by Q2 excluding 1 birth year (`count=14`) → Q2 blocked with `HTTP 403 BLOCKED_DIFFERENCING`.
6. **Date-Shifting Invariance:** Confirms identical research cohort count with and without per-patient date shifting.

---

## Query API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Pipeline run metadata, table counts, and Zero-PII audit result |
| `GET` | `/api/research-question` | Primary research question answer and cohort funnel |
| `POST` | `/api/query/cohort` | Aggregate cohort count query (diagnosis, drug, lab, age, demographics) |
| `GET` | `/api/metrics` | Exact row counts affected by each normalization/privacy rule |
| `GET` | `/api/rejections` | Summary and PII-redacted samples from `rejected_records` |
| `GET` | `/api/audit-log` | Live query and Differencing Firewall decision audit trail |
| `POST` | `/api/demo/run-attacks` | Runs all 6 bad-input and privacy attack scenarios live |

**Example Cohort Query (`POST /api/query/cohort`):**
```bash
curl -X POST http://127.0.0.1:8000/api/query/cohort \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "researcher-1",
    "diagnosis_code": "44054006",
    "drug_name": "metformin",
    "lab_code": "4548-4",
    "lab_operator": ">",
    "lab_value": 5.7,
    "lab_after_first_drug": true,
    "min_age_at_first_drug": 18
  }'
```

---

## Repository Layout

```text
├── cli.py                    # Single-command CLI (--data-dir, --shift-dates, --run-attacks, --serve)
├── entrypoint.py             # Cloud/Docker entrypoint (supports CLINICAL_DATA_DIR or demo seed)
├── Dockerfile                # Multi-stage Node 22 + Python 3.12 production container
├── ONE_PAGER.md              # 1-page design, limitations, multi-query theory & honest AI log
├── requirements.txt          # Python dependencies
├── pytest.ini                # Pytest configuration
├── src/
│   ├── config.py             # Clinical codes (SNOMED/LOINC), k-anonymity floor, date bounds
│   ├── normalizers.py        # Pure date, generic drug, and lab unit normalizers
│   ├── privacy.py            # HMAC-SHA256 pseudonymizer, date shifter, PII leak scanner
│   ├── pipeline.py           # DuckDB vectorized ETL, rejection audit, research query
│   ├── differencing_guard.py # Stateful multi-query differencing attack firewall
│   ├── api.py                # FastAPI aggregate-only Query API (serves frontend/dist)
│   └── attacks.py            # 6-scenario bad-input & privacy attack harness
├── frontend/                 # React 19 + TypeScript + Vite + Tailwind CSS v4 + Lucide
│   ├── src/api/client.ts     # Typed REST API client
│   ├── src/types/clinical.ts # TypeScript domain models
│   ├── src/components/       # Sidebar, Topbar, StatusTag, CohortFunnelChart, RecordsDonutChart
│   └── src/pages/            # Overview, CohortQuery, SafetyTests, DataReports, AuditTrail
└── tests/                    # 21 automated pytest tests
```

---

## Deploying Live (Docker — Render / Railway / Fly.io)

Because raw patient CSVs are intentionally excluded from git, the included multi-stage `Dockerfile` builds the React + TypeScript bundle and launches FastAPI via `entrypoint.py`:

```bash
docker build -t cohortshield .
docker run -p 8000:8000 cohortshield
```

- **Render / Railway (Zero-config Live URL):** Connect this GitHub repo → select **Docker** runtime → deploy. With default `COHORTSHIELD_DEMO_SEED=1`, the container automatically seeds an isolated synthetic demo dataset at boot so the live URL works immediately.
- **Mounting a custom 4-CSV folder:** Pass `-v /path/to/csvs:/data -e CLINICAL_DATA_DIR=/data`.

---

## Data & Security Compliance
- Uses only synthetic records from the MITRE Coherent Data Set (CC BY 4.0) and synthetic test fixtures generated at runtime.
- No raw CSVs, DuckDB files, passwords, or API keys are committed (enforced by `.gitignore`).
