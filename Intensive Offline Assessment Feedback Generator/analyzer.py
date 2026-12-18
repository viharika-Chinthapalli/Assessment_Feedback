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


def _group_by_topic(rows: list[dict]) -> list[tuple[str, list[str], str]]:
    buckets: dict[str, list[dict]] = {}
    for r in rows:
        topic = (r.get("topic") or "").strip() or "General"
        buckets.setdefault(topic, []).append(r)
    out: list[tuple[str, list[str], str]] = []
    for topic, items in buckets.items():
        subs = []
        for r in items:
            sub = (r.get("subtopic") or "").strip()
            if sub and sub not in subs:
                subs.append(sub)
        levels = [str(r.get("level") or "").lower() for r in items]
        if "not attempted" in levels:
            level = "Not Attempted"
        elif "beginner" in levels:
            level = "Beginner"
        elif "intermediate" in levels:
            level = "Intermediate"
        else:
            level = "Advance"
        out.append((topic, subs, level))
    return out


def _catalog_coaching_points(topic_rows: list[dict]) -> dict:
    """Long EDGE-style grouped bullets from the topic table (fallback when LLM fails)."""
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

    well = []
    for topic, subs, level in _group_by_topic(strong)[:5]:
        named = ", ".join(subs[:5]) if subs else topic
        well.append(
            f"{topic} is a clear strength: {named} sit at {level}, which shows you handle "
            f"this area confidently when the pattern is familiar."
        )
    if not well:
        well.append(
            "Keep practising consistently — this attempt gives a clear baseline to improve from."
        )

    lost = []
    for topic, subs, level in _group_by_topic(lagging)[:5]:
        named = ", ".join(subs[:5]) if subs else topic
        if level == "Not Attempted":
            lost.append(
                f"{topic} left a gap because {named} are Not Attempted — there was little or "
                f"no evidence on these Topic › Subtopic areas in this attempt."
            )
        else:
            lost.append(
                f"{topic} is uneven: {named} sit at Beginner, so misses likely clustered where "
                f"depth or multi-step reasoning was needed."
            )
    if not lost:
        lost.append("No major Topic › Subtopic gaps were flagged from this attempt.")

    next_steps = []
    for topic, subs, level in _group_by_topic(lagging)[:5]:
        focus = subs[0] if subs else topic
        extra = ", then ".join(subs[1:3]) if len(subs) > 1 else ""
        next_steps.append(
            f"Prioritise {topic}: start with {focus} on short timed drills"
            + (f", then {extra}" if extra else "")
            + f" — practice is assigned against these exact Topic › Subtopic names "
            f"(currently {level})."
        )
    if not next_steps:
        next_steps.append(
            "Revisit one weak Topic › Subtopic daily using the topic table below."
        )
    next_steps.append(
        "For coding or Web Coding, dry-run logic and test empty / single / max cases "
        "before submit so Not Attempted slots do not remain."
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
                        f"{label} was Not Attempted (no submissions). "
                        "Must appear in where_you_lost_marks and what_to_work_on_next "
                        "with concrete catalog Topic › Subtopic practice names."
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
                    "message": f"{label} is weak relative to the section max — prioritize Beginner topics.",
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


SYSTEM_PROMPT = """You write polished Nxtwave Intensive Offline Assessment coaching feedback.

Rules (critical):
- Use ONLY score_snapshot, topic_rows_computed, weak_or_missing_topics, strong_topics,
  section_gaps, and coding signals. Do not invent scores.
- Never quote full questions, options, IDs, or code.
- Topic and Subtopic must be EXACT values from topic_rows_computed (FINAL catalog).
  Prefer "Topic › Subtopic" or Topic then list Subtopics (e.g. Loops › For Loop,
  CSS Flexbox › Flex Container). Never invent vague labels.
  These exact names are used later to assign practice questions — keep them precise.
- ALWAYS address every section_gaps not_attempted entry in where_you_lost_marks AND
  what_to_work_on_next (name concrete catalog Subtopics to practice).
- Tone: calm, professional, encouraging — like a senior coach, not a rubric dump.
- Do NOT write mark remarks: no "full marks", "out of", "(2/2)", "(15/15)", or "X/Y"
  fractions in bullets or summary. Use levels and topic names only.

Levels use ONLY: Beginner / Intermediate / Advance / Not Attempted.

NARRATIVE STYLE (match this depth; write original wording):
Each bullet = 1–3 full sentences that GROUP related Topic › Subtopic names by theme.
Explain what the pattern means (strength, gap, or how to practice).

Example shape (adapt to THIS student's topic_rows — do not copy these topics):
- "SQL fundamentals are a clear strength: SQL Syntax and Commands, Data Manipulation Language,
  and Filtering and Sorting Data sit at Advance, which shows you can structure queries when
  the pattern is familiar."
- "Web Coding contributed little because Flex Container and Event Listeners are Not Attempted —
  that section left a gap in hands-on evidence."
- "Prioritise Loops: start with For Loop on timed drills, then Nested Loops and While Loop
  until each feels automatic."

what_went_well — 3 to 5 long bullets: Advance / Intermediate clusters.
where_you_lost_marks — 3 to 5 long bullets: Beginner / Not Attempted clusters + every
  not_attempted section gap; note uneven strengths within a family when relevant.
what_to_work_on_next — 4 to 6 long actionable bullets: ordered practice plan with exact
  Topic › Subtopic, methods (timed drills, mini projects for Web Coding, dry-run before code),
  Prioritise Not Attempted and Beginner first.

Return JSON:
{
  "result_line": "Result — <short coaching summary grounded in overall score>",
  "what_went_well": ["long professional bullet", "..."],
  "where_you_lost_marks": ["long professional bullet", "..."],
  "what_to_work_on_next": ["long actionable bullet", "..."],
  "final_summary": "2-3 encouraging sentences naming top priority Topic › Subtopic names",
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
            "Write long professional coaching bullets like the Edge-style sample: "
            "group related Topic › Subtopic names, name levels, explain the pattern, "
            "and give concrete practice steps. No mark fractions. "
            "Use only names from topic_rows_computed / FINAL catalog."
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
    # Keep LLM narrative; only fill missing sections from catalog fallback
    points = _catalog_coaching_points(ctx["topic_rows_computed"])
    for key in ("what_went_well", "where_you_lost_marks", "what_to_work_on_next"):
        items = result.get(key)
        if not isinstance(items, list) or not items:
            result[key] = points[key]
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
