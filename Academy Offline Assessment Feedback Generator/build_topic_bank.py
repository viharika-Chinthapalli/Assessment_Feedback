"""
Build Academy Offline topic bank from questions CSVs.

Uses Question Topic / Subtopic as hints only — verifies and corrects using
question content, options text, module/unit/course tags, and extra tags.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from topic_catalog import infer_topic_subtopic

QUESTIONS_DIR = Path(__file__).resolve().parent / "questions"

FILES = {
    "Frontend Development": "Academy Questions - Frontend Questions.csv",
    "Programming with Problem Solving (DSA)": "Academy Questions - Problem Solving with DSA Questions.csv",
    "Software Engineering Fundamentals": "Academy Questions - Software Engineering Fundamentals Questio.csv",
    "Backend Development": "Academy Questions - Backend Development Questions.csv",
}

# Assessment section buckets used by the feedback app (when mappable)
FRONTEND_SECTION_FROM_TOPIC = {
    "TOPIC_HTML_CSS_MCQ": "HTML & CSS MCQs",
    "TOPIC_HTML_CSS_CODING_ANALYSIS": "HTML & CSS MCQs",
    "TOPIC_HTML_CSS_CODE_ANALYSIS": "HTML & CSS MCQs",
    "TOPIC_INTRODUCTION_TO_HTML": "HTML & CSS MCQs",
    "TOPIC_JS_MCQ": "JavaScript MCQs",
    "TOPIC_JS_CODING_ANALYSIS": "JavaScript MCQs",
    "TOPIC_JS_CODING": "JavaScript Coding",
    "TOPIC_REACT_MCQ": "React MCQs",
    "TOPIC_REACT_CODING_ANALYSIS": "React MCQs",
    "TOPIC_REACT_COMPONENTS": "React MCQs",
    "TOPIC_REACTJS_CODING": "React IDE Coding",
    "TOPIC_IDE_CODING": "React IDE Coding",
    "TOPIC_PRODUCTION_READY_MCQ": "Production Ready MCQs",
}


def _s(val) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val).strip()


def humanize_code(code: str) -> str:
    code = _s(code)
    if not code:
        return ""
    code = re.sub(r"^(TOPIC_|SUB_TOPIC_|MODULE_|UNIT_|COURSE_)", "", code, flags=re.I)
    code = code.replace("_", " ").strip()
    code = re.sub(r"\s+", " ", code)
    # Drop noisy prefixes left in subtopics
    code = re.sub(r"^(Sub Topic|SUB TOPIC)\s+", "", code, flags=re.I)
    # Fix common tech casing
    repl = {
        "Html": "HTML",
        "Css": "CSS",
        "Js": "JS",
        "Javascript": "JavaScript",
        "Reactjs": "React",
        "React Js": "React",
        "Nodejs": "Node.js",
        "Node Js": "Node.js",
        "Sql": "SQL",
        "Dbms": "DBMS",
        "Oops": "OOPs",
        "Oop": "OOP",
        "Api": "API",
        "Jwt": "JWT",
        "Dom": "DOM",
        "Ide": "IDE",
        "Mcq": "MCQ",
        "Json": "JSON",
        "Http": "HTTP",
        "Rest": "REST",
        "Crud": "CRUD",
        "Css Flexbox": "CSS Flexbox",
    }
    titled = code.title()
    for a, b in repl.items():
        titled = re.sub(rf"\b{re.escape(a)}\b", b, titled, flags=re.I)
    # Clean typos seen in data
    titled = titled.replace("Condtional", "Conditional").replace("Deboucning", "Debouncing")
    titled = titled.replace("Bootsrap", "Bootstrap").replace("Stagging", "Staging")
    titled = titled.replace("Addeventlistener", "addEventListener")
    titled = titled.replace("Clearinterval", "clearInterval").replace("Cleartimeout", "clearTimeout")
    titled = titled.replace("Namings", "Naming")
    titled = titled.replace("7Step", "7-Step").replace("7step", "7-Step")
    return titled.strip()


def strip_html(text: str) -> str:
    text = text or ""
    text = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style.*?>.*?</style>", " ", text)
    text = re.sub(r"(?is)<video.*?>.*?</video>", " ", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
    )
    return re.sub(r"\s+", " ", text).strip()


def options_text(raw: str) -> str:
    raw = _s(raw)
    if not raw:
        return ""
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            parts = []
            for opt in data:
                if isinstance(opt, dict):
                    parts.append(_s(opt.get("option_content")))
                else:
                    parts.append(_s(opt))
            return " ".join(parts)
    except Exception:
        pass
    return raw


def first_heading(content: str) -> str:
    plain = content or ""
    for m in re.finditer(r"(?m)^#{1,3}\s+(.+)$", plain):
        title = re.sub(r"[*`]?", "", m.group(1)).strip()
        title = re.sub(r"\s+", " ", title)
        if title and "refer to the video" not in title.lower():
            return title[:120]
    # HTML-stripped fallback: first substantial sentence
    flat = strip_html(plain)
    if not flat:
        return ""
    return flat[:100].rstrip(" ,.;:")


def dsa_subtopic_from_tags_and_content(extra: str, content: str, options: str) -> str:
    plain = strip_html(content)
    blob = f"{extra} {plain} {options}".lower()
    # Prefer structured extra-tag family names
    m = re.search(
        r"dsa_mcq_([a-z0-9]+)_mcq|dsa_coding_([a-z0-9]+)|_([a-z]+)_mcq",
        extra.lower().replace("-", "_"),
    )
    tag_map = {
        "linkedlist": "Linked List",
        "tree": "Trees",
        "binarytree": "Trees",
        "bst": "Binary Search Tree",
        "graph": "Graphs",
        "heap": "Heaps",
        "stack": "Stacks",
        "queue": "Queues",
        "array": "Arrays",
        "string": "Strings",
        "sorting": "Sorting",
        "searching": "Searching",
        "recursion": "Recursion",
        "recursionbacktracking": "Recursion & Backtracking",
        "backtracking": "Backtracking",
        "dp": "Dynamic Programming",
        "dynamicprogramming": "Dynamic Programming",
        "greedy": "Greedy",
        "hashing": "Hashing",
        "twopointers": "Two Pointers",
        "slidingwindow": "Sliding Window",
        "bitmanipulation": "Bit Manipulation",
        "math": "Math",
    }
    if m:
        key = (m.group(1) or m.group(2) or m.group(3) or "").replace("_", "")
        if key in tag_map:
            return tag_map[key]
    rules = [
        ("Linked List", ("linked list", "linkedlist", "next node", "floyd", "cycle")),
        ("Trees", ("binary tree", "binary search tree", "bst", "preorder", "inorder", "postorder", "null marker", "leaf node")),
        ("Graphs", ("graph", "bfs", "dfs", "adjacency", "shortest path", "topological", "vertices", "undirected")),
        ("Heaps", ("heap", "priority queue", "max-heap", "min-heap")),
        ("Stacks", ("stack", "push(", "pop(", "balanced parentheses", "next greater")),
        ("Queues", ("queue", "dequeue", "enqueue")),
        ("Two Pointers", ("two pointer", "two-pointer", "left and right")),
        ("Sliding Window", ("sliding window", "window size")),
        ("Arrays", ("array", "subarray", "prefix sum", "0-indexed", "sorted array")),
        ("Strings", ("string", "palindrome", "anagram", "substring", "character")),
        ("Sorting", ("sort", "merge sort", "quick sort", "bubble sort", "insertion sort")),
        ("Searching", ("binary search", "lower bound", "upper bound")),
        ("Recursion & Backtracking", ("recursion", "backtrack", "backtracking", "combination sum", "permute")),
        ("Dynamic Programming", ("dynamic programming", "dp[", "memoization", "tabulation", "overlapping sub")),
        ("Hashing", ("hash map", "hashmap", "hash set", "dictionary", "frequency map")),
        ("Greedy", ("greedy",)),
        ("Bit Manipulation", ("bitmask", "xor", "bitwise", "bit manipulation")),
        ("Complexity Analysis", ("time complexity", "space complexity", "big-o", "o(n)")),
    ]
    for label, keys in rules:
        if any(k in blob for k in keys):
            return label
    return "General DSA"


def se_topic_family(topic_code: str, module: str, content: str) -> tuple[str, str]:
    t = topic_code.upper()
    mod = module.lower()
    blob = strip_html(content).lower()
    if "SQL_CODING" in t:
        topic = "SQL Coding"
    elif "SQL_MCQ" in t:
        topic = "SQL MCQs"
    elif "PYTHON_CODING" in t:
        topic = "Python Coding (OOPs)"
    elif "CS_FUNDAMENTALS" in t:
        topic = "CS Fundamentals"
    else:
        # infer
        if any(k in blob for k in ("select ", "join", "group by", "sql")):
            topic = "SQL MCQs"
        elif "class " in blob or "polymorphism" in blob or "inheritance" in blob:
            topic = "Python Coding (OOPs)"
        else:
            topic = "CS Fundamentals"

    sub = ""
    if "normalization" in mod or "normal form" in blob:
        sub = "Normalization"
    elif "transaction" in mod or "acid" in blob:
        sub = "Transactions & ACID"
    elif "join" in mod or " join" in blob:
        sub = "Joins"
    elif "aggregat" in mod or "group by" in blob:
        sub = "Aggregations & GROUP BY"
    elif "encapsulation" in mod or "inheritance" in mod:
        sub = "Encapsulation & Inheritance"
    elif "polymorphism" in mod or "abstraction" in mod:
        sub = "Abstraction & Polymorphism"
    elif "network" in mod or "osi" in blob or "tcp" in blob:
        sub = "Computer Networks"
    elif "operating" in mod or "process" in blob and "cpu" in blob:
        sub = "Operating Systems"
    elif "dbms" in mod or "database" in blob:
        sub = "DBMS"
    elif "oops" in mod or "oop" in blob:
        sub = "OOPs"
    return topic, sub


def backend_family(topic_code: str, module: str, extra: str, content: str) -> tuple[str, str]:
    t = topic_code.upper()
    blob = f"{extra} {module} {strip_html(content)}".lower()
    if "DOCKER" in t or "docker" in blob:
        topic = "Docker"
    elif "LINUX" in t or "linux" in blob:
        topic = "Linux"
    elif "GIT" in t or re.search(r"\bgit\b", blob):
        topic = "Git"
    elif "IDE_CODING" in t:
        topic = "Backend IDE Coding"
    elif "NODEJS_CODING" in t or "nodejs coding" in blob:
        topic = "Node.js Coding"
    elif "NODE_MCQ" in t or "express" in blob or "node" in blob:
        topic = "Node.js"
    elif "JS_MCQ" in t or "http" in blob:
        topic = "JavaScript / HTTP"
    elif "SSE" in t:
        topic = "Server-Sent Events"
    else:
        topic = "Backend Fundamentals"

    sub = humanize_code("")  # placeholder
    # Prefer module-derived subtopic
    if module:
        sub = humanize_code(module)
    elif "jwt" in blob:
        sub = "JWT Authentication"
    elif "crud" in blob:
        sub = "CRUD Operations"
    elif "async" in blob or "promise" in blob:
        sub = "Async Processing"
    elif "docker" in blob:
        sub = "Containers"
    else:
        sub = "General"
    return topic, sub


FRONTEND_CONTENT_SUBTOPICS = [
    ("CSS Flexbox", ("flexbox", "justify-content", "align-items", "flex-direction", "flex-wrap")),
    ("CSS Grid", ("grid-template", "grid-column", "display: grid", "css grid")),
    ("CSS Box Model", ("box-sizing", "padding", "margin", "border-box", "content-box")),
    ("CSS Selectors", ("pseudo-class", "nth-child", "specificity", "selector")),
    ("CSS Positioning", ("position:", "z-index", "absolute", "relative", "sticky", "fixed")),
    ("CSS Transitions & Animations", ("transition", "animation", "@keyframes", "transform")),
    ("CSS Units", ("vh", "vw", "rem", "em", "viewport")),
    ("Bootstrap", ("bootstrap", "navbar", "carousel", "col-md", "container-fluid")),
    ("Tailwind CSS", ("tailwind", "bg-gradient", "utility class")),
    ("HTML Semantics", ("semantic", "<header", "<section", "<article", "<nav", "<footer")),
    ("HTML Lists & Tables", ("ordered list", "unordered list", "<table", "<tr", "<td", "list-style")),
    ("HTML Forms & Media", ("<form", "<input", "<img", "src=", "alt=")),
    ("JavaScript Arrays", ("array", ".map(", ".filter(", ".reduce(", "splice", "slice")),
    ("JavaScript Objects", ("object.", "object literal", "key-value", "destructur")),
    ("JavaScript Functions", ("arrow function", "callback", "function(", "hoisting")),
    ("JavaScript Conditionals & Loops", ("if (", "else", "for (", "while (", "switch")),
    ("DOM & Events", ("addeventlistener", "document.", "queryselector", "dom", "onclick")),
    ("Async JavaScript", ("promise", "async", "await", "fetch(", "then(")),
    ("Timers", ("settimeout", "setinterval", "cleartimeout", "clearinterval")),
    ("ES6 Features", ("spread", "rest parameter", "template literal", "let ", "const ")),
    ("React Components", ("functional component", "class component", "jsx", "props")),
    ("React Hooks", ("usestate", "useeffect", "usecontext", "usereducer", "useref", "custom hook")),
    ("React Lists & Keys", ("key={", "keys in react", ".map(")),
    ("React Forms & Events", ("onchange", "onsubmit", "controlled component")),
    ("React Router", ("react-router", "browserrouter", "route path", "useNavigate", "usenavigate")),
    ("State Management", ("redux", "context api", "provider")),
    ("Production & Deployment", ("vercel", "github", "netlify", "ci/cd", "environment variable", "staging")),
]


def infer_frontend_subtopic(content: str, options: str) -> str:
    blob = f"{strip_html(content)} {options}".lower()
    for label, keys in FRONTEND_CONTENT_SUBTOPICS:
        if any(k in blob for k in keys):
            return label
    return "General"


def is_thin_label(label: str) -> bool:
    s = (label or "").strip()
    if not s:
        return True
    low = s.lower()
    if low in ("general", "nan", "none", "task", "concept check", "untitled question"):
        return True
    # Raw stems / code fences are not usable curriculum labels
    if "```" in s or s.endswith("?") or len(s) > 70:
        return True
    if s.lower().startswith(
        ("what ", "how ", "which ", "identify ", "predict ", "select ", "fill in", "given ", "consider ", "analyze ", "determine ", "evaluate ", "if ", "in the ", "in code")
    ):
        return True
    return False


def clean_curriculum_label(label: str, *, allow_long: bool = False) -> str:
    """Humanize TOPIC_/MODULE_/SUB_TOPIC_ tags into Intensive-style names."""
    s = humanize_code(label)
    if not s:
        return ""
    while re.search(r"\s+Coding Analysis\b", s, flags=re.I):
        s = re.sub(r"(\s+Coding Analysis)+$", "", s, flags=re.I).strip()
    s = re.sub(r"\s+Mcqs?$", "", s, flags=re.I).strip()
    s = re.sub(r"\s+Part\s+\d+$", "", s, flags=re.I).strip()
    s = re.sub(r"\s+And\s+", " & ", s).strip()
    # Never treat project / question titles as curriculum labels
    if is_thin_label(s):
        return ""
    if re.search(
        r"\b(Application|Transformer|Processor|Calculator|Finder|Detector|Selector|Toggle|Adder)\b",
        s,
        re.I,
    ):
        return ""
    if not allow_long and len(s) > 56:
        return ""
    return s


def frontend_family(
    topic_code: str,
    sub_code: str,
    module: str,
    unit: str,
    content: str,
    options: str = "",
) -> tuple[str, str, str]:
    """
    Return (assessment_section, Topic, Subtopic) using CSV tags — never question text.

    Same idea as Intensive: Topic / Subtopic are curriculum labels for practice,
    not the coding project title or stem.
    """
    section = FRONTEND_SECTION_FROM_TOPIC.get(topic_code.upper(), "")
    t = topic_code.upper()
    if not section:
        blob = strip_html(content).lower()
        if "react" in blob or "jsx" in blob or "usestate" in blob:
            section = "React MCQs"
        elif "bootstrap" in blob or "flexbox" in blob or "css" in blob or "html" in blob:
            section = "HTML & CSS MCQs"
        elif "production" in blob or "vercel" in blob or "github" in blob:
            section = "Production Ready MCQs"
        elif "promise" in blob or "javascript" in blob or "array" in blob:
            section = "JavaScript MCQs"
        else:
            section = "General"

    if "HTML_CSS" in t or section.startswith("HTML"):
        family = "HTML & CSS"
    elif "PRODUCTION" in t:
        family = "Production Ready"
    elif "REACT" in t or "IDE_CODING" in t:
        family = "React"
    elif "JS_" in t or section.startswith("JavaScript"):
        family = "JavaScript"
    else:
        family = section or "Frontend"

    # Intensive-style: Topic = skill family; Subtopic = CSV/module/unit curriculum tag.
    # Never use project titles or question stems (those break practice matching).
    module_label = clean_curriculum_label(module, allow_long=True)
    unit_label = clean_curriculum_label(unit, allow_long=True)
    sub_label = clean_curriculum_label(sub_code, allow_long=True)

    topic = family
    subtopic = (
        sub_label
        or module_label
        or unit_label
        or infer_frontend_subtopic(content, options)
        or "General"
    )
    if is_thin_label(subtopic):
        subtopic = "General"
    if subtopic.lower() == topic.lower():
        subtopic = module_label or unit_label or "General"
        if subtopic.lower() == topic.lower():
            subtopic = "General"

    return section or family, topic, subtopic


def _assessment_section(competency: str, topic_code: str, content: str) -> str:
    t = topic_code.upper()
    if competency.startswith("Frontend"):
        section = FRONTEND_SECTION_FROM_TOPIC.get(t, "")
        if section:
            return section
        blob = strip_html(content).lower()
        if "react" in blob or "jsx" in blob:
            return "React MCQs"
        if "html" in blob or "css" in blob or "bootstrap" in blob:
            return "HTML & CSS MCQs"
        if "production" in blob or "vercel" in blob:
            return "Production Ready MCQs"
        return "JavaScript MCQs"
    if "DSA" in competency or "Problem Solving" in competency:
        if "PYTHON" in t:
            return "Python Coding"
        if "CODING" in t:
            return "DSA Coding"
        return "DSA MCQs"
    if competency.startswith("Software"):
        if "SQL_CODING" in t:
            return "SQL Coding"
        if "SQL" in t:
            return "SQL MCQs"
        if "PYTHON" in t:
            return "Python Coding (OOPs)"
        return "CS Fundamentals"
    if competency.startswith("Backend"):
        if "DOCKER" in t:
            return "Docker"
        if "LINUX" in t:
            return "Linux"
        if "GIT" in t:
            return "Git"
        if "IDE" in t:
            return "Backend IDE Coding"
        if "NODEJS_CODING" in t:
            return "Node.js Coding"
        return "Node.js"
    return competency


def _family_hint(competency: str, assessment_section: str, topic_code: str) -> str:
    if competency.startswith("Frontend"):
        return assessment_section or topic_code
    if "DSA" in competency or "Problem Solving" in competency:
        return "DSA"
    if competency.startswith("Software"):
        return "Software Engineering"
    if competency.startswith("Backend"):
        return "Backend"
    return competency


def correct_row(competency: str, row: dict) -> dict:
    qid = _s(row.get("Question ID"))
    topic_code = _s(row.get("Question Topic"))
    sub_code = _s(row.get("Question Subtopic"))
    content = _s(row.get("Question Content"))
    options = options_text(_s(row.get("Options Data ") or row.get("Options Data")))
    module = _s(row.get("Module Tag of Question"))
    unit = _s(row.get("Unit Tag of Question"))
    extra = _s(row.get("Extra Tags"))
    short = _s(row.get("Short Text"))

    csv_topic = humanize_code(topic_code) or ""
    csv_sub = humanize_code(sub_code) or ""

    assessment_section = _assessment_section(competency, topic_code, content)
    family = _family_hint(competency, assessment_section, topic_code)
    # Match Intensive-style catalog using content + CSV tags (never question titles)
    topic, subtopic = infer_topic_subtopic(
        f"{content}\n{options}",
        family_hint=family,
        tags=(sub_code, module, unit, extra, topic_code),
    )

    return {
        "question_id": qid,
        "competency": competency,
        "assessment_section": assessment_section,
        "topic": topic,
        "subtopic": subtopic,
        "csv_topic": csv_topic,
        "csv_subtopic": csv_sub,
        "short_text": short[:120],
        "heading": first_heading(content)[:120],
        "corrected": True,
        "needs_review": not bool(csv_sub),
        "source": "catalog_match",
    }


def build() -> dict:
    question_map: dict[str, dict] = {}
    taxonomy: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    section_tax: dict[str, dict[str, dict[str, set[str]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(set))
    )
    stats = {}

    for competency, fname in FILES.items():
        path = QUESTIONS_DIR / fname
        df = pd.read_csv(path)
        # unify options col
        if "Options Data " in df.columns and "Options Data" not in df.columns:
            df["Options Data"] = df["Options Data "]
        n = 0
        reviewed = 0
        for _, row in df.iterrows():
            rec = correct_row(competency, row.to_dict())
            qid = rec["question_id"]
            if not qid:
                continue
            question_map[qid] = rec
            sub_for_tax = rec["subtopic"] if not is_thin_label(rec["subtopic"]) else "General"
            taxonomy[competency][rec["topic"]].add(sub_for_tax)
            if rec["assessment_section"]:
                section_tax[competency][rec["assessment_section"]][rec["topic"]].add(
                    sub_for_tax
                )
            n += 1
            if rec["needs_review"]:
                reviewed += 1
        stats[competency] = {
            "questions": n,
            "topics": len(taxonomy[competency]),
            "flagged_for_review": reviewed,
        }

    taxonomy_out = {
        comp: [
            {"topic": t, "subtopics": sorted(subs)}
            for t, subs in sorted(tax.items(), key=lambda kv: kv[0].lower())
        ]
        for comp, tax in taxonomy.items()
    }
    section_out = {
        comp: {
            section: [
                {"topic": t, "subtopics": sorted(subs)}
                for t, subs in sorted(topics.items(), key=lambda kv: kv[0].lower())
            ]
            for section, topics in sorted(sections.items())
        }
        for comp, sections in section_tax.items()
    }

    return {
        "stats": stats,
        "question_map": question_map,
        "taxonomy": taxonomy_out,
        "taxonomy_by_section": section_out,
    }


def main() -> None:
    data = build()
    out_map = QUESTIONS_DIR / "academy_question_topic_map.json"
    out_tax = QUESTIONS_DIR / "academy_topics_taxonomy.json"
    out_sec = QUESTIONS_DIR / "academy_topics_by_section.json"
    out_md = QUESTIONS_DIR / "academy_topics_CLEAN.md"

    # Store compact question map
    out_map.write_text(
        json.dumps(data["question_map"], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    out_tax.write_text(
        json.dumps({"stats": data["stats"], "taxonomy": data["taxonomy"]}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    out_sec.write_text(
        json.dumps(data["taxonomy_by_section"], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    lines = ["# Academy Offline — Topics & Subtopics (content-verified)", ""]
    lines.append("Built from question CSVs using content + tags; CSV Topic/Subtopic used as hints only.")
    lines.append("")
    for comp, st in data["stats"].items():
        lines.append(
            f"- **{comp}**: {st['questions']} questions, {st['topics']} topics "
            f"({st['flagged_for_review']} needed content/tag correction vs thin CSV labels)"
        )
    lines.append("")
    for comp, sections in data["taxonomy_by_section"].items():
        lines.append(f"## {comp}")
        lines.append("")
        if sections:
            for section, topics in sections.items():
                lines.append(f"### {section}")
                for block in topics:
                    lines.append(f"- **{block['topic']}**")
                    for s in block["subtopics"]:
                        lines.append(f"  - {s}")
                lines.append("")
        else:
            for block in data["taxonomy"][comp]:
                lines.append(f"- **{block['topic']}**")
                for s in block["subtopics"]:
                    lines.append(f"  - {s}")
            lines.append("")
    out_md.write_text("\n".join(lines), encoding="utf-8")

    print("stats", json.dumps(data["stats"], indent=2))
    print("wrote", out_map.name, len(data["question_map"]), "questions")
    print("wrote", out_tax.name)
    print("wrote", out_sec.name)
    print("wrote", out_md.name)


if __name__ == "__main__":
    main()
