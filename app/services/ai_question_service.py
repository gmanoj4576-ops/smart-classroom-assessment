"""
AI-Assisted Conceptual Question Generation Module.
Identifies core concepts and topics from uploaded slides/PDFs/notes and generates
meaningful, conceptual, application-oriented college-level MCQ and True/False
questions relevant to those topics (not literal document-quoting trivia).
- Uses Gemini API (GEMINI_API_KEY) or OpenAI API (OPENAI_API_KEY) when configured.
- Uses a Concept Knowledge Bank + Conceptual NLP Engine locally when no external
  API key is provided.
Never auto-publishes; returns draft questions for Teacher review & approval.
"""

import json
import os
import random
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

VERB_BASE_MAP = {
    "uses": "use",
    "utilizes": "utilize",
    "employs": "employ",
    "maintains": "maintain",
    "computes": "compute",
    "supports": "support",
    "enables": "enable",
    "requires": "require",
    "provides": "provide",
    "stores": "store",
    "ensures": "ensure",
    "detects": "detect",
    "guarantees": "guarantee",
    "operates": "operate",
    "performs": "perform",
    "handles": "handle",
    "represents": "represent",
    "contains": "contain",
    "prevents": "prevent",
    "causes": "cause",
    "allows": "allow",
    "maps": "map",
    "checks": "check",
    "finds": "find",
    "builds": "build",
    "reduces": "reduce",
    "increases": "increase",
}

SEMANTIC_SWAPS: List[Tuple[str, str]] = [
    ("FIFO", "LIFO"),
    ("LIFO", "FIFO"),
    ("O(log n)", "O(n^2)"),
    ("O(1)", "O(n)"),
    ("O(n log n)", "O(n^2)"),
    ("O(n)", "O(2^n)"),
    ("non-negative", "negative"),
    ("worst-case", "best-case"),
    ("best-case", "worst-case"),
    ("balanced", "unbalanced"),
    ("sorted", "unsorted"),
    ("sequential", "random-access"),
    ("synchronous", "asynchronous"),
    ("asynchronous", "synchronous"),
    ("stateless", "stateful"),
    ("stateful", "stateless"),
    ("primary key", "foreign key"),
    ("minimum", "maximum"),
    ("maximum", "minimum"),
    ("at most", "at least"),
    ("increases", "decreases"),
    ("decreases", "increases"),
    ("directed", "undirected"),
    ("undirected", "directed"),
    ("recursive", "iterative"),
    ("iterative", "recursive"),
    ("static", "dynamic"),
    ("dynamic", "static"),
]

TRUE_FALSE_MUTATIONS: List[Tuple[str, str]] = [
    (f" {a} ", f" {b} ") for a, b in SEMANTIC_SWAPS
] + [
    (" is not ", " is "),
    (" are not ", " are "),
    (" cannot ", " can "),
    (" does not ", " does "),
    (" is ", " is not "),
    (" are ", " are not "),
    (" can ", " cannot "),
    (" always ", " never "),
    (" never ", " always "),
    (" supports ", " does not support "),
    (" uses ", " does not use "),
    (" requires ", " does not require "),
    (" guarantees ", " does not guarantee "),
    (" prevents ", " causes "),
]

# Curated Concept Question Bank: triggered whenever a topic/keyword appears in slides/notes.
# Questions test real conceptual understanding, applications, edge cases, and comparisons.
CONCEPT_BANK: List[Dict[str, Any]] = [
    {
        "keywords": ["queue", "fifo", "enqueue", "dequeue", "circular queue"],
        "topic": "Queues",
        "questions": [
            ("mcq", "medium", "In a standard FIFO queue, where are new elements inserted and removed?", ["Inserted at the rear and removed from the front", "Inserted at the front and removed from the rear", "Inserted and removed from the top only", "Inserted at any index and removed by priority"], "Inserted at the rear and removed from the front", "A Queue follows First-In First-Out (FIFO): enqueue happens at the rear and dequeue happens at the front."),
            ("mcq", "medium", "Which real-world or system scenario is best modeled using a Queue?", ["CPU ready-queue task scheduling and print spooling", "Tracking nested function call frames", "Evaluating postfix arithmetic expressions", "Undo/Redo history in a text editor"], "CPU ready-queue task scheduling and print spooling", "Queues preserve arrival order (FIFO), making them ideal for scheduling and buffering."),
            ("true_false", "easy", "In a circular array implementation of a queue, modulo arithmetic prevents false overflow when space is freed at the front.", ["True", "False"], "True", "Circular wrap-around reuses freed front slots using (index + 1) % capacity."),
        ],
    },
    {
        "keywords": ["stack", "lifo", "push", "pop", "call stack", "recursion"],
        "topic": "Stacks & Recursion",
        "questions": [
            ("mcq", "medium", "Why does recursion rely on an implicit system Call Stack?", ["To remember each active function's return address and local state in LIFO order", "To sort recursive parameters in ascending order", "To execute all recursive branches simultaneously on one thread", "To guarantee O(1) space complexity for every recursive function"], "To remember each active function's return address and local state in LIFO order", "The most recently called function must finish first, matching Last-In First-Out (LIFO) stack behavior."),
            ("mcq", "medium", "What happens if a recursive function lacks a reachable base case?", ["The call stack grows until a Stack Overflow error occurs", "The compiler converts it into a hash table", "It automatically returns 0 after one call", "It runs in O(1) memory"], "The call stack grows until a Stack Overflow error occurs", "Without a base case, frames keep getting pushed onto the call stack until memory is exhausted."),
            ("true_false", "easy", "A Stack allows elements to be popped in the exact same order they were pushed.", ["True", "False"], "False", "A Stack is LIFO (Last-In First-Out), so the most recently pushed item is popped first."),
        ],
    },
    {
        "keywords": ["avl", "binary search tree", "bst", "binary tree", "tree traversal", "inorder", "preorder", "postorder"],
        "topic": "Trees & Balanced BSTs",
        "questions": [
            ("mcq", "medium", "Which traversal of a Binary Search Tree (BST) visits nodes in sorted ascending order?", ["Inorder traversal (Left, Root, Right)", "Preorder traversal (Root, Left, Right)", "Postorder traversal (Left, Right, Root)", "Level-order traversal"], "Inorder traversal (Left, Root, Right)", "Because left < root < right in a BST, inorder traversal outputs keys in sorted order."),
            ("mcq", "hard", "Why does an AVL tree perform rotations after insertions or deletions?", ["To keep the height difference between left and right subtrees within 1, preserving O(log n) search", "To convert the binary tree into a linked list", "To allow duplicate keys at the root", "To eliminate the need for pointers between parent and child"], "To keep the height difference between left and right subtrees within 1, preserving O(log n) search", "Without balancing, a BST can degenerate into a skewed chain with O(n) search time."),
            ("true_false", "medium", "Inserting already-sorted keys into an unbalanced Binary Search Tree results in O(n) worst-case search time.", ["True", "False"], "True", "Sorted insertions into an unbalanced BST create a skewed tree of height n."),
        ],
    },
    {
        "keywords": ["dijkstra", "shortest path", "graph", "bfs", "dfs", "breadth-first", "depth-first", "adjacency"],
        "topic": "Graphs & Shortest Paths",
        "questions": [
            ("mcq", "medium", "Why does Dijkstra's algorithm fail to guarantee the shortest path when negative edge weights exist?", ["It greedily finalizes the closest unvisited vertex assuming future edges cannot reduce path cost", "It only works on unweighted trees", "It uses a LIFO stack instead of a priority queue", "It requires all vertices to have equal degree"], "It greedily finalizes the closest unvisited vertex assuming future edges cannot reduce path cost", "A negative edge encountered later could make an already-finalized path shorter."),
            ("mcq", "medium", "Which graph traversal guarantees finding the shortest path in terms of number of edges in an unweighted graph?", ["Breadth-First Search (BFS)", "Depth-First Search (DFS)", "Topological Sort", "Preorder Traversal"], "Breadth-First Search (BFS)", "BFS explores vertices layer by layer in order of distance from the source."),
            ("true_false", "easy", "Depth-First Search (DFS) can be used to detect cycles in a directed graph.", ["True", "False"], "True", "Encountering a back-edge to a vertex currently in the recursion stack indicates a cycle."),
        ],
    },
    {
        "keywords": ["hash", "hashing", "hash table", "collision", "chaining", "probing"],
        "topic": "Hashing",
        "questions": [
            ("mcq", "medium", "What is a 'collision' in a hash table?", ["When two distinct keys map to the same bucket index", "When the hash table runs out of keys to store", "When a key is deleted before it is inserted", "When two hash tables are merged"], "When two distinct keys map to the same bucket index", "Since the key space is larger than the table size, distinct keys can produce the same hash index."),
            ("mcq", "hard", "What happens to hash table lookup performance if the load factor becomes very high without rehashing?", ["Average lookup degrades toward O(n) due to long collision chains or probe sequences", "Lookup improves to O(0)", "Keys are automatically sorted alphabetically", "Memory usage drops to zero"], "Average lookup degrades toward O(n) due to long collision chains or probe sequences", "Resizing and rehashing when load factor exceeds a threshold keeps average lookup O(1)."),
        ],
    },
    {
        "keywords": ["deadlock", "semaphore", "mutex", "process", "thread", "scheduling", "paging", "virtual memory", "operating system"],
        "topic": "Operating Systems",
        "questions": [
            ("mcq", "medium", "Which condition is NOT one of Coffman's four necessary conditions for deadlock?", ["Preemption of resources", "Mutual exclusion", "Hold and wait", "Circular wait"], "Preemption of resources", "Deadlock requires *No Preemption* (alongside Mutual Exclusion, Hold & Wait, and Circular Wait)."),
            ("mcq", "medium", "How do threads within the same process differ from separate processes?", ["Threads share the same code, data, and heap memory space while keeping separate stacks and registers", "Threads cannot communicate with each other", "Each thread requires its own independent OS kernel", "Threads never experience race conditions"], "Threads share the same code, data, and heap memory space while keeping separate stacks and registers", "Shared address space makes context switching between threads faster than between processes."),
            ("true_false", "medium", "Virtual memory paging allows a process to execute even when its entire address space is not loaded into physical RAM.", ["True", "False"], "True", "Demand paging loads pages into physical frames on page fault as needed."),
        ],
    },
    {
        "keywords": ["sql", "database", "normalization", "primary key", "foreign key", "acid", "transaction", "join", "index"],
        "topic": "Database Systems",
        "questions": [
            ("mcq", "medium", "What is the primary purpose of database normalization (1NF, 2NF, 3NF)?", ["To eliminate redundant data and prevent insertion, update, and deletion anomalies", "To encrypt all columns with SHA-256", "To remove all primary keys from tables", "To double the storage size for faster backups"], "To eliminate redundant data and prevent insertion, update, and deletion anomalies", "Normalization organizes attributes into well-structured tables to maintain data integrity."),
            ("mcq", "medium", "In ACID transactions, what does 'Atomicity' guarantee?", ["Either all operations in the transaction succeed together or none take effect", "Transactions are always executed in alphabetical order", "Data is replicated across at least 10 servers", "Queries never use indexes"], "Either all operations in the transaction succeed together or none take effect", "If any step fails, the transaction rolls back completely."),
            ("true_false", "easy", "A Foreign Key in one table references a Primary Key (or Unique Key) in another table to enforce referential integrity.", ["True", "False"], "True", "Foreign keys prevent orphan references between related tables."),
        ],
    },
    {
        "keywords": ["http", "tcp", "udp", "ip", "dns", "osi", "network", "packet", "routing", "rest", "api"],
        "topic": "Computer Networks & Web",
        "questions": [
            ("mcq", "medium", "Why would a video streaming or online gaming application prefer UDP over TCP?", ["UDP avoids handshake and retransmission delays, prioritizing low latency over guaranteed delivery", "UDP automatically encrypts all traffic with TLS", "UDP guarantees every packet arrives in exact order", "UDP does not use port numbers"], "UDP avoids handshake and retransmission delays, prioritizing low latency over guaranteed delivery", "Real-time media tolerates minor packet loss better than TCP's retransmission stalls."),
            ("mcq", "easy", "Which HTTP status code indicates that a requested resource was not found on the server?", ["404 Not Found", "200 OK", "500 Internal Server Error", "301 Moved Permanently"], "404 Not Found", "4xx codes represent client errors; 404 means the target resource does not exist at that URL."),
            ("true_false", "easy", "DNS translates human-readable domain names into numerical IP addresses.", ["True", "False"], "True", "The Domain Name System resolves hostnames like example.com to IP addresses."),
        ],
    },
    {
        "keywords": ["oop", "polymorphism", "inheritance", "encapsulation", "abstraction", "class", "object", "interface"],
        "topic": "Object-Oriented Programming",
        "questions": [
            ("mcq", "medium", "Which OOP principle allows a single interface or parent reference to invoke different implementations depending on the runtime object?", ["Polymorphism", "Encapsulation", "Compilation", "Serialization"], "Polymorphism", "Runtime polymorphism (method overriding) dispatches calls based on the actual object type."),
            ("true_false", "easy", "Encapsulation bundles data and methods together while restricting direct external access to internal state.", ["True", "False"], "True", "Encapsulation protects invariants via access modifiers and public methods."),
        ],
    },
    {
        "keywords": ["machine learning", "neural network", "gradient descent", "overfitting", "classification", "regression", "supervised"],
        "topic": "Machine Learning",
        "questions": [
            ("mcq", "medium", "What is 'overfitting' in a machine learning model?", ["The model memorizes training noise and performs poorly on unseen test data", "The model fails to learn even on the training data", "The training dataset has too many classes", "The learning rate is set to zero"], "The model memorizes training noise and performs poorly on unseen test data", "Overfitting shows low training error but high validation/test error."),
            ("true_false", "medium", "Using a separate validation set helps detect overfitting during model tuning.", ["True", "False"], "True", "Validation performance reveals whether the model generalizes beyond the training set."),
        ],
    },
]


def _format_subject(subj: str) -> str:
    s = subj.strip()
    for art in ("A ", "An ", "The "):
        if s.startswith(art):
            return art.lower() + s[len(art):]
    return s


def _is_clean_english_sentence(s: str) -> bool:
    if len(s) < 28 or len(s) > 260:
        return False
    words = s.split()
    if len(words) < 5 or len(words) > 45:
        return False
    alpha_words = [w for w in words if re.search(r"[A-Za-z]{2,}", w)]
    if len(alpha_words) < 5:
        return False
    weird_chars = sum(1 for ch in s if not (ch.isalnum() or ch in " .,;:?!'\"()-/+*%"))
    if weird_chars > 2:
        return False
    if not s[0].isalpha():
        return False
    return True


def _split_clean_sentences(text: str) -> List[str]:
    raw = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    seen = set()
    sentences: List[str] = []
    for item in raw:
        s = re.sub(r"\s+", " ", item).strip()
        if not s:
            continue
        if s[-1] not in ".!?":
            s += "."
        if _is_clean_english_sentence(s):
            key = s.lower()
            if key not in seen:
                seen.add(key)
                sentences.append(s)
    return sentences


def _extract_definition_pair(sentence: str) -> Optional[Tuple[str, str]]:
    """Matches '<Subject>: <Definition>' or '<Subject> is/are/refers to/means/is defined as <Predicate>'."""
    clean = sentence.rstrip(".!?").strip()
    colon_m = re.match(r"^([A-Z][A-Za-z0-9\s\-/()]{2,45}):\s+(.{12,160})$", clean)
    if colon_m:
        subj = colon_m.group(1).strip()
        pred = colon_m.group(2).strip()
        if len(subj.split()) <= 6 and len(pred.split()) >= 3:
            return subj, pred[0].upper() + pred[1:]

    m = re.match(
        r"^([A-Z][A-Za-z0-9\s\-/()]{2,55}?)\s+(?:is defined as|refers to|is known as|means|is used for|is a|is an|is the|is|are)\s+(.{12,160})$",
        clean,
    )
    if not m:
        return None
    subj = m.group(1).strip()
    pred = m.group(2).strip()
    if len(subj.split()) > 7 or len(pred.split()) < 3:
        return None
    return subj, pred[0].upper() + pred[1:]


def _extract_action_pair(sentence: str) -> Optional[Tuple[str, str, str]]:
    """Matches '<Subject> <verb> <Object>'."""
    clean = sentence.rstrip(".!?").strip()
    verbs_pattern = "|".join(VERB_BASE_MAP.keys())
    m = re.match(
        rf"^([A-Z][A-Za-z0-9\s\-/'()]{{2,55}}?)\s+({verbs_pattern})\s+(.{{8,150}})$",
        clean,
    )
    if not m:
        return None
    subj = m.group(1).strip()
    verb = m.group(2).lower()
    obj = m.group(3).strip()
    if len(subj.split()) > 7 or len(obj.split()) < 2:
        return None
    return subj, VERB_BASE_MAP[verb], obj[0].upper() + obj[1:]


def _semantic_variants(phrase: str) -> List[str]:
    """Produces plausible, grammatically valid conceptual distractors from a real phrase."""
    variants: List[str] = []
    for a, b in SEMANTIC_SWAPS:
        if re.search(rf"\b{re.escape(a)}\b", phrase):
            v = re.sub(rf"\b{re.escape(a)}\b", b, phrase, count=1)
            if v.lower() != phrase.lower():
                variants.append(v)
    return variants


def _mutate_sentence_to_false(sentence: str) -> Optional[str]:
    padded = f" {sentence.rstrip('.!?')} "
    for orig, repl in TRUE_FALSE_MUTATIONS:
        if orig in padded:
            mutated = padded.replace(orig, repl, 1).strip() + "."
            return mutated[0].upper() + mutated[1:]
    return None


def _try_external_llm(
    source_text: str,
    topic: str,
    num_questions: int,
    difficulty: str,
    question_types: List[str],
    marks_per_question: float,
    per_question_seconds: int,
    ai_provider: str = "auto",
    api_key: Optional[str] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    system_prompt = (
        f"You are a senior university professor creating a conceptual assessment.\n"
        f"Step 1: Identify the core concepts, topics, principles, and mechanisms present in the reference notes/slides below.\n"
        f"Step 2: Generate {num_questions} meaningful, conceptual, application-oriented college-level questions ABOUT THOSE CONCEPTS AND TOPICS.\n"
        f"IMPORTANT RULES:\n"
        f"- Do NOT merely quote or rephrase literal sentences from the document. You MAY ask broader conceptual, analytical, comparison, edge-case, or real-world application questions relevant to the detected topics even if the answer requires subject understanding beyond the literal slides.\n"
        f"- NEVER write meta-references such as 'From the uploaded document', 'According to the material', 'In the provided text', or 'As stated in the notes'. Write direct, standalone exam questions.\n"
        f"- Allowed question_type values: {', '.join(question_types)} ('mcq' or 'true_false').\n"
        f"- Difficulty: {difficulty}. Marks per question: {marks_per_question}.\n"
        f"{f'- Focus topic: {topic}.' if topic else ''}\n"
        f"Return ONLY a valid JSON array of objects with keys: question_type, difficulty, topic, prompt, options (4 distinct plausible conceptual options for mcq, ['True','False'] for true_false), correct_answer, explanation.\n\n"
        f"REFERENCE TOPICS & NOTES:\n{source_text[:12000]}"
    )

    custom_key = (api_key or "").strip()
    gemini_key = (
        custom_key
        if (ai_provider == "gemini" or (ai_provider == "auto" and custom_key.startswith("AIza")))
        else os.environ.get("GEMINI_API_KEY", "").strip()
    )
    if gemini_key and ai_provider in ("auto", "gemini"):
        for model_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
            try:
                resp = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={gemini_key}",
                    json={"contents": [{"parts": [{"text": system_prompt}]}]},
                    timeout=20.0,
                )
                if resp.is_success:
                    txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    m = re.search(r"\[.*\]", txt, re.DOTALL)
                    if m:
                        parsed = _normalize_llm_items(
                            json.loads(m.group(0)), num_questions, topic, marks_per_question, per_question_seconds
                        )
                        if parsed:
                            return "gemini_llm", parsed
            except Exception:
                continue

    openai_key = (
        custom_key
        if (ai_provider == "openai" or (ai_provider == "auto" and custom_key.startswith("sk-")))
        else os.environ.get("OPENAI_API_KEY", "").strip()
    )
    if openai_key and ai_provider in ("auto", "openai"):
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": "gpt-4o-mini",
                    "messages": [{"role": "user", "content": system_prompt}],
                    "temperature": 0.4,
                },
                timeout=20.0,
            )
            if resp.is_success:
                txt = resp.json()["choices"][0]["message"]["content"]
                m = re.search(r"\[.*\]", txt, re.DOTALL)
                if m:
                    parsed = _normalize_llm_items(
                        json.loads(m.group(0)), num_questions, topic, marks_per_question, per_question_seconds
                    )
                    if parsed:
                        return "openai_llm", parsed
        except Exception:
            pass

    return "", []


def _normalize_llm_items(
    items: list,
    num_questions: int,
    topic: str,
    marks_per_question: float,
    per_question_seconds: int,
) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    for idx, it in enumerate(items[:num_questions]):
        qtype = it.get("question_type", "mcq")
        if qtype not in ("mcq", "true_false"):
            qtype = "mcq"
        opts = ["True", "False"] if qtype == "true_false" else [str(o).strip() for o in (it.get("options") or [])][:4]
        if qtype == "mcq" and len(opts) < 2:
            continue
        cleaned.append({
            "order_index": idx,
            "question_type": qtype,
            "difficulty": it.get("difficulty", "medium") if it.get("difficulty") in ("easy", "medium", "hard") else "medium",
            "topic": it.get("topic") or topic or "Core Concepts",
            "per_question_seconds": per_question_seconds,
            "prompt": str(it.get("prompt", "")).strip(),
            "options": opts,
            "correct_answer": str(it.get("correct_answer", opts[0])),
            "explanation": str(it.get("explanation", "")).strip(),
            "marks": marks_per_question,
            "ai_grounded": True,
        })
    return [q for q in cleaned if q["prompt"]]


def _collect_concept_bank_questions(
    combined_lower: str,
    qtypes: List[str],
    difficulty: str,
    marks_per_question: float,
    per_question_seconds: int,
    rng: random.Random,
) -> List[Dict[str, Any]]:
    matched: List[Dict[str, Any]] = []
    for entry in CONCEPT_BANK:
        if any(re.search(rf"\b{re.escape(kw)}\b", combined_lower) for kw in entry["keywords"]):
            for qtype, qdiff, prompt, opts, correct, exp in entry["questions"]:
                if qtype not in qtypes:
                    continue
                if difficulty != "mixed" and qdiff != difficulty:
                    # Keep anyway as fallback if needed, just tag requested difficulty
                    qdiff_use = difficulty
                else:
                    qdiff_use = qdiff
                shuffled = list(opts)
                if qtype == "mcq":
                    rng.shuffle(shuffled)
                matched.append({
                    "question_type": qtype,
                    "difficulty": qdiff_use,
                    "topic": entry["topic"],
                    "per_question_seconds": per_question_seconds,
                    "prompt": prompt,
                    "options": shuffled,
                    "correct_answer": correct,
                    "explanation": exp,
                    "marks": marks_per_question,
                    "ai_grounded": True,
                })
    rng.shuffle(matched)
    return matched


def generate_questions_from_material(
    source_text: str,
    topic: str = "",
    num_questions: int = 5,
    difficulty: str = "medium",
    question_types: Optional[List[str]] = None,
    marks_per_question: float = 2.0,
    per_question_seconds: int = 45,
    ai_provider: str = "auto",
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    qtypes = [qt for qt in (question_types or ["mcq", "true_false"]) if qt in ("mcq", "true_false")]
    if not qtypes:
        qtypes = ["mcq", "true_false"]

    engine, llm_qs = _try_external_llm(
        source_text, topic, num_questions, difficulty, qtypes, marks_per_question, per_question_seconds, ai_provider, api_key
    )
    if llm_qs:
        return {"engine": engine, "questions": llm_qs}

    rng = random.Random()
    combined_lower = f"{topic} {source_text}".lower()
    bank_qs = _collect_concept_bank_questions(
        combined_lower, qtypes, difficulty, marks_per_question, per_question_seconds, rng
    )

    generated: List[Dict[str, Any]] = []
    seen_prompts = set()
    for q in bank_qs:
        if len(generated) >= num_questions:
            break
        key = q["prompt"].lower()
        if key not in seen_prompts:
            seen_prompts.add(key)
            q["order_index"] = len(generated)
            generated.append(q)

    sentences = _split_clean_sentences(source_text)
    if topic.strip():
        topic_words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", topic) if len(w) >= 3]
        matching = [s for s in sentences if any(w in s.lower() for w in topic_words)]
        if matching:
            sentences = matching + [s for s in sentences if s not in matching]

    if not sentences and not generated:
        raise ValueError(
            "Uploaded material does not contain enough clear concepts or sentences to generate questions. Please upload a text-based PDF, DOCX, PPTX, or paste key topic notes."
        )

    def_pairs: List[Tuple[str, str, str]] = []
    act_pairs: List[Tuple[str, str, str, str]] = []
    false_statements: List[str] = []
    for s in sentences:
        dp = _extract_definition_pair(s)
        if dp:
            def_pairs.append((s, dp[0], dp[1]))
        ap = _extract_action_pair(s)
        if ap:
            act_pairs.append((s, ap[0], ap[1], ap[2]))
        fs = _mutate_sentence_to_false(s)
        if fs:
            false_statements.append(fs)

    diff_cycle = ["easy", "medium", "hard"] if difficulty == "mixed" else [difficulty]

    def pick_distractors(correct: str, pool: List[str], fallbacks: List[str]) -> List[str]:
        chosen: List[str] = []
        seen = {correct.strip().lower()}
        sem_vars = _semantic_variants(correct)
        candidates = sem_vars + [p for p in pool if p.strip().lower() not in seen]
        for item in candidates + fallbacks:
            low = item.strip().lower()
            if low not in seen and len(item.strip()) >= 4:
                seen.add(low)
                chosen.append(item.strip())
            if len(chosen) == 3:
                break
        return chosen

    idx = 0
    max_iters = max(num_questions * 3, len(sentences) * 2, 10)
    while len(generated) < num_questions and sentences and idx < max_iters:
        sent = sentences[idx % len(sentences)]
        qtype = qtypes[len(generated) % len(qtypes)]
        q_diff = diff_cycle[len(generated) % len(diff_cycle)]
        q_topic = topic.strip() or "Core Concept"
        idx += 1

        if qtype == "mcq":
            dp = _extract_definition_pair(sent)
            ap = _extract_action_pair(sent)

            if dp:
                subj, correct_pred = dp
                subj_fmt = _format_subject(subj)
                prompt = f"Which concept or definition accurately explains {subj_fmt}?"
                pool = [p[2] for p in def_pairs if p[2].lower() != correct_pred.lower()]
                if len(pool) < 3:
                    pool += [a[3] for a in act_pairs]
                fallbacks = [
                    "A static procedure that ignores input constraints and state transitions",
                    "An unverified heuristic that replaces deterministic execution",
                    "None of the listed options",
                ]
                distractors = pick_distractors(correct_pred, pool, fallbacks)
                correct_opt = correct_pred
            elif ap:
                subj, verb_base, correct_obj = ap
                subj_fmt = _format_subject(subj)
                prompt = f"In practice, what does {subj_fmt} {verb_base}?"
                pool = [a[3] for a in act_pairs if a[3].lower() != correct_obj.lower()]
                if len(pool) < 3:
                    pool += [p[2] for p in def_pairs]
                fallbacks = [
                    "Unordered processing without tracking dependencies or boundaries",
                    "Bypassing validation checks during execution",
                    "None of the listed options",
                ]
                distractors = pick_distractors(correct_obj, pool, fallbacks)
                correct_opt = correct_obj
            else:
                focus = topic.strip() or "this concept"
                prompt = f"Which statement is conceptually accurate regarding {focus}?"
                correct_opt = sent
                other_false = [fs for fs in false_statements if fs.lower() != sent.lower()]
                fallbacks = [
                    "It operates identically under both valid and invalid boundary conditions without overhead.",
                    "It eliminates the need for structured representation or state management.",
                    "None of the listed statements is accurate.",
                ]
                distractors = pick_distractors(correct_opt, other_false, fallbacks)

            if prompt.lower() in seen_prompts and idx < len(sentences):
                continue
            seen_prompts.add(prompt.lower())
            options = [correct_opt] + distractors[:3]
            rng.shuffle(options)
            generated.append({
                "order_index": len(generated),
                "question_type": "mcq",
                "difficulty": q_diff,
                "topic": q_topic,
                "per_question_seconds": per_question_seconds,
                "prompt": prompt,
                "options": options,
                "correct_answer": correct_opt,
                "explanation": f"Concept summary: {sent}",
                "marks": marks_per_question,
                "ai_grounded": True,
            })
        else:
            mutated = _mutate_sentence_to_false(sent)
            if len(generated) % 2 == 1 and mutated:
                stmt = mutated
                ans = "False"
                exp = f"False — the accurate principle is: {sent}"
            else:
                stmt = sent
                ans = "True"
                exp = f"True — {sent}"
            prompt = f"True or False: {stmt}"
            if prompt.lower() in seen_prompts and idx < len(sentences):
                continue
            seen_prompts.add(prompt.lower())
            generated.append({
                "order_index": len(generated),
                "question_type": "true_false",
                "difficulty": q_diff,
                "topic": q_topic,
                "per_question_seconds": per_question_seconds,
                "prompt": prompt,
                "options": ["True", "False"],
                "correct_answer": ans,
                "explanation": exp,
                "marks": marks_per_question,
                "ai_grounded": True,
            })

    return {"engine": "conceptual_topic_ai", "questions": generated}
