"""Helpers for batch/week feedback lookup + Excel export."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from bigquery_client import bq_config, get_bq_client, read_submissions  # noqa: E402
from feedback_builder import OUTPUT_HEADERS, build_feedback_document, build_output_row
from analyzer import analyze_student
from config import Cutoffs
from processor import compute_scores, group_students

# Columns useful in the downloadable Excel (skip huge full-doc text by default)
EXCEL_HEADERS = [
    h for h in OUTPUT_HEADERS if h != "feedback_document"
] + ["feedback_uuid", "feedback_url", "html_report_path"]

CAMPUS_MADHAPUR = "Madhapur"
CAMPUS_KUKATPALLY = "Kukatpally"


def readable_feedback_label(specific_tag: str, campus: str = "") -> str:
    """
    Human-readable saved-feedback name.
      Madhapur-Batch-B22-W15
      Kukatpally-Month-M2-W4
    """
    tag = (specific_tag or "").strip()
    campus_l = (campus or "").strip()
    if not campus_l:
        campus_l = (
            CAMPUS_KUKATPALLY if "KUKATPALLY" in tag.upper() else CAMPUS_MADHAPUR
        )
    kind = "MAIN"
    up = tag.upper()
    if "_MOCK_" in up:
        kind = "MOCK"
    m = re.search(r"_([A-Z]+\d+)_W(\d+)\s*$", tag, flags=re.IGNORECASE)
    if m:
        code = m.group(1).upper()
        # Normalize letter + int (B22, M2, A1)
        lm = re.fullmatch(r"([A-Z]+)(\d+)", code)
        if lm:
            code = f"{lm.group(1)}{int(lm.group(2))}"
        week = int(m.group(2))
        slot = "Month" if campus_l == CAMPUS_KUKATPALLY else "Batch"
        return f"{campus_l}-{slot}-{code}-W{week}-{kind}"
    # Fallback: short end of tag
    short = tag.split("_")[-3:]
    return f"{campus_l}-{'-'.join(short)}" if short else campus_l or tag


def normalize_batch_code(batch: str, campus: str = CAMPUS_MADHAPUR) -> str:
    """
    Normalize batch input to tag code:
      Madhapur: 22 / B22 → B22
      Kukatpally: M2 / A1 / 2 → M2 (digits-only defaults to M)
    """
    raw = (batch or "").strip().upper().replace(" ", "")
    if not raw:
        raise ValueError("Batch is required (e.g. B22, M2, A1).")
    m = re.fullmatch(r"([A-Z]+)(\d+)", raw)
    if m:
        return f"{m.group(1)}{int(m.group(2))}"
    digits = re.sub(r"[^0-9]", "", raw)
    if not digits:
        raise ValueError("Batch must look like B22, M2, A1, or a number.")
    prefix = "M" if campus == CAMPUS_KUKATPALLY else "B"
    return f"{prefix}{int(digits)}"


def build_tag_pattern(
    batch: str,
    week: str,
    campus: str = CAMPUS_MADHAPUR,
) -> str:
    """Normalize batch/week into the {BATCH}_W{n} fragment used in specific_tag."""
    batch_code = normalize_batch_code(batch, campus)
    w = re.sub(r"[^0-9]", "", str(week).strip())
    if not w:
        raise ValueError("Week must include a number (e.g. 15 or W15).")
    return f"{batch_code}_W{int(w)}"


def _campus_clause(campus: str) -> str:
    if campus == CAMPUS_KUKATPALLY:
        return "AND UPPER(specific_tag) LIKE '%KUKATPALLY%'"
    # Madhapur intensive tags do not include KUKATPALLY
    return (
        "AND UPPER(specific_tag) LIKE '%INTENSIVE_OFFLINE%'"
        " AND UPPER(specific_tag) NOT LIKE '%KUKATPALLY%'"
    )


def find_matching_tags(
    batch: str,
    week: str,
    assessment_kind: str = "MAIN",
    campus: str = CAMPUS_MADHAPUR,
) -> list[dict[str, Any]]:
    """Return matching specific_tag rows with user/row counts."""
    fragment = build_tag_pattern(batch, week, campus)
    cfg = bq_config()
    client = get_bq_client()
    full = cfg["full_table"]
    kind = (assessment_kind or "ALL").strip().upper()
    kind_clause = ""
    if kind == "MAIN":
        kind_clause = "AND UPPER(specific_tag) LIKE '%_MAIN_%'"
    elif kind == "MOCK":
        kind_clause = "AND UPPER(specific_tag) LIKE '%_MOCK_%'"

    sql = f"""
    SELECT
      specific_tag,
      ANY_VALUE(assessment_title) AS assessment_title,
      COUNT(DISTINCT user_id) AS users,
      COUNT(*) AS row_count
    FROM `{full}`
    WHERE UPPER(specific_tag) LIKE '%{fragment.upper()}%'
      {_campus_clause(campus)}
      {kind_clause}
    GROUP BY specific_tag
    ORDER BY users DESC
    """
    df = client.query(sql).to_dataframe()
    return df.to_dict(orient="records")


def apply_llm_settings(
    *,
    provider: str,
    api_key: str,
    api_key_2: str = "",
    model: str = "",
) -> None:
    """Apply UI-chosen LLM settings for this process (overrides .env for the run)."""
    import os

    from llm_client import reset_key_rotation

    provider = (provider or "groq").strip().lower()
    os.environ["LLM_PROVIDER"] = provider
    key = (api_key or "").strip()
    key2 = (api_key_2 or "").strip()
    model = (model or "").strip()

    if provider == "cursor":
        if key:
            os.environ["CURSOR_API_KEY"] = key
        if model:
            os.environ["CURSOR_MODEL"] = model
    elif provider == "groq":
        if key:
            os.environ["GROQ_API_KEY"] = key
        if key2:
            os.environ["GROQ_API_KEY_2"] = key2
        if model:
            os.environ["OPENAI_MODEL"] = model
    elif provider == "claude":
        if key:
            os.environ["ANTHROPIC_API_KEY"] = key
        if model:
            os.environ["OPENAI_MODEL"] = model
    elif provider == "openrouter":
        if key:
            os.environ["OPENROUTER_API_KEY"] = key
        if model:
            os.environ["OPENAI_MODEL"] = model
    reset_key_rotation()


def public_report_url(report_uuid: str, base_url: str = "") -> str:
    """Build Streamlit query-param route for a student HTML page."""
    uid = (report_uuid or "").strip()
    if not uid:
        return ""
    base = (base_url or "").strip().rstrip("/")
    if base:
        return f"{base}/?r={uid}"
    return f"?r={uid}"


def generate_feedback_rows(
    specific_tag: str,
    *,
    create_html: bool = True,
    limit: int | None = None,
    progress_cb=None,
    base_url: str = "",
) -> list[dict[str, str]]:
    """Run the feedback pipeline for one specific_tag; write UUID HTML reports."""
    from llm_client import close_cursor_runtime, reset_key_rotation
    from html_report import write_feedback_html

    reset_key_rotation()
    where = f"specific_tag = '{specific_tag.replace(chr(39), chr(39)+chr(39))}'"
    rows = read_submissions(where_sql=where)
    students = group_students(rows)
    if limit is not None:
        students = students[:limit]

    cutoffs = Cutoffs.from_env()
    paths = cache_paths(specific_tag)
    html_dir = paths["dir"] / "html"
    by_uuid_dir = CACHE_ROOT / "by_uuid"
    out: list[dict[str, str]] = []
    total = len(students)
    for i, student in enumerate(students, start=1):
        if progress_cb:
            progress_cb(i, total, student.user_id)
        compute_scores(student)
        analysis = analyze_student(student)
        doc_text = build_feedback_document(student, analysis, cutoffs)
        row = build_output_row(student, analysis, cutoffs, doc_text)
        row["google_doc_url"] = ""
        if create_html:
            path, report_uuid = write_feedback_html(student, analysis, cutoffs, html_dir)
            # Flat lookup for ?r=<uuid> routing (survives across weeks)
            by_uuid_dir.mkdir(parents=True, exist_ok=True)
            uuid_path = by_uuid_dir / f"{report_uuid}.html"
            uuid_path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            row["html_report_path"] = str(path)
            row["feedback_uuid"] = report_uuid
            row["feedback_url"] = public_report_url(report_uuid, base_url)
            _register_uuid(
                report_uuid,
                {
                    "user_id": student.user_id,
                    "user_name": student.user_name,
                    "specific_tag": specific_tag,
                    "html_path": str(uuid_path),
                },
            )
        else:
            row["html_report_path"] = ""
            row["feedback_uuid"] = ""
            row["feedback_url"] = ""
        out.append(row)
    close_cursor_runtime()
    return out


def load_report_html_by_uuid(report_uuid: str) -> str | None:
    """Load HTML content for Streamlit ?r=<uuid> routing."""
    uid = (report_uuid or "").strip()
    if not uid or ".." in uid or "/" in uid or "\\" in uid:
        return None
    path = CACHE_ROOT / "by_uuid" / f"{uid}.html"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    # Fallback: search week folders
    for html_path in CACHE_ROOT.glob(f"*/html/{uid}.html"):
        try:
            return html_path.read_text(encoding="utf-8")
        except OSError:
            continue
    return None


def _register_uuid(report_uuid: str, info: dict[str, Any]) -> None:
    import json

    index_path = CACHE_ROOT / "uuid_index.json"
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if index_path.is_file():
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    data[report_uuid] = info
    index_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def create_sheet_index(
    rows: list[dict[str, str]],
    *,
    display_name: str,
    base_url: str,
) -> dict[str, str] | None:
    """Create a Google Spreadsheet and return its docs.google.com/spreadsheets URL.

    Opens the Google sign-in browser automatically when the token is missing/expired.
    """
    from google_auth import get_credentials
    from sheets_client import create_feedback_index_sheet

    if not any((r.get("feedback_uuid") or "").strip() for r in rows):
        return None
    # Ensures oauth-client + token; may open browser once for local sign-in
    get_credentials()
    return create_feedback_index_sheet(rows, display_name=display_name, base_url=base_url)


def build_excel_index_bytes(
    rows: list[dict[str, str]],
    *,
    display_name: str = "",
    base_url: str = "",
) -> bytes | None:
    """
    Build an Excel (.xlsx) index sheet — open in Excel / Excel Online (sheet.new).
    Columns: learner + UUID HTML feedback links.
    """
    if not rows:
        return None
    base = (base_url or "").rstrip("/")
    data: list[dict[str, str]] = []
    for i, row in enumerate(rows, start=1):
        uid = (row.get("feedback_uuid") or "").strip()
        link = (row.get("feedback_url") or "").strip()
        if not link and uid:
            link = public_report_url(uid, base)
        data.append(
            {
                "#": str(i),
                "Learner": str(row.get("user_name") or ""),
                "User id": str(row.get("user_id") or ""),
                "Overall score": str(row.get("overall_score") or ""),
                "Out of": str(row.get("overall_max") or ""),
                "Feedback UUID": uid,
                "HTML feedback link": link,
            }
        )
    df = pd.DataFrame(data)
    buf = io.BytesIO()
    sheet_name = "Feedback index"[:31]
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        # Optional title row context via workbook properties only — keep sheet clean
        ws = writer.sheets[sheet_name]
        if display_name:
            ws.sheet_properties.tabColor = "1B3A5F"
    return buf.getvalue()


def zip_html_reports(specific_tag: str) -> bytes | None:
    """Zip all HTML reports for a tag (for download)."""
    import zipfile

    html_dir = cache_paths(specific_tag)["dir"] / "html"
    if not html_dir.is_dir():
        return None
    files = sorted(html_dir.glob("*.html"))
    if not files:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, arcname=f.name)
    return buf.getvalue()


def zip_html_reports_from_rows(
    rows: list[dict[str, str]],
    *,
    limit: int = 2,
) -> bytes | None:
    """Zip the first N student HTML reports from result rows (UUID files preferred)."""
    import zipfile

    buf = io.BytesIO()
    added = 0
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for row in rows:
            if added >= max(limit, 0):
                break
            path_str = (row.get("html_report_path") or "").strip()
            uid = (row.get("feedback_uuid") or "").strip()
            candidates: list[Path] = []
            if uid:
                candidates.append(CACHE_ROOT / "by_uuid" / f"{uid}.html")
            if path_str:
                candidates.append(Path(path_str))
            chosen: Path | None = None
            for cand in candidates:
                if cand.is_file():
                    chosen = cand
                    break
            if not chosen:
                continue
            name = f"{uid or chosen.stem}.html"
            zf.write(chosen, arcname=name)
            added += 1
    if added == 0:
        return None
    return buf.getvalue()


def rows_to_excel_bytes(rows: list[dict[str, str]], include_full_document: bool = False) -> bytes:
    headers = list(OUTPUT_HEADERS) if include_full_document else list(EXCEL_HEADERS)
    data = [{h: r.get(h, "") for h in headers} for r in rows]
    df = pd.DataFrame(data, columns=headers)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Feedback")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Local cache — avoid regenerating the same week
# ---------------------------------------------------------------------------

CACHE_ROOT = Path(__file__).resolve().parent / "feedback_cache"


def _safe_tag_dirname(specific_tag: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", (specific_tag or "").strip())[:120]


def cache_paths(specific_tag: str) -> dict[str, Path]:
    folder = CACHE_ROOT / _safe_tag_dirname(specific_tag)
    return {
        "dir": folder,
        "excel": folder / "feedback.xlsx",
        "csv": folder / "feedback.csv",
        "meta": folder / "meta.json",
    }


def get_cached_feedback(specific_tag: str) -> dict[str, Any] | None:
    """Return cached excel/zip bytes + meta if a full run was saved for this tag."""
    import json

    paths = cache_paths(specific_tag)
    if not paths["meta"].is_file():
        return None
    try:
        meta = json.loads(paths["meta"].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    excel_bytes = paths["excel"].read_bytes() if paths["excel"].is_file() else None
    preview_rows: list[dict[str, str]] = []
    if paths["csv"].is_file():
        try:
            df = pd.read_csv(paths["csv"], dtype=str).fillna("")
            preview_rows = df.to_dict(orient="records")
        except Exception:  # noqa: BLE001
            preview_rows = []
    zip_bytes = zip_html_reports(specific_tag)
    html_count = int(meta.get("html_count") or 0)
    if not html_count:
        html_count = sum(
            1
            for r in preview_rows
            if (r.get("feedback_uuid") or r.get("html_report_path") or "").strip()
        )
    display_name = meta.get("display_name") or readable_feedback_label(
        specific_tag, str(meta.get("campus") or "")
    )
    safe_display = re.sub(r"[^A-Za-z0-9._-]+", "_", display_name)
    index_path = paths["dir"] / "feedback_index.xlsx"
    excel_index_bytes = index_path.read_bytes() if index_path.is_file() else None
    if not excel_index_bytes and preview_rows:
        excel_index_bytes = build_excel_index_bytes(
            preview_rows,
            display_name=display_name,
            base_url=str(meta.get("base_url") or ""),
        )
    return {
        "specific_tag": specific_tag,
        "display_name": display_name,
        "excel_bytes": excel_bytes,
        "excel_name": f"Feedback_{safe_display}.xlsx",
        "excel_index_bytes": excel_index_bytes,
        "excel_index_name": f"Feedback_index_{safe_display}.xlsx",
        "zip_bytes": zip_bytes,
        "zip_name": f"Feedback_HTML_{safe_display}.zip",
        "meta": meta,
        "preview_rows": preview_rows,
        "generated_at": meta.get("generated_at") or "",
        "student_count": int(meta.get("student_count") or len(preview_rows) or 0),
        "html_count": html_count,
        "sheet_index_url": meta.get("sheet_index_url") or "",
        "path": str(paths["excel"]),
    }


def save_cached_feedback(
    specific_tag: str,
    rows: list[dict[str, str]],
    *,
    create_html: bool = True,
    campus: str = "",
    sheet_index_url: str = "",
    base_url: str = "",
) -> dict[str, Any]:
    """Persist Excel index + CSV + UUID HTML folder for later open/download."""
    import json
    from datetime import datetime, timezone

    paths = cache_paths(specific_tag)
    paths["dir"].mkdir(parents=True, exist_ok=True)

    # Fill absolute feedback_url when base_url is known
    if base_url:
        for r in rows:
            uid = (r.get("feedback_uuid") or "").strip()
            if uid:
                r["feedback_url"] = public_report_url(uid, base_url)
    if sheet_index_url:
        for r in rows:
            r["sheet_index_url"] = sheet_index_url

    display_name = readable_feedback_label(specific_tag, campus)
    safe_display = re.sub(r"[^A-Za-z0-9._-]+", "_", display_name)
    excel_index_bytes = build_excel_index_bytes(
        rows, display_name=display_name, base_url=base_url
    )
    excel_bytes = rows_to_excel_bytes(rows, include_full_document=False)
    paths["excel"].write_bytes(excel_bytes)
    index_path = paths["dir"] / "feedback_index.xlsx"
    if excel_index_bytes:
        index_path.write_bytes(excel_index_bytes)

    headers = list(OUTPUT_HEADERS)
    for extra in ("feedback_uuid", "feedback_url", "html_report_path", "sheet_index_url"):
        if extra not in headers:
            headers.append(extra)
    df = pd.DataFrame([{h: r.get(h, "") for h in headers} for r in rows])
    df.to_csv(paths["csv"], index=False, encoding="utf-8")

    html_count = sum(1 for r in rows if (r.get("feedback_uuid") or r.get("html_report_path") or "").strip())
    meta = {
        "specific_tag": specific_tag,
        "display_name": display_name,
        "campus": campus,
        "student_count": len(rows),
        "create_html": bool(create_html),
        "html_count": html_count,
        "sheet_index_url": sheet_index_url or "",
        "base_url": (base_url or "").rstrip("/"),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "excel_file": paths["excel"].name,
        "excel_index_file": index_path.name if excel_index_bytes else "",
        "csv_file": paths["csv"].name,
        "html_dir": "html",
    }
    paths["meta"].write_text(json.dumps(meta, indent=2), encoding="utf-8")
    zip_bytes = zip_html_reports(specific_tag)
    return {
        "specific_tag": specific_tag,
        "display_name": display_name,
        "excel_bytes": excel_bytes,
        "excel_name": f"Feedback_{safe_display}.xlsx",
        "excel_index_bytes": excel_index_bytes,
        "excel_index_name": f"Feedback_index_{safe_display}.xlsx",
        "zip_bytes": zip_bytes,
        "zip_name": f"Feedback_HTML_{safe_display}.zip",
        "meta": meta,
        "preview_rows": rows,
        "generated_at": meta["generated_at"],
        "student_count": len(rows),
        "html_count": html_count,
        "sheet_index_url": sheet_index_url or "",
        "path": str(paths["excel"]),
    }


def list_cached_feedbacks() -> list[dict[str, Any]]:
    """List all cached week exports (newest first)."""
    import json

    if not CACHE_ROOT.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for meta_path in CACHE_ROOT.glob("*/meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        excel = meta_path.parent / "feedback.xlsx"
        if not excel.is_file():
            continue
        tag = meta.get("specific_tag") or meta_path.parent.name
        campus = meta.get("campus") or ""
        items.append(
            {
                "specific_tag": tag,
                "display_name": meta.get("display_name")
                or readable_feedback_label(tag, campus),
                "campus": campus,
                "student_count": int(meta.get("student_count") or 0),
                "generated_at": meta.get("generated_at") or "",
                "path": str(excel),
            }
        )
    items.sort(key=lambda x: x.get("generated_at") or "", reverse=True)
    return items


def import_csv_into_cache(
    csv_path: Path | str,
    *,
    specific_tag: str | None = None,
    campus: str = "",
) -> dict[str, Any] | None:
    """Import an existing outputs/*.csv into the cache (e.g. prior CLI run)."""
    path = Path(csv_path)
    if not path.is_file():
        return None
    df = pd.read_csv(path, dtype=str).fillna("")
    if df.empty:
        return None
    rows = df.to_dict(orient="records")
    tag = specific_tag or str(rows[0].get("assessment_tag") or "").strip()
    if not tag:
        return None
    return save_cached_feedback(tag, rows, create_html=True, campus=campus)
