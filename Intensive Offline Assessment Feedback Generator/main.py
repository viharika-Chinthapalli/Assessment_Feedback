"""
Intensive Offline Assessment Feedback Generator.

Generate per-student assessment feedback as Google Docs + index output.

Data source (default: BigQuery service account):
  python main.py --source bigquery
  python main.py --source bigquery --limit 2
  python main.py --preview
  python main.py --list-tables

Legacy Google Sheet source still supported:
  python main.py --source sheet --sheet-url "..." --sheet-name "Sheet1"
"""

from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from analyzer import analyze_student  # noqa: E402
from config import Cutoffs  # noqa: E402
from docs_client import create_feedback_doc  # noqa: E402
from feedback_builder import (  # noqa: E402
    OUTPUT_HEADERS,
    build_feedback_document,
    build_output_row,
)
from llm_client import close_cursor_runtime, reset_key_rotation  # noqa: E402
from processor import compute_scores, group_students  # noqa: E402
from sheets_client import read_sheet_as_dicts, write_new_subsheet  # noqa: E402


def _user_id_from_row(row: dict[str, str]) -> str:
    lower_map = {(k or "").strip().lower(): v for k, v in row.items()}
    for name in ("user id", "user_id", "userid"):
        if name in lower_map and (lower_map[name] or "").strip():
            return (lower_map[name] or "").strip()
    return ""


def _unique_submission_ids(rows: list[dict[str, str]]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for row in rows:
        uid = _user_id_from_row(row)
        if not uid or uid in seen:
            continue
        seen.add(uid)
        ordered.append(uid)
    return ordered


def _default_source() -> str:
    raw = (os.environ.get("DATA_SOURCE") or "").strip().lower()
    if raw in ("bigquery", "bq", "sheet", "sheets"):
        return "bigquery" if raw in ("bigquery", "bq") else "sheet"
    # Prefer BigQuery when configured
    if all(
        (os.environ.get(k) or "").strip()
        for k in ("BQ_KEY_PATH", "BQ_PROJECT_ID", "BQ_DATASET_ID", "BQ_TABLE_ID")
    ):
        return "bigquery"
    return "sheet"


def _load_rows(
    source: str,
    *,
    sheet_url: str | None,
    sheet_name: str | None,
    where_sql: str | None,
    assessment_id: str | None,
    row_limit: int | None,
) -> tuple[list[dict[str, str]], str]:
    """Return (rows, source_label)."""
    if source == "bigquery":
        from bigquery_client import read_submissions

        rows = read_submissions(
            where_sql=where_sql,
            assessment_id=assessment_id,
            limit=row_limit,
        )
        return rows, "bigquery"
    if not sheet_url or not sheet_name:
        raise SystemExit(
            "Sheet source requires --sheet-url and --sheet-name "
            "(or set DATA_SOURCE=bigquery with BQ_* env vars)."
        )
    print(f"Reading sheet '{sheet_name}' (original will not be modified)...", flush=True)
    rows = read_sheet_as_dicts(sheet_url, sheet_name)
    return rows, f"sheet:{sheet_name}"


def _write_index(
    out_rows: list[list[str]],
    *,
    output_sheet_url: str | None,
    output_title: str,
    source_label: str,
) -> str:
    """Write feedback index to Google Sheet tab and/or local CSV. Returns location label."""
    locations: list[str] = []
    sheet_url = (output_sheet_url or os.environ.get("FEEDBACK_OUTPUT_SHEET_URL") or "").strip()
    if sheet_url:
        written = write_new_subsheet(sheet_url, output_title, OUTPUT_HEADERS, out_rows)
        locations.append(f"sheet_tab:{written}")
        print(f"Wrote index tab '{written}' with {len(out_rows)} row(s).", flush=True)

    out_dir = BASE_DIR / "outputs"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_source = "".join(c if c.isalnum() or c in "-_" else "_" for c in source_label)[:40]
    csv_path = out_dir / f"Feedback_{safe_source}_{stamp}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(OUTPUT_HEADERS)
        writer.writerows(out_rows)
    locations.append(str(csv_path))
    print(f"Wrote local index CSV: {csv_path}", flush=True)

    if not locations:
        return ""
    return " | ".join(locations)


def run(
    *,
    source: str = "bigquery",
    sheet_url: str | None = None,
    sheet_name: str | None = None,
    output_sheet_url: str | None = None,
    output_title: str | None = None,
    limit: int | None = None,
    skip_docs: bool = False,
    where_sql: str | None = None,
    assessment_id: str | None = None,
    row_limit: int | None = None,
) -> dict:
    reset_key_rotation()
    rows, source_label = _load_rows(
        source,
        sheet_url=sheet_url,
        sheet_name=sheet_name,
        where_sql=where_sql,
        assessment_id=assessment_id,
        row_limit=row_limit,
    )
    print(f"Loaded {len(rows)} submission row(s) from {source_label}.", flush=True)

    submission_ids = _unique_submission_ids(rows)
    print(f"Unique User Id(s) in submissions: {len(submission_ids)}", flush=True)

    students = group_students(rows)
    grouped_ids = [s.user_id for s in students]
    grouped_set = set(grouped_ids)
    missing_from_group = [uid for uid in submission_ids if uid not in grouped_set]
    if missing_from_group:
        print(
            f"WARNING: {len(missing_from_group)} submission User Id(s) not grouped: "
            f"{missing_from_group[:10]}{'...' if len(missing_from_group) > 10 else ''}",
            flush=True,
        )

    if len(grouped_ids) != len(grouped_set):
        print("WARNING: duplicate User Id(s) after grouping — keeping first occurrence only.", flush=True)
        seen: set[str] = set()
        deduped = []
        for s in students:
            if s.user_id in seen:
                continue
            seen.add(s.user_id)
            deduped.append(s)
        students = deduped

    expected_ids = list(submission_ids)
    if limit is not None:
        students = students[:limit]
        expected_ids = [s.user_id for s in students]
        print(f"--limit {limit}: expecting feedback for {len(expected_ids)} student(s).", flush=True)
    else:
        by_id = {s.user_id: s for s in students}
        students = [by_id[uid] for uid in expected_ids if uid in by_id]
        extras = [s for s in by_id.values() if s.user_id not in set(expected_ids)]
        students.extend(extras)
        expected_ids = [s.user_id for s in students]

    print(f"Processing {len(students)} student(s).", flush=True)

    cutoffs = Cutoffs.from_env()
    if cutoffs.any_configured():
        print("Using configured cutoffs from .env", flush=True)
    else:
        print("No cutoffs configured.", flush=True)

    out_rows: list[list[str]] = []
    doc_links: list[dict] = []
    failures: list[dict] = []
    written_ids: list[str] = []
    written_id_set: set[str] = set()

    for i, student in enumerate(students, start=1):
        print(f"[{i}/{len(students)}] {student.user_name} ({student.user_id}) ...", flush=True)
        if student.user_id in written_id_set:
            print(f"  SKIP duplicate User Id already written: {student.user_id}", flush=True)
            continue
        try:
            compute_scores(student)
            analysis = analyze_student(student)
            doc_text = build_feedback_document(student, analysis, cutoffs)
            row = build_output_row(student, analysis, cutoffs, doc_text)

            if not skip_docs:
                created = create_feedback_doc(student, analysis, cutoffs)
                row["google_doc_url"] = created["url"]
                doc_links.append(created)
                print(f"  Doc: {created['url']}", flush=True)
            else:
                row["google_doc_url"] = ""

            out_rows.append([row.get(h, "") for h in OUTPUT_HEADERS])
            written_ids.append(student.user_id)
            written_id_set.add(student.user_id)
            time.sleep(0.4)
        except Exception as exc:  # noqa: BLE001
            failures.append(
                {"user_id": student.user_id, "user_name": student.user_name, "error": str(exc)}
            )
            print(f"  FAILED: {exc}", flush=True)

    close_cursor_runtime()

    title = output_title or (
        f"Feedback_{sheet_name}" if sheet_name else f"Feedback_{source}"
    )
    written = _write_index(
        out_rows,
        output_sheet_url=output_sheet_url or sheet_url,
        output_title=title,
        source_label=source_label,
    )

    failed_ids = {f["user_id"] for f in failures}
    expected_set = set(expected_ids)
    skipped_ids = sorted(expected_set - written_id_set - failed_ids)
    coverage = {
        "submission_unique_ids": len(submission_ids),
        "expected_ids": len(expected_ids),
        "feedback_written": len(written_id_set),
        "failed": len(failed_ids),
        "skipped_missing_from_feedback": skipped_ids,
        "duplicate_feedback_prevented": True,
    }
    if skipped_ids:
        print(
            f"ERROR: {len(skipped_ids)} User Id(s) from submissions have no feedback row: "
            f"{skipped_ids[:20]}{'...' if len(skipped_ids) > 20 else ''}",
            flush=True,
        )
    else:
        print(
            f"Coverage OK: every expected User Id has feedback or a failure record "
            f"({len(written_id_set)} written, {len(failed_ids)} failed).",
            flush=True,
        )
    if failures:
        print(f"{len(failures)} student(s) failed.", flush=True)

    status = "ok"
    if failures or skipped_ids:
        status = "partial"

    return {
        "status": status,
        "source": source_label,
        "output_index": written,
        "students_written": len(out_rows),
        "google_docs": doc_links,
        "failures": failures,
        "coverage": coverage,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate student assessment feedback (MCQ / Coding / Web Coding) "
            "from BigQuery submissions (or a Google Sheet) as Google Docs + index."
        )
    )
    parser.add_argument(
        "--source",
        choices=("bigquery", "sheet"),
        default=_default_source(),
        help="Submission data source (default: bigquery if BQ_* env set, else sheet)",
    )
    parser.add_argument("--sheet-url", help="Google Sheet URL (sheet source / optional index output)")
    parser.add_argument("--sheet-name", help="Source subsheet / tab name (sheet source only)")
    parser.add_argument(
        "--output-sheet-url",
        help="Optional Google Sheet URL for the feedback index tab "
        "(defaults to FEEDBACK_OUTPUT_SHEET_URL or --sheet-url)",
    )
    parser.add_argument("--output-sheet", help="Name for the index feedback tab", default=None)
    parser.add_argument("--limit", type=int, default=None, help="Process only first N students")
    parser.add_argument(
        "--row-limit",
        type=int,
        default=None,
        help="Limit BigQuery rows fetched (useful for dry runs)",
    )
    parser.add_argument(
        "--assessment-id",
        default=None,
        help="Filter BigQuery rows by organisation assessment id",
    )
    parser.add_argument(
        "--where",
        default=None,
        help="Optional BigQuery SQL WHERE clause body (without the word WHERE)",
    )
    parser.add_argument(
        "--skip-docs",
        action="store_true",
        help="Only write the index output (no Google Docs)",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Print BigQuery table schema + sample rows and exit",
    )
    parser.add_argument(
        "--list-tables",
        action="store_true",
        help="List BigQuery tables in the configured dataset and exit",
    )
    parser.add_argument(
        "--list-datasets",
        action="store_true",
        help="List BigQuery datasets visible to the service account and exit",
    )
    args = parser.parse_args()

    if args.list_datasets:
        from bigquery_client import list_datasets

        project = (os.environ.get("BQ_PROJECT_ID") or "").strip()
        print(f"Datasets in project {project or '(BQ_PROJECT_ID)'}:")
        for name in list_datasets():
            print(f"  - {name}")
        return

    if args.list_tables:
        from bigquery_client import bq_config, list_tables

        cfg = bq_config()
        print(f"Tables in {cfg['project_id']}.{cfg['dataset_id']}:")
        for name in list_tables():
            print(f"  - {name}")
        return

    if args.preview:
        from bigquery_client import preview_submissions

        info = preview_submissions(limit=5)
        print(f"Table: {info['full_table']}")
        print("Schema:")
        for name, ftype in info["schema"]:
            print(f"  {name:40} {ftype}")
        print(f"\nPreview ({info['preview_rows']} row(s)):")
        for i, row in enumerate(info["head"], start=1):
            print(f"--- row {i} ---")
            for k, v in row.items():
                text = "" if v is None else str(v)
                if len(text) > 120:
                    text = text[:117] + "..."
                print(f"  {k}: {text}")
        return

    source = args.source
    sheet_url = (args.sheet_url or "").strip() or None
    sheet_name = (args.sheet_name or "").strip() or None

    if source == "sheet" and (not sheet_url or not sheet_name):
        sheet_url = (sheet_url or input("Sheet URL: ").strip()).strip() or None
        sheet_name = (sheet_name or input("Sub sheet name: ").strip()).strip() or None
        if not sheet_url or not sheet_name:
            raise SystemExit("sheet URL and sub sheet name are required for --source sheet")

    result = run(
        source=source,
        sheet_url=sheet_url,
        sheet_name=sheet_name,
        output_sheet_url=(args.output_sheet_url or "").strip() or None,
        output_title=args.output_sheet,
        limit=args.limit,
        skip_docs=args.skip_docs,
        where_sql=args.where,
        assessment_id=args.assessment_id,
        row_limit=args.row_limit,
    )
    print(result)
    if result.get("failures") or (result.get("coverage") or {}).get("skipped_missing_from_feedback"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
