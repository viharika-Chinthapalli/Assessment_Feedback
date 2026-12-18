"""Evidence-based MCQ / Coding / Web Coding analysis per student."""

from __future__ import annotations

import json
import re

from config import CODING, MCQ, SECTION_ORDER, WEB_CODING
from llm_client import chat_json
from processor import StudentData, _is_correct, compute_scores, section_label
from topics import build_topic_stats


def _strip_mark_remarks(text: str) -> str:
    if not text:
        return text
    s = str(text)
    s = re.sub(r"\bfull marks\b", "", s, flags=re.I)
    s = re.sub(r"\bpartial marks\b", "", s, flags=re.I)
    s = re.sub(r"\(\s*\d+\s*/\s*\d+\s*\)", "", s)
    s = re.sub(r"\b\d+\s*/\s*\d+\b", "", s)
    s = re.sub(r"\bscored\s+\d+(?:\.\d+)?\s+out of\s+\d+(?:\.\d+)?\b", "", s, flags=re.I)
    s = re.sub(r"\b\d+(?:\.\d+)?\s+out of\s+\d+(?:\.\d+)?\b", "", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    return s.strip(" ,;:-")


def _sanitize_coaching(result: dict) -> dict:
    for key in ("what_went_well", "where_you_lost_marks", "what_to_work_on_next"):
        items = result.get(key)
        if isinstance(items, list):
            cleaned = []
            for item in items:
                if isinstance(item, str):
                    t = _strip_mark_remarks(item)
                    if t:
                        cleaned.append(t)
                else:
                    cleaned.append(item)
            result[key] = cleaned
    if isinstance(result.get("final_summary"), str):
        result["final_summary"] = _strip_mark_remarks(result["final_summary"])
    return result


def _topic_label(row: dict) -> str:
    topic = (row.get("topic") or "").strip()
    sub = (row.get("subtopic") or "").strip()
    if topic and sub:
        return f"{topic} › {sub}"
    return (row.get("topic_area") or topic or sub or "").strip()


def _catalog_coaching_points(topic_rows: list[dict]) -> dict:
    """Catalog Topic › Subtopic points (same style as Academy) — no mark fractions."""
    strong = [
        r
        for r in topic_rows
        if str(r.get("level", "")).lower() in ("advance", "intermediate")
    ]
    lagging = [
        r
        for r in topic_rows
        if str(r.get("level", "")).lower() in ("beginner", "not attempted")
    ]
    lagging.sort(
        key=lambda r: 0
        if str(r.get("level", "")).lower() == "not attempted"
        else 1
        if str(r.get("level", "")).lower() == "beginner"
        else 2
    )

    well = []
    for r in strong[:6]:
        name = _topic_label(r)
        level = r.get("level") or "Advance"
        if name:
            well.append(
                f"{name} — {level}. Solid work here; keep short revision so this stays strong."
            )
    if not well:
        well.append(
            "Keep practising consistently — this attempt gives a clear baseline to improve from."
        )

    lost = []
    for r in lagging[:8]:
        name = _topic_label(r)
        level = r.get("level") or "Beginner"
        if not name:
            continue
        if str(level).lower() == "not attempted":
            lost.append(
                f"{name} — Not Attempted. No evidence on this Topic › Subtopic in this attempt."
            )
        else:
            lost.append(
                f"{name} — Beginner. Needs focused revision before the next attempt."
            )
    if not lost:
        lost.append("No major Topic › Subtopic gaps were flagged from this attempt.")

    next_steps = []
    for r in lagging[:6]:
        name = _topic_label(r)
        if name:
            next_steps.append(
                f"Practice {name} with short timed drills; practice is assigned against this exact name."
            )
    if not next_steps:
        next_steps.append(
            "Revisit one weak Topic › Subtopic daily using the topic table below."
        )
    next_steps.append(
        "Prioritise Not Attempted and Beginner rows first, then Intermediate areas."
    )

    return {
        "what_went_well": well,
        "where_you_lost_marks": lost,
        "what_to_work_on_next": next_steps,
    }


def _mcq_stats(student: StudentData) -> dict:
    sec = student.sections.get(MCQ)
    if not sec:
        return {"correct": 0, "incorrect": 0, "unknown": 0, "incorrect_samples": []}
    correct = incorrect = unknown = 0
    incorrect_samples = []
    for q in sec.questions:
        verdict = _is_correct(q)
        if verdict is True:
            correct += 1
        elif verdict is False:
            incorrect += 1
            if len(incorrect_samples) < 12:
                incorrect_samples.append(
                    {
                        "question_snippet": (q.question_content or "")[:180],
                        "result": (q.evaluation_result or "")[:40],
                    }
                )
        else:
            unknown += 1
    return {
        "correct": correct,
        "incorrect": incorrect,
        "unknown": unknown,
        "incorrect_samples": incorrect_samples,
    }


def _coding_payload(student: StudentData, section: str) -> list[dict]:
    sec = student.sections.get(section)
    if not sec:
        return []
    out = []
    for q in sec.questions:
        verdict = _is_correct(q)
        out.append(
            {
                "question_id": q.question_id,
                "question_content": (q.question_content or "")[:1200],
                "evaluation_result": q.evaluation_result,
                "user_score": q.question_user_score,
                "max_score": q.question_actual_score,
                "correct": verdict,
                "attempted": q.question_user_score is not None
                or bool((q.evaluation_result or "").strip()),
            }
        )
    return out


def _section_gaps(scores: dict) -> list[dict]:
    """Flag zero / empty / weak sections so coaching never skips them."""
    gaps = []
    detail = scores.get("detail") or {}
    for key in SECTION_ORDER:
        d = detail.get(key) or {}
        label = d.get("label") or section_label(key)
        score = d.get("score")
        max_marks = d.get("max_marks") or 0
        qcount = d.get("question_count") or 0
        if qcount == 0 or (score is not None and float(score) == 0 and float(max_marks) == 0):
            gaps.append(
                {
                    "section": label,
                    "kind": "not_attempted",
                    "message": (
                        f"{label} was not attempted (0 out of 0 / no submissions). "
                        "Must appear in where_you_lost_marks and what_to_work_on_next "
                        "with concrete HTML/CSS/JS (or section) practice topics."
                    ),
                }
            )
        elif score is not None and max_marks and float(score) / float(max_marks) < 0.4:
            gaps.append(
                {
                    "section": label,
                    "kind": "weak_score",
                    "score": score,
                    "max": max_marks,
                    "message": f"{label} scored {score} out of {max_marks} — prioritize weak topics.",
                }
            )
    return gaps


def build_analysis_context(student: StudentData) -> dict:
    scores = compute_scores(student)
    topic_rows = build_topic_stats(student)
    return {
        "student": {
            "user_id": student.user_id,
            "user_name": student.user_name,
            "date": student.assessment_date,
            "assessment_title": student.assessment_title,
            "assessment_tag": student.assessment_tag,
        },
        "scores": scores,
        "topic_rows_computed": topic_rows,
        "section_gaps": _section_gaps(scores),
        "coding": _coding_payload(student, CODING),
        "web_coding": _coding_payload(student, WEB_CODING),
        "mcq": _mcq_stats(student),
        "data_flags": student.flags
        + [
            f"{section_label(k)}: {f}"
            for k, sec in student.sections.items()
            for f in sec.flags
        ],
    }


SYSTEM_PROMPT = """You write clear, motivating Nxtwave Intensive Offline Assessment feedback for students.

Goal: After the assessment, the learner must understand — topic by topic —
what went well, where they lagged, and exactly what to practice next.

Rules (critical):
- Use ONLY score_snapshot, topic_rows_computed, and section_gaps. Do not invent scores.
- Never quote full questions, options, IDs, or code.
- Topic and Subtopic must be EXACT values from topic_rows_computed (FINAL catalog).
  Refer to them as "Topic › Subtopic" (e.g. Loops › For Loop, CSS Flexbox › Flex Container).
  Never use vague labels: Core Concepts, DSA, OOP Basics, Python Basics, Programming Basics.
  These exact names are used later to assign practice questions — keep them precise.
- ALWAYS address every section_gaps entry. If Web Coding (or any section) is
  not_attempted / 0 out of 0, you MUST include it in where_you_lost_marks AND
  what_to_work_on_next with HTML Basics, CSS Basics, Flexbox, JavaScript Basics practice.
- Tone: calm, specific, encouraging — like a senior coach.

NARRATIVE STYLE:
Each bullet = 1–3 full sentences.
Name concrete topics the student can search and practice.
Do NOT write mark remarks: no "full marks", "out of", "(2/2)", "(15/15)", or "X/Y" fractions
in bullets or summary. Use levels and Topic › Subtopic only (overall score stays in result_line).

Levels use ONLY: Beginner / Intermediate / Advance / Not Attempted.
Use exact Topic and Subtopic fields from topic_rows_computed.
what_went_well — 3 to 5 bullets: Advance / Intermediate Topic › Subtopic (no mark fractions).
where_you_lost_marks — 3 to 5 bullets: Beginner / Not Attempted Topic › Subtopic AND every not_attempted section gap.
what_to_work_on_next — 4 to 6 actionable bullets: what to revise/practice for each lagging
  or missing Topic › Subtopic (timed drills, mini projects for Web Coding, coding patterns, etc.).

Return JSON:
{
  "result_line": "Result — <short coaching summary grounded in overall score>",
  "what_went_well": ["..."],
  "where_you_lost_marks": ["..."],
  "what_to_work_on_next": ["..."],
  "final_summary": "2-3 encouraging sentences with clear next priorities",
  "data_limitations": ["only if needed"]
}
"""


def _fallback_analysis(
    ctx: dict,
    strong_topics: list[dict],
    weak_topics: list[dict],
) -> dict:
    """Deterministic coaching when the LLM returns invalid JSON."""
    del strong_topics, weak_topics
    scores = ctx.get("scores") or {}
    overall = scores.get("overall_score")
    overall_max = scores.get("overall_max")
    points = _catalog_coaching_points(ctx.get("topic_rows_computed") or [])
    return {
        "result_line": (
            f"Result — You scored {overall} out of {overall_max}. "
            "Use the topic table below to guide your next practice block."
        ),
        **points,
        "final_summary": (
            "Focus on Beginner and Not Attempted Topic › Subtopic rows first, then "
            "consolidate Intermediate areas with short daily drills."
        ),
        "data_limitations": [
            "LLM coaching JSON was invalid; this report used catalog topic points."
        ],
    }


def _ensure_gap_coaching(analysis: dict, gaps: list[dict]) -> dict:
    """If the model skipped a not-attempted section, inject clear coaching bullets."""
    lost = list(analysis.get("where_you_lost_marks") or [])
    next_steps = list(analysis.get("what_to_work_on_next") or [])
    blob = " ".join(lost + next_steps).lower()

    for gap in gaps:
        if gap.get("kind") != "not_attempted":
            continue
        section = gap.get("section") or ""
        key = section.lower()
        if key and key in blob:
            continue
        if "web" in key:
            lost.append(
                f"{section} — Not Attempted. No evidence of HTML, CSS, or JavaScript practice "
                "on this attempt."
            )
            next_steps.append(
                "Prioritise Web Coding: practice HTML Hyperlinks › Anchor Element, "
                "CSS Box Model › Padding, CSS Box Model › Margin, CSS Flexbox › Flex Container, "
                "CSS Backgrounds › Linear Gradients, and DOM › Event Listeners."
            )
        elif "cod" in key and "web" not in key:
            lost.append(
                f"{section} — Not Attempted. Coding problem-solving could not be assessed."
            )
            next_steps.append(
                "Start Coding practice with Loops › For Loop, Loops › While Loop, "
                "Lists › List Indexing, and Functions › Functions."
            )
        else:
            lost.append(
                f"{section} — Not Attempted. This section left a gap in this attempt."
            )
            next_steps.append(
                f"Schedule focused practice for {section} using the Not Attempted "
                "Topic › Subtopic rows in your topic table."
            )

    analysis["where_you_lost_marks"] = lost
    analysis["what_to_work_on_next"] = next_steps
    return analysis


def analyze_student(student: StudentData, provisional_status: str | None = None) -> dict:
    del provisional_status
    ctx = build_analysis_context(student)
    scores = ctx["scores"]
    detail = scores.get("detail") or {}

    sections = []
    for key in scores.get("section_order") or detail.keys():
        d = detail.get(key) or {}
        sections.append(
            {
                "key": key,
                "label": d.get("label"),
                "score": 0.0 if d.get("score") is None else d.get("score"),
                "max": 0.0 if d.get("max_marks") is None else d.get("max_marks"),
                "correct": d.get("correct", 0),
                "incorrect": d.get("incorrect", 0),
                "unknown": d.get("unknown", 0),
                "question_count": d.get("question_count", 0),
            }
        )

    weak_topics = [
        r for r in ctx["topic_rows_computed"]
        if str(r.get("level", "")).lower() in ("beginner", "not attempted", "intermediate")
    ]
    strong_topics = [
        r for r in ctx["topic_rows_computed"]
        if str(r.get("level", "")).lower() == "advance"
    ]

    user = {
        "score_snapshot": {
            "overall": scores.get("overall_score"),
            "overall_max": scores.get("overall_max"),
            "sections": sections,
        },
        "topic_rows_computed": ctx["topic_rows_computed"],
        "strong_topics": strong_topics,
        "weak_or_missing_topics": weak_topics,
        "section_gaps": ctx["section_gaps"],
        "coding_signals": {
            "coding_attempted": sum(1 for x in ctx["coding"] if x.get("attempted")),
            "coding_total": len(ctx["coding"]),
            "web_attempted": sum(1 for x in ctx["web_coding"] if x.get("attempted")),
            "web_total": len(ctx["web_coding"]),
        },
        "mcq_counts": {
            k: ctx["mcq"][k] for k in ("correct", "incorrect", "unknown")
        },
        "instructions": (
            "Write a finished student coaching report. "
            "Celebrate strong topics by name. "
            "Call out every weak/missing topic and every section_gaps not_attempted section. "
            "End with a clear practice plan students can follow topic-wise."
        ),
    }
    try:
        result = chat_json(SYSTEM_PROMPT, json.dumps(user, ensure_ascii=False))
        if not isinstance(result, dict):
            raise ValueError("LLM returned non-object JSON")
    except Exception as exc:  # noqa: BLE001
        print(f"[analyzer] LLM failed ({exc}); using score-based fallback coaching.", flush=True)
        result = _fallback_analysis(ctx, strong_topics, weak_topics)

    result = _ensure_gap_coaching(result, ctx["section_gaps"])
    # Lock coaching bullets to catalog Topic › Subtopic points (same as Academy)
    points = _catalog_coaching_points(ctx["topic_rows_computed"])
    result["what_went_well"] = points["what_went_well"]
    result["where_you_lost_marks"] = points["where_you_lost_marks"]
    result["what_to_work_on_next"] = points["what_to_work_on_next"]
    if not (result.get("final_summary") or "").strip():
        result["final_summary"] = (
            "Focus on Beginner and Not Attempted Topic › Subtopic rows first, then "
            "consolidate Intermediate areas with short daily drills."
        )
    result = _sanitize_coaching(result)
    result["topic_rows"] = ctx["topic_rows_computed"]
    result["_scores"] = ctx["scores"]
    result["_mcq"] = ctx["mcq"]
    result["_flags"] = list(ctx["data_flags"] or [])
    return result
