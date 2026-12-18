"""Map EDGE questions to Topic › Subtopic (Intensive-style curriculum labels)."""

from __future__ import annotations

import re
from dataclasses import dataclass

# (display_section, Topic, Subtopic, keywords) — first match wins; order matters
TOPIC_RULES: list[tuple[str, str, str, tuple[str, ...]]] = [
    # OS
    ("CS Fundamentals", "Operating Systems", "Memory Management", ("memory management", "paging", "segmentation", "page replacement", "virtual memory", "tlb")),
    ("CS Fundamentals", "Operating Systems", "Deadlocks", ("deadlock", "banker's algorithm", "circular wait")),
    ("CS Fundamentals", "Operating Systems", "CPU Scheduling", ("cpu scheduling", "round robin", "fcfs", "sjf", "priority scheduling", "multilevel queue")),
    ("CS Fundamentals", "Operating Systems", "File Systems", ("file system", "inode", "directory structure")),
    ("CS Fundamentals", "Operating Systems", "Process Synchronization", ("synchronization", "semaphore", "mutex", "critical section", "monitor ")),
    ("CS Fundamentals", "Operating Systems", "Processes and Threads", ("process", "thread", "pcb", "context switch", "multiprocessing")),
    ("CS Fundamentals", "Operating Systems", "Inter-Process Communication", ("ipc", "inter-process", "interprocess", "shared memory", "message passing", "pipe")),
    ("CS Fundamentals", "Operating Systems", "Distributed Systems", ("distributed system", "distributed computing")),
    ("CS Fundamentals", "Operating Systems", "System Calls", ("system call", "syscall")),
    ("CS Fundamentals", "Operating Systems", "Operating Systems Basics", ("operating system", "os ", "kernel")),
    # OOPS
    ("CS Fundamentals", "OOPs", "Polymorphism", ("polymorphism", "runtime polymorphism", "vptr", "vtable", "virtual function")),
    ("CS Fundamentals", "OOPs", "Encapsulation", ("encapsulation", "data hiding")),
    ("CS Fundamentals", "OOPs", "Inheritance", ("inheritance", "extends", "base class", "derived class")),
    ("CS Fundamentals", "OOPs", "Abstraction", ("abstraction", "abstract class", "abstract method")),
    ("CS Fundamentals", "OOPs", "Object Composition", ("composition", "aggregation", "has-a")),
    ("CS Fundamentals", "OOPs", "Operator Overloading", ("operator overloading",)),
    ("CS Fundamentals", "OOPs", "SOLID Design Principles", ("solid", "single responsibility", "open/closed", "liskov", "dependency inversion")),
    ("CS Fundamentals", "OOPs", "Exception Handling", ("exception", "try-catch", "throw")),
    ("CS Fundamentals", "OOPs", "Interfaces and Contracts", ("interface", "implements")),
    ("CS Fundamentals", "OOPs", "General OOP Concepts", ("oop", "object oriented", "class and object", "constructor", "destructor")),
    # Computer Networks
    ("CS Fundamentals", "Computer Networks", "Network Layer", ("network layer", "ip address", "ipv4", "ipv6", "routing table")),
    ("CS Fundamentals", "Computer Networks", "Transport Layer", ("transport layer", "tcp", "udp", "port number")),
    ("CS Fundamentals", "Computer Networks", "Application Layer", ("application layer", "http", "ftp", "dns", "smtp")),
    ("CS Fundamentals", "Computer Networks", "Data Link Layer", ("data link", "mac address", "framing", "crc")),
    ("CS Fundamentals", "Computer Networks", "Routing Protocols", ("routing protocol", "ospf", "bgp", "rip ")),
    ("CS Fundamentals", "Computer Networks", "Physical Layer", ("physical layer", "modulation", "multiplexing")),
    ("CS Fundamentals", "Computer Networks", "Quality of Service (QoS)", ("qos", "quality of service")),
    ("CS Fundamentals", "Computer Networks", "Network Security", ("network security", "firewall", "encryption", "ssl", "tls")),
    ("CS Fundamentals", "Computer Networks", "Network Topologies", ("topology", "star topology", "mesh topology", "bus topology")),
    ("CS Fundamentals", "Computer Networks", "Presentation Layer", ("presentation layer",)),
    ("CS Fundamentals", "Computer Networks", "OSI Model", ("computer network", "osi", "osi model")),
    # DBMS theory → CS Fundamentals
    ("CS Fundamentals", "DBMS", "Transactions", ("transaction", "acid", "commit", "rollback", "isolation level")),
    ("CS Fundamentals", "DBMS", "Normalization", ("normalization", "1nf", "2nf", "3nf", "bcnf", "normal form")),
    ("CS Fundamentals", "DBMS", "Keys", ("primary key", "foreign key", "candidate key", "super key")),
    ("CS Fundamentals", "DBMS", "Recovery", ("recovery", "log-based", "checkpoint")),
    ("CS Fundamentals", "DBMS", "Indexing", ("index", "b+ tree", "b-tree", "indexing")),
    ("CS Fundamentals", "DBMS", "Constraints", ("constraint", "referential integrity", "check constraint")),
    ("CS Fundamentals", "DBMS", "Relational Algebra", ("relational algebra", "projection", "selection", "cartesian")),
    ("CS Fundamentals", "DBMS", "ER Modeling", ("er model", "entity relationship", "entity-relationship", "cardinality")),
    ("CS Fundamentals", "DBMS", "Stored Procedures", ("stored procedure", "trigger", "function in sql")),
    ("CS Fundamentals", "DBMS", "Database Management Systems", ("dbms", "database")),
    # DSA MCQ-style topics (when present in MCQ content)
    ("CS Fundamentals", "DSA Concepts", "Heaps", ("heap", "priority queue", "min-heap", "max-heap")),
    ("CS Fundamentals", "DSA Concepts", "Bit Manipulation", ("bit manipulation", "bitwise", "xor", "bitmask")),
    ("CS Fundamentals", "DSA Concepts", "Arrays and Strings", ("array", "string", "substring", "palindrome")),
    ("CS Fundamentals", "DSA Concepts", "Linked Lists", ("linked list", "singly linked", "doubly linked")),
    ("CS Fundamentals", "DSA Concepts", "Graphs", ("graph", "bfs", "dfs", "adjacency", "shortest path", "dijkstra")),
    ("CS Fundamentals", "DSA Concepts", "Binary Search", ("binary search", "lower bound", "upper bound")),
    ("CS Fundamentals", "DSA Concepts", "Complexity Analysis", ("time complexity", "space complexity", "big-o", "o(n)")),
    ("CS Fundamentals", "DSA Concepts", "Recursion and Backtracking", ("recursion", "backtracking", "recursive")),
    ("CS Fundamentals", "DSA Concepts", "Trees", ("binary tree", "bst", "avl", "tree traversal", "inorder")),
    ("CS Fundamentals", "DSA Concepts", "Hashing", ("hash", "hashmap", "hashtable", "collision")),
    # DSA Coding
    ("DSA Coding", "Greedy", "Greedy Algorithms", ("greedy",)),
    ("DSA Coding", "Graphs", "Graph Traversal", ("graph", "bfs", "dfs", "traversal")),
    ("DSA Coding", "Dynamic Programming", "Memoization and Tabulation", ("dynamic programming", "dp ", "memoization", "tabulation")),
    ("DSA Coding", "Arrays and Strings", "Arrays, Strings and Hashing", ("array", "string", "hash")),
    ("DSA Coding", "Searching and Sorting", "Binary Search and Sorting", ("sort", "search", "binary search")),
    ("DSA Coding", "Recursion", "Recursion and Backtracking", ("recursion", "backtrack")),
    ("DSA Coding", "Trees and Heaps", "Tree and Heap Problems", ("tree", "heap")),
    ("DSA Coding", "Problem Solving", "Edge Cases and Complexity", ("edge case", "complexity", "constraint")),
    ("DSA Coding", "Problem Solving", "Problem Solving Approach", ("approach", "algorithm")),
    # SQL
    ("SQL", "SQL Queries", "Basic SQL Queries", ("select", "from ", "basic query")),
    ("SQL", "SQL Queries", "Filtering and Sorting Data", ("where ", "order by", "filter", "sort")),
    ("SQL", "SQL Queries", "Joins across tables", ("join", "inner join", "left join")),
    ("SQL", "SQL Queries", "Grouping and Aggregation", ("group by", "aggregate", "count(", "sum(", "avg(")),
    ("SQL", "SQL Queries", "Subqueries and CTEs", ("subquery", "cte", "with ")),
    ("SQL", "SQL Queries", "Window Functions and Ranking", ("window", "over (", "rank(", "dense_rank")),
    ("SQL", "SQL Basics", "SQL Syntax and Commands", ("sql", "syntax")),
    ("SQL", "SQL Basics", "Data Manipulation Language", ("insert", "update", "delete", "dml")),
]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower())


def infer_topic(question_content: str, section_hint: str | None = None) -> tuple[str, str, str]:
    """Return (display_section, Topic, Subtopic)."""
    text = _norm(question_content)
    for section, topic, subtopic, keys in TOPIC_RULES:
        if section_hint and section != section_hint:
            if not (
                (section_hint == "CS Fundamentals" and section == "CS Fundamentals")
                or (section_hint == "SQL" and section == "SQL")
                or (section_hint == "DSA Coding" and section == "DSA Coding")
            ):
                continue
        if any(k in text for k in keys):
            return section, topic, subtopic

    for section, topic, subtopic, keys in TOPIC_RULES:
        if any(k in text for k in keys):
            return section, topic, subtopic

    if section_hint == "DSA Coding":
        return "DSA Coding", "Problem Solving", "Problem Solving Approach"
    if section_hint == "SQL":
        return "SQL", "SQL Queries", "Basic SQL Queries"
    return "CS Fundamentals", "CS Fundamentals", "Core CS Concepts"


def section_hint_for_internal(section_key: str) -> str:
    from config import CS_MCQ, DSA_CODING, SQL_CODING, SQL_MCQ

    if section_key == DSA_CODING:
        return "DSA Coding"
    if section_key in (SQL_CODING, SQL_MCQ):
        return "SQL"
    if section_key == CS_MCQ:
        return "CS Fundamentals"
    return "CS Fundamentals"


@dataclass
class TopicStat:
    section: str
    topic: str
    subtopic: str
    correct: int = 0
    incorrect: int = 0
    unanswered: int = 0
    coding_attempted: int = 0
    coding_total: int = 0

    @property
    def topic_area(self) -> str:
        return f"{self.topic} › {self.subtopic}"

    @property
    def level(self) -> str:
        """Beginner / Intermediate / Advance / Not Attempted."""
        if self.coding_total:
            if self.coding_attempted == 0:
                return "Not Attempted"
            ratio = self.coding_attempted / self.coding_total
            if ratio >= 0.75:
                return "Advance"
            if ratio >= 0.4:
                return "Intermediate"
            return "Beginner"
        total = self.correct + self.incorrect + self.unanswered
        if total == 0:
            return "Not Attempted"
        if self.correct + self.incorrect == 0:
            return "Not Attempted"
        rate = self.correct / max(self.correct + self.incorrect, 1)
        if self.unanswered and self.correct + self.incorrect == 0:
            return "Not Attempted"
        if rate >= 0.75 and self.incorrect <= 1:
            return "Advance"
        if rate >= 0.45:
            return "Intermediate"
        return "Beginner"


def build_topic_stats(student) -> list[dict]:
    """Deterministic Topic › Subtopic rows from question content + evaluation."""
    from config import CS_MCQ, DSA_CODING, SQL_CODING, SQL_MCQ

    buckets: dict[tuple[str, str, str], TopicStat] = {}

    def get_stat(section: str, topic: str, subtopic: str) -> TopicStat:
        key = (section, topic, subtopic)
        if key not in buckets:
            buckets[key] = TopicStat(section=section, topic=topic, subtopic=subtopic)
        return buckets[key]

    for section_key, sec in student.sections.items():
        hint = section_hint_for_internal(section_key)
        for q in sec.questions:
            section, topic, subtopic = infer_topic(q.question_content, hint)
            if section_key == DSA_CODING:
                section = "DSA Coding"
            elif section_key == SQL_CODING:
                section = "SQL"
            elif section_key == SQL_MCQ:
                section = "SQL"
            elif section_key == CS_MCQ:
                section = "CS Fundamentals"

            st = get_stat(section, topic, subtopic)
            if section_key in (DSA_CODING, SQL_CODING):
                st.coding_total += 1
                if (q.code_content or "").strip() and (q.code_content or "").strip().lower() not in (
                    "none",
                    "null",
                ):
                    st.coding_attempted += 1
            else:
                result = (q.evaluation_result or "").strip().upper()
                options = (q.response_options or "").strip()
                if result in ("CORRECT", "TRUE", "RIGHT"):
                    st.correct += 1
                elif result in ("INCORRECT", "FALSE", "WRONG"):
                    st.incorrect += 1
                elif not options or options.lower() in ("none", "[]", "null"):
                    st.unanswered += 1
                else:
                    st.unanswered += 1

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
    order = {"DSA Coding": 0, "SQL": 1, "CS Fundamentals": 2}
    rows.sort(key=lambda r: (order.get(r["section"], 9), r["topic"], r["subtopic"]))
    return rows


def mcq_correct_count(questions) -> int:
    n = 0
    for q in questions:
        if (q.evaluation_result or "").strip().upper() in ("CORRECT", "TRUE", "RIGHT"):
            n += 1
    return n
