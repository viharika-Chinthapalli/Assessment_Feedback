"""Intensive-style Topic › Subtopic catalog for Academy Offline.

Uses cheatsheets/TOPIC_SUBTOPIC_TAGS_FINAL.csv (HTML & CSS, JS Programming,
React, DSA, SE, Backend, …). Labels are curriculum names for practice —
never question titles.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent / "cheatsheets" / "TOPIC_SUBTOPIC_TAGS_FINAL.csv"

# Extra keywords → must resolve to a Subtopic that exists in the catalog
_EXTRA_KEYWORDS: dict[str, tuple[str, ...]] = {
    # CSS / HTML (from Intensive)
    "Text Decorations": ("text-decoration",),
    "Text Color": ("color:", "text color"),
    "Text Align": ("text-align",),
    "Linear Gradients": ("linear-gradient",),
    "Radial Gradients": ("radial-gradient",),
    "Height": ("height:",),
    "Width": ("width:",),
    "Padding": ("padding",),
    "Margin": ("margin",),
    "Flex Container": ("display: flex", "display:flex", "flex container", "flexbox"),
    "Justify Content": ("justify-content",),
    "Align Items": ("align-items",),
    "Flex Direction": ("flex-direction",),
    "Flex Wrap": ("flex-wrap",),
    "Anchor Element": ("href", "<a ", "anchor", "hyperlink"),
    "Inline Elements": ("inline element", "inline-level", "display: inline"),
    "DOM Selection": ("getelementbyid", "queryselector", "dom selection", "getelementsby"),
    "Event Listeners": ("addeventlistener", "onclick", "event listener"),
    "Fetch API": ("fetch(", "fetch api"),
    "HTTP Request Methods": ("request method", "http method", "method: \"get\"", "method: \"post\""),
    "HTTP": ("http", "https", "status code"),
    "Logical Operators": ("logical", "&&", "||", "!", " and ", " or "),
    "Ternary Operator": ("ternary", "? :"),
    "Nested Conditionals": ("nested if", "nested conditional"),
    "For Loop": ("for loop", "for (", "for i", "for("),
    "While Loop": ("while loop", "while (", "while("),
    "Nested Loops": ("nested loop", "nested for", "nested while"),
    "String Methods": ("string method", "touppercase", "tolowercase", "trim(", "split(", "includes("),
    "String Concatenation": ("concatenation", "concat", "string +"),
    "Promises": ("promise", ".then(", ".catch("),
    "Creating Promises": ("new promise", "creating promise"),
    "Async Await": ("async", "await"),
    "Arrow Functions": ("arrow function", "=>"),
    "map": (".map(",),
    "filter": (".filter(",),
    "reduce": (".reduce(",),
    "Accessing Object Properties": ("object property", "dot notation", "bracket notation"),
    "Object Destructuring": ("object destructur", "destructuring"),
    "Spread Operator": ("spread", "...arr", "...obj"),
    "Rest Parameter": ("rest parameter", "...args"),
    # React
    "JSX": ("jsx", "react.createelement"),
    "Components": ("react component", "functional component"),
    "Props": ("props.", "props,", "props}"),
    "Functional Components": ("functional component", "function component"),
    "useState": ("usestate",),
    "useEffect": ("useeffect",),
    "Rules of Hooks": ("rules of hooks", "only call hooks"),
    "useRef": ("useref",),
    "useContext": ("usecontext",),
    "useReducer": ("usereducer",),
    "useCallback": ("usecallback",),
    "useMemo": ("usememo",),
    "Routing": ("react-router", "browserrouter", "routes", "<route"),
    "Link and NavLink": ("navlink", "<link ", "to="),
    "Protected Routes": ("protected route", "private route"),
    "Conditional Rendering": ("conditional rendering", "&& (", "? ("),
    "Lists and Keys": ("key={", "keys in react"),
    "State and Events": ("onClick", "onchange", "setstate", "usestate"),
    "Redux": ("redux", "useselector", "usedispatch", "createstore"),
    "Context API": ("createcontext", "usecontext", "context.provider"),
    "Authentication and Authorization": ("authentication", "authorization", "jwt", "login"),
    "Fetching Data with Hooks": ("fetch(", "useeffect", "api call"),
    "Commits": ("commit", "git commit"),
    "Vercel Deployment": ("vercel",),
    "Environment Variables": ("process.env", "environment variable", ".env"),
    "7-Step Approach": ("7-step", "7 step"),
    "Requirement Document": ("requirement document", "prd"),
    # DSA
    "Linked List": ("linked list", "linkedlist"),
    "Trees": ("binary tree", "bst", "preorder", "inorder"),
    "Graphs": ("graph", "bfs", "dfs", "adjacency"),
    "Heaps": ("heap", "priority queue"),
    "Dynamic Programming": ("dynamic programming", "memoization", "dp["),
    "Two Pointers": ("two pointer", "two-pointers"),
    "Sliding Window": ("sliding window",),
    "Hashing": ("hash map", "hashmap", "hash set"),
    "Bit Manipulation": ("bitmask", "bitwise", "xor"),
    "Complexity Analysis": ("time complexity", "space complexity", "big-o"),
    # Backend / SE
    "JWT Authentication": ("jwt", "json web token"),
    "CRUD Operations": ("crud",),
    "Express Basics": ("express", "app.get", "app.post"),
    "REST APIs": ("rest api", "restful"),
    "Middleware": ("middleware", "app.use"),
    "Containers": ("docker", "dockerfile", "container"),
    "Normalization": ("normalization", "1nf", "2nf", "3nf", "bcnf"),
    "Transactions": ("transaction", "acid"),
    "Joins": ("join", "inner join", "left join"),
    "Aggregations": ("group by", "aggregate", "count(", "sum("),
}

# Academy CSV SUB_TOPIC_ / MODULE_ / short tags → catalog Subtopic
_TAG_TO_SUBTOPIC: dict[str, str] = {
    "JS_PROMISES": "Promises",
    "JS_PROMISES_PART_2": "Promise Chaining",
    "MORE_MODERN_JS_CONCEPTS": "Spread Operator",
    "MORE_MODERN_JS_CONCEPTS_PART_2": "Rest Parameter",
    "MORE_JS_CONCEPTS": "Arrow Functions",
    "JS_OPERATORS": "Logical Operators",
    "JS_CLASSES_IN_JS": "JS Classes",
    "ACCESSING_OBJECT_PROPERTIES": "Accessing Object Properties",
    "EVENT_LISTENERS": "Event Listeners",
    "HTTP": "HTTP",
    "HTTP_REQUESTS_USING_JS": "Fetch API",
    "FORMS": "HTML Forms",
    "CSS_FLEXBOX": "Flex Container",
    "CSS_FLEXBOX_MEDIA_QUERIES": "Media Queries",
    "CSS_BOX_MODEL": "Padding",
    "CSS_GRID": "Grid Template Columns",
    "CSS_POSITIONING": "Relative Position",
    "CSS_GRADIENTS_AND_TRANSITIONS": "Linear Gradients",
    "CSS_TRANSFORMS_AND_ANIMATIONS": "Relative Position",
    "SIZING_ELEMENTS_BOX_SIZING": "Box Sizing",
    "HTML_HYPERLINKS": "Anchor Element",
    "REACT_HOOKS": "useState",
    "REACT_COMPONENTS": "Components",
    "REACT_BASIC": "JSX",
    "REACT_ROUTER": "Routing",
    "REACT_CALLBACK": "useCallback",
    "REACT_STATE": "State and Events",
    "REACT_JSX": "JSX",
    "CONDITIONAL_RENDERING": "Conditional Rendering",
    "STATE_AND_EVENTS": "State and Events",
    "STATE_HOOK": "useState",
    "STATE_MANAGEMENT": "Redux",
    "REDUX": "Redux",
    "API_CALL_WITH_HOOKS": "Fetching Data with Hooks",
    "SCHEDULERS_WITH_HOOKS": "Schedulers",
    "AUTHENTICATION_AND_AUTHORIZATION": "Authentication and Authorization",
    "AUTHENTICATION_AUTHORIZATION": "Authentication and Authorization",
    "ROUTING_USING_REACT_ROUTER": "Routing",
    "MAKING_API_CALL_WITH_HOOKS": "Fetching Data with Hooks",
    "EFFECT_HOOKS": "useEffect",
    "REACT_CONTEXT": "Context API",
    "MORE_ARRAY_METHODS": "Array Methods",
    "LINKEDLIST": "Linked List",
    "TREE": "Trees",
    "GRAPH": "Graphs",
    "HEAP": "Heaps",
    "ARRAY": "Arrays",
    "STRING": "Strings",
    "SORTING": "Sorting",
    "SEARCHING": "Searching",
    "RECURSION": "Recursion",
    "DP": "Dynamic Programming",
    "HASHING": "Hashing",
    "GREEDY": "Greedy",
}


@dataclass(frozen=True)
class CatalogEntry:
    course: str
    topic: str
    subtopic: str


@lru_cache(maxsize=1)
def load_catalog() -> tuple[CatalogEntry, ...]:
    if not CATALOG_PATH.is_file():
        raise FileNotFoundError(f"Missing catalog: {CATALOG_PATH}")
    rows: list[CatalogEntry] = []
    with CATALOG_PATH.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            course = (row.get("Course") or "").strip()
            topic = (row.get("Topic") or "").strip()
            subtopic = (row.get("Subtopic") or "").strip()
            if course and topic and subtopic:
                rows.append(CatalogEntry(course, topic, subtopic))
    if not rows:
        raise ValueError(f"Empty catalog: {CATALOG_PATH}")
    return tuple(rows)


def resolve_catalog(
    subtopic: str,
    preferred_courses: tuple[str, ...] = (),
) -> CatalogEntry:
    key = (subtopic or "").lower()
    matches = [e for e in load_catalog() if e.subtopic.lower() == key]
    if not matches:
        # fallback: Topic name equals subtopic (e.g. Dictionaries › Dictionaries)
        matches = [e for e in load_catalog() if e.topic.lower() == key]
    if not matches:
        return load_catalog()[0]
    for course in preferred_courses:
        for e in matches:
            if e.course == course:
                return e
    return matches[0]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower())


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<script.*?>.*?</script>", " ", text or "")
    text = re.sub(r"(?is)<style.*?>.*?</style>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
    )
    return re.sub(r"\s+", " ", text).strip()


def _normalize_tag(raw: str) -> str:
    s = (raw or "").strip().upper()
    s = re.sub(r"^(TOPIC_|SUB_TOPIC_|MODULE_|UNIT_|COURSE_)", "", s)
    s = re.sub(r"[^A-Z0-9]+", "_", s).strip("_")
    return s


def subtopic_from_tags(*tags: str) -> str | None:
    """Map Academy CSV tags to a catalog Subtopic name."""
    for tag in tags:
        key = _normalize_tag(tag)
        if not key:
            continue
        if key in _TAG_TO_SUBTOPIC:
            return _TAG_TO_SUBTOPIC[key]
        # soft contains
        for k, sub in _TAG_TO_SUBTOPIC.items():
            if k in key or key in k:
                return sub
    return None


def preferred_courses_for_family(family_hint: str) -> tuple[str, ...]:
    h = (family_hint or "").lower()
    if "react" in h:
        return ("React", "JS Programming", "HTML & CSS")
    if "production" in h:
        return ("Production Ready", "JS Programming")
    if "html" in h or "css" in h:
        return ("HTML & CSS", "JS Programming")
    if "javascript" in h or "js" in h:
        return ("JS Programming", "HTML & CSS", "React")
    if "dsa" in h or "problem" in h:
        return ("DSA", "Programming with Python", "JS Programming")
    if "software" in h or "sql" in h or "cs fund" in h:
        return ("Software Engineering", "Programming with Python", "HTML & CSS")
    if "backend" in h or "node" in h:
        return ("Backend", "JS Programming")
    return ()


def match_catalog(
    question_content: str,
    *,
    preferred_courses: tuple[str, ...] = (),
    tag_hint_subtopic: str | None = None,
) -> CatalogEntry:
    """Pick the best catalog Topic › Subtopic (Intensive-style scoring)."""
    text = _norm(_strip_html(question_content))
    catalog = load_catalog()
    best: CatalogEntry | None = None
    best_score = 0

    # Strong boost when CSV tags already name a catalog subtopic
    if tag_hint_subtopic:
        hinted = resolve_catalog(tag_hint_subtopic, preferred_courses)
        # verify hint exists as exact subtopic
        if hinted.subtopic.lower() == tag_hint_subtopic.lower() or any(
            e.subtopic.lower() == tag_hint_subtopic.lower() for e in catalog
        ):
            best = resolve_catalog(tag_hint_subtopic, preferred_courses)
            best_score = 40

    for entry in catalog:
        score = 0
        sub = entry.subtopic
        sub_l = sub.lower()
        if sub_l in text:
            score += 20 + len(sub_l)
        if "nested" in text and sub_l in ("for loop", "while loop"):
            score -= 25
        tokens = [
            t
            for t in re.findall(r"[a-z0-9+#]+", sub_l)
            if len(t) > 2 and t not in {"and", "the", "for", "with"}
        ]
        for tok in tokens:
            if tok in text:
                score += 2
        for kw in _EXTRA_KEYWORDS.get(sub, ()):
            kw_l = kw.lower()
            if kw_l in text:
                score += 8 + len(kw_l)
        if preferred_courses and entry.course in preferred_courses:
            score += 15 - preferred_courses.index(entry.course)
        if tag_hint_subtopic and entry.subtopic.lower() == tag_hint_subtopic.lower():
            score += 30
        if score > best_score:
            best_score = score
            best = entry

    if best and best_score >= 4:
        return best

    # Fallback defaults by preferred course
    defaults = {
        "HTML & CSS": "Margin",
        "JS Programming": "Variables",
        "React": "Components",
        "Production Ready": "Commits",
        "DSA": "Arrays",
        "Software Engineering": "Basic SQL Queries",
        "Backend": "Express Basics",
        "Programming with Python": "Variables",
    }
    for course in preferred_courses:
        if course in defaults:
            return resolve_catalog(defaults[course], preferred_courses)
    return catalog[0]


def infer_topic_subtopic(
    question_content: str,
    *,
    family_hint: str = "",
    tags: tuple[str, ...] = (),
) -> tuple[str, str]:
    """Return (Topic, Subtopic) curriculum labels for one question."""
    preferred = preferred_courses_for_family(family_hint)
    hint = subtopic_from_tags(*tags)
    entry = match_catalog(
        question_content,
        preferred_courses=preferred,
        tag_hint_subtopic=hint,
    )
    return entry.topic, entry.subtopic
