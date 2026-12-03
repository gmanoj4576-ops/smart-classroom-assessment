"""
AI-Assisted Question Generation Module.
Generates meaningful, accurate, grammatical college-level MCQ and True/False
questions strictly grounded in uploaded teaching materials / notes.
- Uses Gemini API (GEMINI_API_KEY) or OpenAI API (OPENAI_API_KEY) when configured.
- Uses a smart concept/definition/mechanism/semantic-distractor engine locally
  so questions and options read like real college exam items.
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
        f"Generate {num_questions} clear, accurate, college-level examination questions from the subject content below.\n"
        f"CRITICAL STYLE RULE: Write direct exam questions. NEVER write phrases like 'Based on the uploaded document', 'According to the material', or 'In the provided text'.\n"
        f"Allowed question_type values: {', '.join(question_types)} ('mcq' or 'true_false').\n"
        f"Difficulty: {difficulty}. Marks per question: {marks_per_question}.\n"
        f"{f'Focus topic: {topic}.' if topic else ''}\n"
        f"Return ONLY a JSON array of objects with keys: question_type, difficulty, topic, prompt, options (4 distinct plausible options for mcq, ['True','False'] for true_false), correct_answer, explanation.\n\n"
        f"CONTENT:\n{source_text[:12000]}"
    )

    custom_key = (api_key or "").strip()
    gemini_key = custom_key if (ai_provider == "gemini" or (ai_provider == "auto" and custom_key.startswith("AIza"))) else os.environ.get("GEMINI_API_KEY", "").strip()
    if gemini_key and ai_provider in ("auto", "gemini"):
        try:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": system_prompt}]}]},
                timeout=18.0,
            )
            if resp.is_success:
                txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                m = re.search(r"\[.*\]", txt, re.DOTALL)
                if m:
                    return "gemini_llm", _normalize_llm_items(json.loads(m.group(0)), num_questions, topic, marks_per_question, per_question_seconds)
        except Exception:
            pass

    openai_key = custom_key if (ai_provider == "openai" or (ai_provider == "auto" and custom_key.startswith("sk-"))) else os.environ.get("OPENAI_API_KEY", "").strip()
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
                timeout=18.0,
            )
            if resp.is_success:
                txt = resp.json()["choices"][0]["message"]["content"]
                m = re.search(r"\[.*\]", txt, re.DOTALL)
                if m:
                    return "openai_llm", _normalize_llm_items(json.loads(m.group(0)), num_questions, topic, marks_per_question, per_question_seconds)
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
            "Uploaded material does not contain enough clear English sentences to generate questions. Please upload a clean text-based PDF, DOCX, PPTX, or paste lecture notes."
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
    rng = random.Random()
    generated: List[Dict[str, Any]] = []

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

    for idx in range(num_questions):
        sent = sentences[idx % len(sentences)]
        qtype = qtypes[idx % len(qtypes)]
        q_diff = diff_cycle[idx % len(diff_cycle)]
        q_topic = topic.strip() or "Uploaded Lecture Material"

        if qtype == "mcq":
            dp = _extract_definition_pair(sent)
            ap = _extract_action_pair(sent)

            if dp:
                subj, correct_pred = dp
                subj_fmt = _format_subject(subj)
                prompt = f"Which of the following best describes {subj_fmt}?"
                pool = [p[2] for p in def_pairs if p[2].lower() != correct_pred.lower()]
                if len(pool) < 3:
                    pool += [a[3] for a in act_pairs]
                fallbacks = [
                    "A mechanism that operates without any structural ordering or constraints",
                    "An approach that bypasses validation and stores entries sequentially",
                    "None of the above",
                ]
                distractors = pick_distractors(correct_pred, pool, fallbacks)
                correct_opt = correct_pred
            elif ap:
                subj, verb_base, correct_obj = ap
                subj_fmt = _format_subject(subj)
                prompt = f"What does {subj_fmt} {verb_base}?"
                pool = [a[3] for a in act_pairs if a[3].lower() != correct_obj.lower()]
                if len(pool) < 3:
                    pool += [p[2] for p in def_pairs]
                fallbacks = [
                    "Unordered sequential scans across unindexed blocks",
                    "Direct execution without checking constraints or dependencies",
                    "None of the above",
                ]
                distractors = pick_distractors(correct_obj, pool, fallbacks)
                correct_opt = correct_obj
            else:
                topic_label = topic.strip() or "this topic"
                prompt = f"Which of the following statements about {topic_label} is correct?"
                correct_opt = sent
                other_false = [fs for fs in false_statements if fs.lower() != sent.lower()]
                fallbacks = [
                    "It always runs in O(1) constant time regardless of input size.",
                    "It ignores boundary conditions and never requires structured state.",
                    "None of the above.",
                ]
                distractors = pick_distractors(correct_opt, other_false, fallbacks)

            options = [correct_opt] + distractors[:3]
            rng.shuffle(options)
            generated.append({
                "order_index": idx,
                "question_type": "mcq",
                "difficulty": q_diff,
                "topic": q_topic,
                "per_question_seconds": per_question_seconds,
                "prompt": prompt,
                "options": options,
                "correct_answer": correct_opt,
                "explanation": f"Grounded in source material: \"{sent}\"",
                "marks": marks_per_question,
                "ai_grounded": True,
            })
        else:
            mutated = _mutate_sentence_to_false(sent)
            if idx % 2 == 1 and mutated:
                stmt = mutated
                ans = "False"
                exp = f"False — the material states: \"{sent}\""
            else:
                stmt = sent
                ans = "True"
                exp = "True — directly stated in the uploaded material."

            generated.append({
                "order_index": idx,
                "question_type": "true_false",
                "difficulty": q_diff,
                "topic": q_topic,
                "per_question_seconds": per_question_seconds,
                "prompt": f"True or False: {stmt}",
                "options": ["True", "False"],
                "correct_answer": ans,
                "explanation": exp,
                "marks": marks_per_question,
                "ai_grounded": True,
            })

    return {"engine": "smart_english_material_nlp", "questions": generated}
