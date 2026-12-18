"""Competency tag lookup + UUID HTML feedback cache for Academy Offline."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from google.cloud import bigquery

load_dotenv(Path(__file__).resolve().parent / ".env")

from bigquery_client import (  # noqa: E402
    bq_config,
    get_bq_client,
    read_submissions,
)
from feedback_builder import OUTPUT_HEADERS, build_feedback_document, build_output_row
from analyzer import analyze_student
from config import Cutoffs
from processor import compute_scores, group_students

EXCEL_HEADERS = [
    h for h in OUTPUT_HEADERS if h != "feedback_document"
] + ["feedback_uuid", "feedback_url", "html_report_path", "specific_tag", "assessment_title"]

CACHE_ROOT = Path(__file__).resolve().parent / "feedback_cache"


def readable_feedback_label(specific_tag: str, campus: str = "") -> str:
    """Human-readable competency tag (underscores → spaces)."""
    tag = (specific_tag or "").strip()
    if not tag:
        return campus or "Assessment"
    human = re.sub(r"^AcademyCompetency[_-]?", "", tag, flags=re.I)
    human = re.sub(r"_+", " ", human).strip()
    human = re.sub(r"\s+-\s+", " - ", human)
    return human or tag


def _escape_sql_literal(value: str) -> str:
    return (value or "").replace("'", "''")


# Known Academy competencies (labels for UI). Keys match the skill fragment in specific_tag.
COMPETENCY_OPTIONS: list[tuple[str, str]] = [
    ("Frontend-Development", "Frontend Development"),
    ("Programming-with-Problem-Solving(DSA)", "Programming with Problem Solving (DSA)"),
    ("Software-Engineering-Fundamentals", "Software Engineering Fundamentals"),
    ("Backend-Development", "Backend Development"),
    ("Gen-AI", "Gen AI"),
]


def list_competency_skills() -> list[dict[str, Any]]:
    """
    Distinct competency skills from BigQuery tags, merged with known options.
    Returns [{skill, label, users, tags}, ...] sorted by users desc then label.
    """
    cfg = bq_config()
    client = get_bq_client()
    sql = f"""
    SELECT
      REGEXP_EXTRACT(specific_tag, r'^AcademyCompetency_(.+)_(?:MAIN|MOCK)_OFFLINE') AS skill,
      COUNT(DISTINCT specific_tag) AS tag_count,
      COUNT(DISTINCT user_id) AS users
    FROM `{cfg['full_table']}`
    WHERE specific_tag IS NOT NULL
      AND STARTS_WITH(specific_tag, 'AcademyCompetency_')
    GROUP BY skill
    HAVING skill IS NOT NULL
    ORDER BY users DESC, skill
    """
    df = client.query(sql).to_dataframe()
    by_skill: dict[str, dict[str, Any]] = {}
    for _, row in df.iterrows():
        skill = str(row["skill"] or "").strip()
        if not skill:
            continue
        by_skill[skill] = {
            "skill": skill,
            "label": skill.replace("-", " "),
            "users": int(row["users"] or 0),
            "tag_count": int(row["tag_count"] or 0),
        }
    # Merge known labels / ensure Gen-AI appears even with 0 rows
    for skill, label in COMPETENCY_OPTIONS:
        if skill in by_skill:
            by_skill[skill]["label"] = label
        else:
            by_skill[skill] = {
                "skill": skill,
                "label": label,
                "users": 0,
                "tag_count": 0,
            }
    # Prefer COMPETENCY_OPTIONS order, then any extra skills from BQ
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for skill, _label in COMPETENCY_OPTIONS:
        if skill in by_skill:
            ordered.append(by_skill[skill])
            seen.add(skill)
    for skill, meta in sorted(by_skill.items(), key=lambda kv: (-kv[1]["users"], kv[0])):
        if skill not in seen:
            ordered.append(meta)
    return ordered


def find_matching_tags(
    search: str,
    *,
    assessment_title: str | None = None,
) -> list[dict[str, Any]]:
    """Return matching specific_tag rows with user counts (competency tag search)."""
    needle = (search or "").strip()
    if not needle:
        raise ValueError(
            "Select a competency (or enter a tag fragment) to search."
        )
    cfg = bq_config()
    client = get_bq_client()
    full = cfg["full_table"]
    params: list[bigquery.ScalarQueryParameter] = [
        bigquery.ScalarQueryParameter("search", "STRING", f"%{needle.upper()}%"),
    ]
    title_clause = ""
    if assessment_title and assessment_title.strip():
        title_clause = "AND assessment_title = @assessment_title"
        params.append(
            bigquery.ScalarQueryParameter(
                "assessment_title", "STRING", assessment_title.strip()
            )
        )
    sql = f"""
    SELECT
      specific_tag,
      ANY_VALUE(assessment_title) AS assessment_title,
      COUNT(DISTINCT user_id) AS users,
      COUNT(*) AS row_count
    FROM `{full}`
    WHERE UPPER(specific_tag) LIKE @search
      {title_clause}
    GROUP BY specific_tag
    ORDER BY users DESC
    """
    job_config = bigquery.QueryJobConfig(query_parameters=params)
    df = client.query(sql, job_config=job_config).to_dataframe()
    return df.to_dict(orient="records")


def list_colleges(search: str = "") -> list[dict[str, Any]]:
    """Alias for find_matching_tags."""
    return find_matching_tags(search)


def list_distinct_assessment_titles(specific_tag: str) -> list[str]:
    """Titles available for one competency tag."""
    tag = _escape_sql_literal(specific_tag)
    cfg = bq_config()
    client = get_bq_client()
    sql = f"""
    SELECT DISTINCT assessment_title
    FROM `{cfg['full_table']}`
    WHERE specific_tag = '{tag}'
      AND assessment_title IS NOT NULL
    ORDER BY assessment_title
    """
    df = client.query(sql).to_dataframe()
    return [str(x).strip() for x in df["assessment_title"].tolist() if str(x).strip()]


def apply_llm_settings(
    *,
    provider: str,
    api_key: str,
    api_key_2: str = "",
    model: str = "",
) -> None:
    import os

    from llm_client import reset_key_rotation

    provider = (provider or "groq").strip().lower()
    os.environ["LLM_PROVIDER"] = provider

    def _clean(raw: str) -> str:
        value = (raw or "").strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1].strip()
        return value

    key = _clean(api_key)
    key2 = _clean(api_key_2)
    model = (model or "").strip()

    # Always overwrite from the UI paste (clear stale secrets/env keys).
    if provider == "cursor":
        os.environ["CURSOR_API_KEY"] = key
        if model:
            os.environ["CURSOR_MODEL"] = model
    elif provider == "groq":
        os.environ["GROQ_API_KEY"] = key
        if key2:
            os.environ["GROQ_API_KEY_2"] = key2
        elif "GROQ_API_KEY_2" in os.environ:
            del os.environ["GROQ_API_KEY_2"]
        if model:
            os.environ["OPENAI_MODEL"] = model
    elif provider == "claude":
        os.environ["ANTHROPIC_API_KEY"] = key
        if model:
            os.environ["OPENAI_MODEL"] = model
    elif provider == "openrouter":
        os.environ["OPENROUTER_API_KEY"] = key
        if model:
            os.environ["OPENAI_MODEL"] = model
    reset_key_rotation()


def public_report_url(report_uuid: str, base_url: str = "") -> str:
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
    assessment_title: str | None = None,
) -> list[dict[str, str]]:
    from llm_client import close_cursor_runtime, reset_key_rotation
    from html_report import write_feedback_html

    reset_key_rotation()
    tag_lit = _escape_sql_literal(specific_tag)
    where = f"specific_tag = '{tag_lit}'"
    if assessment_title and assessment_title.strip():
        where += f" AND assessment_title = '{_escape_sql_literal(assessment_title.strip())}'"
    rows = read_submissions(where_sql=where)
    students = group_students(rows)
    if limit is not None:
        students = students[:limit]

    cutoffs = Cutoffs.from_env()
    paths = cache_paths(specific_tag, assessment_title)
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
        row["specific_tag"] = specific_tag
        row["assessment_title"] = assessment_title or ""
        row["google_doc_url"] = ""
        if create_html:
            path, report_uuid = write_feedback_html(student, analysis, cutoffs, html_dir)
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
    uid = (report_uuid or "").strip()
    if not uid or ".." in uid or "/" in uid or "\\" in uid:
        return None
    path = CACHE_ROOT / "by_uuid" / f"{uid}.html"
    if path.is_file():
        return path.read_text(encoding="utf-8")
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


def zip_html_reports(cache_key: str) -> bytes | None:
    import zipfile

    html_dir = cache_paths_from_key(cache_key)["dir"] / "html"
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


def _safe_cache_key(specific_tag: str, assessment_title: str | None = None) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", (specific_tag or "").strip())[:80]
    if assessment_title and assessment_title.strip():
        suffix = re.sub(r"[^A-Za-z0-9._-]+", "_", assessment_title.strip())[:40]
        return f"{base}__{suffix}"[:120]
    return base[:120]


def cache_paths(specific_tag: str, assessment_title: str | None = None) -> dict[str, Path]:
    return cache_paths_from_key(_safe_cache_key(specific_tag, assessment_title))


def cache_paths_from_key(cache_key: str) -> dict[str, Path]:
    folder = CACHE_ROOT / cache_key
    return {
        "dir": folder,
        "excel": folder / "feedback.xlsx",
        "csv": folder / "feedback.csv",
        "meta": folder / "meta.json",
    }


def _cache_key_for_tag(specific_tag: str, meta: dict[str, Any] | None = None) -> str:
    if meta and meta.get("cache_key"):
        return str(meta["cache_key"])
    title = (meta or {}).get("assessment_title") or ""
    return _safe_cache_key(specific_tag, title or None)


def get_cached_feedback(
    specific_tag: str,
    *,
    assessment_title: str | None = None,
) -> dict[str, Any] | None:
    import json

    paths = cache_paths(specific_tag, assessment_title)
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
    cache_key = _cache_key_for_tag(specific_tag, meta)
    zip_bytes = zip_html_reports(cache_key)
    html_count = int(meta.get("html_count") or 0)
    if not html_count:
        html_count = sum(
            1
            for r in preview_rows
            if (r.get("feedback_uuid") or r.get("html_report_path") or "").strip()
        )
    display_name = meta.get("display_name") or readable_feedback_label(specific_tag)
    safe_display = re.sub(r"[^A-Za-z0-9._-]+", "_", display_name)
    return {
        "specific_tag": specific_tag,
        "display_name": display_name,
        "excel_bytes": excel_bytes,
        "excel_name": f"Feedback_{safe_display}.xlsx",
        "zip_bytes": zip_bytes,
        "zip_name": f"Feedback_HTML_{safe_display}.zip",
        "meta": meta,
        "preview_rows": preview_rows,
        "generated_at": meta.get("generated_at") or "",
        "student_count": int(meta.get("student_count") or len(preview_rows) or 0),
        "html_count": html_count,
        "path": str(paths["excel"]),
        "cache_key": cache_key,
    }


def save_cached_feedback(
    specific_tag: str,
    rows: list[dict[str, str]],
    *,
    create_html: bool = True,
    campus: str = "",
    base_url: str = "",
    assessment_title: str | None = None,
) -> dict[str, Any]:
    import json
    from datetime import datetime, timezone

    paths = cache_paths(specific_tag, assessment_title)
    cache_key = _safe_cache_key(specific_tag, assessment_title)
    paths["dir"].mkdir(parents=True, exist_ok=True)

    if base_url:
        for r in rows:
            uid = (r.get("feedback_uuid") or "").strip()
            if uid:
                r["feedback_url"] = public_report_url(uid, base_url)

    display_name = readable_feedback_label(specific_tag)
    if assessment_title and assessment_title.strip():
        display_name = f"{display_name} — {assessment_title.strip()}"
    safe_display = re.sub(r"[^A-Za-z0-9._-]+", "_", display_name)
    excel_bytes = rows_to_excel_bytes(rows, include_full_document=False)
    paths["excel"].write_bytes(excel_bytes)

    headers = list(OUTPUT_HEADERS)
    for extra in (
        "feedback_uuid",
        "feedback_url",
        "html_report_path",
        "specific_tag",
        "assessment_title",
    ):
        if extra not in headers:
            headers.append(extra)
    df = pd.DataFrame([{h: r.get(h, "") for h in headers} for r in rows])
    df.to_csv(paths["csv"], index=False, encoding="utf-8")

    html_count = sum(
        1 for r in rows if (r.get("feedback_uuid") or r.get("html_report_path") or "").strip()
    )
    meta = {
        "specific_tag": specific_tag,
        "display_name": display_name,
        "assessment_title": (assessment_title or "").strip(),
        "cache_key": cache_key,
        "campus": campus,
        "student_count": len(rows),
        "create_html": bool(create_html),
        "html_count": html_count,
        "base_url": (base_url or "").rstrip("/"),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "excel_file": paths["excel"].name,
        "csv_file": paths["csv"].name,
        "html_dir": "html",
    }
    paths["meta"].write_text(json.dumps(meta, indent=2), encoding="utf-8")
    zip_bytes = zip_html_reports(cache_key)
    return {
        "specific_tag": specific_tag,
        "display_name": display_name,
        "excel_bytes": excel_bytes,
        "excel_name": f"Feedback_{safe_display}.xlsx",
        "zip_bytes": zip_bytes,
        "zip_name": f"Feedback_HTML_{safe_display}.zip",
        "meta": meta,
        "preview_rows": rows,
        "generated_at": meta["generated_at"],
        "student_count": len(rows),
        "html_count": html_count,
        "path": str(paths["excel"]),
    }


def list_cached_feedbacks() -> list[dict[str, Any]]:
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
        title = meta.get("assessment_title") or ""
        items.append(
            {
                "specific_tag": tag,
                "display_name": meta.get("display_name")
                or readable_feedback_label(tag),
                "assessment_title": title,
                "cache_key": meta.get("cache_key")
                or _safe_cache_key(tag, title or None),
                "student_count": int(meta.get("student_count") or 0),
                "generated_at": meta.get("generated_at") or "",
                "path": str(excel),
                "cache_dir": str(meta_path.parent),
            }
        )
    items.sort(key=lambda x: x.get("generated_at") or "", reverse=True)
    return items


def _collect_uuids_from_cache_dir(folder: Path) -> list[str]:
    uuids: list[str] = []
    csv_path = folder / "feedback.csv"
    if csv_path.is_file():
        try:
            df = pd.read_csv(csv_path, dtype=str).fillna("")
            if "feedback_uuid" in df.columns:
                uuids.extend(
                    str(u).strip()
                    for u in df["feedback_uuid"].tolist()
                    if str(u).strip()
                )
        except Exception:  # noqa: BLE001
            pass
    html_dir = folder / "html"
    if html_dir.is_dir():
        for html_path in html_dir.glob("*.html"):
            stem = html_path.stem
            if len(stem) >= 32 and "-" in stem:
                uuids.append(stem)
            elif len(stem) == 32:
                uuids.append(stem)
    return list(dict.fromkeys(uuids))


def _purge_uuids(uuids: list[str]) -> None:
    import json

    if not uuids:
        return
    by_uuid_dir = CACHE_ROOT / "by_uuid"
    for uid in uuids:
        path = by_uuid_dir / f"{uid}.html"
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                pass
    index_path = CACHE_ROOT / "uuid_index.json"
    if not index_path.is_file():
        return
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(data, dict):
        return
    changed = False
    for uid in uuids:
        if uid in data:
            del data[uid]
            changed = True
    if changed:
        index_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def delete_cached_feedback(
    specific_tag: str,
    *,
    assessment_title: str | None = None,
    cache_key: str | None = None,
) -> bool:
    """Delete one saved competency-tag cache (folder + public UUID HTML copies)."""
    import shutil

    if cache_key:
        folder = cache_paths_from_key(cache_key)["dir"]
    else:
        folder = cache_paths(specific_tag, assessment_title)["dir"]
    if not folder.is_dir():
        return False
    uuids = _collect_uuids_from_cache_dir(folder)
    try:
        shutil.rmtree(folder)
    except OSError:
        return False
    _purge_uuids(uuids)
    return True


def delete_all_cached_feedbacks() -> int:
    """Delete every saved competency cache. Returns number of folders removed."""
    import shutil

    if not CACHE_ROOT.is_dir():
        return 0
    removed = 0
    for meta_path in list(CACHE_ROOT.glob("*/meta.json")):
        folder = meta_path.parent
        if folder.name in ("by_uuid",):
            continue
        uuids = _collect_uuids_from_cache_dir(folder)
        try:
            shutil.rmtree(folder)
            removed += 1
            _purge_uuids(uuids)
        except OSError:
            continue
    by_uuid = CACHE_ROOT / "by_uuid"
    if by_uuid.is_dir():
        try:
            shutil.rmtree(by_uuid)
        except OSError:
            pass
    index_path = CACHE_ROOT / "uuid_index.json"
    if index_path.is_file():
        try:
            index_path.unlink()
        except OSError:
            pass
    return removed