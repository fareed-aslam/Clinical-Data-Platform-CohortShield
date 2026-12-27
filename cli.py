"""One-command CLI for the Mini Clinical Data Platform.

Examples:
  python cli.py --data-dir "D:/hackathon/coherent-clinical-data-csv"
  python cli.py --data-dir "D:/hackathon/coherent-clinical-data-csv" --shift-dates --run-attacks --serve
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import uvicorn

from src.attacks import run_all_attacks
from src.pipeline import run_pipeline


def _print_banner(title: str) -> None:
    print(f"\n{'=' * 72}\n  {title}\n{'=' * 72}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Mini Clinical Data Platform: Privacy-preserving ETL, Query API, and Audit Dashboard."
    )
    parser.add_argument(
        "--data-dir",
        required=True,
        help="Path to folder containing patients.csv, conditions.csv, medications.csv, observations.csv",
    )
    parser.add_argument(
        "--db-path",
        default="output/clinical.duckdb",
        help="Output DuckDB path (default: output/clinical.duckdb)",
    )
    parser.add_argument(
        "--report-path",
        default="output/pipeline_report.json",
        help="Output JSON report path (default: output/pipeline_report.json)",
    )
    parser.add_argument(
        "--shift-dates",
        action="store_true",
        help="Enable Bonus HIPAA-style per-patient deterministic date shifting (+/-180 days)",
    )
    parser.add_argument(
        "--verify-date-shift",
        action="store_true",
        help="Run an extra comparison pass to verify date shifting leaves the research answer unchanged",
    )
    parser.add_argument(
        "--run-attacks",
        action="store_true",
        help="Run the automated 'Break My Pipeline' bad-input and privacy attack suite",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Launch the FastAPI Query API & interactive Dashboard after pipeline finishes",
    )
    parser.add_argument("--host", default="127.0.0.1", help="API host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="API port (default: 8000)")

    args = parser.parse_args()

    _print_banner("1. RUNNING CLINICAL ETL & PRIVACY PIPELINE")
    summary = run_pipeline(
        data_dir=args.data_dir,
        db_path=args.db_path,
        shift_dates=args.shift_dates,
        report_path=args.report_path,
    )

    print(f"Data directory : {summary.data_dir}")
    print(f"DuckDB output  : {summary.db_path}")
    print(f"Elapsed time   : {summary.elapsed_seconds}s")
    print(f"Date shifting  : {'ENABLED (+/-180 days per patient)' if summary.date_shifting_enabled else 'DISABLED'}")
    print(f"Zero-PII audit : {'PASSED' if summary.privacy_audit['passed'] else 'FAILED'}")
    print(f"Multi-unit numeric labs remaining : {summary.privacy_audit['multi_unit_numeric_labs_remaining']}")

    _print_banner("2. INGESTION & REJECTION SUMMARY")
    print(f"{'Table':<15} {'Raw Rows':>12} {'Clean Rows':>12} {'Rejected':>10}")
    print("-" * 52)
    for tbl, counts in summary.table_counts.items():
        print(f"{tbl:<15} {counts['raw_rows']:>12,} {counts['clean_rows']:>12,} {counts['rejected_rows']:>10,}")
    print(f"\nTotal rejected/removed rows logged (zero silent drops): {summary.total_rejected_rows:,}")
    for r in summary.rejections_by_reason:
        print(f"  - [{r['source_table']}] {r['reason_code']}: {r['count']:,}")

    _print_banner("3. NORMALIZATION METRICS")
    for m in summary.normalization_metrics:
        print(f"  - [{m['table']}] {m['rule']}: {m['rows_affected']:,} rows — {m['explanation']}")

    _print_banner("4. RESEARCH QUESTION ANSWER")
    rq = summary.research_question
    print(f"Question : {rq['question']}")
    print(f"Answer   : {rq['answer']} patients")
    print("Cohort Funnel:")
    for step, val in rq["cohort_funnel"].items():
        print(f"  - {step}: {val}")

    if args.verify_date_shift:
        _print_banner("BONUS CHECK: DATE-SHIFTING INVARIANCE")
        alt_db = Path(args.db_path).with_name("clinical_shift_verify.duckdb")
        alt_summary = run_pipeline(
            data_dir=args.data_dir,
            db_path=alt_db,
            shift_dates=not args.shift_dates,
            report_path=None,
        )
        same = alt_summary.research_question["answer"] == rq["answer"]
        print(f"Primary run (shift={args.shift_dates})     : {rq['answer']}")
        print(f"Comparison run (shift={not args.shift_dates}) : {alt_summary.research_question['answer']}")
        print(f"Invariance verified: {'PASS' if same else 'FAIL'}")
        if alt_db.exists():
            alt_db.unlink()

    if args.run_attacks:
        _print_banner("5. BREAK-MY-PIPELINE BAD INPUT & PRIVACY ATTACKS")
        attack_report = run_all_attacks()
        for s in attack_report["scenarios"]:
            status = "PASS" if s["passed"] else "FAIL"
            print(f"  [{status}] {s['name']}")
            print(f"         Injected : {s['injected']}")
            print(f"         Observed : {s['observed']}")
        print(f"\nOverall attack suite: {attack_report['passed_count']}/{attack_report['total_scenarios']} PASSED")
        if not attack_report["all_passed"]:
            return 1

    if args.serve:
        _print_banner(f"6. STARTING QUERY API & DASHBOARD -> http://{args.host}:{args.port}")
        os.environ["CLINICAL_DB_PATH"] = str(Path(args.db_path).resolve())
        from src.api import create_app

        uvicorn.run(create_app(db_path=args.db_path), host=args.host, port=args.port)

    return 0


if __name__ == "__main__":
    sys.exit(main())
