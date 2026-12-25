"""
Dedicated Assessment AI Engine.
1. Online Assessment AI API (via ASSESSMENT_AI_KEY / ANTHROPIC_API_KEY / OPENROUTER_API_KEY
   or a teacher-provided key):
   - Anthropic Claude (`sk-ant-...`) via Messages API (`claude-3-5-sonnet-latest` / `claude-3-5-haiku-latest`)
   - OpenRouter (`sk-or-...` or any Assessment AI key) via Chat Completions API
2. Built-in Assessment AI Core (`assessment_ai_core`):
   - Extracts core concepts, definitions, mechanisms, and principles directly from
     the uploaded document (PPTX, PDF, DOCX, XLSX, CSV, TXT) and builds non-repeating
     MCQ & True/False questions with domain-grounded distractors.
"""

import json
import os
import random
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "they", "their", "them", "which", "when",
    "where", "what", "who", "how", "why", "into", "onto", "upon", "about", "such",
    "can", "will", "would", "could", "should", "may", "might", "also", "more",
    "most", "some", "many", "each", "other", "than", "then", "only", "used",
    "using", "between", "through", "during", "before", "after", "above", "below",
}

ANTONYM_PAIRS: List[Tuple[str, str]] = [
    ("increases", "decreases"),
    ("decreases", "increases"),
    ("increase", "decrease"),
    ("decrease", "increase"),
    ("higher", "lower"),
    ("lower", "higher"),
    ("faster", "slower"),
    ("slower", "faster"),
    ("always", "never"),
    ("never", "always"),
    ("cannot", "can"),
    ("eliminates", "introduces"),
    ("enforces", "bypasses"),
    ("prevents", "causes"),
    ("supports", "blocks"),
    ("requires", "omits"),
    ("absorbs", "reflects"),
    ("converts", "separates"),
    ("uniquely", "partially"),
    ("static", "dynamic"),
    ("dynamic", "static"),
    ("synchronous", "asynchronous"),
    ("asynchronous", "synchronous"),
    ("primary", "secondary"),
    ("internal", "external"),
    ("positive", "negative"),
    ("single", "multiple"),
    ("all", "only selected"),
    ("before", "after"),
]


def _build_assessment_prompt(
    source_text: str,
    topic: str,
    num_questions: int,
    difficulty: str,
    question_types: List[str],
    marks_per_question: float,
) -> str:
    return (
        f"You are an expert university assessment designer.\n"
        f"Analyze the teaching material below to identify the core concepts, principles, and mechanisms.\n"
        f"Create {num_questions} high-quality college-level assessment questions about those exact concepts.\n\n"
        f"STRICT ASSESSMENT RULES:\n"
        f"1. Mix Bloom's levels (Conceptual Understanding, Application/Scenario, Analysis, and Key Principles).\n"
        f"2. Every question MUST be directly relevant to the concepts in the provided material.\n"
        f"3. NEVER write meta-phrases like 'According to the uploaded document', 'In the provided text', or 'As stated in the slides'.\n"
        f"4. For 'mcq': provide 4 distinct, closely related, plausible options where the 3 distractors represent realistic student misconceptions. NEVER use 'None of the above' or 'All of the above'.\n"
        f"5. For 'true_false': options must be ['True', 'False'] and correct_answer must be 'True' or 'False'.\n"
        f"6. Allowed question_type values: {', '.join(question_types)}.\n"
        f"7. Difficulty: {difficulty}. Marks per question: {marks_per_question}.\n"
        f"{f'8. Focus topic: {topic}.' if topic else ''}\n\n"
        f"Return a JSON object with a single key 'questions' containing an array of {num_questions} objects, each with:\n"
        f"question_type, difficulty, topic, prompt, options, correct_answer, explanation.\n\n"
        f"TEACHING MATERIAL:\n{source_text[:14000]}"
    )


def _normalize_items(
    items: list,
    num_questions: int,
    topic: str,
    marks_per_question: float,
    per_question_seconds: int,
) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    seen = set()
    for it in items:
        if len(cleaned) >= num_questions:
            break
        qtype = it.get("question_type", "mcq")
        if qtype not in ("mcq", "true_false"):
            qtype = "mcq"
        prompt = str(it.get("prompt", "")).strip()
        if not prompt or prompt.lower() in seen:
            continue
        seen.add(prompt.lower())

        if qtype == "true_false":
            opts = ["True", "False"]
            ans = "False" if str(it.get("correct_answer", "True")).strip().lower() == "false" else "True"
        else:
            raw_opts = [str(o).strip() for o in (it.get("options") or []) if str(o).strip()]
            opts = []
            seen_o = set()
            for o in raw_opts:
                if o.lower() not in seen_o:
                    seen_o.add(o.lower())
                    opts.append(o)
                if len(opts) == 4:
                    break
            if len(opts) < 2:
                continue
            ans = str(it.get("correct_answer", opts[0])).strip()
            if ans not in opts:
                opts[0] = ans

        cleaned.append({
            "order_index": len(cleaned),
            "question_type": qtype,
            "difficulty": it.get("difficulty", "medium") if it.get("difficulty") in ("easy", "medium", "hard") else "medium",
            "topic": str(it.get("topic") or topic or "Assessment Concept").strip(),
            "per_question_seconds": per_question_seconds,
            "prompt": prompt,
            "options": opts,
            "correct_answer": ans,
            "explanation": str(it.get("explanation", "")).strip(),
            "marks": marks_per_question,
            "ai_grounded": True,
        })
    return cleaned


def _parse_json_questions(raw_text: str) -> list:
    txt = raw_text.strip()
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict) and isinstance(obj.get("questions"), list):
            return obj["questions"]
        if isinstance(obj, list):
            return obj
    except Exception:
        pass
    m = re.search(r"\[.*\]", txt, re.DOTALL)
    if m:
        try:
            arr = json.loads(m.group(0))
            if isinstance(arr, list):
                return arr
        except Exception:
            pass
    return []


def _call_assessment_ai_api(
    source_text: str,
    topic: str,
    num_questions: int,
    difficulty: str,
    question_types: List[str],
    marks_per_question: float,
    per_question_seconds: int,
    api_key: Optional[str] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    prompt = _build_assessment_prompt(source_text, topic, num_questions, difficulty, question_types, marks_per_question)
    active_key = (
        (api_key or "").strip()
        or os.environ.get("ASSESSMENT_AI_KEY", "").strip()
        or os.environ.get("ANTHROPIC_API_KEY", "").strip()
        or os.environ.get("OPENROUTER_API_KEY", "").strip()
    )
    if not active_key:
        return "", []

    # 1) Anthropic Claude API (sk-ant-...)
    if active_key.startswith("sk-ant-"):
        try:
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": active_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": os.environ.get("ASSESSMENT_AI_MODEL", "claude-3-5-haiku-latest"),
                    "max_tokens": 2048,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=8.5,
            )
            if resp.is_success:
                txt = resp.json()["content"][0]["text"]
                items = _parse_json_questions(txt)
                parsed = _normalize_items(items, num_questions, topic, marks_per_question, per_question_seconds)
                if parsed:
                    return "claude_assessment_ai", parsed
        except Exception:
            pass

    # 2) OpenRouter / Dedicated Assessment AI API
    try:
        model = os.environ.get("ASSESSMENT_AI_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
        api_url = os.environ.get("ASSESSMENT_AI_URL", "https://openrouter.ai/api/v1/chat/completions")
        resp = httpx.post(
            api_url,
            headers={
                "Authorization": f"Bearer {active_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.35,
            },
            timeout=8.5,
        )
        if resp.is_success:
            txt = resp.json()["choices"][0]["message"]["content"]
            items = _parse_json_questions(txt)
            parsed = _normalize_items(items, num_questions, topic, marks_per_question, per_question_seconds)
            if parsed:
                return "assessment_ai_api", parsed
    except Exception:
        pass

    return "", []


_BOILERPLATE_RE = re.compile(
    r"\b(submitted by|partial fulfillment|partial fulfilment|bachelor of technology|master of technology|declaration|we affirm|reg\.?\s*number|student name|student signature|academic year|table of contents|acknowledg(?:e)?ment|bonafide|certificate|department of|guided by|university)\b",
    re.IGNORECASE,
)


def _extract_sentences(text: str) -> List[str]:
    raw = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    seen = set()
    content: List[str] = []
    fallback: List[str] = []
    for chunk in raw:
        s = re.sub(r"\s+", " ", chunk).strip()
        if len(s) < 18 or len(s) > 260 or not s[0].isalpha():
            continue
        words = s.split()
        if len(words) < 4 or len(re.findall(r"[A-Za-z]{2,}", s)) < 3:
            continue
        if s[-1] not in ".!?":
            s += "."
        if s.lower() in seen:
            continue
        seen.add(s.lower())
        if _BOILERPLATE_RE.search(s):
            fallback.append(s)
        else:
            content.append(s)
    return content if content else fallback


def _trim_option(opt: str, max_len: int = 125) -> str:
    t = re.sub(r"\s+", " ", opt).strip().rstrip(".")
    if len(t) <= max_len:
        return t
    cut = t[:max_len].rsplit(" ", 1)[0]
    return (cut or t[:max_len]).rstrip(",;:") + "..."


def _extract_key_terms(text: str) -> List[str]:
    caps = re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Z][A-Za-z0-9\-]{2,})?\b", text)
    words = re.findall(r"\b[a-zA-Z]{4,}\b", text)
    freq: Dict[str, int] = {}
    for w in words:
        lw = w.lower()
        if lw not in STOPWORDS:
            freq[lw] = freq.get(lw, 0) + 1
    ranked = [w.capitalize() for w, _ in sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:15]]
    merged: List[str] = []
    seen = set()
    for t in caps + ranked:
        if t.lower() not in seen and t.lower() not in STOPWORDS:
            seen.add(t.lower())
            merged.append(t)
    return merged[:20]


def _flip_statement(sentence: str) -> Optional[str]:
    padded = f" {sentence.rstrip('.!?')} "
    for a, b in ANTONYM_PAIRS:
        if f" {a} " in padded:
            res = padded.replace(f" {a} ", f" {b} ", 1).strip() + "."
            return res[0].upper() + res[1:]
    for orig, repl in ((" is not ", " is "), (" are not ", " are "), (" is ", " is not "), (" are ", " are not "), (" can ", " cannot ")):
        if orig in padded:
            res = padded.replace(orig, repl, 1).strip() + "."
            return res[0].upper() + res[1:]
    return None


def _build_confusing_distractors(correct: str, pool: List[str], terms: List[str], focus: str) -> List[str]:
    chosen: List[str] = []
    seen = {correct.strip().lower()}

    # 1. Flip an antonym/qualifier inside the correct answer for a super confusing distractor
    flipped = _flip_statement(correct)
    if flipped:
        chosen.append(flipped.rstrip("."))
        seen.add(flipped.rstrip(".").lower())

    # 2. Swap a real document term into the correct answer
    for src_t in terms:
        if len(chosen) >= 3:
            break
        if re.search(rf"\b{re.escape(src_t)}\b", correct, flags=re.IGNORECASE):
            for rep_t in terms:
                if rep_t.lower() == src_t.lower():
                    continue
                swapped = re.sub(rf"\b{re.escape(src_t)}\b", rep_t, correct, count=1, flags=re.IGNORECASE).strip()
                if swapped.lower() not in seen and len(swapped) >= 6:
                    seen.add(swapped.lower())
                    chosen.append(swapped)
                    break

    # 3. Other real phrases from the document
    for item in pool:
        if len(chosen) >= 3:
            break
        c = item.strip()
        if c.lower() not in seen and len(c) >= 6:
            seen.add(c.lower())
            chosen.append(c)

    # 4. Domain-grounded conceptual contrasts (never 'None of the above' or 'unrelated')
    other_t = next((t for t in terms if t.lower() != focus.lower()), "supporting parameters")
    contrasts = [
        f"Applies {other_t} only after bypassing {focus} validation",
        f"Replaces {focus} with an unindexed {other_t} fallback",
        f"Restricts {other_t} to read-only initialization before {focus} runs",
    ]
    for c in contrasts:
        if len(chosen) >= 3:
            break
        if c.lower() not in seen:
            seen.add(c.lower())
            chosen.append(c)
    return chosen[:3]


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

    engine, llm_qs = _call_assessment_ai_api(
        source_text, topic, num_questions, difficulty, qtypes, marks_per_question, per_question_seconds, api_key
    )
    if llm_qs:
        return {"engine": engine, "questions": llm_qs}

    # Built-in Bloom's-Taxonomy Document Analyzer fallback (when no API key is configured)
    sentences = _extract_sentences(source_text)
    if topic.strip():
        tws = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", topic)]
        matched = [s for s in sentences if any(w in s.lower() for w in tws)]
        if matched:
            sentences = matched + [s for s in sentences if s not in matched]

    if not sentences:
        raise ValueError(
            "Uploaded document does not contain enough readable text. Upload a text-based PDF, DOCX, PPTX, XLSX, CSV, or paste class notes."
        )

    terms = _extract_key_terms(source_text)
    defs: List[Tuple[str, str, str]] = []
    acts: List[Tuple[str, str, str, str]] = []
    for s in sentences:
        m = re.match(
            r"^([A-Za-z][A-Za-z0-9\s\-/()]{1,50}?)\s+(?:is defined as|refers to|means|is used to|is used for|is a|is an|is the|is|are|:)\s+(.{10,180})$",
            s.rstrip(".!?"),
        )
        if m and len(m.group(1).split()) <= 6:
            defs.append((s, m.group(1).strip(), _trim_option(m.group(2).strip()[0].upper() + m.group(2).strip()[1:])))
            continue
        am = re.match(
            r"^([A-Za-z][A-Za-z0-9\s\-/()]{1,50}?)\s+(uses|converts|produces|reduces|improves|enables|controls|operates|maintains|eliminates|enforces|absorbs|prevents|creates|transfers)\s+(.{8,160})$",
            s.rstrip(".!?"),
            re.IGNORECASE,
        )
        if am and len(am.group(1).split()) <= 6:
            acts.append((s, am.group(1).strip(), am.group(2).lower(), _trim_option(am.group(3).strip()[0].upper() + am.group(3).strip()[1:])))

    rng = random.Random()
    diff_cycle = ["easy", "medium", "hard"] if difficulty == "mixed" else [difficulty]
    mcq_pool: List[Dict[str, Any]] = []
    tf_pool: List[Dict[str, Any]] = []

    stems = [
        "Which of the following accurately explains {s}?",
        "What is the primary purpose of {s}?",
        "How does {s} operate in this context?",
        "Which key principle defines {s}?",
    ]

    pred_pool = [d[2] for d in defs] + [a[3] for a in acts] + [_trim_option(s) for s in sentences]

    for idx, sent in enumerate(sentences):
        q_topic = topic.strip() or (terms[idx % len(terms)] if terms else "Course Concept")
        dp = next((d for d in defs if d[0] == sent), None)
        ap = next((a for a in acts if a[0] == sent), None)

        if dp:
            _, subj, pred = dp
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": stems[idx % len(stems)].format(s=subj),
                "correct": pred,
                "distractors": [_trim_option(x) for x in _build_confusing_distractors(pred, [p for p in pred_pool if p != pred], terms, subj)],
                "explanation": sent,
            })
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which concept or term corresponds to: \"{pred}\"?",
                "correct": subj,
                "distractors": [_trim_option(x) for x in _build_confusing_distractors(subj, [t for t in terms if t.lower() != subj.lower()], terms, subj)],
                "explanation": sent,
            })
        elif ap:
            _, subj, verb, obj = ap
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"What does {subj} {verb.rstrip('s')} in practice?",
                "correct": obj,
                "distractors": [_trim_option(x) for x in _build_confusing_distractors(obj, [p for p in pred_pool if p != obj], terms, subj)],
                "explanation": sent,
            })
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which component or mechanism {verb} {obj[0].lower() + obj[1:]}?",
                "correct": subj,
                "distractors": [_trim_option(x) for x in _build_confusing_distractors(subj, [t for t in terms if t.lower() != subj.lower()], terms, subj)],
                "explanation": sent,
            })
        else:
            focus = terms[idx % len(terms)] if terms else (topic.strip() or "this principle")
            short_sent = _trim_option(sent)
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which statement regarding {focus} is accurate?",
                "correct": short_sent,
                "distractors": [_trim_option(x) for x in _build_confusing_distractors(short_sent, [_trim_option(s2) for s2 in sentences if s2 != sent], terms, focus)],
                "explanation": sent,
            })
            flipped = _trim_option(_flip_statement(sent) or f"{focus} operates without any structural constraints")
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which claim about {focus} is INCORRECT?",
                "correct": flipped,
                "distractors": [_trim_option(x) for x in _build_confusing_distractors(flipped, [_trim_option(s2) for s2 in sentences if s2 != sent], terms, focus)],
                "explanation": f"Incorrect: {flipped}. Accurate principle: {sent}",
            })

        flipped_tf = _flip_statement(sent)
        if idx % 2 == 1 and flipped_tf:
            tf_pool.append({"question_type": "true_false", "topic": q_topic, "prompt": f"True or False: {flipped_tf}", "correct": "False", "explanation": f"False — {sent}"})
            tf_pool.append({"question_type": "true_false", "topic": q_topic, "prompt": f"True or False: {sent}", "correct": "True", "explanation": f"True — {sent}"})
        else:
            tf_pool.append({"question_type": "true_false", "topic": q_topic, "prompt": f"True or False: {sent}", "correct": "True", "explanation": f"True — {sent}"})
            if flipped_tf:
                tf_pool.append({"question_type": "true_false", "topic": q_topic, "prompt": f"True or False: {flipped_tf}", "correct": "False", "explanation": f"False — {sent}"})

    generated: List[Dict[str, Any]] = []
    seen_p = set()
    m_i, t_i = 0, 0
    for _ in range(num_questions * 3):
        if len(generated) >= num_questions:
            break
        want = qtypes[len(generated) % len(qtypes)]
        pick = None
        if want == "mcq" and m_i < len(mcq_pool):
            pick = mcq_pool[m_i]
            m_i += 1
        elif want == "true_false" and t_i < len(tf_pool):
            pick = tf_pool[t_i]
            t_i += 1
        elif m_i < len(mcq_pool):
            pick = mcq_pool[m_i]
            m_i += 1
        elif t_i < len(tf_pool):
            pick = tf_pool[t_i]
            t_i += 1
        if not pick or pick["prompt"].lower() in seen_p:
            continue
        seen_p.add(pick["prompt"].lower())
        if pick["question_type"] == "mcq":
            opts = [pick["correct"]] + pick["distractors"][:3]
            rng.shuffle(opts)
        else:
            opts = ["True", "False"]
        generated.append({
            "order_index": len(generated),
            "question_type": pick["question_type"],
            "difficulty": diff_cycle[len(generated) % len(diff_cycle)],
            "topic": pick["topic"],
            "per_question_seconds": per_question_seconds,
            "prompt": pick["prompt"],
            "options": opts,
            "correct_answer": pick["correct"],
            "explanation": pick["explanation"],
            "marks": marks_per_question,
            "ai_grounded": True,
        })

    return {"engine": "assessment_ai_core", "questions": generated}


def parse_imported_questions(
    raw_text: str,
    marks_per_question: float = 2.0,
    per_question_seconds: int = 45,
    topic: str = "",
) -> List[Dict[str, Any]]:
    """
    Parses questions generated by ChatGPT, Gemini, or any Word/TXT/JSON document.
    Supports:
    - JSON array or {"questions": [...]}
    - Numbered Q&A blocks (Q1. / 1. ... A) ... B) ... C) ... D) ... Answer: ... Explanation: ...)
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("No question text or file content provided.")

    # 1. Try JSON format first
    json_items = _parse_json_questions(raw_text)
    if json_items:
        parsed = _normalize_items(json_items, 50, topic, marks_per_question, per_question_seconds)
        if parsed:
            return parsed

    # 2. Parse numbered/lettered Q&A blocks (from ChatGPT, Gemini, or Word docs)
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    # Split into blocks starting with Q1., Q1:, 1., 1), Question 1:
    blocks = re.split(r"(?:^|\n)\s*(?:\*{0,2}(?:Question\s+\d+|Q\s*\d+|\d+)\s*[.):]\*{0,2})\s+", text, flags=re.IGNORECASE)
    parsed_list: List[Dict[str, Any]] = []

    for blk in blocks:
        blk = blk.strip()
        if len(blk) < 10:
            continue
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue

        prompt_lines: List[str] = []
        options_map: Dict[str, str] = {}
        options_list: List[str] = []
        answer_raw = ""
        explanation_lines: List[str] = []
        mode = "prompt"

        for ln in lines:
            clean_ln = re.sub(r"^\*{1,2}|\*{1,2}$", "", ln).strip()
            ans_m = re.match(r"^(?:Correct\s+Answer|Answer|Ans|Key)\s*[:\-]\s*(.+)$", clean_ln, flags=re.IGNORECASE)
            if ans_m:
                answer_raw = re.sub(r"\*{1,2}", "", ans_m.group(1)).strip()
                mode = "meta"
                continue
            exp_m = re.match(r"^(?:Explanation|Reason|Rationale)\s*[:\-]\s*(.+)$", clean_ln, flags=re.IGNORECASE)
            if exp_m:
                explanation_lines.append(re.sub(r"\*{1,2}", "", exp_m.group(1)).strip())
                mode = "explanation"
                continue
            opt_m = re.match(r"^(?:[-*]\s*)?(?:\(([A-Da-d])\)|([A-Da-d])[.)])\s+(.+)$", clean_ln)
            if opt_m:
                letter = (opt_m.group(1) or opt_m.group(2)).upper()
                opt_text = re.sub(r"\*{1,2}", "", opt_m.group(3)).strip()
                options_map[letter] = opt_text
                options_list.append(opt_text)
                mode = "options"
                continue

            if mode == "prompt":
                prompt_lines.append(re.sub(r"\*{1,2}", "", clean_ln))
            elif mode == "explanation":
                explanation_lines.append(re.sub(r"\*{1,2}", "", clean_ln))

        prompt_text = " ".join(prompt_lines).strip()
        if not prompt_text or len(prompt_text) < 8:
            continue

        # Detect True/False vs MCQ
        answer_clean = answer_raw.strip().rstrip(".").lower()
        is_tf = (
            len(options_list) == 2 and {o.lower() for o in options_list} == {"true", "false"}
        ) or (
            not options_list and answer_clean in ("true", "false")
        )

        if is_tf:
            qtype = "true_false"
            opts = ["True", "False"]
            correct = "False" if "false" in answer_raw.lower() else "True"
        elif len(options_list) >= 2:
            qtype = "mcq"
            opts = options_list[:4]
            # Map letter answer like "B" or "B)" or "B. ..." to option text
            letter_m = re.match(r"^\(?([A-Da-d])\)?(?:[.)\s]|$)", answer_raw.strip())
            if letter_m and letter_m.group(1).upper() in options_map:
                correct = options_map[letter_m.group(1).upper()]
            elif answer_raw and answer_raw in opts:
                correct = answer_raw
            else:
                # Partial match
                matched = next((o for o in opts if answer_raw and answer_raw.lower() in o.lower()), None)
                correct = matched or opts[0]
        else:
            continue

        parsed_list.append({
            "order_index": len(parsed_list),
            "question_type": qtype,
            "difficulty": "medium",
            "topic": topic.strip() or "AI Generated",
            "per_question_seconds": per_question_seconds,
            "prompt": prompt_text,
            "options": opts,
            "correct_answer": correct,
            "explanation": " ".join(explanation_lines).strip(),
            "marks": marks_per_question,
            "ai_grounded": True,
        })

    if not parsed_list:
        raise ValueError(
            "Could not detect structured questions. Please paste JSON or numbered Q&A (Q1. ... A) ... B) ... C) ... D) ... Answer: ...)."
        )
    return parsed_list
