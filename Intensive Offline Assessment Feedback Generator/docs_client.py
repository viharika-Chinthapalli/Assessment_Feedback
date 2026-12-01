"""Create polished Google Docs from a styled .docx (Drive convert — no Docs API required).

Optional / future path — used by `main.py` when generating Google Docs.
Streamlit HTML reports do not call this module.
"""

from __future__ import annotations

import os
import re

from googleapiclient.http import MediaInMemoryUpload

from config import Cutoffs
from google_auth import get_drive_service
from processor import StudentData
from styled_doc import build_feedback_docx_bytes


def _safe_title_part(name: str) -> str:
    """Sanitize one title segment (keeps slash out of name; id is appended separately)."""
    cleaned = re.sub(r'[\\/:*?"<>|]+', " ", name or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:80] or "Learner"


def _share_anyone_with_link(drive, file_id: str) -> None:
    """Anyone with the link can edit the doc."""
    drive.permissions().create(
        fileId=file_id,
        body={"type": "anyone", "role": "writer"},
        fields="id",
        supportsAllDrives=True,
    ).execute()


def create_feedback_doc(
    student: StudentData,
    analysis: dict,
    cutoffs: Cutoffs,
) -> dict:
    """
    Build a sample-style Word doc and upload+convert to Google Docs via Drive.
    Title format: Assessment Feedback — {Name}/{user_id}
    Shared as: anyone with the link can edit.
    Returns {document_id, url, title, user_id}.
    """
    drive = get_drive_service()
    name_part = _safe_title_part(student.user_name)
    id_part = re.sub(r'[\\:*?"<>|]+', "", (student.user_id or "").strip()) or "unknown"
    # Keep the slash between name and id (e.g. Assessment Feedback — Kunda Bharde/abc123)
    title = f"Assessment Feedback — {name_part}/{id_part}"
    docx_bytes = build_feedback_docx_bytes(student, analysis, cutoffs)

    metadata: dict = {
        "name": title,
        "mimeType": "application/vnd.google-apps.document",
    }
    folder_id = os.environ.get("GOOGLE_OUTPUT_FOLDER_ID", "").strip()
    if folder_id:
        metadata["parents"] = [folder_id]

    media = MediaInMemoryUpload(
        docx_bytes,
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        resumable=False,
    )
    created = (
        drive.files()
        .create(
            body=metadata,
            media_body=media,
            fields="id, webViewLink, name",
            supportsAllDrives=True,
        )
        .execute()
    )
    doc_id = created["id"]
    _share_anyone_with_link(drive, doc_id)
    url = created.get("webViewLink") or f"https://docs.google.com/document/d/{doc_id}/edit"
    return {
        "document_id": doc_id,
        "url": url,
        "title": created.get("name") or title,
        "user_id": student.user_id,
    }
