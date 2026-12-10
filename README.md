# A study assistant for DSAI course notes (team Fine-Tuners)

Kemal Sivro and Volodymyr Rodin, Applied AI 2026-27.

The assistant answers a student's question from one DSAI course's notes. It finds the
relevant passages in the notes and puts them in the prompt of an open model used as
released. The project measures whether finding the right notes helps, and which search
finds them best:

- **B0**: the model with no notes (the floor),
- **B1**: BM25 keyword search, top 5 passages (the baseline to beat),
- then an embedding search and a hybrid of the two, with the same model, prompt and split.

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
| `notebooks/vault_qa.py` | Code the notebooks share: questions, notes index, prompts, model calls, grading. |
| `notebooks/make_grading_page.py`, `notebooks/make_sample_sources.py` | Build the hand-grading page and the passages each sample answer cites. |
| `results/` | Every B0 and B1 answer on the dev questions (`<run>.jsonl`, with the model id, provider, settings, date and passages used) and the model grader's grade of each (`<run>.grades.jsonl`). |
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
`openai/gpt-oss-20b` to Groq and `google/gemini-3.5-flash-lite` to Google AI Studio.

Then run the notebooks in order from `notebooks/`. Notebook 02 and the grading in 03 stop
on a provider's daily limit; run the cell again later and it continues where it stopped.
The test split and the classmate questions are not read until the final evaluation.
