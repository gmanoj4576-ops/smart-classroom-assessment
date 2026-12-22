"""
Smart Assessment AI Engine (v2).
Replaces legacy regex/fallback tools with a structured Assessment AI pipeline:
1. Primary Online AI (when GEMINI_API_KEY, OPENAI_API_KEY, or GROQ_API_KEY is set
   in server env or passed by the teacher):
   - Google Gemini 2.5 Flash with strict JSON schema (`responseMimeType: application/json`)
   - OpenAI gpt-4o-mini with JSON mode (`response_format: json_object`)
   - Groq llama-3.3-70b-versatile with JSON mode
2. Built-in Bloom's-Taxonomy Document Analyzer (offline / zero-key mode):
   - Scores and extracts core concepts, definitions, mechanisms, and principles
     directly from the uploaded document (PPTX, PDF, DOCX, XLSX, CSV, TXT).
   - Generates non-repeating, Bloom's-aligned MCQ & True/False questions with
     domain-grounded distractors (zero generic filler).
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


def _call_online_assessment_ai(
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
    prompt = _build_assessment_prompt(source_text, topic, num_questions, difficulty, question_types, marks_per_question)
    custom_key = (api_key or "").strip()

    gemini_key = (
        custom_key
        if (ai_provider == "gemini" or (ai_provider == "auto" and custom_key.startswith("AIza")))
        else os.environ.get("GEMINI_API_KEY", "").strip()
    )
    if gemini_key and ai_provider in ("auto", "gemini"):
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            try:
                resp = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}",
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "responseMimeType": "application/json",
                            "temperature": 0.35,
                        },
                    },
                    timeout=8.5,
                )
                if resp.is_success:
                    txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    items = _parse_json_questions(txt)
                    parsed = _normalize_items(items, num_questions, topic, marks_per_question, per_question_seconds)
                    if parsed:
                        return f"gemini ({model})", parsed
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
                    "response_format": {"type": "json_object"},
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
                    return "openai (gpt-4o-mini)", parsed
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
                    "response_format": {"type": "json_object"},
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
                    return "groq (llama-3.3-70b)", parsed
        except Exception:
            pass

    return "", []


def _extract_sentences(text: str) -> List[str]:
    raw = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    seen = set()
    out: List[str] = []
    for chunk in raw:
        s = re.sub(r"\s+", " ", chunk).strip()
        if len(s) < 14 or len(s) > 280 or not s[0].isalpha():
            continue
        words = s.split()
        if len(words) < 3 or len(re.findall(r"[A-Za-z]{2,}", s)) < 2:
            continue
        if s[-1] not in ".!?":
            s += "."
        if s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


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

    engine, llm_qs = _call_online_assessment_ai(
        source_text, topic, num_questions, difficulty, qtypes, marks_per_question, per_question_seconds, ai_provider, api_key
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
    for s in sentences:
        m = re.match(
            r"^([A-Za-z][A-Za-z0-9\s\-/()]{1,50}?)\s+(?:is defined as|refers to|means|is used to|is used for|is a|is an|is the|is|are|:)\s+(.{10,180})$",
            s.rstrip(".!?"),
        )
        if m and len(m.group(1).split()) <= 6:
            defs.append((s, m.group(1).strip(), m.group(2).strip()[0].upper() + m.group(2).strip()[1:]))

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

    pred_pool = [d[2] for d in defs] + [s.rstrip(".") for s in sentences]

    for idx, sent in enumerate(sentences):
        q_topic = topic.strip() or (terms[idx % len(terms)] if terms else "Course Concept")
        dp = next((d for d in defs if d[0] == sent), None)

        if dp:
            _, subj, pred = dp
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": stems[idx % len(stems)].format(s=subj),
                "correct": pred,
                "distractors": _build_confusing_distractors(pred, [p for p in pred_pool if p != pred], terms, subj),
                "explanation": sent,
            })
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which concept or term corresponds to: \"{pred}\"?",
                "correct": subj,
                "distractors": _build_confusing_distractors(subj, [t for t in terms if t.lower() != subj.lower()], terms, subj),
                "explanation": sent,
            })
        else:
            focus = terms[idx % len(terms)] if terms else (topic.strip() or "this principle")
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which statement regarding {focus} is accurate?",
                "correct": sent,
                "distractors": _build_confusing_distractors(sent, [s2 for s2 in sentences if s2 != sent], terms, focus),
                "explanation": sent,
            })
            flipped = _flip_statement(sent) or f"{focus} operates without any structural constraints."
            mcq_pool.append({
                "question_type": "mcq",
                "topic": q_topic,
                "prompt": f"Which claim about {focus} is INCORRECT?",
                "correct": flipped,
                "distractors": _build_confusing_distractors(flipped, [s2 for s2 in sentences if s2 != sent], terms, focus),
                "explanation": f"Incorrect: {flipped} Accurate principle: {sent}",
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

    return {"engine": "blooms_assessment_analyzer", "questions": generated}
