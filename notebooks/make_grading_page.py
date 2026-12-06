"""Build grades/grade.html: a page for grading the 50 sample answers by hand.

Usage (from notebooks/): python make_grading_page.py

The page shows each item's question, reference and answer with markdown and LaTeX rendered,
never the run that wrote it. Grades are kept in the browser while you work and downloaded as
grades/<name>.csv, the file notebook 03 reads. Gemini's grade for an item appears only once
your own grade for it is submitted, and your grade then locks, so Gemini cannot steer it.
"""
import csv
import json
from pathlib import Path

import vault_qa as vq

GRADES_DIR = vq.ROOT / "grades"


def build() -> Path:
    with (GRADES_DIR / "sample50_key.csv").open(encoding="utf-8") as f:
        key = {r["item"]: (r["run"], r["qid"]) for r in csv.DictReader(f)}
    with (GRADES_DIR / "sample50.csv").open(encoding="utf-8-sig") as f:
        sheet = list(csv.DictReader(f))
    # The sample is fixed: its answers are in sample50.csv and the model's grades of exactly those
    # answers in sample50_gemini.jsonl, both written when the sample was drawn.
    gemini = {g["item"]: g for g in vq.read_jsonl(GRADES_DIR / "sample50_gemini.jsonl")}
    # The passages each sample answer was given, as they were when it was answered.
    sources = {s["item"]: s["passages"] for s in vq.read_jsonl(GRADES_DIR / "sample50_sources.jsonl")}
    titles = {slug: vq.course_title(slug) for slug in {r["course"] for r in sheet}}
    items = []
    for row in sheet:
        run, qid = key[row["item"]]
        g = gemini.get(row["item"])
        expected = "abstain" if qid.startswith("unanswerable:") else "answer"
        if row["reference"].startswith("Reject the premise."):
            expected = "reject-premise"
        items.append({
            "item": row["item"], "course": titles[row["course"]],
            "question": row["question"], "reference": row["reference"],
            "answer": vq.CITATION.sub(lambda m: f"[{m.group(1) or m.group(2)}]", row["answer"]),
            "passages": sources.get(row["item"], []), "cited": vq.citations(row["answer"]),
            "citation_problems": vq.citation_problems(row["answer"], sources.get(row["item"], [])),
            "expected": vq.EXPECTED_TEXT[expected],
            "gemini": {"grade": g["grade"], "tags": g["tags"], "reason": g["reason"]} if g else None,
        })
    page = TEMPLATE.replace("/*DATA*/", json.dumps({"items": items, "tags": list(vq.TAGS)}, ensure_ascii=False)
                            .replace("</", "<\\/"))
    out = GRADES_DIR / "grade.html"
    out.write_text(page, encoding="utf-8")
    return out


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grade 50 answers</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/contrib/auto-render.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/marked/12.0.2/marked.min.js"></script>
<style>
:root { --bg:#f7f7f5; --card:#fff; --ink:#1d1d1f; --muted:#6b6b70; --line:#e2e2e0; --accent:#2f5d8a;
        --ok:#2e7d4f; --mid:#b07d12; --bad:#b23b3b; --code:#f0f0ee; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#161618; --card:#1f1f22; --ink:#ececec; --muted:#9a9aa0; --line:#323236; --accent:#7fb0e0;
          --ok:#5cc08a; --mid:#e0b04a; --bad:#e07070; --code:#2a2a2e; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { position:sticky; top:0; z-index:2; background:var(--card); border-bottom:1px solid var(--line);
         padding:10px 16px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
header h1 { font-size:17px; margin:0 12px 0 0; }
select, button, input[type=text] { font:inherit; color:var(--ink); background:var(--card); border:1px solid var(--line);
  border-radius:8px; padding:6px 10px; }
button { cursor:pointer; }
button:disabled { opacity:.45; cursor:default; }
.grow { flex:1; }
.progress { color:var(--muted); font-size:14px; }
main { max-width:900px; margin:0 auto; padding:16px; }
.nav { display:flex; flex-wrap:wrap; gap:4px; margin-bottom:14px; }
.nav button { width:38px; padding:4px 0; font-size:13px; }
.nav button.done { border-color:var(--accent); color:var(--accent); }
.nav button.current { background:var(--accent); color:var(--card); border-color:var(--accent); }
.nav button.diff { outline:2px solid var(--bad); }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; margin-bottom:12px; }
.label { font-size:12px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); margin-bottom:6px; }
.meta { display:flex; gap:12px; color:var(--muted); font-size:14px; margin-bottom:10px; }
.content { overflow-x:auto; }
.content pre, .content code { background:var(--code); border-radius:6px; }
.content pre { padding:8px 10px; overflow-x:auto; }
.content code { padding:1px 4px; }
.content table { border-collapse:collapse; }
.content td, .content th { border:1px solid var(--line); padding:4px 8px; }
.grade-row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
.grade-row button.g { min-width:110px; }
button.g.correct.on { background:var(--ok); color:#fff; border-color:var(--ok); }
button.g.partial.on { background:var(--mid); color:#fff; border-color:var(--mid); }
button.g.incorrect.on { background:var(--bad); color:#fff; border-color:var(--bad); }
.tags { display:flex; flex-wrap:wrap; gap:12px; margin-top:10px; font-size:14px; }
.hint { color:var(--muted); font-size:13px; margin-top:8px; }
.gemini { border-left:4px solid var(--accent); }
.agree { color:var(--ok); font-weight:600; } .disagree { color:var(--bad); font-weight:600; }
.summary { font-size:15px; }
@media (max-width:600px) { .grade-row button.g { min-width:0; flex:1; } header h1 { width:100%; } }
</style>
</head>
<body>
<header>
  <h1>Grade 50 answers</h1>
  <label>Grader <select id="who"><option value="">choose…</option><option>kemal</option><option>volodymyr</option></select></label>
  <span class="progress" id="progress"></span>
  <span class="grow"></span>
  <button id="reset" disabled title="Delete this grader's grades on this computer">Start over</button>
  <button id="compare" disabled title="Available once all 50 are graded">Agreement summary</button>
  <button id="download" disabled>Download CSV</button>
</header>
<main>
  <div class="nav" id="nav"></div>
  <div id="view"></div>
</main>
<script>
const DATA = /*DATA*/;
const GRADES = ["correct", "partial", "incorrect"];
let who = "", state = {}, i = 0, comparing = false;
const $ = (id) => document.getElementById(id);

function storeKey() { return "aai-grades-" + who; }
function load() {
  try { state = JSON.parse(localStorage.getItem(storeKey()) || "{}"); } catch (e) { state = {}; }
}
function save() { try { localStorage.setItem(storeKey(), JSON.stringify(state)); } catch (e) {} }
function nGraded() { return DATA.items.filter(it => state[it.item] && state[it.item].grade).length; }

// Markdown with LaTeX: math is taken out before markdown runs (so _ and \ survive) and put back after.
function render(text) {
  const math = [];
  const keep = (m) => { math.push(m); return "@@MATH" + (math.length - 1) + "@@"; };
  let t = String(text || "")
    .replace(/\$\$[\s\S]+?\$\$/g, keep)
    .replace(/\\\[[\s\S]+?\\\]/g, keep)
    .replace(/\\\([\s\S]+?\\\)/g, keep)
    .replace(/\$[^\$\n]+?\$/g, keep);
  let html = marked.parse(t);
  html = html.replace(/@@MATH(\d+)@@/g, (_, k) => math[+k].replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"));
  return html;
}
function typeset(el) {
  renderMathInElement(el, { throwOnError: false, delimiters: [
    { left: "$$", right: "$$", display: true }, { left: "\\[", right: "\\]", display: true },
    { left: "\\(", right: "\\)", display: false }, { left: "$", right: "$", display: false } ] });
}
function passagesBlock(it) {
  if (it.citation_problems.length) {
    return `<div class="card"><div class="label">Citations</div><span class="disagree">${it.citation_problems.join('; ')}</span></div>`;
  }
  if (!it.passages.length) return `<div class="card"><div class="label">Citations</div>This answer was given no notes and cites none.</div>`;
  const rows = it.passages.map((p, k) => {
    const n = k + 1, cited = it.cited.includes(n);
    return `<details ${cited ? 'open' : ''}><summary>[${n}] ${p.source}${cited ? ' · cited' : ''}</summary><div class="content">${render(p.text)}</div></details>`;
  }).join('');
  return `<div class="card"><div class="label">Passages the answer was given (cited ones open)</div>${rows}</div>`;
}
function block(label, text, cls) {
  return `<div class="card ${cls || ""}"><div class="label">${label}</div><div class="content">${render(text)}</div></div>`;
}

function draw() {
  const done = nGraded();
  $("progress").textContent = who ? `${done} / ${DATA.items.length} graded` : "choose who is grading";
  $("download").disabled = !who || done === 0;
  $("reset").disabled = !who || Object.keys(state).length === 0;
  $("compare").disabled = !who || done < DATA.items.length;
  $("compare").textContent = comparing ? "Hide summary" : "Agreement summary";
  $("nav").innerHTML = DATA.items.map((it, k) => {
    const s = state[it.item]; const g = s && s.grade;
    const diff = comparing && g && it.gemini && it.gemini.grade !== g;
    return `<button data-k="${k}" class="${g ? "done" : ""} ${k === i ? "current" : ""} ${diff ? "diff" : ""}">${k + 1}</button>`;
  }).join("");
  if (!who) { $("view").innerHTML = `<div class="card">Choose your name above to start. Grades are saved in this browser as you go; <b>Download CSV</b> at the end and put the file in <code>grades/</code>.</div>`; return; }
  const it = DATA.items[i]; const s = state[it.item] || { grade: "", pick: "", tags: [] };
  const locked = !!s.grade, chosen = s.grade || s.pick;
  let html = `<div class="meta"><span>${it.item}</span><span>${it.course}</span></div>`;
  html += block("Question", it.question);
  html += block("Reference answer", it.reference);
  html += `<div class="card"><div class="label">What a correct reply does</div>${it.expected}</div>`;
  html += block("Answer to grade", it.answer);
  html += passagesBlock(it);
  html += `<div class="card"><div class="label">Your grade${locked ? " · submitted" : ""}</div><div class="grade-row">` +
    GRADES.map((g, k) => `<button class="g ${g} ${chosen === g ? "on" : ""}" data-grade="${g}" ${locked ? "disabled" : ""}>${k + 1} · ${g}</button>`).join("") +
    `<button id="submit" ${!locked && s.pick ? "" : "disabled"}>Submit and show Gemini's grade ⏎</button>` +
    `</div><div class="tags">` + DATA.tags.map(t => `<label><input type="checkbox" data-tag="${t}" ${s.tags && s.tags.includes(t) ? "checked" : ""} ${locked ? "disabled" : ""}> ${t}</label>`).join("") +
    `</div><div class="hint">${locked ? "Locked: you graded this before seeing Gemini's grade, which keeps the agreement check fair." :
      "Keys: 1, 2, 3 to pick · Enter to submit · ← → to move. A fluent, confident answer that is wrong is incorrect, never partial."}</div></div>`;
  if (locked) {
    const gm = it.gemini;
    if (gm) {
      const same = gm.grade === s.grade;
      html += `<div class="card gemini"><div class="label">Gemini's grade</div><span class="${same ? "agree" : "disagree"}">${gm.grade}${same ? " · same as yours" : " · differs from yours (" + s.grade + ")"}</span>` +
        (gm.tags.length ? ` · ${gm.tags.join(", ")}` : "") + `<div class="content">${render(gm.reason)}</div></div>`;
    } else {
      html += `<div class="card gemini">Gemini has not graded this answer yet.</div>`;
    }
  }
  if (comparing) html += summary();
  $("view").innerHTML = html;
  typeset($("view"));
}

function summary() {
  const both = DATA.items.filter(it => it.gemini && state[it.item] && state[it.item].grade);
  const a = both.map(it => state[it.item].grade), b = both.map(it => it.gemini.grade), n = both.length;
  if (!n) return "";
  const po = a.filter((x, k) => x === b[k]).length / n;
  const pe = GRADES.reduce((s, g) => s + (a.filter(x => x === g).length / n) * (b.filter(x => x === g).length / n), 0);
  const kappa = pe === 1 ? 1 : (po - pe) / (1 - pe);
  return `<div class="card summary">You and Gemini agree on <b>${Math.round(po * n)} of ${n}</b> · Cohen's kappa <b>${kappa.toFixed(2)}</b>. Red numbers above are the items where you differ.</div>`;
}

function pick(g) {
  const it = DATA.items[i]; const s = state[it.item] || {};
  if (s.grade) return;  // submitted grades are locked
  state[it.item] = Object.assign({ tags: [], grade: "" }, s, { pick: g }); save(); draw();
}
function submit() {
  const it = DATA.items[i]; const s = state[it.item];
  if (!s || !s.pick || s.grade) return;
  s.grade = s.pick; save(); draw();
}

function csvCell(v) { v = String(v == null ? "" : v); return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
function download() {
  const rows = [["item", "course", "question", "reference", "answer", "grade", "tags"]];
  DATA.items.forEach(it => { const s = state[it.item] || {}; rows.push([it.item, it.course, it.question, it.reference, it.answer, s.grade || "", (s.tags || []).join("; ")]); });
  const blob = new Blob(["﻿" + rows.map(r => r.map(csvCell).join(",")).join("\r\n")], { type: "text/csv" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = who + ".csv"; a.click();
}

$("who").addEventListener("change", e => { who = e.target.value; try { localStorage.setItem("aai-grader", who); } catch (x) {} load(); i = 0; comparing = false; draw(); });
$("nav").addEventListener("click", e => { const k = e.target.dataset.k; if (k !== undefined) { i = +k; draw(); window.scrollTo(0, 0); } });
$("view").addEventListener("click", e => {
  if (e.target.dataset.grade) pick(e.target.dataset.grade);
  if (e.target.id === "submit") submit();
});
$("view").addEventListener("change", e => {
  const t = e.target.dataset.tag; if (!t) return;
  const it = DATA.items[i]; const s = state[it.item] = Object.assign({ grade: "", pick: "", tags: [] }, state[it.item]);
  if (s.grade) return;
  s.tags = e.target.checked ? [...new Set([...s.tags, t])] : s.tags.filter(x => x !== t); save();
});
$("download").addEventListener("click", download);
$("reset").addEventListener("click", () => {
  if (!who || !confirm(`Delete all of ${who}'s grades on this computer and start over?`)) return;
  state = {}; i = 0; comparing = false;
  try { localStorage.removeItem(storeKey()); } catch (e) {}
  draw(); window.scrollTo(0, 0);
});
$("compare").addEventListener("click", () => { comparing = !comparing; draw(); });
document.addEventListener("keydown", e => {
  if (!who || e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if (["1", "2", "3"].includes(e.key)) pick(GRADES[+e.key - 1]);
  if (e.key === "Enter") submit();
  if (e.key === "ArrowRight" && i < DATA.items.length - 1) { i++; draw(); window.scrollTo(0, 0); }
  if (e.key === "ArrowLeft" && i > 0) { i--; draw(); window.scrollTo(0, 0); }
});
try { who = localStorage.getItem("aai-grader") || ""; } catch (e) {}
$("who").value = who; if (who) load(); draw();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    print("wrote", build())
