"""
Group submissions by User Id and Question Type (MCQ / Coding / Web Coding).

Feedback signal fields:
  - Question Content
  - Question Correct Answer Actual Score  (max marks for the question)
  - Question Attempt Evaluation Result
  - Question Type

Section score preference:
  1) unique Section Attempt User Score for that section
  2) else sum of Question attempt User Score
  3) else count of CORRECT (MCQ, 1 mark each) when evaluations exist
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from config import CODING, MCQ, QUESTION_TYPE_ALIASES, SECTION_ORDER, WEB_CODING


@dataclass
class QuestionRecord:
    question_id: str
    question_content: str
    question_type_raw: str
    section: str
    evaluation_result: str
    question_user_score: float | None
    question_actual_score: float | None
    section_attempt_id: str
    section_attempt_score: float | None
    question_attempt_start: str
    section_attempt_start: str


@dataclass
class SectionData:
    section: str
    score: float | None
    max_marks: float | None
    score_inconsistent: bool
    questions: list[QuestionRecord] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


@dataclass
class StudentData:
    user_id: str
    user_name: str
    organisation_assessment_id: str = ""
    assessment_title: str = ""
    assessment_tag: str = ""
    sections: dict[str, SectionData] = field(default_factory=dict)
    assessment_date: str | None = None
    flags: list[str] = field(default_factory=list)


def _norm(s: str) -> str:
    return (s or "").strip().lower()


def _get(row: dict[str, str], *names: str) -> str:
    lower_map = {_norm(k): v for k, v in row.items()}
    for name in names:
        if _norm(name) in lower_map:
            return (lower_map[_norm(name)] or "").strip()
    return ""


def _parse_float(raw: str) -> float | None:
    raw = (raw or "").strip()
    if not raw or raw.lower() in ("none", "null", "n/a", "-", ""):
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def section_label(section_key: str) -> str:
    from config import SECTION_META

    meta = SECTION_META.get(section_key)
    if meta:
        return meta["label"]
    return section_key.replace("_", " ").strip().title() or "Other"


def map_question_type(question_type: str) -> str | None:
    """Map Question Type to a section key. Unknown types become dynamic sections."""
    raw = (question_type or "").strip()
    if not raw:
        return None
    key = _norm(raw).replace(" ", "_").replace("-", "_")
    if key in QUESTION_TYPE_ALIASES:
        return QUESTION_TYPE_ALIASES[key]
    # Fuzzy contains for known families
    if "web" in key and "cod" in key:
        return WEB_CODING
    if "web" in key and any(x in key for x in ("html", "css", "js", "react", "front")):
        return WEB_CODING
    if "mcq" in key or "multiple" in key:
        return MCQ
    if "cod" in key or "program" in key or key == "dsa":
        return CODING
    # Keep whatever type is in the sheet as its own section
    return key or None


def _pick_date(values: list[str]) -> str | None:
    parsed: list[datetime] = []
    for raw in values:
        raw = (raw or "").strip()
        if not raw or raw.lower() == "none":
            continue
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%d/%m/%Y %H:%M:%S",
            "%Y-%m-%d",
        ):
            try:
                piece = raw[:19] if len(raw) >= 19 else raw
                parsed.append(datetime.strptime(piece, fmt))
                break
            except ValueError:
                continue
    if not parsed:
        return None
    return max(parsed).strftime("%d %B %Y")


def _dedupe(questions: list[QuestionRecord]) -> tuple[list[QuestionRecord], list[str]]:
    by_qid: dict[str, QuestionRecord] = {}
    flags: list[str] = []
    for q in questions:
        key = q.question_id or str(id(q))
        if key not in by_qid:
            by_qid[key] = q
            continue
        prev = by_qid[key]
        # Prefer row with evaluation / score filled
        if (q.evaluation_result or q.question_user_score is not None) and not (
            prev.evaluation_result or prev.question_user_score is not None
        ):
            by_qid[key] = q
        flags.append(f"Duplicate question_id {q.question_id}")
    return list(by_qid.values()), flags


def _is_correct(q: QuestionRecord) -> bool | None:
    result = (q.evaluation_result or "").strip().upper()
    if result in ("CORRECT", "TRUE", "RIGHT", "PASS", "PASSED", "SUCCESS"):
        return True
    if result in ("INCORRECT", "FALSE", "WRONG", "FAIL", "FAILED"):
        return False
    # BigQuery Intensive Offline table uses PARTIALLY_CORRECT for partial credit
    if result in ("PARTIALLY_CORRECT", "PARTIAL", "PARTIALLY CORRECT"):
        return False  # treat as not fully correct for strength/gap tagging
    if q.question_user_score is not None and q.question_actual_score is not None:
        if q.question_actual_score <= 0:
            return None
        return q.question_user_score >= q.question_actual_score - 1e-9
    return None


def _section_max(questions: list[QuestionRecord]) -> float:
    total = 0.0
    for q in questions:
        if q.question_actual_score is not None:
            total += q.question_actual_score
        else:
            # Missing actual score: assume 1 for MCQ-like evaluated items
            total += 1.0
    return round(total, 2)


def _section_score(questions: list[QuestionRecord]) -> tuple[float | None, list[str]]:
    flags: list[str] = []
    if not questions:
        return 0.0, ["No questions in this section"]

    # Prefer Section Attempt User Score (unique per Section Attempt Id)
    by_attempt: dict[str, list[float]] = defaultdict(list)
    for q in questions:
        if q.section_attempt_score is None:
            continue
        aid = q.section_attempt_id or "_default"
        by_attempt[aid].append(round(q.section_attempt_score, 4))

    attempt_scores: list[float] = []
    for _aid, vals in by_attempt.items():
        uniq = sorted(set(vals))
        if len(uniq) == 1:
            attempt_scores.append(uniq[0])
        elif uniq:
            flags.append(f"Inconsistent Section Attempt User Score {uniq} — using first")
            attempt_scores.append(uniq[0])

    if len(attempt_scores) == 1:
        flags.append(f"Section score from Section Attempt User Score={attempt_scores[0]}")
        return float(attempt_scores[0]), flags
    if len(attempt_scores) > 1:
        # Multiple section attempts — take the latest-looking / max as provisional
        chosen = max(attempt_scores)
        flags.append(
            f"Multiple section attempt scores {attempt_scores} — using max={chosen}"
        )
        return float(chosen), flags

    # Fallback: sum of per-question user scores
    q_scores = [q.question_user_score for q in questions if q.question_user_score is not None]
    if q_scores and len(q_scores) == len(questions):
        total = round(sum(q_scores), 2)
        flags.append(f"Section score from sum of Question attempt User Score={total}")
        return total, flags

    # Fallback: correct count for evaluated questions
    correct = sum(1 for q in questions if _is_correct(q) is True)
    evaluated = sum(1 for q in questions if _is_correct(q) is not None)
    if evaluated:
        flags.append(
            f"Section score from evaluation correct-count={correct}/{evaluated} "
            f"(missing Section Attempt User Score)"
        )
        return float(correct), flags

    flags.append("Section score unavailable — insufficient score/evaluation data")
    return None, flags


def group_students(rows: list[dict[str, str]]) -> list[StudentData]:
    by_user: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        uid = _get(row, "User Id", "user_id", "UserID", "userid")
        if not uid:
            continue
        by_user[uid].append(row)

    students: list[StudentData] = []
    for user_id, user_rows in by_user.items():
        title = _get(user_rows[0], "Assessment Title", "assessment_title")
        tag = _get(
            user_rows[0],
            "Assessment Tag Str",
            "assessment_tag_str",
            "Assessment Tag",
            "specific_tag",
        )
        org = _get(
            user_rows[0],
            "Organisation Assessment Id",
            "Organization Assessment Id",
            "organisation_assessment_id",
        )
        display_name = _get(
            user_rows[0],
            "user_name",
            "User Name",
            "Learner Name",
            "learner_name",
            "Name",
            "Candidate Name",
            "Student Name",
        )
        if not display_name:
            display_name = user_id

        student = StudentData(
            user_id=user_id,
            user_name=display_name,
            organisation_assessment_id=org,
            assessment_title=title,
            assessment_tag=tag,
        )

        pending: dict[str, list[QuestionRecord]] = defaultdict(list)
        all_dates: list[str] = []

        for row in user_rows:
            q_type = _get(row, "Question Type", "question_type")
            section = map_question_type(q_type)
            if section is None:
                student.flags.append(
                    f"Missing Question Type for Question Id="
                    f"{_get(row, 'Question Id', 'question_id')}"
                )
                continue

            rec = QuestionRecord(
                question_id=_get(row, "Question Id", "question_id"),
                question_content=_get(row, "Question Content", "question_content"),
                question_type_raw=q_type,
                section=section,
                evaluation_result=_get(
                    row,
                    "Question Attempt Evaluation Result",
                    "question_attempt_evaluation_result",
                    "candidate_evaluation_result",
                    "evaluation_result",
                ),
                question_user_score=_parse_float(
                    _get(
                        row,
                        "Question attempt User Score",
                        "Question Attempt User Score",
                        "question_attempt_user_score",
                        "questionattempt_user_score",  # BigQuery Intensive Offline schema
                    )
                ),
                question_actual_score=_parse_float(
                    _get(
                        row,
                        "Question Correct Answer Actual Score",
                        "question_correct_answer_actual_score",
                    )
                ),
                section_attempt_id=_get(row, "Section Attempt Id", "section_attempt_id"),
                section_attempt_score=_parse_float(
                    _get(
                        row,
                        "Section Attempt User Score",
                        "section_attempt_user_score",
                        "user_section_score",  # BigQuery Intensive Offline schema
                    )
                ),
                question_attempt_start=_get(
                    row, "Question Attempt Start Datetime", "question_attempt_start_datetime"
                ),
                section_attempt_start=_get(
                    row, "Section Attempt Start Datetime", "section_attempt_start_datetime"
                ),
            )
            all_dates.extend([rec.question_attempt_start, rec.section_attempt_start])
            pending[section].append(rec)

        # Only sections that actually appear in the sheet for this learner
        ordered_keys = [k for k in SECTION_ORDER if k in pending]
        ordered_keys += sorted(k for k in pending if k not in ordered_keys)

        for section_key in ordered_keys:
            questions = pending.get(section_key, [])
            questions, dup_flags = _dedupe(questions)
            if not questions:
                continue

            score, score_flags = _section_score(questions)
            max_marks = _section_max(questions)
            sec = SectionData(
                section=section_key,
                score=score,
                max_marks=max_marks,
                score_inconsistent=False,
                questions=questions,
                flags=dup_flags + score_flags,
            )
            if score is not None and max_marks > 0 and score > max_marks + 0.01:
                sec.flags.append(
                    f"Score {score} exceeds derived max {max_marks} — capping display max only"
                )
            student.sections[section_key] = sec

        student.assessment_date = _pick_date(all_dates)
        students.append(student)

    students.sort(key=lambda s: s.user_id)
    return students


def compute_scores(student: StudentData) -> dict:
    detail = {}
    overall = 0.0
    overall_max = 0.0
    missing = False

    ordered_keys = list(SECTION_ORDER)
    ordered_keys += sorted(k for k in student.sections if k not in ordered_keys)

    for key in ordered_keys:
        sec = student.sections.get(key)

        # Always emit standard sections (and any extras present), including score 0
        if sec is None or not sec.questions:
            detail[key] = {
                "label": section_label(key),
                "score": 0.0,
                "max_marks": 0.0,
                "percentage": None,
                "question_count": 0,
                "correct": 0,
                "incorrect": 0,
                "unknown": 0,
                "flags": list(sec.flags) if sec else ["No records for this section"],
            }
            continue

        score = sec.score
        max_marks = sec.max_marks if sec.max_marks is not None else 0.0
        if score is None:
            missing = True
            pct = None
            # Still show the section; treat missing score as 0 for totals display
            score_for_total = 0.0
        else:
            score_for_total = float(score)
            pct = round((score_for_total / max_marks) * 100, 2) if max_marks else None

        overall += score_for_total
        overall_max += max_marks

        correct = sum(1 for q in sec.questions if _is_correct(q) is True)
        incorrect = sum(1 for q in sec.questions if _is_correct(q) is False)
        unknown = len(sec.questions) - correct - incorrect

        detail[key] = {
            "label": section_label(key),
            "score": 0.0 if score is None else float(score),
            "max_marks": max_marks,
            "percentage": pct,
            "question_count": len(sec.questions),
            "correct": correct,
            "incorrect": incorrect,
            "unknown": unknown,
            "flags": list(sec.flags),
        }

    return {
        "detail": detail,
        "section_order": ordered_keys,
        "overall_score": None if missing else round(overall, 2),
        "overall_max": round(overall_max, 2),
        "overall_percentage": None
        if missing or not overall_max
        else round((overall / overall_max) * 100, 2),
        "incomplete_scores": missing,
        "assessment_title": student.assessment_title,
        "assessment_tag": student.assessment_tag,
    }
