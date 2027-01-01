# A study assistant for DSAI course notes (team Fine-Tuners)

Kemal Sivro and Volodymyr Rodin, Applied AI 2026-27.

The assistant answers a student's question from one DSAI course's notes. It finds the
relevant passages in the notes and puts them in the prompt of an open model used as
released. The project measures whether finding the right notes helps, and which search
finds them best:

- **B0**: the model with no notes (the floor),
- **B1**: BM25 keyword search, top 5 passages (the baseline to beat),
- **B2**: embedding search with `bge-small-en-v1.5`,
- **B3**: hybrid, the ranks of BM25 and the embedding search combined,
- **B4**: B3 with the agent's prompt and no tools (the control run for the agent),
- **A1 to A4**: an agent that starts from B3's passages and can search again, open a section
  or calculate before it answers, with four open models.

B0 to B4 and A1 use the same model (`gpt-oss-20b`), questions and split.

Fine-tuning is tried only if prompting cannot fix notation, answer format or citations
(rule in the Week 6 handout).

## What is here

| Path | What it is |
|---|---|
| `courses/` | The data: the course notes, flashcards and practice problems of the DSAI Vault study site, written by us. Past exams, past homework and sample papers are not included. |
| [notebooks/01_open_vault.ipynb](notebooks/01_open_vault.ipynb) | Opens `courses/`, counts notes, cards and problems per course, shows the data-quality problems, and writes the dev/test split. |
| [notebooks/02_baseline_bm25.ipynb](notebooks/02_baseline_bm25.ipynb) | B0 and B1 on the dev questions. Every answer goes to `results/` with the model id, the date and the passages used. |
| [notebooks/03_grade_and_compare.ipynb](notebooks/03_grade_and_compare.ipynb) | Grading (both of us by hand on 50 answers, a model from another family on all of them, blind to the run) and the comparison. |
| [notebooks/04_agreement_and_comparison.ipynb](notebooks/04_agreement_and_comparison.ipynb) | Agreement of the three graders on the 50 sample answers (grades and tags), and B0 against B1 on the dev questions. |
| [notebooks/05_better_search.ipynb](notebooks/05_better_search.ipynb) | B2 and B3 against B0 and B1: how often each search finds the answer, and how often the model then gets it right. |
| [notebooks/06_agent.ipynb](notebooks/06_agent.ipynb) | The agent: what the prompt and the tools each add, four models on quality, tool calls and speed, and a second model that checks the grader. |
| [notebooks/07_test.ipynb](notebooks/07_test.ipynb) | The test set and the classmate questions, scored once with the final system (A4) and four systems to compare it with. |
| `notebooks/agent.py` | The agent: its prompt, its three tools and the loop that runs them. |
| `notebooks/vault_qa.py` | Code the notebooks share: questions, notes index, prompts, model calls, grading. |
| `notebooks/make_grading_page.py`, `notebooks/make_sample_sources.py` | Build the hand-grading page and the passages each sample answer cites. |
| `results/` | Every answer on the dev questions (`<run>.jsonl`; `test_<run>.jsonl` and `classmate_<run>.jsonl` for the other two sets; with the model id, provider, settings, date, passages and tool calls) and the model grader's grade of each (`<run>.grades.jsonl`). `passage_labels.jsonl`: which passages hold the answer to each question, marked by a model. `second_grader.jsonl`: the grades of the second grader. |
| `grades/` | The blind sample of 50 answers: `grade.html` (the grading page), `sample50.csv` (the answers, run hidden), `kemal.csv` and `volodymyr.csv` (our grades), `sample50_key.csv` (which run each answer came from), `sample50_gemini.jsonl` (the model grader's grades) and `sample50_sources.jsonl` (the passages behind each answer). |
| [docs/held-out-split.yaml](docs/held-out-split.yaml) | The split, seed 2026: 669 dev and 306 test questions by topic, and the 41 unanswerable questions by category (22 dev, 19 test). |
| [data/unanswerable-questions.yaml](data/unanswerable-questions.yaml) | 41 questions the notes do not answer, or answer the other way. |
| [data/classmate-questions.yaml](data/classmate-questions.yaml) | 25 questions from a classmate in their own words. Test only, reported separately. |
| [docs/data-cards.md](docs/data-cards.md) | The data cards. |
| [docs/Week_06_Handout_Sivro_Rodin.pdf](docs/Week_06_Handout_Sivro_Rodin.pdf) | Week 6 handout: literature matrix, data cards, the dataset opened. Its counts are from before the past exams were removed. |
| [docs/comparison.md](docs/comparison.md) | The comparison file due 14 December, in the seven parts of the brief: run, baseline, approach, comparison, five errors, open risk and our feedback. Validation numbers only. |
| [docs/Week_08_Four_Answers_Sivro_Rodin.pdf](docs/Week_08_Four_Answers_Sivro_Rodin.pdf) | Week 8 four answers: baseline, split, one metric, one open risk. |

## Running it

```bash
pip install -r notebooks/requirements.txt
```

Put the API keys in a file `.env` in this folder (it is in `.gitignore`):

```
GROQ_API_KEY=...
GEMINI_API_KEY=...
OPENROUTER_API_KEY=...
```

A second key per provider can go in `GROQ_API_KEY_ALT`, `GEMINI_API_KEY_ALT` and
`OPENROUTER_API_KEY_ALT`; calls take turns between the keys that are set. Through OpenRouter
each model is pinned to one provider with no fallback (`ROUTE_SETTINGS` in `vault_qa.py`):
`openai/gpt-oss-20b` to Groq, `google/gemini-3.5-flash-lite` to Google AI Studio, and the
other agent models to DeepInfra.

All answers and grades are in `results/`, so every notebook runs from a clean clone with no
keys and makes no calls. Keys are needed only to run something new. The first embedding
search downloads `bge-small-en-v1.5` (about 130 MB) and keeps its vectors in `.cache/`.

Then run the notebooks in order from `notebooks/`. Notebook 02 and the grading in 03 stop
on a provider's daily limit; run the cell again later and it continues where it stopped.
Only notebook 07 reads the test split and the classmate questions. They were scored once, on
29 December 2026, after the final system was fixed.
