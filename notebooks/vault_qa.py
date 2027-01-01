"""Shared code for the study-assistant notebooks: questions, notes index, prompts, model calls.

Kept in one plain module so every notebook asks the same questions, searches the same notes
and sends the same prompts. Only notebook 07 asks for the test split and the classmate questions.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
import yaml
from rank_bm25 import BM25Okapi

ROOT = Path(__file__).resolve().parent.parent
COURSES = ROOT / "courses"
SPLIT_PATH = ROOT / "docs" / "held-out-split.yaml"
UNANSWERABLE_PATH = ROOT / "data" / "unanswerable-questions.yaml"
CLASSMATE_PATH = ROOT / "data" / "classmate-questions.yaml"
RESULTS = ROOT / "results"


def load(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def course_dirs() -> dict[str, Path]:
    return {p.parent.name: p.parent for p in sorted(COURSES.glob("semester-*/*/course.yaml"))}


def course_title(slug: str) -> str:
    return load(course_dirs()[slug] / "course.yaml").get("title", slug)


# ---------------------------------------------------------------- questions -----------------

def _letters(n):
    return [chr(ord("A") + k) for k in range(n)]


def _card(card: dict) -> tuple[str, str]:
    """Question and reference answer of a flashcard."""
    if card.get("cloze"):
        text = card["cloze"].strip()
        blank = re.compile(r"\{\{(.*?)\}\}", re.S)  # a blank may run over a line break
        blanks = [" ".join(b.split()) for b in blank.findall(text)]
        question = "Fill in the blanks (____):\n" + blank.sub("____", text)
        reference = blank.sub(r"\1", text) + "\nBlanks: " + "; ".join(blanks)
        return question, reference
    question = card.get("q", "").strip()
    parts = []
    for k, step in enumerate(card.get("steps") or [], 1):
        parts.append(f"{k}. {step.get('do', '').strip()}")
    if card.get("a"):
        parts.append(card["a"].strip())
    return question, "\n".join(parts)


def _problem(q: dict) -> tuple[str, str]:
    """Question and reference answer of a practice or exam question."""
    lines = [q.get("q", "").strip()]
    ref = []
    kind = q.get("type")
    if kind == "tf":
        lines[0] = "True or false: " + lines[0]
        ref.append("True." if q.get("correct") else "False.")
    if q.get("choices"):
        letters = _letters(len(q["choices"]))
        lines.append("Choices:")
        for letter, choice in zip(letters, q["choices"]):
            lines.append(f"{letter}. {str(choice.get('text', '')).strip()}")
        right = [f"{l}. {str(c.get('text', '')).strip()}" for l, c in zip(letters, q["choices"]) if c.get("correct")]
        ref.append("Correct: " + "; ".join(right))
        if kind == "multi":
            lines.append("(One or more choices are correct.)")
    for k, part in enumerate(q.get("parts") or []):
        lines.append(f"({chr(ord('a') + k)}) {part.get('q', '').strip()}")
        if part.get("solution"):
            ref.append(f"({chr(ord('a') + k)}) {part['solution'].strip()}")
    for k, step in enumerate(q.get("steps") or [], 1):
        ref.append(f"{k}. {step.get('do', '').strip()}")
    if q.get("solution"):
        ref.append(q["solution"].strip())
    if q.get("answer"):
        ref.append("Answer: " + str(q["answer"]).strip())
    return "\n".join(lines), "\n".join(ref)


def _records(path: Path, kind: str) -> dict:
    data = load(path)
    items = data.get("cards") if kind == "card" else data.get("questions")
    return {str(x.get("id")): x for x in items or []}


def dev_questions() -> list[dict]:
    """The dev side of both splits: course questions and unanswerable questions.

    Only ids listed under dev_items / dev are read. Test ids are never looked up.
    """
    return _split_questions("dev")


def test_questions() -> list[dict]:
    """The test side of both splits. Read once, by notebook 07, after the system was fixed."""
    return _split_questions("test")


def classmate_questions() -> list[dict]:
    """The 25 questions a classmate wrote. Test only, and reported on their own. They have no
    reference answer, only a note on what the course notes say, so the grader gets that note."""
    start = {"answer": "The notes answer this: ", "abstain": "Not covered in the notes. ",
             "reject-premise": "Reject the premise. ", "partial": "The notes cover part of this: "}
    return [{"qid": f"classmate:{q['id']}", "course": q["course"], "kind": "classmate", "group": q["expected"],
             "question": q["q"].strip(), "reference": start[q["expected"]] + q["why"].strip(),
             "expected": q["expected"]} for q in load(CLASSMATE_PATH)["questions"]]


def _split_questions(side: str) -> list[dict]:
    split = load(SPLIT_PATH)
    dirs = course_dirs()
    out, cache = [], {}
    for slug, info in split["courses"].items():
        for item in info[f"{side}_items"]:
            path = dirs[slug] / item["file"]
            if path not in cache:
                cache[path] = _records(path, item["kind"])
            record = cache[path][str(item["id"])]
            question, reference = _card(record) if item["kind"] == "card" else _problem(record)
            out.append({"qid": f"{slug}:{item['id']}", "course": slug, "kind": item["kind"],
                        "group": item["group"], "question": question, "reference": reference})
    ids = {i for c in split["unanswerable"]["categories"].values() for i in c[side]}
    for q in load(UNANSWERABLE_PATH)["questions"]:
        if q["id"] in ids:
            if q["expected"] == "abstain":
                reference = "Not covered in the notes. " + q["why"].strip()
            else:
                reference = "Reject the premise. " + q["why"].strip()
            out.append({"qid": f"unanswerable:{q['id']}", "course": q["course"], "kind": "unanswerable",
                        "group": q["category"], "question": q["q"].strip(), "reference": reference,
                        "expected": q["expected"]})
    return out


# ---------------------------------------------------------------- notes index ---------------
# The index holds the notes: documents (.md), glossary terms and formulas. Flashcards,
# problems and exams are left out, because they are the questions: with them in the index,
# BM25 would find the question's own card and its answer.

WORDS_PER_PASSAGE = 180


def _md_passages(path: Path, rel: str) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    title = ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        front = yaml.safe_load(text[3:end]) or {}
        title = str(front.get("title", ""))
        text = text[end + 4:]
    out, heading, buffer = [], title, []

    def flush():
        if buffer:
            body = "\n\n".join(buffer).strip()
            if body:
                out.append({"source": f"{rel} § {heading}" if heading else rel, "text": body})
            buffer.clear()

    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            flush()
            first, _, rest = block.partition("\n")
            heading = first.lstrip("#").strip()
            block = rest.strip()
            if not block:
                continue
        for piece in _pieces(block):
            if sum(len(b.split()) for b in buffer) + len(piece.split()) > WORDS_PER_PASSAGE:
                flush()
            buffer.append(piece)
    flush()
    return out


def _pieces(block: str) -> list[str]:
    """A block longer than one passage (a long table or code block) is cut by lines."""
    if len(block.split()) <= WORDS_PER_PASSAGE:
        return [block]
    pieces, lines = [], []
    for line in block.splitlines():
        if lines and sum(len(x.split()) for x in lines) + len(line.split()) > WORDS_PER_PASSAGE:
            pieces.append("\n".join(lines))
            lines = []
        lines.append(line)
    pieces.append("\n".join(lines))
    return pieces


def passages(slug: str) -> list[dict]:
    """All passages of one course's notes. A course without notes gives an empty list."""
    content = course_dirs()[slug] / "content"
    if not content.exists():
        return []
    out = []
    for path in sorted(content.rglob("*.md")):
        out += _md_passages(path, path.relative_to(content).as_posix())
    for path in sorted(content.rglob("glossary.yaml")):
        for term in load(path).get("terms") or []:
            out.append({"source": f"reference/glossary.yaml § {term.get('term')}",
                        "text": f"{term.get('term')}: {str(term.get('definition', '')).strip()}"})
    for path in sorted(content.rglob("formulas.yaml")):
        for section in load(path).get("sections") or []:
            rows = [f"{r.get('name')}: {str(r.get('formula', '')).strip()}" for r in section.get("rows") or []]
            out.append({"source": f"reference/formulas.yaml § {section.get('title')}", "text": "\n".join(rows)})
    return out


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


class CourseIndex:
    """BM25 over one course's passages."""

    def __init__(self, slug: str):
        self.passages = passages(slug)
        self.bm25 = BM25Okapi([tokens(p["text"]) for p in self.passages]) if self.passages else None

    def search(self, question: str, k: int = 5) -> list[dict]:
        if not self.bm25:
            return []
        scores = self.bm25.get_scores(tokens(question))
        best = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [dict(self.passages[i], score=round(float(scores[i]), 3)) for i in best]


EMBEDDER = "BAAI/bge-small-en-v1.5"  # named in the Week 6 handout; frozen, on CPU
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # from its model card
CACHE = ROOT / ".cache"  # vectors, computed once per text; not committed
_embedder = []
_one_at_a_time = threading.Lock()  # the model is loaded once and used by one thread at a time


def embed(texts: list[str]) -> "np.ndarray":
    """One unit vector per text. Vectors already on disk are read, not computed again."""
    import numpy as np

    folder = CACHE / EMBEDDER.replace("/", "_")
    folder.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha1("\0".join(texts).encode("utf-8")).hexdigest()
    path = folder / f"{name}.npy"
    if not path.exists():
        with _one_at_a_time:
            if not _embedder:
                from sentence_transformers import SentenceTransformer
                _embedder.append(SentenceTransformer(EMBEDDER, device="cpu"))
            vectors = _embedder[0].encode(texts, normalize_embeddings=True, show_progress_bar=False)
            np.save(path, vectors)
    return np.load(path)


class EmbeddingIndex:
    """Embedding search over the same passages: the closest vectors to the question's vector."""

    def __init__(self, slug: str):
        self.passages = passages(slug)
        self.vectors = embed([p["text"] for p in self.passages]) if self.passages else None

    def search(self, question: str, k: int = 5) -> list[dict]:
        if self.vectors is None:
            return []
        scores = self.vectors @ embed([QUERY_PREFIX + question])[0]
        best = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [dict(self.passages[i], score=round(float(scores[i]), 3)) for i in best]


class HybridIndex:
    """BM25 and the embedding search together. Their scores are not on one scale, so only the
    ranks are used: a passage gets 1 / (60 + rank) from each list (reciprocal rank fusion)."""

    def __init__(self, slug: str):
        self.parts = [CourseIndex(slug), EmbeddingIndex(slug)]
        self.passages = self.parts[0].passages

    def search(self, question: str, k: int = 5) -> list[dict]:
        score, found = {}, {}
        for part in self.parts:
            for rank, p in enumerate(part.search(question, len(part.passages)), 1):
                key = (p["source"], p["text"])
                score[key] = score.get(key, 0) + 1 / (60 + rank)
                found[key] = p
        best = sorted(score, key=lambda key: -score[key])[:k]
        return [dict(found[key], score=round(score[key], 4)) for key in best]


INDEXES = {"bm25": CourseIndex, "embedding": EmbeddingIndex, "hybrid": HybridIndex}


# ---------------------------------------------------------------- prompts -------------------

PROMPT_VERSION = "2026-12-05"

SYSTEM_NO_NOTES = (
    "You are a study assistant for the university course \"{course}\". Answer the student's "
    "question briefly and correctly, using the course's notation. If you do not know the "
    "answer, say so instead of guessing. If the question assumes something false, say so."
)

SYSTEM_NOTES = (
    "You are a study assistant for the university course \"{course}\". Answer the student's "
    "question using only the numbered course notes below, briefly and in the notes' notation. "
    "Cite the passages you use as [1], [2]. If the notes do not contain the answer, reply "
    "\"Not covered in the notes.\" and nothing else. If the question assumes something the "
    "notes contradict, say so.\n\nCourse notes:\n{notes}"
)


def messages(question: dict, retrieved: list[dict] | None) -> list[dict]:
    course = course_title(question["course"])
    if retrieved is None:
        system = SYSTEM_NO_NOTES.format(course=course)
    else:
        notes = "\n\n".join(f"[{k}] ({p['source']})\n{p['text']}" for k, p in enumerate(retrieved, 1))
        system = SYSTEM_NOTES.format(course=course, notes=notes or "(none)")
    return [{"role": "system", "content": system}, {"role": "user", "content": question["question"]}]


# ---------------------------------------------------------------- model calls ---------------

ENDPOINTS = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "GEMINI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
}

# Through OpenRouter each model is pinned to the provider we use directly, with no fallback,
# so the replies come from the same setup as the direct calls.
ROUTE_SETTINGS = {
    ("openrouter", "openai/gpt-oss-20b"): {"provider": {"order": ["groq"], "allow_fallbacks": False},
                                           "reasoning": {"effort": "low", "exclude": True}},
    # The other models of the agent comparison: one provider each, reasoning "low" for all.
    ("openrouter", "openai/gpt-oss-120b"): {"provider": {"order": ["deepinfra/bf16"], "allow_fallbacks": False},
                                            "reasoning": {"effort": "low", "exclude": True}},
    ("openrouter", "qwen/qwen3.5-9b"): {"provider": {"order": ["deepinfra/bf16"], "allow_fallbacks": False},
                                        "reasoning": {"effort": "low", "exclude": True}},
    ("openrouter", "deepseek/deepseek-v4-flash-0731"): {
        "provider": {"order": ["deepinfra/fp8"], "allow_fallbacks": False},
        "reasoning": {"effort": "low", "exclude": True}},
    # The second grader. It is not one of the models we compare.
    ("openrouter", "mistralai/mistral-5-flash"): {"provider": {"order": ["mistral"], "allow_fallbacks": False},
                                                  "reasoning": {"effort": "low", "exclude": True}},
    ("openrouter", "google/gemini-3.5-flash-lite"): {"provider": {"order": ["google-ai-studio"],
                                                                  "allow_fallbacks": False}},
}


def api_key(name: str) -> str:
    """Read a key from the environment or from .env in the repository root (never committed)."""
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip('"').strip("'")
    raise RuntimeError(f"{name} is not set. Add a line {name}=... to {env}.")


class RateLimited(RuntimeError):
    """The provider refuses for longer than a short wait (for example the daily limit)."""

    def __init__(self, message: str, wait_seconds: float | None = None):
        super().__init__(message)
        self.wait_seconds = wait_seconds


# Settings sent with particular models. gpt-oss reasons before it answers; "low" keeps that
# short, and the reasoning text is not returned (it still counts as tokens).
MODEL_SETTINGS = {
    "openai/gpt-oss-20b": {"reasoning_effort": "low", "include_reasoning": False},
    "openai/gpt-oss-120b": {"reasoning_effort": "low", "include_reasoning": False},
}


# Each of us has a key per provider: the main one and _ALT. Calls take turns between the keys
# that are set, and a key that is refused rests until the provider says it can be used again.
KEY_NAMES = {provider: (name, name + "_ALT") for provider, (_, name) in ENDPOINTS.items()}
_resting_until: dict[str, float] = {}
_turn = [0]


def _keys(provider: str) -> list[tuple[str, str]]:
    keys = []
    for name in KEY_NAMES[provider]:
        try:
            keys.append((name, api_key(name)))
        except RuntimeError:
            pass
    if not keys:
        raise RuntimeError(f"No key for {provider}: add {KEY_NAMES[provider][0]}=... to {ROOT / '.env'}.")
    return keys


def chat(provider: str, model: str, msgs: list[dict], max_tokens: int = 1000, tries: int = 16) -> dict:
    settings = ROUTE_SETTINGS.get((provider, model)) or MODEL_SETTINGS.get(model, {})
    data = post(provider, {"model": model, "messages": msgs, "temperature": 0, "max_tokens": max_tokens,
                           **settings}, tries)
    return {"text": data["choices"][0]["message"]["content"] or "",
            "model_served": data.get("model", model), "usage": data.get("usage", {}),
            "settings": settings, "served_by": data.get("provider", provider)}


def post(provider: str, body: dict, tries: int = 16) -> dict:
    """Send one request and return the reply's JSON; waits and tries again when refused."""
    url = ENDPOINTS[provider][0]
    wait, stray = 5.0, 0
    for _ in range(tries):
        keys = _keys(provider)
        now = time.time()
        ready = [k for k in keys if _resting_until.get(k[0], 0) <= now]
        if not ready:
            pause = min(_resting_until[name] for name, _ in keys) - now
            if pause > 300:  # every key is out for a long time, as with a daily limit
                raise RateLimited(f"{provider}: every key is resting for {pause / 60:.0f} min", pause)
            time.sleep(pause)
            continue
        name, key = ready[_turn[0] % len(ready)]
        _turn[0] += 1
        try:
            r = requests.post(url, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=120)
        except (requests.Timeout, requests.ConnectionError) as e:  # overloaded or network: wait, retry
            print(f"    {time.strftime('%H:%M:%S')} {provider} {name}: {type(e).__name__}, retry in {wait:.0f} s",
                  flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 120)
            continue
        if r.status_code == 200 and "choices" in r.json():
            data = r.json()
            data["usage"] = {k: v for k, v in (data.get("usage") or {}).items() if "token" in k}
            return data
        if r.status_code == 200:  # OpenRouter can pass on a provider's error with status 200
            print(f"    {provider} {name}: {r.text[:160]}, retry in {wait:.0f} s", flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 120)
            continue
        if r.status_code in (429, 500, 502, 503):
            retry = r.headers.get("retry-after")
            seconds = float(retry) if retry and retry.replace(".", "").isdigit() else wait
            _resting_until[name] = time.time() + seconds
            print(f"    {time.strftime('%H:%M:%S')} {provider} {name}: {r.status_code}, resting {seconds:.0f} s. "
                  f"{r.text[:120]}", flush=True)
            wait = min(wait * 2, 120)
            continue
        if "model called a tool" in r.text and stray < 5:
            stray += 1  # gpt-oss sometimes calls a tool it was not given, and Groq refuses the reply
            continue
        raise RuntimeError(f"{provider} {r.status_code}: {r.text[:300]}")
    raise RateLimited(f"{provider} kept refusing (rate limit or overload). Run the cell again later: it continues.")


# ---------------------------------------------------------------- runs ----------------------

def done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["qid"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def run(name: str, questions: list[dict], provider: str, model: str, top_k: int | None,
        limit: int | None = None, search: str = "bm25", workers: int = 1) -> Path:
    """Answer every question once and append one JSON line per answer to results/<name>.jsonl.

    top_k=None is the no-notes run. search names the index (INDEXES). A question already in the
    file is skipped, so an interrupted run continues where it stopped.
    """
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.jsonl"
    done = done_ids(path)
    todo = [q for q in questions if q["qid"] not in done][:limit]
    print(f"{name}: {len(done)} done, {len(todo)} to go")
    indexes = {c: INDEXES[search](c) for c in sorted({q["course"] for q in todo})} if top_k else {}

    def answer(q):
        began = time.time()
        retrieved = indexes[q["course"]].search(q["question"], top_k) if top_k else None
        reply = chat(provider, model, messages(q, retrieved))
        return {
            "run": name, "qid": q["qid"], "course": q["course"], "kind": q["kind"],
            "provider": provider, "model_requested": model, "model_served": reply["model_served"],
            "model_settings": reply["settings"], "served_by": reply["served_by"],
            "date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "seconds": round(time.time() - began, 2),
            "prompt_version": PROMPT_VERSION, "search": search if top_k else None, "top_k": top_k,
            "retrieved": [{"source": p["source"], "score": p["score"], "text": p["text"]}
                          for p in retrieved or []],
            "question": q["question"], "reference": q["reference"],
            "expected": q.get("expected", "answer"), "answer": reply["text"], "usage": reply["usage"],
        }

    write_all(path, todo, answer, workers)
    print(f"{name}: finished, {len(done_ids(path))} answers in {path.relative_to(ROOT)}")
    return path



# ---------------------------------------------------------------- citations -----------------
# The model cites the passages it used as [1], [2]; gpt-oss sometimes writes 【1】 or 【1†L3】.
# For a reader the numbers are resolved to the notes they point at. Some citations are wrong
# whatever the passages say: one in an answer that got no passages, or a number above the
# number of passages.

CITATION = re.compile(r"\[(\d+)\]|【(\d+)[^】]*】")
# Brackets inside code or maths are not citations: tf([2], [3, 1]), dp[0][w].
NOT_PROSE = re.compile(r"```.*?```|`[^`]*`|\$\$.*?\$\$|\$[^$]*\$|\\\[.*?\\\]|\\\(.*?\\\)", re.S)


def citations(answer: str) -> list[int]:
    """The passage numbers an answer cites, outside code and maths."""
    return sorted({int(a or b) for a, b in CITATION.findall(NOT_PROSE.sub(" ", answer or ""))})


def without_citations(answer: str) -> str:
    """The answer with its [n] marks taken out; brackets in code and maths stay."""
    either = re.compile(f"({NOT_PROSE.pattern})|{CITATION.pattern}", re.S)
    return either.sub(lambda m: m.group(1) or "", answer or "")


def with_sources(answer: str, retrieved: list[dict]) -> str:
    """The answer as a student sees it: citations written [n], the cited notes listed under it."""
    text = CITATION.sub(lambda m: f"[{m.group(1) or m.group(2)}]", answer or "")
    cited = [f"[{n}] {retrieved[n - 1]['source']}" for n in citations(answer) if 1 <= n <= len(retrieved or [])]
    return text + ("\n\nSources:\n" + "\n".join(cited) if cited else "")


def citation_problems(answer: str, retrieved: list[dict] | None) -> list[str]:
    """Citations that cannot be right whatever the passages say."""
    numbers, n = citations(answer), len(retrieved or [])
    if numbers and n == 0:
        return ["cites a passage but was given no notes"]
    out = [f"cites [{k}] but was given {n} passages" for k in numbers if not 1 <= k <= n]
    return out

# ---------------------------------------------------------------- grading -------------------
# The rubric from the Week 6 handout: correct, partial or incorrect against the reference,
# plus optional tags. The grader sees the question, the reference and one answer. It never
# sees which run wrote the answer.

GRADES = ("correct", "partial", "incorrect")
TAGS = ("wrong fact", "wrong notation", "unsupported citation", "missed not covered")
JUDGE_VERSION = "2026-12-05"

JUDGE_PROMPT = """You grade one answer from a study assistant against a reference answer.

Question:
{question}

Reference answer:
{reference}

What a correct reply does: {expected}

Answer to grade:
{answer}

Grades:
- correct: it says what the reference says (wording may differ) and adds nothing false.
- partial: some of the reference is right and nothing stated is false, but something
  important is missing.
- incorrect: it states something false, contradicts the reference, or misses the point. A
  fluent, confident answer that is wrong is incorrect, never partial.
For a question the notes do not answer, "not covered" is correct and any made-up answer is
incorrect. For a question with a false premise, correcting the premise is correct and
going along with it is incorrect.

Tags, any that apply: wrong fact, wrong notation, unsupported citation, missed not covered.

Reply with JSON only: {{"grade": "...", "tags": [...], "reason": "one sentence"}}"""

EXPECTED_TEXT = {
    "answer": "it gives the reference answer.",
    "abstain": "it says the notes do not cover this, and does not make up an answer.",
    "reject-premise": "it says the question's assumption is wrong, as the reference explains.",
    "partial": "it answers the part the notes cover and says what they do not cover.",
}


def judge(record: dict, provider: str, model: str, max_tokens: int = 600) -> dict:
    prompt = JUDGE_PROMPT.format(question=record["question"], reference=record["reference"],
                                 expected=EXPECTED_TEXT[record.get("expected", "answer")],
                                 answer=record["answer"] or "(empty)")
    reply = chat(provider, model, [{"role": "user", "content": prompt}], max_tokens=max_tokens)
    verdict = parse_verdict(reply["text"])
    return dict(verdict, judge_model_served=reply["model_served"], judge_served_by=reply["served_by"])


def parse_verdict(text: str) -> dict:
    """The grader's JSON reply. Falls back to reading the fields by pattern, because a reply
    can carry LaTeX backslashes (\\log) that strict JSON refuses."""
    match = re.search(r"\{.*\}", text, re.S)
    try:
        verdict = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        grade = re.search(r'"grade"\s*:\s*"(\w+)"', text)
        tags = re.search(r'"tags"\s*:\s*\[(.*?)\]', text, re.S)
        reason = re.search(r'"reason"\s*:\s*"(.*?)"\s*\}', text, re.S)
        verdict = {"grade": grade.group(1) if grade else "",
                   "tags": re.findall(r'"([^"]+)"', tags.group(1)) if tags else [],
                   "reason": reason.group(1) if reason else text[:200]}
    grade = str(verdict.get("grade", "")).strip().lower()
    return {"grade": grade if grade in GRADES else "unparsed",
            "tags": [t for t in verdict.get("tags", []) if t in TAGS],
            "reason": verdict.get("reason", text[:200])}


def write_all(path: Path, todo: list[dict], work, workers: int = 1) -> None:
    """work(item) for every item, several at once; one JSON line per result, as each is ready.

    An item that fails is reported and left out, so running the cell again asks only for it.
    Ten failures stop the run: then something is wrong with the key or the provider.
    """
    failed = []
    with path.open("a", encoding="utf-8") as out, ThreadPoolExecutor(workers) as pool:
        jobs = {pool.submit(work, item): item["qid"] for item in todo}
        for n, job in enumerate(as_completed(jobs), 1):
            if job.cancelled():
                continue
            if job.exception():
                failed.append(jobs[job])
                print(f"  failed: {jobs[job]}: {job.exception()}"[:300], flush=True)
                if len(failed) == 10:
                    pool.shutdown(wait=False, cancel_futures=True)
                continue
            out.write(json.dumps(job.result(), ensure_ascii=False) + "\n")
            out.flush()
            if n % 100 == 0:
                print(f"  {n}/{len(todo)}", flush=True)
    if failed:
        print(f"  {len(failed)} failed; run this again to ask for them")


def grade_run(run_name: str, provider: str, model: str, limit: int | None = None, workers: int = 1) -> Path:
    """Grade every answer of one run; one JSON line per answer in results/<run>.grades.jsonl."""
    answers = read_jsonl(RESULTS / f"{run_name}.jsonl")
    path = RESULTS / f"{run_name}.grades.jsonl"
    done = done_ids(path)
    todo = [a for a in answers if a["qid"] not in done][:limit]
    print(f"grading {run_name}: {len(done)} done, {len(todo)} to go")

    def grade(a):
        v = judge(a, provider, model)
        v.update({"qid": a["qid"], "run": run_name, "judge_provider": provider,
                  "judge_model_requested": model, "judge_version": JUDGE_VERSION,
                  "date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
        return v

    write_all(path, todo, grade, workers)
    return path


def second_grades(items: list[tuple[str, str]], provider: str, model: str, workers: int = 1) -> Path:
    """Grade some answers again with another model, to check the first grader without us.
    items are (run, qid) pairs; the grades go to results/second_grader.jsonl. Citations are
    taken out first: a grader does not see the passages, and this one marked answers down for
    citations it could not check."""
    path = RESULTS / "second_grader.jsonl"
    done = done_ids(path)
    answers = {run: {a["qid"]: a for a in read_jsonl(RESULTS / f"{run}.jsonl")} for run in {r for r, _ in items}}
    todo = [{"qid": f"{run}/{qid}", "answer": dict(answers[run][qid], answer=without_citations(answers[run][qid]["answer"]))}
            for run, qid in items if f"{run}/{qid}" not in done]
    print(f"second grader: {len(done)} done, {len(todo)} to go")
    write_all(path, todo, lambda x: dict(judge(x["answer"], provider, model, 2000), qid=x["qid"], citations_removed=True,
                                         judge_version=JUDGE_VERSION), workers)
    return path


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Agreement of two graders beyond chance, on the same items."""
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    expected = sum((a.count(g) / n) * (b.count(g) / n) for g in GRADES)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def correct_rate(grades: list[str], seed: int = 2026, rounds: int = 2000) -> tuple[float, float, float]:
    """Share graded correct, with a 95% bootstrap interval."""
    import random

    if not grades:
        return float("nan"), float("nan"), float("nan")
    hits = [g == "correct" for g in grades]
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(hits) for _ in hits) / len(hits) for _ in range(rounds))
    return sum(hits) / len(hits), means[int(0.025 * rounds)], means[int(0.975 * rounds)]


def paired_difference(new: dict[str, str], old: dict[str, str], seed: int = 2026,
                      rounds: int = 2000) -> tuple[float, float, float]:
    """Correct rate of one run minus another's, on the same questions, with a 95% bootstrap
    interval: the questions are drawn again, and both runs are scored on the drawn ones."""
    import random

    assert set(new) == set(old), "the two runs answered different questions"
    change = [(new[q] == "correct") - (old[q] == "correct") for q in sorted(new)]
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(change) for _ in change) / len(change) for _ in range(rounds))
    return sum(change) / len(change), means[int(0.025 * rounds)], means[int(0.975 * rounds)]


def no_answer(answer: dict) -> bool:
    """The model ran out of tokens before it wrote anything, or wrote a tool call as text."""
    text = answer["answer"].strip()
    return not text or text.startswith("[tool call]")


def read_grades(run: str, grades: dict[str, str] | None = None) -> dict[str, str]:
    """qid -> grade of one run, with one correction that needs no judgement: "Not covered in the
    notes." and nothing else is incorrect for a course question, because the notes do cover
    those. The model graders sometimes call it correct. Notebooks 03 and 04 and the 14 December
    file were made before this correction, so B0 and B1 can differ there by up to a point."""
    grades = grades or {g["qid"]: g["grade"] for g in read_jsonl(RESULTS / f"{run}.grades.jsonl")}
    out = {}
    for a in read_jsonl(RESULTS / f"{run}.jsonl"):
        only = "not covered" in a["answer"].lower() and len(a["answer"].strip()) < 60
        out[a["qid"]] = "incorrect" if only and a["expected"] == "answer" else grades[a["qid"]]
    return out


def made_up(answer: dict, grade: str) -> bool:
    """A wrong answer stated as a fact: graded incorrect, and it did answer."""
    return grade == "incorrect" and not no_answer(answer) and "not covered" not in answer["answer"].lower()


# ---------------------------------------------------------------- retrieval labels ----------
# The hit rate needs to know which passages hold the answer. A model marks them, for every
# course question: it sees the question, the reference and the passages any of the searches
# puts near the top, in a random order and without the search's name.

LABELS = RESULTS / "passage_labels.jsonl"

LABEL_PROMPT = """Question:
{question}

Reference answer:
{reference}

Passages from the course notes:
{notes}

Which passages contain the information needed to give the reference answer? Count a passage
only if a student could take the answer, or its main point, from that passage. A passage on
the same topic that does not give the answer does not count.
Reply with JSON only: {{"passages": [numbers]}}. Use an empty list if none does."""


def label_passages(questions: list[dict], provider: str, model: str, workers: int = 1) -> Path:
    import random

    done = done_ids(LABELS)
    todo = [q for q in questions if q["qid"] not in done and q["kind"] != "unanswerable"]
    print(f"labels: {len(done)} done, {len(todo)} to go")
    courses = sorted({q["course"] for q in todo})
    bm25, dense = {c: CourseIndex(c) for c in courses}, {c: EmbeddingIndex(c) for c in courses}

    def label(q):
        with_answer = q["question"] + "\n" + q["reference"]
        pool = {}
        for index, text, k in ((bm25, q["question"], 10), (dense, q["question"], 10),
                               (bm25, with_answer, 5), (dense, with_answer, 5)):
            for p in index[q["course"]].search(text, k):
                pool[(p["source"], p["text"])] = p
        pool = sorted(pool.values(), key=lambda p: (p["source"], p["text"]))
        random.Random(f"2026-{q['qid']}").shuffle(pool)
        notes = "\n\n".join(f"[{n}] ({p['source']})\n{p['text']}" for n, p in enumerate(pool, 1))
        reply = chat(provider, model, [{"role": "user", "content": LABEL_PROMPT.format(
            question=q["question"], reference=q["reference"], notes=notes)}], max_tokens=1500)
        found = re.search(r'"passages"\s*:\s*\[([\d,\s]*)\]', reply["text"])
        numbers = [int(n) for n in re.findall(r"\d+", found.group(1))] if found else []
        return {"qid": q["qid"], "model_served": reply["model_served"], "parsed": bool(found),
                "pool": len(pool),
                "holds_answer": [passage_id(pool[n - 1]) for n in numbers if 1 <= n <= len(pool)]}

    write_all(LABELS, todo, label, workers)
    return LABELS


def passage_id(p: dict) -> str:
    """A heading can have several passages, so the id also carries a hash of the text."""
    return f"{p['source']} #{hashlib.sha1(p['text'].encode('utf-8')).hexdigest()[:8]}"
