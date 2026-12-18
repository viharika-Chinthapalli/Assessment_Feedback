"""Evidence-based Academy Offline analysis (LLM-assisted, data-grounded).

Topic › Subtopic labels come ONLY from the verified question bank (via
build_topic_stats). The LLM coaches on those exact names — it must not rename
them — so downstream practice assignment can match lagging areas accurately,
same pattern as Intensive / EDGE.
"""

from __future__ import annotations

import json
import re

from config import (
    HTML_CSS_MCQ,
    JS_CODING,
    JS_MCQ,
    PROD_READY_MCQ,
    REACT_IDE_CODING,
    REACT_MCQ,
    SECTION_META,
    SECTION_ORDER,
    TOTAL_MAX_MARKS,
)
from llm_client import chat_json
from processor import StudentData, compute_scores, extract_video_urls
from topics import build_question_evidence, build_topic_stats, lagging_topic_rows, strong_topic_rows


def _mcq_stats(student: StudentData, section: str) -> dict:
    sec = student.sections.get(section)
    if not sec:
        return {
            "correct": 0,
            "incorrect": 0,
            "unanswered": 0,
            "unavailable": 0,
            "incorrect_samples": [],
        }
    correct = incorrect = unanswered = unavailable = 0
    incorrect_samples = []
    for q in sec.questions:
        result = (q.evaluation_result or "").strip().upper()
        options = (q.response_options or "").strip()
        if result in ("CORRECT", "TRUE", "RIGHT") or (
            q.question_score is not None and q.question_score > 0.5
        ):
            correct += 1
        elif result in ("INCORRECT", "FALSE", "WRONG") or (
            q.question_score is not None and q.question_score == 0
        ):
            incorrect += 1
            if len(incorrect_samples) < 10:
                incorrect_samples.append(
                    {
                        "question_snippet": (q.question_content or "")[:180],
                        "result": result or "INCORRECT",
                    }
                )
        elif not options or options.lower() in ("none", "[]", "null"):
            unanswered += 1
        else:
            unavailable += 1
    return {
        "correct": correct,
        "incorrect": incorrect,
        "unanswered": unanswered,
        "unavailable": unavailable,
        "incorrect_samples": incorrect_samples,
    }


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<script.*?>.*?</script>", " ", text or "")
    text = re.sub(r"(?is)<style.*?>.*?</style>", " ", text)
    text = re.sub(r"(?is)<video.*?>.*?</video>", " [reference video embedded] ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _coding_payload(student: StudentData, section: str) -> list[dict]:
    sec = student.sections.get(section)
    if not sec:
        return []
    out = []
    for q in sec.questions:
        videos = q.video_urls or extract_video_urls(q.question_content)
        plain = _strip_html(q.question_content)
        out.append(
            {
                "question_id": q.question_id,
                "question_content": plain[:1600],
                "code_language": q.code_language or "unknown",
                "code_content": (q.code_content or "")[:2500],
                "submission_datetime": q.submission_datetime,
                "has_code": bool((q.code_content or "").strip()),
                "question_score": q.question_score,
                "reference_video_urls": videos,
                "has_reference_video": bool(videos),
            }
        )
    return out


def build_analysis_context(student: StudentData) -> dict:
    scores = compute_scores(student)
    topic_rows = build_topic_stats(student)
    question_evidence = build_question_evidence(student)
    return {
        "student": {
            "user_id": student.user_id,
            "user_name": student.user_name,
            "date": student.assessment_date,
        },
        "scores": scores,
        "topic_rows_computed": topic_rows,
        "question_evidence": question_evidence,
        "html_css_mcq": _mcq_stats(student, HTML_CSS_MCQ),
        "js_mcq": _mcq_stats(student, JS_MCQ),
        "js_coding": _coding_payload(student, JS_CODING),
        "react_mcq": _mcq_stats(student, REACT_MCQ),
        "react_ide": _coding_payload(student, REACT_IDE_CODING),
        "prod_mcq": _mcq_stats(student, PROD_READY_MCQ),
        "data_flags": student.flags
        + [
            f"{SECTION_META[k]['label']}: {f}"
            for k in SECTION_ORDER
            for f in (student.sections.get(k).flags if student.sections.get(k) else [])
        ],
    }


SYSTEM_PROMPT = """You write clear, motivating Nxtwave Academy Offline Assessment feedback.

Goal: After this competency assessment, the learner must understand — topic by topic —
what went well, where they lagged, and exactly what to practice next.

Rules (critical):
- Use ONLY score_snapshot, topic_rows_computed, weak_or_missing_topics, strong_topics,
  coding signals, and MCQ counts. Do not invent scores.
- Never quote full questions, options, IDs, or code.
- Topic and Subtopic must be EXACT values from topic_rows_computed.
  Refer to them as "Topic › Subtopic" (e.g. React › React Hooks, HTML & CSS › CSS Flexbox,
  JavaScript › JS Promises).
  Never invent, rename, merge, or vague-up labels (no "Core Concepts", "Frontend Basics",
  "JS Fundamentals", "React Basics" unless that exact string appears in topic_rows_computed).
  These exact names are used later to assign practice questions — keep them precise.
- Coding / React IDE: marks ONLY if submitted. Score 0 or Not Attempted = no valid
  submission — never suggest credit without submitting.
- If react_ide has_reference_video, mention the demo video only as next-step practice
  (watch → build → submit). Never claim you watched it.
- Tone: calm, specific, encouraging — like a senior coach.
- Do NOT write mark remarks in bullets or summary: no "full marks", "out of",
  "(2/2)", "(15/15)", "X/Y", or similar score fractions. Use levels and Topic › Subtopic only.
  Overall score belongs only in result_line (and the scores table already shows marks).

Levels use ONLY: Beginner / Intermediate / Advance / Not Attempted.

what_went_well — 3 to 5 bullets: Advance / Intermediate Topic › Subtopic (no mark fractions).
where_you_lost_marks — 3 to 5 bullets: Beginner / Not Attempted Topic › Subtopic
  (React IDE Not Attempted = not submitted). No mark fractions.
what_to_work_on_next — 4 to 6 actionable bullets: what to revise/practice for each
  lagging Topic › Subtopic from weak_or_missing_topics (timed drills, mini builds,
  submit habit for coding). Prioritise Not Attempted and Beginner first.

Return JSON:
{
  "result_line": "Result — <short coaching summary grounded in overall score>",
  "what_went_well": ["..."],
  "where_you_lost_marks": ["..."],
  "what_to_work_on_next": ["..."],
  "final_summary": "2-3 encouraging sentences with clear next priorities using exact Topic › Subtopic names",
  "data_limitations": ["only if needed"]
}
Do NOT return topic_rows — those are computed separately and must stay locked.
"""


def _strip_mark_remarks(text: str) -> str:
    """Remove coaching phrases like 'full marks (2/2)' or '(15/15)' from narrative text."""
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
    """Strip mark-fraction remarks from bullets/summary (keep result_line as-is)."""
    for key in (
        "what_went_well",
        "where_you_lost_marks",
        "what_to_work_on_next",
        "next_steps",
    ):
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


def _fallback_analysis(
    ctx: dict,
    strong_topics: list[dict],
    weak_topics: list[dict],
) -> dict:
    scores = ctx.get("scores") or {}
    overall = scores.get("overall_score")
    overall_max = scores.get("overall_max", TOTAL_MAX_MARKS)
    strong_names = [
        f"{r.get('topic', '')} › {r.get('subtopic') or ''}".strip(" ›")
        for r in strong_topics[:5]
    ]
    weak_names = [
        f"{r.get('topic', '')} › {r.get('subtopic') or ''}".strip(" ›")
        for r in weak_topics[:8]
    ]
    well = []
    if strong_names:
        well.append(
            "You showed Advance-level strength on: " + "; ".join(strong_names) + "."
        )
    if not well:
        well.append(
            "Keep practising consistently — this attempt gives a clear baseline to improve from."
        )

    lost = [
        f"{name} needs focused revision based on this attempt." for name in weak_names
    ] or ["No major topic gaps were flagged from the available rows."]

    next_steps = [
        f"Schedule short practice drills on: {name}." for name in weak_names[:6]
    ] or ["Revisit one weak Topic › Subtopic daily with timed practice."]
    next_steps.append(
        "Use the topic table levels (Beginner / Intermediate / Advance / Not Attempted) "
        "to prioritise Not Attempted and Beginner areas first — practice questions will "
        "be assigned against these exact Topic › Subtopic names."
    )

    return {
        "result_line": (
            f"Result — You scored {overall} out of {overall_max}. "
            "Use the topic table below to guide your next practice block."
        ),
        "what_went_well": well,
        "where_you_lost_marks": lost,
        "what_to_work_on_next": next_steps,
        "final_summary": (
            "Focus on the Beginner and Not Attempted Topic › Subtopic rows first, then "
            "consolidate Intermediate areas with short daily drills. Exact names in the "
            "table are what practice will be assigned against."
        ),
        "data_limitations": [
            "LLM coaching JSON was invalid; this report used score-based fallback text."
        ],
    }


def analyze_student(student: StudentData) -> dict:
    ctx = build_analysis_context(student)
    scores = ctx["scores"]
    detail = scores.get("detail") or {}
    topic_rows = ctx["topic_rows_computed"]
    weak_topics = lagging_topic_rows(topic_rows)
    strong_topics = strong_topic_rows(topic_rows)

    # Cap evidence for the LLM; prefer incorrect / not submitted
    evidence = ctx["question_evidence"]
    if len(evidence) > 60:
        priority = [
            e
            for e in evidence
            if (not e.get("correct")) or (e.get("is_coding") and not e.get("submitted"))
        ]
        rest = [e for e in evidence if e not in priority]
        evidence = (priority + rest)[:60]

    user = {
        "score_snapshot": {
            "overall": scores.get("overall_score"),
            "overall_max": scores.get("overall_max", TOTAL_MAX_MARKS),
            "sections": {
                k: {
                    "label": detail.get(k, {}).get("label"),
                    "score": detail.get(k, {}).get("score"),
                    "max": detail.get(k, {}).get("max_marks"),
                    "questions": detail.get(k, {}).get("question_count"),
                }
                for k in SECTION_ORDER
            },
        },
        "topic_rows_computed": topic_rows,
        "strong_topics": strong_topics,
        "weak_or_missing_topics": weak_topics,
        "question_evidence": [
            {
                "section": e.get("section"),
                "topic": e.get("topic_from_question"),
                "subtopic": e.get("subtopic_from_question"),
                "correct": e.get("correct"),
                "is_coding": e.get("is_coding"),
                "submitted": e.get("submitted"),
                "question_score": e.get("question_score"),
            }
            for e in evidence
        ],
        "mcq_counts": {
            "html_css": {
                k: ctx["html_css_mcq"][k]
                for k in ("correct", "incorrect", "unanswered", "unavailable")
            },
            "js": {
                k: ctx["js_mcq"][k]
                for k in ("correct", "incorrect", "unanswered", "unavailable")
            },
            "react": {
                k: ctx["react_mcq"][k]
                for k in ("correct", "incorrect", "unanswered", "unavailable")
            },
            "prod": {
                k: ctx["prod_mcq"][k]
                for k in ("correct", "incorrect", "unanswered", "unavailable")
            },
        },
        "js_coding_signals": [
            {
                "has_code": x.get("has_code"),
                "question_score": x.get("question_score"),
            }
            for x in ctx["js_coding"]
        ],
        "react_ide_signals": [
            {
                "has_code": x.get("has_code"),
                "question_score": x.get("question_score"),
                "has_reference_video": x.get("has_reference_video"),
            }
            for x in ctx["react_ide"]
        ],
        "flags": ctx["data_flags"][:40],
        "instructions": (
            "Write a finished student coaching report. "
            "Celebrate strong topics by exact Topic › Subtopic name. "
            "Call out every weak/missing topic for practice assignment. "
            "End with a clear practice plan using only names from weak_or_missing_topics."
        ),
    }
    try:
        result = chat_json(SYSTEM_PROMPT, json.dumps(user, ensure_ascii=False))
        if not isinstance(result, dict):
            raise ValueError("LLM returned non-object JSON")
    except Exception as exc:  # noqa: BLE001
        print(f"[analyzer] LLM failed ({exc}); using score-based fallback coaching.", flush=True)
        result = _fallback_analysis(ctx, strong_topics, weak_topics)

    # Lock topic table to bank-backed computed rows (practice assignment key)
    result["topic_rows"] = topic_rows
    result["lagging_topics_for_practice"] = [
        {
            "section": r.get("section"),
            "topic": r.get("topic"),
            "subtopic": r.get("subtopic"),
            "topic_area": r.get("topic_area")
            or f"{r.get('topic', '')} › {r.get('subtopic', '')}",
            "level": r.get("level"),
            "correct": r.get("correct"),
            "total": r.get("total"),
        }
        for r in weak_topics
        if str(r.get("level", "")).lower() in ("beginner", "not attempted")
    ]
    # HTML report uses next_steps historically — mirror Intensive field
    if not result.get("next_steps") and result.get("what_to_work_on_next"):
        result["next_steps"] = result["what_to_work_on_next"]
    if not result.get("what_to_work_on_next") and result.get("next_steps"):
        result["what_to_work_on_next"] = result["next_steps"]

    result = _sanitize_coaching(result)
    result["_scores"] = scores
    result["_flags"] = ctx["data_flags"]
    return result
