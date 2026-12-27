"""Container / cloud entrypoint for CohortShield.

- If CLINICAL_DB_PATH already exists, serves it directly.
- If CLINICAL_DATA_DIR is set, runs the full pipeline on that folder first.
- If COHORTSHIELD_DEMO_SEED=1 (for hosted live previews where raw CSVs are not uploaded),
  generates an isolated synthetic demo dataset at startup so the UI & API work immediately.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import uvicorn

from src.attacks import _build_synthetic_attack_dataset
from src.pipeline import run_pipeline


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
                _build_synthetic_attack_dataset(demo_dir)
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
