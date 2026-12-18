"""Topic / Subtopic for Academy Offline — Intensive-style catalog labels.

Uses cheatsheets/TOPIC_SUBTOPIC_TAGS_FINAL.csv (same naming style as Intensive):
  Topic          Subtopic
  CSS Flexbox    Flex Container
  HTTP & Fetch   Fetch API
  Loops          For Loop
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from config import JS_CODING, REACT_IDE_CODING, SECTION_META
from processor import QuestionRecord, StudentData
from topic_catalog import infer_topic_subtopic, preferred_courses_for_family

_BANK_PATH = Path(__file__).resolve().parent / "questions" / "academy_question_topic_map.json"


@lru_cache(maxsize=1)
def _load_question_bank() -> dict[str, dict]:
    if not _BANK_PATH.exists():
        return {}
    try:
        data = json.loads(_BANK_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def section_hint_for_internal(section: str) -> str:
    return SECTION_META.get(section, {}).get("label") or section


def _family_for_section(section: str) -> str:
    label = section_hint_for_internal(section).lower()
    if "react" in label:
        return "React"
    if "html" in label or "css" in label:
        return "HTML & CSS"
    if "production" in label:
        return "Production Ready"
    if "javascript" in label or "js" in label:
        return "JavaScript"
    return label


def resolve_topic_subtopic(q: QuestionRecord, section: str) -> tuple[str, str]:
    """
    Prefer precomputed bank (catalog Topic › Subtopic by question_id).
    Else match question content + tags to the Intensive-style catalog.
    """
    bank = _load_question_bank()
    qid = (q.question_id or "").strip()
    if qid and qid in bank:
        rec = bank[qid]
        topic = (rec.get("topic") or "").strip()
        sub = (rec.get("subtopic") or "").strip()
        if topic and sub:
            return topic, sub

    family = _family_for_section(section)
    return infer_topic_subtopic(
        q.question_content or "",
        family_hint=family,
        tags=(),
    )


def _norm_key(topic: str, subtopic: str) -> tuple[str, str]:
    def n(s: str) -> str:
        s = (s or "").strip().lower()
        s = re.sub(r"[^a-z0-9]+", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    return n(topic), n(subtopic)


def _is_correct(q: QuestionRecord) -> bool:
    result = (q.evaluation_result or "").strip().upper()
    if result in ("CORRECT", "TRUE", "RIGHT"):
        return True
    if q.question_score is not None and q.question_score > 0.5:
        return True
    return False


def _mcq_level(correct: int, total: int) -> str:
    if total <= 0:
        return "Not Attempted"
    ratio = correct / total
    if ratio >= 0.75:
        return "Advance"
    if ratio >= 0.4:
        return "Intermediate"
    return "Beginner"


def _coding_level(q: QuestionRecord) -> str:
    attempted = bool((q.code_content or "").strip()) or (
        q.question_score is not None and q.question_score > 0
    )
    if q.question_score is not None and q.question_score >= 8:
        return "Advance"
    if q.question_score is not None and 0 < q.question_score < 8:
        return "Beginner"
    if attempted:
        return "Intermediate"
    return "Not Attempted"


def build_question_evidence(student: StudentData) -> list[dict]:
    out: list[dict] = []
    for section, sec in student.sections.items():
        if not sec or not sec.questions:
            continue
        hint = section_hint_for_internal(section)
        for q in sec.questions:
            topic, sub = resolve_topic_subtopic(q, section)
            out.append(
                {
                    "section": hint,
                    "section_key": section,
                    "question_id": q.question_id,
                    "topic_from_question": topic,
                    "subtopic_from_question": sub,
                    "snippet": "",
                    "correct": _is_correct(q),
                    "question_score": q.question_score,
                    "is_coding": section in (JS_CODING, REACT_IDE_CODING),
                    "submitted": bool((q.code_content or "").strip())
                    or (q.question_score is not None and q.question_score > 0)
                    or _is_correct(q)
                    or bool((q.evaluation_result or "").strip()),
                }
            )
    return out


def build_topic_stats(student: StudentData) -> list[dict]:
    """Aggregate Topic › Subtopic rows (catalog names, Intensive style)."""
    rows: list[dict] = []
    for section, sec in student.sections.items():
        if not sec or not sec.questions:
            continue
        hint = section_hint_for_internal(section)

        buckets: dict[tuple[str, str], list[QuestionRecord]] = defaultdict(list)
        labels: dict[tuple[str, str], tuple[str, str]] = {}
        for q in sec.questions:
            topic, sub = resolve_topic_subtopic(q, section)
            key = _norm_key(topic, sub)
            buckets[key].append(q)
            labels[key] = (topic, sub)

        for key, qs in buckets.items():
            topic, sub = labels[key]
            if section in (JS_CODING, REACT_IDE_CODING):
                levels = [_coding_level(q) for q in qs]
                priority = {
                    "Advance": 3,
                    "Intermediate": 2,
                    "Beginner": 1,
                    "Not Attempted": 0,
                }
                level = max(levels, key=lambda lv: priority.get(lv, 0))
                rows.append(
                    {
                        "section": hint,
                        "topic": topic,
                        "subtopic": sub,
                        "topic_area": f"{topic} › {sub}",
                        "level": level,
                        "correct": None,
                        "total": len(qs),
                    }
                )
            else:
                correct = sum(1 for q in qs if _is_correct(q))
                rows.append(
                    {
                        "section": hint,
                        "topic": topic,
                        "subtopic": sub,
                        "topic_area": f"{topic} › {sub}",
                        "level": _mcq_level(correct, len(qs)),
                        "correct": correct,
                        "total": len(qs),
                    }
                )
    return rows


def lagging_topic_rows(topic_rows: list[dict] | None = None) -> list[dict]:
    rows = topic_rows or []
    return [
        r
        for r in rows
        if str(r.get("level", "")).lower()
        in ("beginner", "not attempted", "intermediate")
    ]


def strong_topic_rows(topic_rows: list[dict] | None = None) -> list[dict]:
    rows = topic_rows or []
    return [r for r in rows if str(r.get("level", "")).lower() == "advance"]
