"""grades/sample50_sources.jsonl: the passages each sample answer was given, rebuilt from the notes
and results at commit 25c290c (when the sample was drawn), checked against the stored source names.

Usage (from the repository root): python notebooks/make_sample_sources.py .
"""
import csv
import io
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
root = Path(sys.argv[1])
sys.path.insert(0, str(root / "notebooks"))
import vault_qa as vq  # noqa: E402

COMMIT = "25c290c"
tmp = Path(tempfile.mkdtemp())
archive = subprocess.run(["git", "-C", str(root), "archive", COMMIT, "courses"], capture_output=True, check=True).stdout
tarfile.open(fileobj=io.BytesIO(archive)).extractall(tmp, filter="data")
vq.COURSES = tmp / "courses"
old = {}
for line in subprocess.run(["git", "-C", str(root), "show", f"{COMMIT}:results/B1_bm25.jsonl"],
                           capture_output=True, check=True).stdout.decode("utf-8").splitlines():
    r = json.loads(line)
    old[r["qid"]] = r
with (root / "grades" / "sample50_key.csv").open(encoding="utf-8") as f:
    key = list(csv.DictReader(f))
indexes, out, mismatch = {}, [], 0
for k in key:
    passages = []
    if k["run"] == "B1_bm25":
        r = old[k["qid"]]
        if r["course"] not in indexes:
            indexes[r["course"]] = vq.CourseIndex(r["course"])
        found = indexes[r["course"]].search(r["question"], 5)
        if [p["source"] for p in found] != [p["source"] for p in r["retrieved"]]:
            mismatch += 1
        passages = [{"source": p["source"], "text": p["text"]} for p in found]
    out.append({"item": k["item"], "run": k["run"], "qid": k["qid"], "passages": passages})
(root / "grades" / "sample50_sources.jsonl").write_text(
    "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out), encoding="utf-8")
print(f"{len(out)} items, {sum(1 for o in out if o['passages'])} with passages, {mismatch} not matching the stored sources")
