"""Build student-facing Academy Offline feedback text + export rows."""

from __future__ import annotations

from config import ASSESSMENT_META, Cutoffs, DISPLAY_SECTIONS, SECTION_ORDER, SECTION_META
from processor import StudentData


def _fmt_score(score: float | None) -> str:
    if score is None:
        return "N/A"
    if abs(score - round(score)) < 1e-9:
        return str(int(round(score)))
    return f"{score:.2f}".rstrip("0").rstrip(".")


def _display_rows(scores: dict, cutoffs: Cutoffs) -> list[dict]:
    rows = []
    for block in DISPLAY_SECTIONS:
        total = 0.0
        missing = False
        for src in block["source_sections"]:
            detail = scores.get("detail", {}).get(src, {})
            s = detail.get("score")
            qcount = detail.get("question_count", 0) or 0
            if s is None and qcount == 0:
                s = 0.0
            if s is None:
                missing = True
            else:
                total += s
        score = None if missing else round(total, 2)
        if score is not None:
            cutoff = cutoffs.for_display_key(block["key"])
            if cutoff is not None:
                status = "Cleared" if score >= cutoff else "Below the bar"
            else:
                status = "Cutoff pending"
        else:
            status = "Score unavailable"
        rows.append(
            {
                "label": block["label"],
                "score": score,
                "max_marks": block["max_marks"],
                "status": status,
            }
        )
    return rows


def _overall_status(overall: float | None, cutoffs: Cutoffs) -> str:
    if overall is None:
        return "Score incomplete — validation needed"
    if cutoffs.overall is None:
        return "Provisional review (overall cutoff not configured)"
    if overall >= cutoffs.overall:
        return "Qualified in this attempt"
    return "Not qualified in this attempt"


def build_feedback_document(
    student: StudentData,
    analysis: dict,
    cutoffs: Cutoffs,
) -> str:
    scores = analysis.get("_scores") or {}
    overall = scores.get("overall_score")
    display = _display_rows(scores, cutoffs)
    status_line = _overall_status(overall, cutoffs)

    if analysis.get("result_line"):
        result_line = analysis["result_line"].strip()
        if not result_line.lower().startswith("result"):
            result_line = f"Result — {result_line}"
    else:
        result_line = f"Result — {status_line}"

    lines: list[str] = []
    lines.append(ASSESSMENT_META["title"])
    lines.append(ASSESSMENT_META["duration_label"])
    lines.append(ASSESSMENT_META.get("pattern_note", ""))
    lines.append("")
    lines.append(f"Learner: {student.user_name}")
    lines.append(f"User id: {student.user_id}")
    if student.assessment_date:
        lines.append(f"Assessment date: {student.assessment_date}")
    lines.append("")
    lines.append(result_line)
    lines.append("")
    lines.append("Scores")
    lines.append(f"{'Section':<28} {'Score':>8} {'Max':>8}")
    for r in display:
        lines.append(
            f"{r['label']:<28} {_fmt_score(r['score']):>8} {_fmt_score(r['max_marks']):>8}"
        )
    lines.append(
        f"{'Total':<28} {_fmt_score(overall):>8} {_fmt_score(scores.get('overall_max')):>8}"
    )
    lines.append("")
    lines.append("Topic snapshot")
    for row in analysis.get("topic_rows") or []:
        lines.append(
            f"- [{row.get('section')}] {row.get('topic_area') or row.get('topic')} — {row.get('level')}"
        )
    lines.append("")
    lines.append("What went well")
    for b in analysis.get("what_went_well") or []:
        lines.append(f"• {b}")
    lines.append("")
    lines.append("Where you lost marks")
    for b in analysis.get("where_you_lost_marks") or []:
        lines.append(f"• {b}")
    lines.append("")
    lines.append("Next steps")
    for b in analysis.get("next_steps") or []:
        lines.append(f"• {b}")
    if analysis.get("final_summary"):
        lines.append("")
        lines.append(analysis["final_summary"].strip())
    lines.append("")
    lines.append(
        "About this report: Generated from Academy Offline attempt data. "
        "Use it as coaching guidance alongside mentor review."
    )
    return "\n".join(lines)


OUTPUT_HEADERS = [
    "user_id",
    "user_name",
    "assessment_date",
    "overall_score",
    "overall_max",
    "html_css_mcq_score",
    "js_mcq_score",
    "js_coding_score",
    "react_mcq_score",
    "react_ide_score",
    "prod_mcq_score",
    "result_line",
    "what_went_well",
    "where_you_lost_marks",
    "next_steps",
    "final_summary",
    "feedback_document",
    "flags",
]


def build_output_row(
    student: StudentData,
    analysis: dict,
    cutoffs: Cutoffs,
    doc_text: str,
) -> dict[str, str]:
    scores = analysis.get("_scores") or {}
    detail = scores.get("detail") or {}

    def sec(key: str) -> str:
        return _fmt_score((detail.get(key) or {}).get("score"))

    def join_list(key: str) -> str:
        vals = analysis.get(key) or []
        if isinstance(vals, list):
            return " | ".join(str(v) for v in vals)
        return str(vals)

    return {
        "user_id": student.user_id,
        "user_name": student.user_name,
        "assessment_date": student.assessment_date or "",
        "overall_score": _fmt_score(scores.get("overall_score")),
        "overall_max": _fmt_score(scores.get("overall_max")),
        "html_css_mcq_score": sec("HTML_CSS_MCQ"),
        "js_mcq_score": sec("JS_MCQ"),
        "js_coding_score": sec("JS_Coding"),
        "react_mcq_score": sec("React_MCQ"),
        "react_ide_score": sec("React_IDE_Coding"),
        "prod_mcq_score": sec("Production_Ready_MCQ"),
        "result_line": str(analysis.get("result_line") or ""),
        "what_went_well": join_list("what_went_well"),
        "where_you_lost_marks": join_list("where_you_lost_marks"),
        "next_steps": join_list("next_steps"),
        "final_summary": str(analysis.get("final_summary") or ""),
        "feedback_document": doc_text,
        "flags": " | ".join(analysis.get("_flags") or student.flags or []),
    }
