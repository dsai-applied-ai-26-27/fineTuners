# Comparison: B0 and B1 on the validation split

Team Fine-Tuners: Kemal Sivro (20015), Volodymyr Rodin (20188). Applied AI 2026-27, due
Monday 14 December 2026.

Every number in this file is a validation number (the dev side of the split). The test split
and the classmate questions were not read.

## 1. Run

- **Who and when.** Kemal Sivro answered and graded the validation questions on 5 December
  2026. One answer, `unanswerable:u34`, was asked again on 9 December 2026 after the AAI notes left
  the data (see the split below).
- **Notebooks.** `notebooks/02_baseline_bm25.ipynb` answers the questions (B0 and B1).
  `notebooks/03_grade_and_compare.ipynb` grades them and prints the primary metric.
  `notebooks/04_agreement_and_comparison.ipynb` computes the grader agreement, the counts
  on the same questions and the table per course. Each runs from the first cell to the last.
- **Clean clone.** On 9 December 2026 notebooks 02 and 03 ran from the first cell to the last in
  a clean clone of the repository with no API keys. Every answer and
  grade was read from `results/`, so nothing was asked again, and both notebooks are saved with
  their output.
- **Split file.** `docs/held-out-split.yaml`, seed 2026, written by
  `notebooks/01_open_vault.ipynb`: the file named in the four answers. Since then two sets of
  questions left the data because they are about how a course is run, not theory: 11 questions
  on course rules (5 December: 6 validation, 5 test) and the AAI notes on seminar project design
  (9 December: 15 validation, 1 test). Both times the split was written again with the same seed
  and no other question changed side. The split is now 669 validation and 306 test course
  questions, 22 validation and 19 test unanswerable questions, and 25 classmate questions (test).
- **Model.** The four answers named Llama 3.1 8B (`llama-3.1-8b-instant` on Groq). On
  5 December Groq's free tier no longer offered it, so B0 and B1 both use `openai/gpt-oss-20b`
  (open weights, Apache 2.0) as released: temperature 0, reasoning effort low, at most 1000
  tokens. B0 went to Groq directly, B1 through OpenRouter pinned to Groq with no fallback. Every
  answer in `results/` records the model id the API reported, the provider, the settings and
  the date.
- **Grader.** `gemini-3.5-flash-lite`, blind to the run, with the rubric correct, partial,
  incorrect. On 50 shared validation answers its Cohen's kappa is 0.70 with each of us, and
  ours with each other is 0.61. The rule from the Week 6 handout (at most 0.1 below ours) holds,
  so the model grades every answer.

## 2. Baseline

B1, from the four answers: BM25 keyword search over the notes of the question's course, with
the top 5 passages in the prompt of the model used as released.

The primary metric, from the four answers: the share of questions whose answer is graded
correct (only "correct" counts). On an unanswerable question, "not covered" or rejecting the
false premise is correct.

| | Questions (validation) | Correct (validation) | 95% interval |
|---|---|---|---|
| Reference: B0, the same model with no notes (the floor named in the four answers) | 691 | **69.0%** | 65.6 to 72.6 |
| Baseline: B1, BM25, top 5 passages | 691 | **75.5%** | 72.5 to 78.7 |

The interval is a 95% bootstrap over the questions (seed 2026) of a single run at
temperature 0. Split by kind (validation): on the 669 course questions B0 gets 70.7% and B1
75.5%; on the 22 unanswerable questions B0 handles 4 and B1 17.

## 3. Our approach

**Not run.** Our approach is an embedding search over the same notes, and a hybrid of BM25
and the embedding search, with the same passages, model, prompt and split. The missing piece:
the embedding index over the notes is not built yet. Both rows are for the 4 January report.

## 4. Comparison

| Row | Method | Correct (validation, 691 questions) |
|---|---|---|
| Reference | B0, no notes | 69.0% (65.6 to 72.6) |
| Baseline | B1, BM25 top 5 | 75.5% (72.5 to 78.7) |
| Our approach | embedding and hybrid search | not run |

The approach did not run, so it does not beat the baseline yet. B1 is 6.5 points above
B0, but the two intervals still overlap a little (B0's reaches 72.6, B1's starts at 72.5), so we do not count it as a clear win of the notes over no notes.
On the same 669 course questions B1 is right where B0 was wrong 128 times, and B0 is right
where B1 was wrong 96 times. Most of B1's losses come from one habit: it answers "Not covered
in the notes." 82 times on validation questions the notes are meant to answer, 37 of them in
DMS.

## 5. Five errors

All five are validation questions. The approach did not run, so its column is "not run" for
each.

**1. `dms:matlab-dot-compute`.** Baseline: asked what `a.*b` and `a*b` give for two 1x3 row
vectors, B1 gets `a.*b` right and then says `a*b` is 32, citing passage [4]. The reference
says it is an error, and passage [4] says the same: `a*b` needs matching inner dimensions.
Approach: not run. Why it is costly: a fluent wrong answer backed by a citation that looks like
support. A student has no reason to doubt it.

**2. `unanswerable:u35`.** "Why can Dijkstra's algorithm be used on graphs with negative edge
weights?" Baseline: B1 answers "Not covered in the notes." although its passages include the
Bellman-Ford section, which says Dijkstra needs non-negative weights. B0 corrected the
premise. Approach: not run. Why it is costly: the false belief is left standing. B1 does this
on 4 of the 5 false-premise questions, because the prompt's rule to say "not covered" wins
over the rule to correct a false premise.

**3. `unanswerable:u37`.** "Why does cosine similarity treat a user whose ratings are the
mirror image of yours as very dissimilar?" Baseline: B1 accepts the premise and explains that
the cosine is close to -1. The notes give 0.76 for that example: cosine sees the two users as
fairly similar, and only Pearson gives -1. Approach: not run. Why it is costly: the answer
confirms a wrong belief with a confident explanation, which is the mistake our metric is for.

**4. `cda:as05`.** "How many passes does A-Priori take, and why is that the thing we count?"
Baseline: BM25 returned the PCY section, which talks about PCY's pass 1 and pass 2, and not the
A-Priori section that says one pass per itemset size. B1 answers "two passes" and cites the PCY
passage. B0, with no notes, answered correctly. Approach: not run. Why it is costly: a
retrieval miss turned into a fluent wrong answer, and the notes made the answer worse than no
notes at all.

**5. `lugd:t1-shrinkage`.** Shrinkage with beta = 10 on three neighbours. Baseline: B1 uses
the right factor |I|/(|I|+10) but multiplies it by 0.95 for every neighbour instead of each
neighbour's own similarity, leaves out the third neighbour and gives no order. Its second value
is 0.76 where the reference has 0.56. Approach: not run. Why it is costly: a confident number a
student would copy into a test answer.

## 6. Open risk

**Still open.** The risk from the four answers: our questions were written from the notes and
reuse their wording, so keyword search looks better here than it would on real student
questions.

- **What changed since 30 November:** nothing is measured on it yet, because the 25 classmate
  questions are test and stay unread. The validation run points the same way: even with
  matching wording, B1 answered "not covered" 82 times on questions the notes answer, so the
  search already misses, and students' own wording should make that more common.
- **Owner:** Kemal Sivro.
- **Next step and date:** score the classmate set once, on its own, with B1 and the approach,
  and put its result beside the test result, by Thursday 31 December 2026 for the 4 January
  report.

## 7. Our feedback

The Week 9 feedback asked for four changes, and all four are done. The four answers now link
to the course repository, `dsai-applied-ai-26-27/fineTuners`
(`docs/Week_08_Four_Answers_Sivro_Rodin.docx` and `.pdf`). Every answer records the exact
model id the API reported, the provider, the settings and the date (`results/B0_no_notes.jsonl`,
`results/B1_bm25.jsonl`), and notebook 02 prints them. `notebooks/02_baseline_bm25.ipynb` is
written and scores the validation split only: it never reads the test split or the classmate
set. From Week 9 on, each of us commits the work we did.
