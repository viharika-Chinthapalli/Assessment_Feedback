"""Assessment sections for general programs: MCQ, Coding, Web Coding."""

from __future__ import annotations

import os
from dataclasses import dataclass

MCQ = "MCQ"
CODING = "Coding"
WEB_CODING = "Web_Coding"

SECTION_ORDER = [MCQ, CODING, WEB_CODING]

SECTION_META = {
    MCQ: {
        "label": "MCQs",
        "max_marks": None,  # derived from Question Correct Answer Actual Score
        "expected_questions": None,
    },
    CODING: {
        "label": "Coding",
        "max_marks": None,
        "expected_questions": None,
    },
    WEB_CODING: {
        "label": "Web Coding",
        "max_marks": None,
        "expected_questions": None,
    },
}

ASSESSMENT_META = {
    "title": "Intensive Offline Assessment Feedback",
}

DISPLAY_SECTIONS = [
    {"key": "mcq", "label": "MCQs", "source_sections": [MCQ]},
    {"key": "coding", "label": "Coding", "source_sections": [CODING]},
    {"key": "web", "label": "Web Coding", "source_sections": [WEB_CODING]},
]

# Flexible Question Type → section mapping (normalized)
QUESTION_TYPE_ALIASES = {
    "mcq": MCQ,
    "mcqs": MCQ,
    "multiple_choice": MCQ,
    "multiplechoice": MCQ,
    "objective": MCQ,
    "coding": CODING,
    "code": CODING,
    "dsa": CODING,
    "dsa_coding": CODING,
    "programming": CODING,
    "web_coding": WEB_CODING,
    "webcoding": WEB_CODING,
    "web": WEB_CODING,
    "frontend": WEB_CODING,
    "html": WEB_CODING,
    "css": WEB_CODING,
    "javascript": WEB_CODING,
    "js": WEB_CODING,
    "react": WEB_CODING,
}


def _env_float(name: str) -> float | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


@dataclass
class Cutoffs:
    """Optional section cutoffs (absolute marks). None = Cutoff pending."""

    mcq: float | None = None
    coding: float | None = None
    web_coding: float | None = None
    overall: float | None = None

    @classmethod
    def from_env(cls) -> "Cutoffs":
        return cls(
            mcq=_env_float("CUTOFF_MCQ"),
            coding=_env_float("CUTOFF_CODING"),
            web_coding=_env_float("CUTOFF_WEB_CODING"),
            overall=_env_float("CUTOFF_OVERALL"),
        )

    def any_configured(self) -> bool:
        return any(
            v is not None
            for v in (self.mcq, self.coding, self.web_coding, self.overall)
        )

    def for_section(self, key: str) -> float | None:
        return {
            "mcq": self.mcq,
            "coding": self.coding,
            "web": self.web_coding,
        }.get(key)
