"""Build a standalone HTML feedback page (UUID-routable) for Edge assessments."""

from __future__ import annotations

import html
import re
import uuid
from pathlib import Path

from config import ASSESSMENT_META, Cutoffs
from feedback_builder import _display_rows, _fmt_score
from processor import StudentData

LEVEL_COLORS = {
    "advance": "#1B7A3A",
    "intermediate": "#B36B00",
    "beginner": "#B02A37",
    "not attempted": "#666666",
}


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _safe_filename(user_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (user_id or "learner").strip())
    return (cleaned or "learner")[:80]


def build_feedback_html(
    student: StudentData,
    analysis: dict,
    cutoffs: Cutoffs,
) -> str:
    scores = analysis.get("_scores") or {}
    overall = scores.get("overall_score")
    overall_max = scores.get("overall_max", 0)
    display = _display_rows(scores, cutoffs)

    if analysis.get("result_line"):
        result_line = analysis["result_line"].strip()
        if not result_line.lower().startswith("result"):
            result_line = f"Result — {result_line}"
    else:
        result_line = (
            f"Result — You scored {_fmt_score(overall)} out of {_fmt_score(overall_max)}"
        )

    score_rows = "".join(
        f"<tr><td>{_esc(r['label'])}</td>"
        f"<td>{_esc(_fmt_score(r['score']))}</td>"
        f"<td>{_esc(_fmt_score(r['max_marks']))}</td>"
        f"<td>{_esc(r.get('status', ''))}</td></tr>"
        for r in display
    )
    score_rows += (
        f"<tr class='total'><td>Total</td>"
        f"<td>{_esc(_fmt_score(overall))}</td>"
        f"<td>{_esc(_fmt_score(overall_max))}</td>"
        f"<td></td></tr>"
    )

    topic_rows_html = []
    for row in analysis.get("topic_rows") or []:
        topic = (row.get("topic") or "").strip()
        subtopic = (row.get("subtopic") or "").strip()
        if (not topic or not subtopic) and row.get("topic_area"):
            parts = str(row["topic_area"]).split(" › ", 1)
            if not topic:
                topic = parts[0].strip()
            if not subtopic:
                subtopic = parts[1].strip() if len(parts) > 1 else ""
        # Never duplicate the same label into both columns
        if topic and subtopic and topic.lower() == subtopic.lower():
            subtopic = ""
        if not subtopic:
            subtopic = "—"
        level = str(row.get("level") or "")
        color = LEVEL_COLORS.get(level.strip().lower(), "#333333")
        topic_rows_html.append(
            "<tr>"
            f"<td>{_esc(row.get('section', ''))}</td>"
            f"<td>{_esc(topic)}</td>"
            f"<td>{_esc(subtopic)}</td>"
            f"<td style='color:{color};font-weight:700;text-align:center'>{_esc(level)}</td>"
            "</tr>"
        )

    def bullets(key: str) -> str:
        items = analysis.get(key) or []
        if not items:
            return "<p class='muted'>None listed for this attempt.</p>"
        return "<ul>" + "".join(f"<li>{_esc(x)}</li>" for x in items) + "</ul>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{_esc(ASSESSMENT_META["title"])} — {_esc(student.user_name)}</title>
  <style>
    :root {{
      --navy: #1b3a5f;
      --bg: #f4f7fb;
      --card: #ffffff;
      --line: #d0d7de;
      --muted: #5b6b7c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", Calibri, Arial, sans-serif;
      background: linear-gradient(180deg, #e8eef6 0%, var(--bg) 40%, #eef3f8 100%);
      color: #1f2a37;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 920px; margin: 0 auto; padding: 28px 18px 48px; }}
    h1 {{ margin: 0 0 8px; color: var(--navy); font-size: 1.6rem; text-align: center; }}
    .meta {{ text-align: center; color: var(--muted); margin-bottom: 18px; }}
    .result {{
      background: #fff3cd; border: 1px solid #e6a800; border-radius: 10px;
      padding: 14px 16px; margin: 16px 0 22px;
    }}
    .result strong {{ color: var(--navy); }}
    h2 {{ color: var(--navy); font-size: 1.15rem; margin: 28px 0 10px; }}
    table {{
      width: 100%; border-collapse: collapse; background: var(--card);
      border: 1px solid var(--line); border-radius: 8px; overflow: hidden;
    }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--line); font-size: 0.95rem; }}
    th {{ background: var(--navy); color: #fff; text-align: left; }}
    tr:nth-child(even) td {{ background: #f3f6fa; }}
    tr.total td {{ font-weight: 700; background: #e8f1fb; }}
    ul {{ padding-left: 1.2rem; }}
    li {{ margin: 0.35rem 0; }}
    .muted {{ color: var(--muted); font-style: italic; }}
    .summary {{
      background: var(--card); border: 1px solid var(--line);
      border-radius: 10px; padding: 14px 16px; margin-top: 8px;
    }}
    .foot {{
      margin-top: 28px; padding: 12px 14px; background: #e8f1fb;
      border: 1px solid #7ba7d9; border-radius: 8px; font-size: 0.9rem; color: var(--navy);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>{_esc(ASSESSMENT_META["title"])}</h1>
    <div class="meta">
      Learner: <strong>{_esc(student.user_name)}</strong>
      · Id: {_esc(student.user_id)}
      · Date: {_esc(student.assessment_date or "Not available")}
    </div>
    <div class="result">
      <strong>{_esc(result_line)}</strong><br />
      You scored {_esc(_fmt_score(overall))} out of {_esc(_fmt_score(overall_max))}.
    </div>

    <h2>Your scores</h2>
    <table>
      <thead><tr><th>Section</th><th>Your score</th><th>Out of</th><th>Status</th></tr></thead>
      <tbody>{score_rows}</tbody>
    </table>

    <h2>Where you stood, topic by topic</h2>
    <p class="muted">Levels: Beginner / Intermediate / Advance / Not Attempted</p>
    <table>
      <thead><tr><th>Section</th><th>Topic</th><th>Subtopic</th><th>Your level</th></tr></thead>
      <tbody>{"".join(topic_rows_html) or "<tr><td colspan='4'>No topic rows</td></tr>"}</tbody>
    </table>

    <h2>Highlights from this attempt</h2>
    {bullets("what_went_well")}

    <h2>Where you lost marks</h2>
    {bullets("where_you_lost_marks")}

    <h2>What to work on next</h2>
    {bullets("what_to_work_on_next")}

    <h2>Final summary</h2>
    <div class="summary">{_esc(analysis.get("final_summary") or "")}</div>

    <div class="foot">
      About this report: Scores are generated from your submitted answers and are final.
    </div>
  </div>
</body>
</html>
"""


def write_feedback_html(
    student: StudentData,
    analysis: dict,
    cutoffs: Cutoffs,
    output_dir: Path,
    *,
    report_uuid: str | None = None,
) -> tuple[Path, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    uid = (report_uuid or "").strip() or str(uuid.uuid4())
    path = output_dir / f"{uid}.html"
    path.write_text(build_feedback_html(student, analysis, cutoffs), encoding="utf-8")
    alias = output_dir / f"{_safe_filename(student.user_id)}.html"
    if alias.resolve() != path.resolve():
        try:
            alias.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
    return path, uid