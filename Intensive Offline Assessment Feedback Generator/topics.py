"""Map questions to subtopics from TOPIC_SUBTOPIC_TAGS_FINAL.csv only.

Levels: Beginner / Intermediate / Advance / Not Attempted
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from config import CODING, MCQ, SECTION_ORDER, WEB_CODING
from processor import StudentData, _is_correct, section_label as _section_label

CATALOG_PATH = Path(__file__).resolve().parent / "cheatsheets" / "TOPIC_SUBTOPIC_TAGS_FINAL.csv"

# Preferred courses when the same Subtopic name exists in multiple courses
_SECTION_COURSE_PREF = {
    MCQ: ("Programming with Python", "JS Programming"),
    CODING: ("Programming with Python", "JS Programming"),
    WEB_CODING: ("HTML & CSS", "JS Programming"),
}

# Extra keywords → must resolve to a Subtopic that exists in FINAL csv
_EXTRA_KEYWORDS: dict[str, tuple[str, ...]] = {
    # Programming with Python — Basics
    "Print Statements": ("print(", "print statement"),
    "User Input": ("input(", "user input"),
    "Type Checking": ("type(", "isinstance", "type checking"),
    "Constants": ("constant", "uppercase variable"),
    "Order of Instructions": ("order of instructions", "sequential"),
    "Arithmetic Operations": ("arithmetic", "addition", "subtraction", "multiplication", "division"),
    # Python Strings extras
    "String Repetition": ("string repetition", "* ", "repeat string"),
    "String Slicing": ("string slicing", "slicing", "[::"),
    "Negative Indexing": ("negative index", "negative indexing", "[-"),
    "Extended Slicing": ("extended slicing", "step", "[::"),
    "Comparing Strings": ("compare string", "string comparison"),
    "format Method": (".format(", "format method"),
    "f-strings": ("f-string", "f\"", "f'"),
    "Percent Operator Formatting": ("%s", "%d", "% formatting", "percent operator"),
    # Python Loops extras
    "Range Function": ("range(", "range function"),
    "Pass": ("pass", "pass statement"),
    # Lists
    "Lists": ("list", "[]"),
    "List Indexing": ("list indexing", "list index", "list["),
    "List Slicing": ("list slicing",),
    "List Iteration": ("list iteration", "for item in"),
    "Converting to Lists": ("list(", "convert to list"),
    "List Mutability": ("list mutab", "mutable list"),
    "Object Identity": ("is ", "id(", "object identity"),
    "Nested Lists": ("nested list", "2d list", "matrix"),
    "List Methods": ("append(", "extend(", "pop(", "insert(", "list method"),
    "String Split": ("split(", "string split"),
    "String Join": ("join(", "string join"),
    "Reversing Lists and Strings": ("reverse(", "[::-1]", "reversed("),
    # Dictionaries
    "Dictionaries": ("dictionary", "dict ", "{"),
    "Accessing Dictionary Items": ("dict[", ".get(", "dictionary item"),
    "Adding and Modifying Items": ("dict[", "update dictionary", "add key"),
    "Deleting Items": ("del ", "pop(", "popitem"),
    "Dictionary Views": (".keys(", ".values(", ".items(", "dict view"),
    "Dictionary Iteration": ("for key in", "dictionary iteration"),
    "Dictionary Methods": ("dict method", ".get(", ".update("),
    "Copying Dictionaries": ("copy(", "deepcopy", "dict copy"),
    # Python Functions extras
    "Positional Arguments": ("positional argument", "positional"),
    "Keyword Arguments": ("keyword argument", "kwargs="),
    "Default Arguments": ("default argument", "default parameter"),
    "Built-in Functions": ("built-in", "len(", "sum(", "max(", "min(", "sorted("),
    "Mutable vs Immutable Arguments": ("mutable argument", "immutable argument"),
    "Variable-Length Positional Arguments": ("*args", "varargs"),
    "Variable-Length Keyword Arguments": ("**kwargs",),
    "Unpacking Arguments": ("unpack", "*list", "**dict"),
    "Function Call Stack": ("call stack", "stack frame"),
    # Scope and Libraries
    "Namespaces": ("namespace",),
    "Global Variables": ("global ", "global variable"),
    "Local Variables": ("local variable", "local scope"),
    "Math Module": ("import math", "math.", "math module"),
    "Random Module": ("import random", "random.", "random module"),
    "Map": ("map(",),
    "Filter": ("filter(",),
    "Reduce": ("reduce(",),
    # OOP
    "Classes and Objects": ("class ", "object", "__init__"),
    "Instance Attributes": ("self.", "instance attribute"),
    "Class Attributes": ("class attribute", "class var"),
    "Instance Methods": ("instance method", "self"),
    "Class Methods": ("classmethod", "@classmethod"),
    "Static Methods": ("staticmethod", "@staticmethod"),
    "Abstract Classes": ("abstractmethod", "abc", "abstract class"),
    "Abstract Methods": ("abstractmethod", "abstract method"),
    "Operator Overloading": ("__add__", "__str__", "operator overloading"),
    "Method Overriding": ("override", "method overriding"),
    "Method Overloading": ("method overloading",),
    "Class Polymorphism": ("polymorphism",),
    # Errors / Date / Files / Tkinter
    "Raising Exceptions": ("raise ", "raising exception"),
    "Handling Exceptions": ("try:", "except", "exception"),
    "Handling Multiple Exceptions": ("except (", "multiple exception"),
    "Date Class": ("date(", "from datetime import date"),
    "Time Class": ("time(", "from datetime import time"),
    "Datetime Class": ("datetime(", "datetime.now"),
    "Formatting Datetime": ("strftime", "format datetime"),
    "Parsing Datetime": ("strptime", "parse datetime"),
    "Timedelta": ("timedelta",),
    "Absolute Path": ("abspath", "absolute path", "os.path"),
    "Relative Path": ("relative path", "relpath"),
    "Creating Directories": ("makedirs", "mkdir", "os.mkdir"),
    "Renaming and Moving Files": ("os.rename", "shutil.move", "rename"),
    "Listing Directory Contents": ("listdir", "os.listdir", "scandir"),
    "Copying Directories": ("copytree", "shutil.copy"),
    "Deleting Directories": ("rmtree", "os.rmdir", "unlink"),
    "Tkinter Widgets": ("tkinter", "tk.", "widget"),
    "Widget Properties": ("config(", "configure(", "widget property"),
    "Tkinter Events": ("bind(", "tkinter event"),
    "Menu Bar": ("menu", "menubar"),
    # JS Programming — Basics
    "Console Output": ("console.log", "console output"),
    "Variables": ("variable", "let ", "const ", "var "),
    "Declaring Variables": ("declare", "declaring variable"),
    "Data Types": ("data type", "datatype", "primitive"),
    "typeof Operator": ("typeof",),
    "Dialog Boxes": ("alert(", "prompt(", "confirm(", "dialog"),
    "Comments": ("//", "/*", "comment"),
    # Type Conversion
    "Implicit Type Conversion": ("implicit", "coercion"),
    "Explicit Type Conversion": ("explicit", "type casting", "number(", "string(", "boolean("),
    "String to Number Conversion": ("string to number", "parseint", "parsefloat", "number(", "int(", "float("),
    "Number to String Conversion": ("number to string", "tostring", "string(", "str("),
    "Boolean Conversion": ("boolean(", "bool(", "boolean conversion"),
    "Truthy and Falsy Values": ("truthy", "falsy"),
    # Operators
    "Arithmetic Operators": ("arithmetic", "+", "-", "*", "/"),
    "Order of Operations": ("precedence", "order of operations", "pemdas"),
    "Modulus Operator": ("modulus", "% ", "modulo"),
    "Exponentiation Operator": ("exponent", "**", "math.pow"),
    "Increment and Decrement Operators": ("increment", "decrement", "++", "--"),
    "Relational Operators": ("relational", "==", "!=", ">=", "<="),
    "Loose vs Strict Equality": ("===", "!==", "strict equality", "loose equality"),
    "Logical Operators": ("logical", "&&", "||", "!", " and ", " or "),
    # Conditionals
    "If Else": ("if else", "if-else", "else {", "if (", "else:"),
    "Else If": ("else if", "elseif", "elif"),
    "Nested Conditionals": ("nested if", "nested conditional"),
    "Ternary Operator": ("ternary", "? :", "?"),
    "Switch Statement": ("switch", "case "),
    # Strings
    "String Concatenation": ("concatenation", "concat", "+="),
    "Template Literals": ("template literal", "`", "${"),
    "String Indexing": ("string indexing", "string index", "charat"),
    "String Length": ("string length", ".length", "len("),
    "String Methods": ("string method", "touppercase", "tolowercase", "trim(", "split(", "includes(", "upper(", "lower(", "strip("),
    # Loops
    "While Loop": ("while loop", "while (", "while(", "while "),
    "Do-While Loop": ("do while", "do-while", "do {"),
    "For Loop": ("for loop", "for (", "for i", "for(", "for "),
    "Nested Loops": ("nested loop", "nested for", "nested for loop", "nested while"),
    "for...of Loop": ("for...of", "for of", "for (const", "for (let"),
    "Break": ("break;", "break statement", "break"),
    "Continue": ("continue;", "continue statement", "continue"),
    # Functions
    "Functions": ("function", "def "),
    "Function Arguments": ("parameter", "argument"),
    "Return Values": ("return ",),
    "Function Expression": ("function expression", "const fn = function", "= function"),
    "Default Parameters": ("default parameter", "default argument"),
    "Callback Functions": ("callback",),
    "Arrow Functions": ("arrow function", "=>"),
    "Scope": ("scope", "lexical scope"),
    "Hoisting": ("hoisting", "hoist"),
    "Recursion": ("recursion", "recursive"),
    "Closures": ("closure",),
    # Arrays
    "Arrays": ("array", "[]"),
    "Array Indexing": ("array index", "array indexing"),
    "Mutability": ("mutable", "immutable", "mutability"),
    "Array Methods": ("array method", "push(", "pop(", "shift(", "unshift(", "splice("),
    "map": (".map(", " array map"),
    "filter": (".filter(", " array filter"),
    "reduce": (".reduce(", " array reduce"),
    "forEach": (".foreach", "foreach("),
    "Arrays of Objects": ("array of object", "objects in array"),
    # Objects
    "Objects": ("object", "{"),
    "Accessing Object Properties": ("object property", "dot notation", "bracket notation"),
    "Object Destructuring": ("object destructur", "destructuring"),
    "Object Methods": ("object method", "object.keys", "object.values", "object.entries"),
    "Object Iteration": ("for...in", "object iteration"),
    # Modern JS
    "Spread Operator": ("spread", "..."),
    "Rest Parameter": ("rest parameter", "rest operator"),
    "Array Destructuring": ("array destructur",),
    "Factory Functions": ("factory function",),
    "Constructor Functions": ("constructor function", "new "),
    "this Keyword": ("this.", "this keyword"),
    "JS Classes": ("class ", "js class", "extends"),
    # DOM
    "DOM Selection": ("getelementbyid", "queryselector", "dom selection", "getelementsby"),
    "DOM Properties": ("textcontent", "innerhtml", "dom property", "classlist"),
    "DOM Manipulation": ("createelement", "appendchild", "dom manipulation", "removechild"),
    "Event Listeners": ("addeventlistener", "onclick", "event listener"),
    "Keyboard Events": ("keydown", "keyup", "keypress"),
    "Event Object": ("event object", "event.target", "event.preventdefault"),
    # Async
    "Synchronous vs Asynchronous Code": ("synchronous", "asynchronous", "async code"),
    "Schedulers": ("settimeout", "setinterval", "scheduler"),
    "Promises": ("promise", ".then(", ".catch("),
    "Creating Promises": ("new promise", "creating promise"),
    "Promise Chaining": ("promise chain", ".then("),
    "Async Await": ("async", "await"),
    "Try Catch Error Handling": ("try {", "catch (", "try catch", "throw "),
    # HTTP & Fetch
    "URL": ("url", "endpoint"),
    "HTTP": ("http", "https", "status code"),
    "Fetch API": ("fetch(", "fetch api"),
    "HTTP Request Methods": ("get ", "post ", "put ", "delete ", "request method", "http method"),
    "HTTP Response Object": ("response.", "response.json", "response object"),
    # Forms
    "HTML Forms": ("<form", "html form"),
    "Form Events": ("submit", "onchange", "form event", "onsubmit"),
    "preventDefault": ("preventdefault", "prevent default"),
    "Select Element": ("<select", "select element"),
    "Radio Buttons": ("radio", "type=\"radio\""),
    # Performance / Modules
    "Debouncing": ("debounce", "debouncing"),
    "Throttling": ("throttle", "throttling"),
    "CommonJS Modules": ("require(", "module.exports", "commonjs"),
    "ES6 Modules": ("import ", "export ", "es6 module"),
    # HTML & CSS — HTML Basics
    "HTML Document Structure": ("doctype", "<html", "<head", "<body"),
    "Heading Element": ("<h1", "<h2", "<h3", "heading"),
    "Paragraph Element": ("<p>", "paragraph"),
    "Button Element": ("<button", "button"),
    "Container Element": ("<div", "container"),
    "Image Element": ("<img", "image"),
    "Void Elements": ("void element", "self-closing", "br>", "hr>"),
    "Span Element": ("<span", "span"),
    "Block-level Elements": ("block-level", "block element"),
    "Inline Elements": ("inline element", "inline-level"),
    "Unordered List": ("<ul", "unordered list"),
    "Ordered List": ("<ol", "ordered list"),
    "Anchor Element": ("href", "<a ", "anchor", "hyperlink"),
    "Same Page Navigation": ("#id", "same page", "fragment"),
    "Image as Link": ("image as link", "<a ><img"),
    "Video Element": ("<video", "video"),
    "Audio Element": ("<audio", "audio"),
    "Semantic Elements": ("semantic", "<header", "<nav", "<main", "<article", "<section", "<footer"),
    "HTML5 New Elements": ("html5", "<figure", "<figcaption", "<aside"),
    # CSS Basics
    "CSS Syntax": ("css syntax", "selector {"),
    "Text Align": ("text-align",),
    "Text Color": ("color:", "text color"),
    "Text Decorations": ("text-decoration",),
    "Font Family": ("font-family",),
    "Font Size": ("font-size",),
    "Font Style": ("font-style", "italic"),
    "Font Weight": ("font-weight", "bold"),
    "Hex Color Codes": ("#", "hex color", "hex code"),
    "Background Color": ("background-color",),
    "Background Image": ("background-image", "url("),
    "Background Size": ("background-size", "cover", "contain"),
    "Linear Gradients": ("linear-gradient",),
    "Radial Gradients": ("radial-gradient",),
    # Box Model
    "Height": ("height:",),
    "Width": ("width:",),
    "Viewport Units": ("vh", "vw", "vmin", "vmax"),
    "Percentage Units": ("percentage", "%"),
    "Border Width": ("border-width", "border:"),
    "Border Radius": ("border-radius",),
    "Border Color": ("border-color",),
    "Border Style": ("border-style", "solid", "dashed"),
    "Padding": ("padding",),
    "Padding Variants": ("padding-top", "padding-left", "padding-right", "padding-bottom"),
    "Margin": ("margin",),
    "Margin Variants": ("margin-top", "margin-left", "margin-right", "margin-bottom"),
    "Margin Auto": ("margin: auto", "margin auto"),
    # Selectors / Specificity
    "Class Selector": (".class", "class selector", "class="),
    "ID Selector": ("#id", "id selector", "id="),
    "Type Selector": ("type selector", "element selector"),
    "Universal Selector": ("*", "universal selector"),
    "CSS Inheritance": ("inheritance", "inherit"),
    "CSS Specificity": ("specificity",),
    "Inline Styles": ("style=", "inline style"),
    "CSS Cascade": ("cascade",),
    "!important": ("!important",),
    # Sizing
    "Intrinsic Size": ("intrinsic",),
    "Extrinsic Size": ("extrinsic",),
    "Overflow": ("overflow",),
    "Min Size": ("min-width", "min-height"),
    "Max Size": ("max-width", "max-height"),
    "Box Sizing": ("box-sizing", "border-box"),
    # Flexbox
    "Flex Container": ("display: flex", "display:flex", "flex container", "flexbox"),
    "Flex Direction": ("flex-direction",),
    "Justify Content": ("justify-content",),
    "Align Items": ("align-items",),
    "Flex Wrap": ("flex-wrap",),
    "Align Self": ("align-self",),
    "Order": ("order:", "flex order"),
    "Flex Grow": ("flex-grow",),
    "Flex Shrink": ("flex-shrink",),
    # Media / Grid / Position
    "Media Queries": ("@media", "media query"),
    "Media Query Logical Operators": ("only screen", "media and"),
    "Grid Template Columns": ("grid-template-columns", "display: grid"),
    "Grid Template Rows": ("grid-template-rows",),
    "Grid Gap": ("grid-gap", "gap:", "row-gap", "column-gap"),
    "Fractional Unit": ("fr ", "1fr", "fr)"),
    "repeat Function": ("repeat(",),
    "Grid Content Alignment": ("justify-content", "align-content", "place-content"),
    "Grid Items Alignment": ("justify-items", "align-items", "place-items"),
    "Grid Self Alignment": ("justify-self", "align-self", "place-self"),
    "Static Position": ("position: static",),
    "Relative Position": ("position: relative",),
    "Fixed Position": ("position: fixed",),
    "Absolute Position": ("position: absolute",),
    # Tailwind
    "Tailwind Utility Classes": ("tailwind", "tw-"),
    "Tailwind Theme Configuration": ("tailwind.config", "theme"),
    "Tailwind Grid Utilities": ("grid-cols",),
    "Tailwind Responsive Utilities": ("sm:", "md:", "lg:", "xl:"),
}


@dataclass(frozen=True)
class CatalogEntry:
    course: str
    topic: str
    subtopic: str


@lru_cache(maxsize=1)
def load_catalog() -> tuple[CatalogEntry, ...]:
    if not CATALOG_PATH.is_file():
        raise FileNotFoundError(f"Missing subtopic catalog: {CATALOG_PATH}")
    rows: list[CatalogEntry] = []
    with CATALOG_PATH.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            course = (row.get("Course") or "").strip()
            topic = (row.get("Topic") or "").strip()
            subtopic = (row.get("Subtopic") or "").strip()
            if course and topic and subtopic:
                rows.append(CatalogEntry(course, topic, subtopic))
    if not rows:
        raise ValueError(f"Empty subtopic catalog: {CATALOG_PATH}")
    return tuple(rows)


def all_subtopics() -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for e in load_catalog():
        if e.subtopic.lower() in seen:
            continue
        seen.add(e.subtopic.lower())
        out.append(e.subtopic)
    return out


def resolve_catalog(
    subtopic: str,
    preferred_courses: tuple[str, ...] = (),
) -> CatalogEntry:
    """Resolve Subtopic → catalog row, preferring courses for the assessment section."""
    key = (subtopic or "").lower()
    matches = [e for e in load_catalog() if e.subtopic.lower() == key]
    if not matches:
        return load_catalog()[0]
    for course in preferred_courses:
        for e in matches:
            if e.course == course:
                return e
    return matches[0]


def section_label(section_key: str) -> str:
    return _section_label(section_key)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower())


def _strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", text).strip()


def _subtopic_allowed(name: str) -> bool:
    allowed = {e.subtopic.lower() for e in load_catalog()}
    return name.lower() in allowed


def _match_entry(
    question_content: str,
    preferred_courses: tuple[str, ...] = (),
) -> CatalogEntry | None:
    """Pick the best FINAL-catalog entry for this question content."""
    text = _norm(_strip_html(question_content))
    catalog = load_catalog()
    best: CatalogEntry | None = None
    best_score = 0
    for entry in catalog:
        score = 0
        sub = entry.subtopic
        sub_l = sub.lower()
        if sub_l in text:
            score += 20 + len(sub_l)
        # Prefer Nested Loops over plain For/While when "nested" is present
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
                # Longer / more specific keywords win (e.g. linear-gradient > background)
                score += 8 + len(kw_l)
        # Prefer course matching the assessment section when names overlap
        if preferred_courses and entry.course in preferred_courses:
            score += 15 - preferred_courses.index(entry.course)
        if score > best_score:
            best_score = score
            best = entry
    if best_score >= 4:
        return best
    return None


# Defaults when a section has no questions / no match — must exist in FINAL csv
_SECTION_DEFAULTS = {
    MCQ: ["Variables", "Data Types", "For Loop", "While Loop", "String Methods", "Lists"],
    CODING: ["For Loop", "While Loop", "Nested Loops", "List Indexing", "Functions", "Recursion"],
    WEB_CODING: [
        "Anchor Element",
        "Text Color",
        "Padding",
        "Margin",
        "Flex Container",
        "Justify Content",
        "Linear Gradients",
        "DOM Selection",
        "Event Listeners",
        "Fetch API",
    ],
}


def infer_topic(question_content: str, section_key: str) -> tuple[str, str, str]:
    """Return (assessment_section_label, FINAL Topic, FINAL Subtopic)."""
    label = section_label(section_key)
    preferred = _SECTION_COURSE_PREF.get(section_key, ())
    matched = _match_entry(question_content, preferred)
    if matched:
        return label, matched.topic, matched.subtopic
    for cand in _SECTION_DEFAULTS.get(section_key, ["Variables"]):
        if _subtopic_allowed(cand):
            entry = resolve_catalog(cand, preferred)
            return label, entry.topic, entry.subtopic
    entry = resolve_catalog("Variables", preferred) if preferred else load_catalog()[0]
    return label, entry.topic, entry.subtopic


@dataclass
class TopicStat:
    section: str
    topic: str  # FINAL Topic
    subtopic: str  # FINAL Subtopic
    correct: int = 0
    incorrect: int = 0
    unknown: int = 0
    attempted: int = 0
    total: int = 0

    @property
    def topic_area(self) -> str:
        """Backward-compatible display: Topic › Subtopic."""
        return f"{self.topic} › {self.subtopic}"

    @property
    def level(self) -> str:
        """Beginner / Intermediate / Advance / Not Attempted."""
        if self.total == 0:
            return "Not Attempted"
        answered = self.correct + self.incorrect
        if answered == 0:
            if self.attempted:
                return "Beginner"
            return "Not Attempted"
        rate = self.correct / answered
        if rate >= 0.75:
            return "Advance"
        if rate >= 0.45:
            return "Intermediate"
        return "Beginner"


def build_topic_stats(student: StudentData) -> list[dict]:
    buckets: dict[tuple[str, str, str], TopicStat] = {}

    def get(section: str, topic: str, subtopic: str) -> TopicStat:
        key = (section, topic, subtopic)
        if key not in buckets:
            buckets[key] = TopicStat(section=section, topic=topic, subtopic=subtopic)
        return buckets[key]

    def ensure_default(
        section_key: str,
        section_label_name: str,
        subtopic_name: str,
    ) -> TopicStat:
        preferred = _SECTION_COURSE_PREF.get(section_key, ())
        entry = resolve_catalog(subtopic_name, preferred)
        return get(section_label_name, entry.topic, entry.subtopic)

    for section_key, sec in student.sections.items():
        label = section_label(section_key)
        questions = sec.questions if sec else []
        if not questions:
            for sub in _SECTION_DEFAULTS.get(section_key, ["Variables"]):
                if _subtopic_allowed(sub):
                    st = ensure_default(section_key, label, sub)
                    st.total = max(st.total, 1)
            continue

        for q in questions:
            section, topic, subtopic = infer_topic(q.question_content, section_key)
            st = get(section, topic, subtopic)
            st.total += 1
            verdict = _is_correct(q)
            if verdict is True:
                st.correct += 1
                st.attempted += 1
            elif verdict is False:
                st.incorrect += 1
                st.attempted += 1
            else:
                st.unknown += 1
                if q.question_user_score is not None and q.question_user_score > 0:
                    st.attempted += 1

    for section_key in SECTION_ORDER:
        label = section_label(section_key)
        if any(s.section == label for s in buckets.values()):
            continue
        for sub in _SECTION_DEFAULTS.get(section_key, ["Variables"]):
            if _subtopic_allowed(sub):
                ensure_default(section_key, label, sub).total = 1

    rows = [
        {
            "section": s.section,
            "topic": s.topic,
            "subtopic": s.subtopic,
            "topic_area": s.topic_area,
            "level": s.level,
        }
        for s in buckets.values()
    ]
    order = {"MCQs": 0, "Coding": 1, "Web Coding": 2}
    rows.sort(key=lambda r: (order.get(r["section"], 9), r["topic"], r["subtopic"]))
    return rows
