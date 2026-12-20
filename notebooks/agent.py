"""The study assistant as an agent: the same model, with three tools it can call before it answers.

It starts with the same five passages the hybrid run (B3) puts in the prompt. B3 answers from
them at once. The agent may first search again with other words, open the section around a
passage, or do a calculation. Its prompt is also worded differently from B3's, so there is a
control run with this prompt and no tools: agent against control is what the tools add.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import math
import operator
import time
from pathlib import Path

import vault_qa as vq

AGENT_VERSION = "2026-12-20"
FIRST_SEARCH = "hybrid"
TOP_K = 5
MAX_STEPS = 5  # replies with tool calls; after that the model has to answer

START = (
    "You are a study assistant for the university course \"{course}\". Answer the student's "
    "question using only the course notes, briefly and in the notes' notation. The notes found "
    "for the question are below, numbered."
)
ABOUT_TOOLS = (
    " You can call tools to get more:\n"
    "- search_notes: search the notes again, with other words than the question's.\n"
    "- read_section: open the section around a numbered passage, when it looks cut off or "
    "incomplete.\n"
    "- calculate: work out a number. Use it for every calculation.\n"
    "If the notes below already answer the question, answer without tools. If they do not, "
    "search again before you decide."
)
END = (
    " Cite the passages you use as [1], [2]. If the notes still "
    "do not contain the answer, reply \"Not covered in the notes.\" and nothing else. If the "
    "question assumes something the notes contradict, say so.\n\nCourse notes:\n{notes}"
)
SYSTEM = START + ABOUT_TOOLS + END
SYSTEM_NO_TOOLS = START + END  # the control run: the same prompt and settings, without the tools

TOOLS = [
    {"type": "function", "function": {
        "name": "search_notes",
        "description": "Search this course's notes. Returns numbered passages.",
        "parameters": {"type": "object", "required": ["query"], "properties": {
            "query": {"type": "string", "description": "Key terms to look for in the notes"}}}}},
    {"type": "function", "function": {
        "name": "read_section",
        "description": "Read the whole section a numbered passage comes from, and the passages next to it.",
        "parameters": {"type": "object", "required": ["passage"], "properties": {
            "passage": {"type": "integer", "description": "The passage number, as in [3]"}}}}},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "Work out an arithmetic expression, for example (3*4.2 + 10*3.5)/(3+10) or log(8, 2). "
                       "Angles are in radians: cos(radians(30)). Several at once as a list: [2*3, sqrt(2)/2].",
        "parameters": {"type": "object", "required": ["expression"], "properties": {
            "expression": {"type": "string"}}}}},
]


# ---------------------------------------------------------------- tools ---------------------

class ToolError(Exception):
    """A call that cannot be carried out. The message goes back to the model."""


OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
             ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
             ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCTIONS = {"sqrt": math.sqrt, "exp": math.exp, "log": math.log, "ln": math.log, "log2": math.log2,
             "log10": math.log10, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin,
             "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "radians": math.radians,
             "degrees": math.degrees, "abs": abs, "round": round, "min": min, "max": max,
             "floor": math.floor, "ceil": math.ceil, "comb": math.comb}
CONSTANTS = {"pi": math.pi, "e": math.e}


def calculate(expression: str) -> str:
    """Arithmetic only: the expression is read as a tree of numbers, operators and the functions
    above, and nothing else is run. A list gives a list of results."""

    def value(node):
        if isinstance(node, ast.Expression):
            return value(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.Name) and node.id in CONSTANTS:
            return CONSTANTS[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            left, right = value(node.left), value(node.right)
            if isinstance(left, list) or isinstance(right, list):
                raise ToolError("a list holds separate calculations; work out each item inside it")
            # Powers as decimals: a huge one then stops with an error instead of running for hours.
            return OPERATORS[type(node.op)](float(left) if isinstance(node.op, ast.Pow) else left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](value(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS:
            return FUNCTIONS[node.func.id](*[value(a) for a in node.args])
        if isinstance(node, (ast.List, ast.Tuple)):
            return [value(item) for item in node.elts]
        raise ToolError(f"only numbers, + - * / ** and these functions: {', '.join(FUNCTIONS)}")

    try:
        return written(value(ast.parse(expression.strip().replace("^", "**"), mode="eval")))
    except ToolError:
        raise
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError) as e:
        raise ToolError(f"cannot work this out: {e}") from e


def written(result) -> str:
    if isinstance(result, list):
        return "[" + ", ".join(written(r) for r in result) + "]"
    return f"{float(result):.6g}"


class Notebook:
    """The passages shown for one question, numbered in the order they were shown."""

    def __init__(self, index):
        self.index, self.shown = index, []

    def number(self, p: dict) -> tuple[int, bool]:
        for n, old in enumerate(self.shown, 1):
            if (old["source"], old["text"]) == (p["source"], p["text"]):
                return n, False
        self.shown.append({"source": p["source"], "score": p.get("score"), "text": p["text"]})
        return len(self.shown), True

    def show(self, found: list[dict]) -> str:
        """New passages in full; one that is in the conversation already only by its number."""
        out = []
        for p in found:
            n, new = self.number(p)
            out.append(f"[{n}] ({p['source']})\n{p['text']}" if new else f"[{n}] (shown above)")
        return "\n\n".join(out) or "(none)"

    def call(self, name: str, arguments: str) -> str:
        try:
            args = json.loads(arguments or "{}")
        except json.JSONDecodeError as e:
            raise ToolError(f"the arguments are not valid JSON: {e}") from e
        if not isinstance(args, dict):
            raise ToolError("the arguments must be a JSON object")
        if name == "search_notes":
            if not isinstance(args.get("query"), str) or not args["query"].strip():
                raise ToolError("search_notes needs a query")
            return self.show(self.index.search(args["query"], TOP_K))
        if name == "read_section":
            n = args.get("passage")
            if type(n) is not int or not 1 <= n <= len(self.shown):
                raise ToolError(f"read_section needs a passage number from 1 to {len(self.shown)}")
            return self.show(self.section(self.shown[n - 1]))
        if name == "calculate":
            if not isinstance(args.get("expression"), str):
                raise ToolError("calculate needs an expression")
            return f"{args['expression']} = {calculate(args['expression'])}"
        raise ToolError(f"there is no tool called {name}")

    def section(self, p: dict) -> list[dict]:
        """Every passage under the same heading, and the one before and after in the document."""
        every = self.index.passages
        file = p["source"].split(" § ")[0]
        here = [i for i, q in enumerate(every) if q["source"] == p["source"]]
        near = range(max(0, min(here) - 1), min(len(every), max(here) + 2))
        return [every[i] for i in near if every[i]["source"].split(" § ")[0] == file]


# ---------------------------------------------------------------- one question --------------

def ask(question: dict, index, provider: str, model: str, tools: bool = True) -> dict:
    """Answer one question; returns the answer and everything the model did on the way."""
    began = time.time()
    book = Notebook(index)
    notes = book.show(index.search(question["question"], TOP_K))
    system = SYSTEM if tools else SYSTEM_NO_TOOLS
    msgs = [{"role": "system", "content": system.format(course=vq.course_title(question["course"]), notes=notes)},
            {"role": "user", "content": question["question"]}]
    settings = vq.ROUTE_SETTINGS.get((provider, model), {})
    calls, usage, replies = [], {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0}, 0
    while True:
        last = len({c["step"] for c in calls}) >= MAX_STEPS
        body = {"model": model, "messages": msgs, "temperature": 0, "max_tokens": 1500, **settings}
        if tools:
            body.update(tools=TOOLS, tool_choice="none" if last else "auto")
        if last:
            msgs.append({"role": "user", "content": "No more tool calls. Answer the question now."})
        replies += 1
        try:
            data = vq.post(provider, body)
        except RuntimeError as e:
            # Some providers refuse a tool call they cannot read instead of returning it.
            if not any(word in str(e).lower() for word in ("tool", "pars")) or last:
                raise
            calls.append({"step": replies, "tool": None, "arguments": None, "ok": False, "error": str(e)[:300]})
            msgs.append({"role": "user", "content": "Your last tool call could not be read. Call a tool with "
                                                    "valid arguments, or answer the question."})
            continue
        for k in usage:
            usage[k] += (data.get("usage") or {}).get(k) or 0
        reply = data["choices"][0]["message"]
        wanted = [] if last else reply.get("tool_calls") or []
        if not wanted:
            break
        msgs.append({"role": "assistant", "content": reply.get("content") or "", "tool_calls": wanted})
        for c in wanted:
            name, arguments = c["function"]["name"], c["function"].get("arguments") or ""
            try:
                result, error = book.call(name, arguments), None
            except ToolError as e:
                result = error = f"Error: {e}"
            calls.append({"step": replies, "tool": name, "arguments": arguments, "ok": error is None, "error": error})
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": result})
    return {"answer": reply.get("content") or "", "tool_calls": calls, "replies": replies,
            "retrieved": book.shown, "seconds": round(time.time() - began, 2), "usage": usage,
            "model_served": data.get("model", model), "served_by": data.get("provider", provider),
            "model_settings": settings}


def run(name: str, questions: list[dict], provider: str, model: str, limit: int | None = None,
        workers: int = 1, tools: bool = True) -> Path:
    """Like vq.run, for the agent: one JSON line per answer, and a stopped run continues."""
    path = vq.RESULTS / f"{name}.jsonl"
    done = vq.done_ids(path)
    todo = [q for q in questions if q["qid"] not in done][:limit]
    print(f"{name}: {len(done)} done, {len(todo)} to go")
    indexes = {c: vq.INDEXES[FIRST_SEARCH](c) for c in sorted({q["course"] for q in todo})}

    def answer(q):
        return {"run": name, "qid": q["qid"], "course": q["course"], "kind": q["kind"], "provider": provider,
                "model_requested": model, "agent_version": AGENT_VERSION, "search": FIRST_SEARCH, "top_k": TOP_K,
                "date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "question": q["question"], "reference": q["reference"], "expected": q.get("expected", "answer"),
                **ask(q, indexes[q["course"]], provider, model, tools)}

    vq.write_all(path, todo, answer, workers)
    print(f"{name}: finished, {len(vq.done_ids(path))} answers in {path.relative_to(vq.ROOT)}")
    return path
