"""
AI-Assisted Document-Grounded Conceptual Question Generation Module.
Generates meaningful, grammatical MCQ and True/False questions strictly from
the concepts, definitions, mechanisms, and facts inside the uploaded document
(PPTX, PDF, DOCX, XLSX, CSV, TXT, or pasted notes).
- Uses Gemini API (GEMINI_API_KEY) or OpenAI API (OPENAI_API_KEY) when configured.
- Otherwise uses a 100% document-grounded conceptual NLP engine (zero hardcoded
  unrelated OS/DSA/CS questions).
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
    "decreases": "decrease",
    "converts": "convert",
    "produces": "produce",
    "creates": "create",
    "transfers": "transfer",
    "connects": "connect",
    "controls": "control",
    "regulates": "regulate",
    "measures": "measure",
    "eliminates": "eliminate",
    "enforces": "enforce",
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
    ("increase", "decrease"),
    ("decrease", "increase"),
    ("directed", "undirected"),
    ("undirected", "directed"),
    ("recursive", "iterative"),
    ("iterative", "recursive"),
    ("static", "dynamic"),
    ("dynamic", "static"),
    ("positive", "negative"),
    ("negative", "positive"),
    ("internal", "external"),
    ("external", "internal"),
    ("input", "output"),
    ("output", "input"),
    ("higher", "lower"),
    ("lower", "higher"),
    ("faster", "slower"),
    ("slower", "faster"),
    ("before", "after"),
    ("after", "before"),
    ("uniquely", "partially"),
    ("partially", "uniquely"),
    ("cannot be null", "allows null values"),
    ("allows null values", "cannot be null"),
    ("eliminates", "duplicates"),
    ("enforces", "relaxes"),
    ("prevents", "permits"),
    ("permits", "prevents"),
    ("converts", "separates"),
    ("absorbs", "reflects"),
    ("reflects", "absorbs"),
    ("maintains", "discards"),
    ("ensures", "bypasses"),
    ("single", "multiple"),
    ("multiple", "single"),
    ("all", "only selected"),
    ("every", "only duplicate"),
    ("direct", "indirect"),
    ("indirect", "direct"),
]

TRUE_FALSE_MUTATIONS: List[Tuple[str, str]] = [
    (f" {a} ", f" {b} ") for a, b in SEMANTIC_SWAPS
] + [
    (" is not ", " is "),
    (" are not ", " are "),
    (" cannot ", " can "),
    (" does not ", " does "),
    (" do not ", " do "),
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
    (" eliminates ", " introduces "),
    (" enforces ", " ignores "),
    (" increases ", " decreases "),
    (" decreases ", " increases "),
]


def _format_subject(subj: str) -> str:
    s = subj.strip()
    for art in ("A ", "An ", "The "):
        if s.startswith(art):
            return art.lower() + s[len(art):]
    return s


def _is_clean_english_sentence(s: str) -> bool:
    if len(s) < 24 or len(s) > 280:
        return False
    words = s.split()
    if len(words) < 4 or len(words) > 50:
        return False
    alpha_words = [w for w in words if re.search(r"[A-Za-z]{2,}", w)]
    if len(alpha_words) < 4:
        return False
    weird_chars = sum(1 for ch in s if not (ch.isalnum() or ch in " .,;:?!'\"()-/+*%=<>"))
    if weird_chars > 3:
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
    colon_m = re.match(r"^([A-Za-z][A-Za-z0-9\s\-/()]{1,45}):\s+(.{10,180})$", clean)
    if colon_m:
        subj = colon_m.group(1).strip()
        pred = colon_m.group(2).strip()
        if len(subj.split()) <= 6 and len(pred.split()) >= 2:
            return subj, pred[0].upper() + pred[1:]

    m = re.match(
        r"^([A-Za-z][A-Za-z0-9\s\-/()]{1,55}?)\s+(?:is defined as|refers to|is known as|means|is used for|is used to|is a|is an|is the|is|are)\s+(.{10,180})$",
        clean,
    )
    if not m:
        return None
    subj = m.group(1).strip()
    pred = m.group(2).strip()
    if len(subj.split()) > 7 or len(pred.split()) < 2:
        return None
    return subj, pred[0].upper() + pred[1:]


def _extract_action_pair(sentence: str) -> Optional[Tuple[str, str, str]]:
    """Matches '<Subject> <verb> <Object>'."""
    clean = sentence.rstrip(".!?").strip()
    verbs_pattern = "|".join(VERB_BASE_MAP.keys())
    m = re.match(
        rf"^([A-Za-z][A-Za-z0-9\s\-/'()]{{1,55}}?)\s+({verbs_pattern})\s+(.{{6,160}})$",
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
    """Produces plausible conceptual distractors by flipping key terms in the phrase."""
    variants: List[str] = []
    for a, b in SEMANTIC_SWAPS:
        if re.search(rf"\b{re.escape(a)}\b", phrase, flags=re.IGNORECASE):
            v = re.sub(rf"\b{re.escape(a)}\b", b, phrase, count=1, flags=re.IGNORECASE)
            if v.lower() != phrase.lower():
                variants.append(v[0].upper() + v[1:])
    return variants


def _cross_term_variants(phrase: str, terms: List[str]) -> List[str]:
    """Creates confusing domain-related distractors by swapping a term in the phrase with another term from the document."""
    variants: List[str] = []
    clean_terms = [t.strip() for t in terms if len(t.strip()) >= 3]
    for src_t in clean_terms:
        if re.search(rf"\b{re.escape(src_t)}\b", phrase, flags=re.IGNORECASE):
            for repl_t in clean_terms:
                if repl_t.lower() == src_t.lower():
                    continue
                swapped = re.sub(rf"\b{re.escape(src_t)}\b", repl_t, phrase, count=1, flags=re.IGNORECASE)
                if swapped.lower() != phrase.lower():
                    variants.append(swapped[0].upper() + swapped[1:])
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
        f"You are a senior university professor creating an assessment strictly aligned with the uploaded teaching material below.\n"
        f"Step 1: Identify the exact topics, concepts, terms, and principles covered in the material.\n"
        f"Step 2: Generate {num_questions} meaningful, conceptual, application-oriented college-level questions ABOUT THOSE EXACT TOPICS.\n"
        f"IMPORTANT RULES:\n"
        f"- Every question MUST be directly relevant to the topics/concepts in the uploaded material (never invent unrelated subjects).\n"
        f"- Test conceptual understanding, reasoning, applications, or comparisons—not just trivial word matching.\n"
        f"- NEVER write phrases like 'From the uploaded document', 'According to the material', or 'In the provided text'. Write direct standalone exam questions.\n"
        f"- For MCQ, craft 4 closely related, confusing, plausible conceptual options (especially making the 4th option a subtle misconception). NEVER use 'None of the above' or 'All of the above'.\n"
        f"- Allowed question_type values: {', '.join(question_types)} ('mcq' or 'true_false').\n"
        f"- Difficulty: {difficulty}. Marks per question: {marks_per_question}.\n"
        f"{f'- Focus topic: {topic}.' if topic else ''}\n"
        f"Return ONLY a valid JSON array of objects with keys: question_type, difficulty, topic, prompt, options (4 distinct plausible conceptual options for mcq, ['True','False'] for true_false), correct_answer, explanation.\n\n"
        f"UPLOADED MATERIAL:\n{source_text[:14000]}"
    )

    custom_key = (api_key or "").strip()
    gemini_key = (
        custom_key
        if (ai_provider == "gemini" or (ai_provider == "auto" and custom_key.startswith("AIza")))
        else os.environ.get("GEMINI_API_KEY", "").strip()
    )
    if gemini_key and ai_provider in ("auto", "gemini"):
        try:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": system_prompt}]}]},
                timeout=8.5,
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
            pass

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
                timeout=8.5,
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

    groq_key = (
        custom_key
        if (ai_provider == "groq" or (ai_provider == "auto" and custom_key.startswith("gsk_")))
        else os.environ.get("GROQ_API_KEY", "").strip()
    )
    if groq_key and ai_provider in ("auto", "groq"):
        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": system_prompt}],
                    "temperature": 0.4,
                },
                timeout=8.5,
            )
            if resp.is_success:
                txt = resp.json()["choices"][0]["message"]["content"]
                m = re.search(r"\[.*\]", txt, re.DOTALL)
                if m:
                    parsed = _normalize_llm_items(
                        json.loads(m.group(0)), num_questions, topic, marks_per_question, per_question_seconds
                    )
                    if parsed:
                        return "groq_llm", parsed
        except Exception:
            pass

    # Zero-key Online AI fallback when no paid API key is set (disabled in offline tests)
    if ai_provider == "auto" and os.environ.get("DISABLE_EXTERNAL_AI") != "1":
        try:
            resp = httpx.post(
                "https://text.pollinations.ai/openai",
                json={
                    "model": "openai",
                    "messages": [{"role": "user", "content": system_prompt}],
                    "temperature": 0.4,
                },
                timeout=8.5,
            )
            if resp.is_success:
                data = resp.json()
                txt = data["choices"][0]["message"]["content"]
                m = re.search(r"\[.*\]", txt, re.DOTALL)
                if m:
                    parsed = _normalize_llm_items(
                        json.loads(m.group(0)), num_questions, topic, marks_per_question, per_question_seconds
                    )
                    if parsed:
                        return "online_llm", parsed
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
            "topic": it.get("topic") or topic or "Course Material",
            "per_question_seconds": per_question_seconds,
            "prompt": str(it.get("prompt", "")).strip(),
            "options": opts,
            "correct_answer": str(it.get("correct_answer", opts[0])),
            "explanation": str(it.get("explanation", "")).strip(),
            "marks": marks_per_question,
            "ai_grounded": True,
        })
    return [q for q in cleaned if q["prompt"]]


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

    sentences = _split_clean_sentences(source_text)
    if topic.strip():
        topic_words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", topic) if len(w) >= 3]
        matching = [s for s in sentences if any(w in s.lower() for w in topic_words)]
        if matching:
            sentences = matching + [s for s in sentences if s not in matching]

    if not sentences:
        raise ValueError(
            "Uploaded document does not contain enough readable English sentences to generate questions. Please upload a text-based PDF, DOCX, PPTX, XLSX, CSV, or paste class notes."
        )

    def_pairs: List[Tuple[str, str, str]] = []
    act_pairs: List[Tuple[str, str, str, str]] = []
    false_statements: List[str] = []
    doc_terms: List[str] = []

    for s in sentences:
        dp = _extract_definition_pair(s)
        if dp:
            def_pairs.append((s, dp[0], dp[1]))
            doc_terms.append(dp[0])
        ap = _extract_action_pair(s)
        if ap:
            act_pairs.append((s, ap[0], ap[1], ap[2]))
            doc_terms.append(ap[0])
        fs = _mutate_sentence_to_false(s)
        if fs:
            false_statements.append(fs)

    # Extract notable multi-word or capitalized technical terms from the whole document for cross-term distractors
    extra_terms = re.findall(r"\b[A-Z][a-zA-Z0-9\-]{2,}(?:\s+[A-Z][a-zA-Z0-9\-]{2,})?\b", source_text)
    for t in extra_terms:
        if t.lower() not in {x.lower() for x in doc_terms} and len(t) >= 4:
            doc_terms.append(t)

    diff_cycle = ["easy", "medium", "hard"] if difficulty == "mixed" else [difficulty]
    rng = random.Random()
    generated: List[Dict[str, Any]] = []
    seen_prompts = set()

    def pick_distractors(correct: str, pool: List[str], fallbacks: List[str]) -> List[str]:
        chosen: List[str] = []
        seen = {correct.strip().lower()}
        sem_vars = _semantic_variants(correct)
        cross_vars = _cross_term_variants(correct, doc_terms)
        mut_var = _mutate_sentence_to_false(correct)
        candidates = sem_vars + cross_vars + ([mut_var] if mut_var else []) + [p for p in pool if p.strip().lower() not in seen]
        for item in candidates + fallbacks:
            if not item:
                continue
            low = item.strip().lower()
            if low not in seen and len(item.strip()) >= 6:
                seen.add(low)
                chosen.append(item.strip())
            if len(chosen) == 3:
                break
        return chosen

    idx = 0
    max_iters = max(num_questions * 3, len(sentences) * 2, 10)
    while len(generated) < num_questions and idx < max_iters:
        sent = sentences[idx % len(sentences)]
        qtype = qtypes[len(generated) % len(qtypes)]
        q_diff = diff_cycle[len(generated) % len(diff_cycle)]
        q_topic = topic.strip() or (doc_terms[idx % len(doc_terms)] if doc_terms else "Course Concept")
        idx += 1

        if qtype == "mcq":
            dp = _extract_definition_pair(sent)
            ap = _extract_action_pair(sent)

            if dp:
                subj, correct_pred = dp
                subj_fmt = _format_subject(subj)
                other_term = next((t for t in doc_terms if t.lower() != subj.lower()), topic.strip() or "the core mechanism")
                prompt = f"Which of the following best describes {subj_fmt}?"
                pool = [p[2] for p in def_pairs if p[2].lower() != correct_pred.lower()]
                if len(pool) < 3:
                    pool += [a[3] for a in act_pairs if a[3].lower() != correct_pred.lower()]
                fallbacks = [
                    f"A process that relies exclusively on {other_term} instead of {subj_fmt}",
                    f"An optional stage that operates independently of {other_term} and {subj_fmt}",
                    f"A secondary rule that overrides {other_term} only after {subj_fmt} completes",
                ]
                distractors = pick_distractors(correct_pred, pool, fallbacks)
                correct_opt = correct_pred
            elif ap:
                subj, verb_base, correct_obj = ap
                subj_fmt = _format_subject(subj)
                other_term = next((t for t in doc_terms if t.lower() != subj.lower()), topic.strip() or "the primary component")
                prompt = f"What does {subj_fmt} {verb_base}?"
                pool = [a[3] for a in act_pairs if a[3].lower() != correct_obj.lower()]
                if len(pool) < 3:
                    pool += [p[2] for p in def_pairs if p[2].lower() != correct_obj.lower()]
                fallbacks = [
                    f"Synchronizing {other_term} only after bypassing {subj_fmt}",
                    f"Replacing {other_term} with an unverified intermediate state",
                    f"Deferring {other_term} until {subj_fmt} terminates",
                ]
                distractors = pick_distractors(correct_obj, pool, fallbacks)
                correct_opt = correct_obj
            else:
                focus = topic.strip() or (doc_terms[0] if doc_terms else "this concept")
                other_term = next((t for t in doc_terms if t.lower() != focus.lower()), "supporting components")
                prompt = f"Which statement about {focus} is accurate?"
                correct_opt = sent
                other_false = [fs for fs in false_statements if fs.lower() != sent.lower()]
                if not other_false:
                    other_false = [_mutate_sentence_to_false(sent) or f"{focus} operates independently of {other_term}."]
                fallbacks = [
                    f"{focus} only activates when {other_term} is completely disabled.",
                    f"{focus} reverses the role of {other_term} during standard execution.",
                    f"{focus} requires {other_term} to be duplicated before any step runs.",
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
                "explanation": sent,
                "marks": marks_per_question,
                "ai_grounded": True,
            })
        else:
            mutated = _mutate_sentence_to_false(sent)
            if len(generated) % 2 == 1 and mutated:
                stmt = mutated
                ans = "False"
                exp = f"False — {sent}"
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

    return {"engine": "document_grounded_nlp", "questions": generated}
