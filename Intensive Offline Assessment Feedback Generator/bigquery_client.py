"""Read assessment submission rows from BigQuery via a service-account key.

Credentials and table identifiers come from environment variables
(see .env.example). Access is read-only.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd
from google.cloud import bigquery
from google.oauth2 import service_account


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


# Default shared Intensive Offline submissions table (override with BQ_TABLE_ID)
DEFAULT_TABLE_ID = "y_intensive_offline_users_topin_question_attempt_details"

# Columns available in the shared table (documentation + select list)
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


def bq_config() -> dict[str, str]:
    key_path = _env("BQ_KEY_PATH")
    project_id = _env("BQ_PROJECT_ID")
    dataset_id = _env("BQ_DATASET_ID")
    table_id = _env("BQ_TABLE_ID", DEFAULT_TABLE_ID)
    missing = [
        name
        for name, val in (
            ("BQ_KEY_PATH", key_path),
            ("BQ_PROJECT_ID", project_id),
            ("BQ_DATASET_ID", dataset_id),
        )
        if not val
    ]
    if missing:
        raise ValueError(
            "BigQuery is not configured. Set these in .env: " + ", ".join(missing)
        )
    path = Path(key_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"BQ_KEY_PATH not found: {path}. Use the absolute path to the JSON key file."
        )
    return {
        "key_path": str(path.resolve()),
        "project_id": project_id,
        "dataset_id": dataset_id,
        "table_id": table_id,
        "full_table": f"{project_id}.{dataset_id}.{table_id}",
    }


def get_bq_client() -> bigquery.Client:
    cfg = bq_config()
    credentials = service_account.Credentials.from_service_account_file(cfg["key_path"])
    return bigquery.Client(credentials=credentials, project=cfg["project_id"])


def list_datasets() -> list[str]:
    """List datasets visible to the service account in BQ_PROJECT_ID."""
    key_path = _env("BQ_KEY_PATH")
    project_id = _env("BQ_PROJECT_ID")
    if not key_path or not project_id:
        raise ValueError("Set BQ_KEY_PATH and BQ_PROJECT_ID to list datasets.")
    path = Path(key_path)
    if not path.is_file():
        raise FileNotFoundError(f"BQ_KEY_PATH not found: {path}")
    credentials = service_account.Credentials.from_service_account_file(str(path.resolve()))
    client = bigquery.Client(credentials=credentials, project=project_id)
    return [d.dataset_id for d in client.list_datasets()]


def list_tables() -> list[str]:
    cfg = bq_config()
    client = get_bq_client()
    return [
        t.table_id
        for t in client.list_tables(f"{cfg['project_id']}.{cfg['dataset_id']}")
    ]


def describe_table(table_id: str | None = None) -> list[tuple[str, str]]:
    cfg = bq_config()
    tid = table_id or cfg["table_id"]
    client = get_bq_client()
    table = client.get_table(f"{cfg['project_id']}.{cfg['dataset_id']}.{tid}")
    return [(f.name, f.field_type) for f in table.schema]


def _dataframe_to_row_dicts(df: pd.DataFrame) -> list[dict[str, str]]:
    """Convert BigQuery result to the same shape Sheets gives the processor."""
    if df.empty:
        return []
    # Normalize column labels: strip; keep original casing for flexible _get matching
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
    """
    Load submission rows from the configured BigQuery table.

    where_sql: optional raw SQL predicate (no leading WHERE), e.g.
               "DATE(section_attempt_start_datetime) >= '2026-11-01'"
    assessment_id: filter by organisation assessment id when that column exists
    """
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
            "Organisation Assessment Id",
            "Organization Assessment Id",
        )
        if not col:
            raise ValueError(
                "assessment_id filter requested but no organisation assessment id "
                "column found. Use --where instead, or run --preview to inspect columns."
            )
        clauses.append(f"CAST(`{col}` AS STRING) = @assessment_id")
        params.append(
            bigquery.ScalarQueryParameter("assessment_id", "STRING", assessment_id)
        )
    if where_sql:
        clauses.append(f"({where_sql})")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    if limit is not None and limit > 0:
        query += f" LIMIT {int(limit)}"

    job_config = bigquery.QueryJobConfig(query_parameters=params) if params else None
    print(f"Querying BigQuery table `{cfg['full_table']}` ...", flush=True)
    df = client.query(query, job_config=job_config).to_dataframe()
    print(f"BigQuery returned {len(df)} row(s), {len(df.columns)} column(s).", flush=True)
    return _dataframe_to_row_dicts(df)


def preview_submissions(limit: int = 5) -> dict[str, Any]:
    cfg = bq_config()
    client = get_bq_client()
    schema = describe_table()
    df = client.query(
        f"SELECT * FROM `{cfg['full_table']}` LIMIT {int(limit)}"
    ).to_dataframe()
    return {
        "full_table": cfg["full_table"],
        "schema": schema,
        "preview_rows": len(df),
        "columns": list(df.columns),
        "head": df.head(limit).to_dict(orient="records"),
    }
