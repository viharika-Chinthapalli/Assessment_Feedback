"""Group Academy Offline submissions into 6 Frontend competency sections."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from config import (
    HTML_CSS_KEYWORDS,
    HTML_CSS_MCQ,
    JS_CODING,
    JS_KEYWORDS,
    JS_MCQ,
    PROD_KEYWORDS,
    PROD_READY_MCQ,
    REACT_IDE_CODING,
    REACT_KEYWORDS,
    REACT_MCQ,
    SECTION_META,
    SECTION_ORDER,
    TOTAL_MAX_MARKS,
)

VIDEO_SRC_RE = re.compile(
    r"""<source[^>]+src=["']([^"']+)["']"""
    r"""|https?://[^\s"'<>]+(?:\.webm|\.mp4|\.mov)(?:\?[^\s"'<>]*)?"""
    r"""|(?:youtube\.com/watch\?v=|youtu\.be/)[\w-]+""",
    re.IGNORECASE,
)


@dataclass
class QuestionRecord:
    question_id: str
    question_content: str
    question_type_raw: str
    section: str
    evaluation_result: str
    response_options: str
    submission_datetime: str
    code_content: str
    code_language: str
    sheet_section_score: float | None = None
    question_score: float | None = None
    section_attempt_id: str = ""
    video_urls: list[str] = field(default_factory=list)


@dataclass
class SectionData:
    section: str
    score: float | None
    score_inconsistent: bool
    questions: list[QuestionRecord] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


@dataclass
class StudentData:
    user_id: str
    user_name: str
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


def _parse_score(raw: str) -> float | None:
    raw = (raw or "").strip()
    if not raw or raw.lower() in ("none", "null", "n/a", "-", ""):
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _is_mcq_type(question_type: str) -> bool:
    key = _norm(question_type).replace(" ", "_").replace("-", "_")
    if "multiple_choice" in key or key == "mcq":
        return True
    return "mcq" in key and "coding" not in key


def _is_ide_coding(question_type: str) -> bool:
    key = _norm(question_type).replace(" ", "_").replace("-", "_")
    return "ide" in key and "cod" in key


def _is_js_coding(question_type: str) -> bool:
    key = _norm(question_type).replace(" ", "_").replace("-", "_")
    # Never treat MCQ / code-analysis MCQ / IDE as JS coding
    if _is_mcq_type(question_type) or _is_ide_coding(question_type):
        return False
    if "analysis" in key or "multiple" in key:
        return False
    if key in ("coding", "javascript_coding", "js_coding"):
        return True
    return key.endswith("_coding") and "sql" not in key and "ide" not in key


def extract_video_urls(content: str) -> list[str]:
    """Pull reference video URLs from React IDE (and similar) question HTML."""
    text = content or ""
    found: list[str] = []
    seen: set[str] = set()
    for m in VIDEO_SRC_RE.finditer(text):
        url = (m.group(1) or m.group(0) or "").strip()
        if not url or url in seen:
            continue
        if url.startswith("http") or url.startswith("//"):
            if url.startswith("//"):
                url = "https:" + url
            seen.add(url)
            found.append(url)
    return found


def classify_mcq_by_content(content: str) -> str | None:
    text = _norm(content)
    if not text:
        return None
    scores = {
        REACT_MCQ: sum(1 for k in REACT_KEYWORDS if k in text),
        PROD_READY_MCQ: sum(1 for k in PROD_KEYWORDS if k in text),
        HTML_CSS_MCQ: sum(1 for k in HTML_CSS_KEYWORDS if k in text),
        JS_MCQ: sum(1 for k in JS_KEYWORDS if k in text),
    }
    best = max(scores, key=scores.get)
    if scores[best] <= 0:
        return None
    # Prefer React/Prod when they fire — less overlap with generic HTML/JS cues
    if scores[REACT_MCQ] > 0 and scores[REACT_MCQ] >= scores[HTML_CSS_MCQ]:
        return REACT_MCQ
    if scores[PROD_READY_MCQ] > 0 and scores[PROD_READY_MCQ] >= max(
        scores[JS_MCQ], scores[HTML_CSS_MCQ]
    ):
        return PROD_READY_MCQ
    return best


def _parse_dt(raw: str) -> datetime | None:
    raw = (raw or "").strip()
    if not raw or raw.lower() == "none":
        return None
    candidates = [raw[:26], raw[:19], raw[:10]]
    for piece in candidates:
        for fmt in (
            "%Y-%m-%d %H:%M:%S.%f",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
        ):
            try:
                return datetime.strptime(piece, fmt)
            except ValueError:
                continue
    return None


def _pick_assessment_date(values: list[str]) -> str | None:
    parsed = [d for d in (_parse_dt(v) for v in values) if d]
    if not parsed:
        return None
    return max(parsed).strftime("%d %B %Y")


def _dedupe_questions(questions: list[QuestionRecord]) -> tuple[list[QuestionRecord], list[str]]:
    by_qid: dict[str, QuestionRecord] = {}
    flags: list[str] = []
    for q in questions:
        key = q.question_id or str(id(q))
        if key not in by_qid:
            by_qid[key] = q
            continue
        prev = by_qid[key]
        if (q.evaluation_result or q.question_score is not None) and not (
            prev.evaluation_result or prev.question_score is not None
        ):
            by_qid[key] = q
        flags.append(f"Duplicate question_id {q.question_id}")
    return list(by_qid.values()), flags


def _mcq_correct_count(questions: list[QuestionRecord]) -> float:
    n = 0
    for q in questions:
        result = (q.evaluation_result or "").strip().upper()
        if result in ("CORRECT", "TRUE", "RIGHT"):
            n += 1
        elif q.question_score is not None and q.question_score > 0.5:
            n += 1
    return float(n)


def _section_score_from_questions(questions: list[QuestionRecord]) -> tuple[float | None, list[str]]:
    flags: list[str] = []
    if not questions:
        return 0.0, ["No questions in this section"]

    sheet_vals = [
        round(q.sheet_section_score, 4)
        for q in questions
        if q.sheet_section_score is not None
    ]
    unique = sorted(set(sheet_vals))
    derived = _mcq_correct_count(questions)

    if len(unique) == 1:
        flags.append(
            f"Section score from sheet={unique[0]} "
            f"(rows={len(questions)}, correct-count={int(derived)})"
        )
        return float(unique[0]), flags

    if len(unique) > 1:
        counts = Counter(sheet_vals)
        majority_score, majority_n = counts.most_common(1)[0]
        if majority_n >= max(1, int(0.7 * len(sheet_vals))):
            flags.append(
                f"Section score from majority sheet value={majority_score} "
                f"({majority_n}/{len(sheet_vals)} rows); also saw {unique}"
            )
            return float(majority_score), flags
        flags.append(
            f"Inconsistent sheet scores {unique}; using correct-count {int(derived)}/{len(questions)}"
        )
        return derived, flags

    # Prefer sum of question scores for coding-like rows when present
    q_scores = [q.question_score for q in questions if q.question_score is not None]
    if q_scores and len(q_scores) == len(questions):
        total = float(sum(q_scores))
        flags.append(f"Score from sum of question scores={total}")
        return total, flags

    flags.append(f"Score from correct count {int(derived)}/{len(questions)} (1 mark each)")
    return derived, flags


def _unique_sheet_score(values: list[float]) -> tuple[float | None, bool]:
    unique = sorted(set(round(s, 4) for s in values))
    if not unique:
        return None, False
    if len(unique) > 1:
        return unique[0], True
    return unique[0], False


def _assign_mcq_sections(
    pending: list[QuestionRecord],
) -> tuple[dict[str, list[QuestionRecord]], list[str]]:
    """Assign MCQs to HTML/CSS, JS, React, Prod via section attempts + content."""
    flags: list[str] = []
    by_attempt: dict[str, list[QuestionRecord]] = defaultdict(list)
    for q in pending:
        key = q.section_attempt_id or f"_orphan_{q.question_id}"
        by_attempt[key].append(q)

    groups: list[tuple[datetime | None, str, list[QuestionRecord]]] = []
    for aid, qs in by_attempt.items():
        starts = [_parse_dt(q.submission_datetime) for q in qs]
        starts = [d for d in starts if d]
        start = min(starts) if starts else None
        groups.append((start, aid, qs))
    groups.sort(key=lambda g: g[0] or datetime.max)

    # Expected Frontend order among MCQ sections by size: 15, 15, 15, 10
    size_order = [HTML_CSS_MCQ, JS_MCQ, REACT_MCQ, PROD_READY_MCQ]
    assigned: dict[str, list[QuestionRecord]] = {k: [] for k in size_order}
    used_targets: list[str] = []

    for start, aid, qs in groups:
        n = len(qs)
        # Content vote
        votes: Counter[str] = Counter()
        for q in qs:
            guess = classify_mcq_by_content(q.question_content)
            if guess:
                votes[guess] += 1
        content_winner = votes.most_common(1)[0][0] if votes else None

        target: str | None = None
        # Prefer strong content vote first (Frontend MCQ topics are distinctive).
        if content_winner and votes[content_winner] >= max(3, n // 3):
            target = content_winner
        # Production Ready is ~10 Q; only when clearly closer to 10 than 15.
        elif (
            PROD_READY_MCQ not in used_targets
            and abs(n - 10) <= 2
            and abs(n - 10) < abs(n - 15)
        ):
            target = PROD_READY_MCQ
        else:
            for cand in size_order:
                if cand in used_targets:
                    continue
                expected = SECTION_META[cand]["expected_questions"]
                if abs(n - expected) <= 3:
                    target = cand
                    break
            if target is None:
                for cand in size_order:
                    if cand not in used_targets:
                        target = cand
                        break
        if target is None:
            target = content_winner or HTML_CSS_MCQ

        used_targets.append(target)
        for q in qs:
            q.section = target
            assigned[target].append(q)
        flags.append(
            f"MCQ section_attempt {aid[:8]}… n={n} → {SECTION_META[target]['label']}"
            + (f" (content={SECTION_META[content_winner]['label']})" if content_winner else "")
        )

    return assigned, flags


def group_students(rows: list[dict[str, str]]) -> list[StudentData]:
    by_user: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        uid = _get(row, "user_id")
        if uid:
            by_user[uid].append(row)

    students: list[StudentData] = []
    for user_id, user_rows in by_user.items():
        name = _get(user_rows[0], "user_name", "User Name", "learner_name")
        if not name or name.lower() in ("unknown", "none"):
            name = user_id[:12] + ("…" if len(user_id) > 12 else "")
        student = StudentData(user_id=user_id, user_name=name)

        pending_mcqs: list[QuestionRecord] = []
        coding_score_values: dict[str, list[float]] = defaultdict(list)
        all_dts: list[str] = []

        for row in user_rows:
            q_type = _get(row, "question_type")
            content = _get(row, "question_content")
            score = _parse_score(
                _get(row, "user_section_score", "user_exam_attempt_score", "User Section Score")
            )
            q_score = _parse_score(
                _get(row, "questionattempt_user_score", "question_attempt_user_score")
            )
            sub_dt = _get(
                row,
                "section_attempt_start_datetime",
                "question_attempt_start_datetime",
                "submission_datetime",
            )
            videos = extract_video_urls(content)
            rec = QuestionRecord(
                question_id=_get(row, "question_id"),
                question_content=content,
                question_type_raw=q_type,
                section="",
                evaluation_result=_get(
                    row,
                    "question_attempt_evaluation_result",
                    "candidate_evaluation_result",
                ),
                response_options=_get(row, "candidate_response_options", "response_options"),
                submission_datetime=sub_dt,
                code_content=_get(row, "code_content"),
                code_language=_get(row, "code_language"),
                sheet_section_score=score,
                question_score=q_score,
                section_attempt_id=_get(row, "section_attempt_id"),
                video_urls=videos,
            )
            all_dts.append(sub_dt)

            if _is_ide_coding(q_type):
                rec.section = REACT_IDE_CODING
                if score is not None:
                    coding_score_values[REACT_IDE_CODING].append(score)
                elif q_score is not None:
                    coding_score_values[REACT_IDE_CODING].append(q_score)
                student.sections.setdefault(
                    REACT_IDE_CODING,
                    SectionData(section=REACT_IDE_CODING, score=None, score_inconsistent=False),
                ).questions.append(rec)
                if videos:
                    student.flags.append(
                        f"React IDE question includes reference video URL(s): {', '.join(videos[:2])}"
                    )
                continue

            if _is_js_coding(q_type):
                rec.section = JS_CODING
                if score is not None:
                    coding_score_values[JS_CODING].append(score)
                student.sections.setdefault(
                    JS_CODING,
                    SectionData(section=JS_CODING, score=None, score_inconsistent=False),
                ).questions.append(rec)
                continue

            if _is_mcq_type(q_type):
                pending_mcqs.append(rec)
                continue

            student.flags.append(
                f"Unmapped question_type '{q_type}' for question_id={rec.question_id}"
            )

        pending_mcqs, dup_flags = _dedupe_questions(pending_mcqs)
        student.flags.extend(dup_flags)
        assigned, assign_flags = _assign_mcq_sections(pending_mcqs)
        student.flags.extend(assign_flags)

        for section_key, qs in assigned.items():
            score, sflags = _section_score_from_questions(qs)
            max_m = float(SECTION_META[section_key]["max_marks"])
            if score is not None:
                score = min(score, max_m)
            expected = SECTION_META[section_key]["expected_questions"]
            if qs and abs(len(qs) - expected) > 3:
                sflags.append(f"Expected about {expected} questions, classified {len(qs)}")
            student.sections[section_key] = SectionData(
                section=section_key,
                score=score,
                score_inconsistent=False,
                questions=qs,
                flags=sflags,
            )

        for section_key in (JS_CODING, REACT_IDE_CODING):
            meta = SECTION_META[section_key]
            sec = student.sections.get(section_key)
            if sec is None:
                student.sections[section_key] = SectionData(
                    section=section_key,
                    score=None,
                    score_inconsistent=False,
                    flags=[f"No records found for {meta['label']}"],
                )
                continue
            qs, dup_flags = _dedupe_questions(sec.questions)
            sec.questions = qs
            sec.flags.extend(dup_flags)
            sheet_score, inconsistent = _unique_sheet_score(
                coding_score_values.get(section_key, [])
            )
            if sheet_score is None:
                # Fall back to sum of question scores
                q_scores = [q.question_score for q in qs if q.question_score is not None]
                if q_scores:
                    sheet_score = float(sum(q_scores))
                    sec.flags.append(f"Coding score from sum of question scores={sheet_score}")
            sec.score = sheet_score
            sec.score_inconsistent = inconsistent
            if sheet_score is None:
                sec.flags.append("Section score missing (user_section_score empty)")
            elif inconsistent:
                sec.flags.append(f"Inconsistent section scores across rows — using {sheet_score}")
            if len(sec.questions) != meta["expected_questions"]:
                sec.flags.append(
                    f"Expected {meta['expected_questions']} questions, found {len(sec.questions)}"
                )

        for key in (HTML_CSS_MCQ, JS_MCQ, REACT_MCQ, PROD_READY_MCQ):
            if key not in student.sections:
                student.sections[key] = SectionData(
                    section=key,
                    score=0.0,
                    score_inconsistent=False,
                    flags=[f"No records found for {SECTION_META[key]['label']}"],
                )

        student.assessment_date = _pick_assessment_date(all_dts)
        students.append(student)
    return students


def compute_scores(student: StudentData) -> dict:
    detail: dict = {}
    total = 0.0
    missing = False
    for key in SECTION_ORDER:
        meta = SECTION_META[key]
        sec = student.sections.get(key)
        score = sec.score if sec else None
        qcount = len(sec.questions) if sec else 0
        if score is None and qcount == 0:
            score = 0.0
        if score is None:
            missing = True
        else:
            total += float(score)
        detail[key] = {
            "label": meta["label"],
            "score": score,
            "max_marks": meta["max_marks"],
            "question_count": qcount,
            "duration": meta["duration"],
        }
    return {
        "detail": detail,
        "section_order": list(SECTION_ORDER),
        "overall_score": None if missing else round(total, 2),
        "overall_max": TOTAL_MAX_MARKS,
    }
