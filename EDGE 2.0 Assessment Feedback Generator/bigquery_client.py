"""Read Edge assessment submission rows from BigQuery via a service-account key."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
from google.cloud import bigquery
from google.oauth2 import service_account


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


DEFAULT_TABLE_ID = "y_nxtwave_edge_users_topin_question_attempt_details"

# Edge 2.0 assessments started on this date — ignore earlier rows in the shared table.
DEFAULT_EDGE_DATA_START_DATE = "2026-07-31"


def edge_data_start_date() -> str:
    """ISO date (YYYY-MM-DD) from which Edge 2.0 attempts are valid."""
    return _env("EDGE_DATA_START_DATE", DEFAULT_EDGE_DATA_START_DATE) or DEFAULT_EDGE_DATA_START_DATE


def edge_data_start_sql(alias: str = "") -> str:
    """
    SQL predicate: attempt on/after Edge 2.0 start (section time, else question time).
    Prefixed with AND when used after an existing WHERE clause fragment.
    """
    prefix = f"{alias}." if alias else ""
    start = edge_data_start_date()
    return (
        f"DATE(COALESCE("
        f"{prefix}section_attempt_start_datetime, "
        f"{prefix}question_attempt_start_datetime"
        f")) >= DATE('{start}')"
    )


TABLE_COLUMNS = (
    "user_id",
    "organisation_assessment_id",
    "assessment_title",
    "specific_tag",
    "question_id",
    "questionattempt_user_score",
    "question_attempt_evaluation_result",
    "question_type",
    "section_attempt_id",
    "user_section_score",
    "section_attempt_start_datetime",
    "question_attempt_start_datetime",
    "question_content",
)


def _service_account_info() -> dict[str, Any] | None:
    raw = _env("BQ_SERVICE_ACCOUNT_JSON")
    if not raw:
        return None
    try:
        info = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "BQ_SERVICE_ACCOUNT_JSON is not valid JSON. "
            "Paste the full service-account key file contents."
        ) from exc
    if not isinstance(info, dict):
        raise ValueError("BQ_SERVICE_ACCOUNT_JSON must be a JSON object.")
    return info


def bq_config() -> dict[str, str]:
    project_id = _env("BQ_PROJECT_ID")
    dataset_id = _env("BQ_DATASET_ID")
    table_id = _env("BQ_TABLE_ID", DEFAULT_TABLE_ID)
    key_path = _env("BQ_KEY_PATH")
    has_json = bool(_env("BQ_SERVICE_ACCOUNT_JSON"))

    missing = [
        name
        for name, val in (
            ("BQ_PROJECT_ID", project_id),
            ("BQ_DATASET_ID", dataset_id),
        )
        if not val
    ]
    if missing:
        raise ValueError(
            "BigQuery is not configured. Set these in .env or Streamlit secrets: "
            + ", ".join(missing)
        )
    if not has_json and not key_path:
        raise ValueError(
            "BigQuery credentials missing. Set BQ_SERVICE_ACCOUNT_JSON "
            "(Streamlit Cloud) or BQ_KEY_PATH (local key file)."
        )
    if key_path and not has_json:
        path = Path(key_path)
        if not path.is_file():
            raise FileNotFoundError(
                f"BQ_KEY_PATH not found: {path}. Use the absolute path to the JSON key file."
            )
        key_path = str(path.resolve())
    return {
        "key_path": key_path,
        "project_id": project_id,
        "dataset_id": dataset_id,
        "table_id": table_id,
        "full_table": f"{project_id}.{dataset_id}.{table_id}",
    }


def _credentials() -> service_account.Credentials:
    info = _service_account_info()
    if info is not None:
        return service_account.Credentials.from_service_account_info(info)
    cfg = bq_config()
    return service_account.Credentials.from_service_account_file(cfg["key_path"])


def get_bq_client() -> bigquery.Client:
    cfg = bq_config()
    return bigquery.Client(credentials=_credentials(), project=cfg["project_id"])


def describe_table(table_id: str | None = None) -> list[tuple[str, str]]:
    cfg = bq_config()
    client = get_bq_client()
    tid = table_id or cfg["table_id"]
    table = client.get_table(f"{cfg['project_id']}.{cfg['dataset_id']}.{tid}")
    return [(f.name, f.field_type) for f in table.schema]


def _dataframe_to_row_dicts(df: pd.DataFrame) -> list[dict[str, str]]:
    if df.empty:
        return []
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    rows: list[dict[str, str]] = []
    for record in df.to_dict(orient="records"):
        out: dict[str, str] = {}
        for key, val in record.items():
            if val is None or (isinstance(val, float) and pd.isna(val)):
                out[str(key)] = ""
            elif isinstance(val, pd.Timestamp):
                out[str(key)] = val.strftime("%Y-%m-%d %H:%M:%S")
            else:
                out[str(key)] = str(val).strip()
        rows.append(out)
    return rows


def _find_column(schema_names: list[str], *candidates: str) -> str | None:
    lower = {n.lower(): n for n in schema_names}
    for cand in candidates:
        if cand.lower() in lower:
            return lower[cand.lower()]
    return None


def read_submissions(
    *,
    where_sql: str | None = None,
    limit: int | None = None,
    assessment_id: str | None = None,
    columns: list[str] | None = None,
) -> list[dict[str, str]]:
    cfg = bq_config()
    client = get_bq_client()
    schema = describe_table()
    schema_names = [name for name, _ in schema]

    cols = columns or list(TABLE_COLUMNS)
    select = ", ".join(f"`{c}`" for c in cols)
    query = f"SELECT {select} FROM `{cfg['full_table']}`"
    clauses: list[str] = []
    params: list[bigquery.ScalarQueryParameter] = []

    if assessment_id:
        col = _find_column(
            schema_names,
            "organisation_assessment_id",
            "organization_assessment_id",
        )
        if not col:
            raise ValueError("assessment_id filter requested but column not found.")
        clauses.append(f"CAST(`{col}` AS STRING) = @assessment_id")
        params.append(
            bigquery.ScalarQueryParameter("assessment_id", "STRING", assessment_id)
        )
    if where_sql:
        clauses.append(f"({where_sql})")
    # Always scope to Edge 2.0 window (table may contain older shared rows).
    clauses.append(edge_data_start_sql())
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    if limit is not None and limit > 0:
        query += f" LIMIT {int(limit)}"

    job_config = bigquery.QueryJobConfig(query_parameters=params) if params else None
    print(f"Querying BigQuery table `{cfg['full_table']}` ...", flush=True)
    df = client.query(query, job_config=job_config).to_dataframe()
    print(f"BigQuery returned {len(df)} row(s), {len(df.columns)} column(s).", flush=True)
    return _dataframe_to_row_dicts(df)