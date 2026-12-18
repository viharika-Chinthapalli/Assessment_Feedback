"""Academy Offline (Frontend Competency) assessment structure and cutoffs."""

from __future__ import annotations

import os
from dataclasses import dataclass

# --- Internal section keys ---
HTML_CSS_MCQ = "HTML_CSS_MCQ"
JS_MCQ = "JS_MCQ"
JS_CODING = "JS_Coding"
REACT_MCQ = "React_MCQ"
REACT_IDE_CODING = "React_IDE_Coding"
PROD_READY_MCQ = "Production_Ready_MCQ"

SECTION_ORDER = [
    HTML_CSS_MCQ,
    JS_MCQ,
    JS_CODING,
    REACT_MCQ,
    REACT_IDE_CODING,
    PROD_READY_MCQ,
]

SECTION_META = {
    HTML_CSS_MCQ: {
        "label": "HTML & CSS MCQs",
        "max_marks": 15,
        "expected_questions": 15,
        "duration": "15 minutes",
    },
    JS_MCQ: {
        "label": "JavaScript MCQs",
        "max_marks": 15,
        "expected_questions": 15,
        "duration": "15 minutes",
    },
    JS_CODING: {
        "label": "JavaScript Coding",
        "max_marks": 20,
        "expected_questions": 2,
        "duration": "40 minutes",
    },
    REACT_MCQ: {
        "label": "React MCQs",
        "max_marks": 15,
        "expected_questions": 15,
        "duration": "15 minutes",
    },
    REACT_IDE_CODING: {
        "label": "React IDE Coding",
        "max_marks": 40,
        "expected_questions": 1,
        "duration": "90 minutes",
    },
    PROD_READY_MCQ: {
        "label": "Production Ready MCQs",
        "max_marks": 10,
        "expected_questions": 10,
        "duration": "10 minutes",
    },
}

TOTAL_MAX_MARKS = sum(m["max_marks"] for m in SECTION_META.values())  # 115
ASSESSMENT_META = {
    "title": "NXTWAVE ACADEMY OFFLINE ASSESSMENT FEEDBACK",
    "duration_label": "185 minutes • 6 sections • 115 marks",
    "pattern_note": (
        "HTML & CSS MCQs (15) · JavaScript MCQs (15) · JavaScript Coding (2) · "
        "React MCQs (15) · React IDE Coding (1) · Production Ready MCQs (10)"
    ),
}

# Student-facing score table (1:1 with internal sections)
DISPLAY_SECTIONS = [
    {
        "key": "html_css",
        "label": SECTION_META[HTML_CSS_MCQ]["label"],
        "source_sections": [HTML_CSS_MCQ],
        "max_marks": SECTION_META[HTML_CSS_MCQ]["max_marks"],
    },
    {
        "key": "js_mcq",
        "label": SECTION_META[JS_MCQ]["label"],
        "source_sections": [JS_MCQ],
        "max_marks": SECTION_META[JS_MCQ]["max_marks"],
    },
    {
        "key": "js_coding",
        "label": SECTION_META[JS_CODING]["label"],
        "source_sections": [JS_CODING],
        "max_marks": SECTION_META[JS_CODING]["max_marks"],
    },
    {
        "key": "react_mcq",
        "label": SECTION_META[REACT_MCQ]["label"],
        "source_sections": [REACT_MCQ],
        "max_marks": SECTION_META[REACT_MCQ]["max_marks"],
    },
    {
        "key": "react_ide",
        "label": SECTION_META[REACT_IDE_CODING]["label"],
        "source_sections": [REACT_IDE_CODING],
        "max_marks": SECTION_META[REACT_IDE_CODING]["max_marks"],
    },
    {
        "key": "prod",
        "label": SECTION_META[PROD_READY_MCQ]["label"],
        "source_sections": [PROD_READY_MCQ],
        "max_marks": SECTION_META[PROD_READY_MCQ]["max_marks"],
    },
]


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
    """Optional section cutoffs. None = do not label Cleared / Below the bar."""

    html_css: float | None = None
    js_mcq: float | None = None
    js_coding: float | None = None
    react_mcq: float | None = None
    react_ide: float | None = None
    prod: float | None = None
    overall: float | None = None

    @classmethod
    def from_env(cls) -> "Cutoffs":
        return cls(
            html_css=_env_float("CUTOFF_HTML_CSS"),
            js_mcq=_env_float("CUTOFF_JS_MCQ"),
            js_coding=_env_float("CUTOFF_JS_CODING"),
            react_mcq=_env_float("CUTOFF_REACT_MCQ"),
            react_ide=_env_float("CUTOFF_REACT_IDE"),
            prod=_env_float("CUTOFF_PROD"),
            overall=_env_float("CUTOFF_OVERALL"),
        )

    def any_configured(self) -> bool:
        return any(
            v is not None
            for v in (
                self.html_css,
                self.js_mcq,
                self.js_coding,
                self.react_mcq,
                self.react_ide,
                self.prod,
                self.overall,
            )
        )

    def for_display_key(self, key: str) -> float | None:
        return {
            "html_css": self.html_css,
            "js_mcq": self.js_mcq,
            "js_coding": self.js_coding,
            "react_mcq": self.react_mcq,
            "react_ide": self.react_ide,
            "prod": self.prod,
        }.get(key)


# Content cues for MCQ bucket fallback (when section sizes are ambiguous)
HTML_CSS_KEYWORDS = (
    "html",
    "css",
    "bootstrap",
    "flexbox",
    "grid-template",
    "selector",
    "border-radius",
    "justify-items",
    "place-content",
    "vh",
    "vw",
    "<p ",
    "<div",
    "stylesheet",
)
JS_KEYWORDS = (
    "javascript",
    "promise",
    "callback",
    "array method",
    "settimeout",
    "setinterval",
    "localstorage",
    "sessionstorage",
    "http method",
    "fetch(",
    "node",
    "shadowing",
    ".catch(",
    "rest parameter",
)
REACT_KEYWORDS = (
    "react",
    "usestate",
    "useeffect",
    "usememo",
    "usecallback",
    "jsx",
    "componentdidupdate",
    "props",
    "stale closure",
    "controlled component",
    "refs",
)
PROD_KEYWORDS = (
    "production ready",
    "production-ready",
    "vercel",
    "github best",
    "requirement document",
    "deployment",
    "messy",
    "understanding instructions",
)
