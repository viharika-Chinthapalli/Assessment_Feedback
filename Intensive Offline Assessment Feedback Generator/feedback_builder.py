"""Build student-facing feedback document for Intensive Offline assessments."""

from __future__ import annotations

from config import ASSESSMENT_META, CODING, Cutoffs, MCQ, SECTION_ORDER, WEB_CODING
from processor import StudentData, section_label


def _fmt_score(score: float | None) -> str:
    if score is None:
        return "0"
    if abs(score - round(score)) < 1e-9:
        return str(int(round(score)))
    return f"{score:.2f}".rstrip("0").rstrip(".")


def _display_rows(scores: dict, cutoffs: Cutoffs | None = None) -> list[dict]:
    """
    Always list standard sections (MCQs, Coding, Web Coding), including score 0.
    Extra question types from the sheet are appended after.
    """
    del cutoffs  # cutoffs unused — status column removed from reports
    detail = scores.get("detail") or {}
    ordered = list(SECTION_ORDER)
    for key in scores.get("section_order") or []:
        if key not in ordered:
            ordered.append(key)
    for key in detail:
        if key not in ordered:
            ordered.append(key)

    rows = []
    for key in ordered:
        d = detail.get(key) or {}
        score = d.get("score")
        if score is None:
            score = 0.0
        max_marks = d.get("max_marks")
        if max_marks is None:
            max_marks = 0.0
        rows.append(
            {
                "key": key,
                "label": d.get("label") or section_label(key),
                "score": score,
                "max_marks": max_marks,
            }
        )
    return rows


def build_feedback_document(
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
        result_line = f"Result — You scored {_fmt_score(overall)} out of {_fmt_score(overall_max)}"

    lines: list[str] = []
    lines.append(ASSESSMENT_META["title"])
    lines.append("")
    lines.append(f"Learner: {student.user_name}")
    lines.append(f"Assessment date: {student.assessment_date or 'Not available'}")
    lines.append("")
    lines.append(result_line)
    lines.append(f"You scored {_fmt_score(overall)} out of {_fmt_score(overall_max)}.")
    lines.append("")
    lines.append("Your scores")
    lines.append("")
    lines.append("Section\tYour score\tOut of")
    for i, row in enumerate(display, start=1):
        lines.append(
            f"{i}. {row['label']}\t{_fmt_score(row['score'])}\t{_fmt_score(row['max_marks'])}"
        )
    lines.append(f"Total\t{_fmt_score(overall)}\t{_fmt_score(overall_max)}")
    lines.append("")
    lines.append("Where you stood, topic by topic")
    lines.append("")
    lines.append(
        "Each topic below is marked Beginner, Intermediate, Advance or Not Attempted, "
        "based on the marks you scored in that part of the paper."
    )
    lines.append("")
    lines.append("Section\tTopic\tSubtopic\tYour level")
    for row in analysis.get("topic_rows") or []:
        topic = row.get("topic") or ""
        subtopic = row.get("subtopic") or ""
        if not topic and not subtopic and row.get("topic_area"):
            parts = str(row["topic_area"]).split(" › ", 1)
            topic = parts[0]
            subtopic = parts[1] if len(parts) > 1 else parts[0]
        lines.append(
            f"{row.get('section', '')}\t{topic}\t{subtopic}\t{row.get('level', '')}"
        )
    lines.append("")
    lines.append("Highlights from this attempt")
    lines.append("")
    for bullet in analysis.get("what_went_well") or [
        "No clear topic strengths could be evidenced from available data."
    ]:
        lines.append(f"• {bullet}")
    lines.append("")
    lines.append("Where the score slipped")
    lines.append("")
    for bullet in analysis.get("where_you_lost_marks") or [
        "Key areas to improve could not be determined from available data."
    ]:
        lines.append(f"• {bullet}")
    lines.append("")
    lines.append("Focus plan for your next attempt")
    lines.append("")
    for bullet in analysis.get("what_to_work_on_next") or [
        "Focus on the weaker topic areas listed above."
    ]:
        lines.append(f"• {bullet}")
    lines.append("")
    lines.append("About this report: Scores are generated from your submitted answers and are final.")

    return "\n".join(lines)


def build_output_row(
    student: StudentData,
    analysis: dict,
    cutoffs: Cutoffs,
    feedback_text: str,
) -> dict[str, str]:
    scores = analysis.get("_scores") or {}
    display = _display_rows(scores, cutoffs)
    by_key = {r["key"]: r for r in display}
    detail = scores.get("detail", {})

    def _sec(key: str, field: str) -> str:
        row = by_key.get(key) or {}
        if field in ("score", "max_marks"):
            return _fmt_score(row.get(field))
        return str((detail.get(key) or {}).get(field, "") or "")

    return {
        "user_id": student.user_id,
        "user_name": student.user_name,
        "organisation_assessment_id": student.organisation_assessment_id,
        "assessment_title": student.assessment_title,
        "assessment_tag": student.assessment_tag,
        "assessment_date": student.assessment_date or "",
        "overall_score": _fmt_score(scores.get("overall_score")),
        "overall_max": _fmt_score(scores.get("overall_max")),
        "overall_percentage": _fmt_score(scores.get("overall_percentage")),
        "sections_present": " | ".join(r["label"] for r in display),
        "mcq_score": _sec(MCQ, "score"),
        "mcq_max": _sec(MCQ, "max_marks"),
        "coding_score": _sec(CODING, "score"),
        "coding_max": _sec(CODING, "max_marks"),
        "web_coding_score": _sec(WEB_CODING, "score"),
        "web_coding_max": _sec(WEB_CODING, "max_marks"),
        "mcq_correct": _sec(MCQ, "correct"),
        "mcq_incorrect": _sec(MCQ, "incorrect"),
        "coding_question_count": _sec(CODING, "question_count"),
        "web_coding_question_count": _sec(WEB_CODING, "question_count"),
        "what_went_well": " | ".join(analysis.get("what_went_well") or []),
        "where_you_lost_marks": " | ".join(analysis.get("where_you_lost_marks") or []),
        "what_to_work_on_next": " | ".join(analysis.get("what_to_work_on_next") or []),
        "final_summary": analysis.get("final_summary") or "",
        "data_flags": " | ".join(analysis.get("_flags") or []),
        "google_doc_url": "",
        "feedback_document": feedback_text,
    }


OUTPUT_HEADERS = [
    "user_id",
    "user_name",
    "organisation_assessment_id",
    "assessment_title",
    "assessment_tag",
    "assessment_date",
    "overall_score",
    "overall_max",
    "overall_percentage",
    "sections_present",
    "mcq_score",
    "mcq_max",
    "coding_score",
    "coding_max",
    "web_coding_score",
    "web_coding_max",
    "mcq_correct",
    "mcq_incorrect",
    "coding_question_count",
    "web_coding_question_count",
    "what_went_well",
    "where_you_lost_marks",
    "what_to_work_on_next",
    "final_summary",
    "data_flags",
    "google_doc_url",
    "feedback_document",
]
