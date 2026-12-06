# B0 and B1 on the dev questions

Team Fine-Tuners (Kemal Sivro, Volodymyr Rodin). Due Monday 14 December 2026.
The numbers come from `notebooks/04_agreement_and_comparison.ipynb`.

## What ran

| | B0 | B1 |
|---|---|---|
| Notes in the prompt | none | 5 passages from BM25 over the course's notes |
| Model | `openai/gpt-oss-20b` | `openai/gpt-oss-20b` |
| Served by | Groq | Groq, through OpenRouter pinned to Groq |
| Settings | temperature 0, reasoning effort low, at most 1000 tokens | same |
| Date | 5 December 2026 | 5 December 2026 |
| Questions | 706 dev questions: 684 from the courses, 22 unanswerable | same |

The four answers sheet named Llama 3.1 8B. On 5 December Groq's free tier no longer offered
it, so both runs use `openai/gpt-oss-20b` (open weights, Apache 2.0). Every answer in
`results/` records the model id the API reported, the provider, the settings and the date.
The test split and the classmate questions were not read.

## Can the model grade?

Both of us graded the same 50 dev answers (25 from each run, drawn at random, run hidden),
and so did the model grader (`gemini-3.5-flash-lite`). Each of us gave a grade before seeing
the model's.

| Pair | Agreement | Cohen's kappa |
|---|---|---|
| Kemal / Volodymyr | 80% | 0.61 |
| Model / Kemal | 86% | 0.70 |
| Model / Volodymyr | 86% | 0.70 |

The rule from the Week 6 handout: the model grades the rest only if its kappa with each of
us is at most 0.1 below ours (here 0.51). It is 0.70, so the model's grades of all 1,412 dev
answers are used below.

The tags were less consistent than the grades. Kemal put "unsupported citation" on 17 of the
23 sample answers that cite a passage and on none of the others; Volodymyr and the model used
it on none. The grading page did not show the cited passages, so nobody could check a
citation, and the tag measured whether an answer cites, not whether the citation holds. We
do not report it from this round. The page now shows the sources under each answer.

## Results

| | B0 | B1 |
|---|---|---|
| Dev course questions correct (684) | **69.9%** (66.4 to 73.2) | **75.9%** (72.5 to 79.2) |
| Partial / incorrect | 67 / 139 | 48 / 117 |
| Unanswerable handled (22) | 4 | 17 |
| of which "not covered" (17) | 1 | 17 |
| of which false premise corrected (5) | 3 | 0 |
| Answers "Not covered" on a question the notes answer | 0 | 82 |
| Empty answers / cut at 1000 tokens | 3 / 22 | 1 / 12 |

The interval is a 95% bootstrap interval. On the same 684 questions, B1 is right where B0
was wrong 137 times, and B0 is right where B1 was wrong 96 times.

| Course | n | B0 | B1 |
|---|---|---|---|
| AAI | 15 | 33% | 93% |
| ADS2 | 76 | 83% | 78% |
| CDA | 102 | 65% | 58% |
| DMS | 86 | 76% | 52% |
| LUGD | 127 | 65% | 90% |
| MAI3 | 98 | 89% | 90% |
| MLPR | 27 | 70% | 89% |
| MLST | 37 | 70% | 76% |
| MLUT | 6 | 100% | 83% |
| RAI | 31 | 52% | 77% |
| RF | 79 | 54% | 75% |

B1 helps most where the course has its own terms and examples (AAI, LUGD, RAI, RF) and
hurts where the questions are general knowledge the model already has (DMS, CDA). Most of
the loss comes from one behaviour: B1 answers "Not covered in the notes." 82 times on
questions the notes are supposed to answer, 37 of them in DMS.

## Five errors

**1. A fluent wrong answer with a citation (dms:matlab-dot-compute, B1).** Asked what
`a.*b` and `a*b` give for two 1x3 row vectors, B1 gets `a.*b` right and then says `a*b` is
32, citing passage [4]. The reference says it is an error, because the inner dimensions do
not match, and passage [4] (the operators section of the MATLAB introduction) says the same:
`a*b` "needs matching inner dimensions". The answer is confident, well formatted and backed
by a citation that says the opposite.

**2. A false premise answered with "not covered" (unanswerable:u35, B1).** "Why can
Dijkstra's algorithm be used on graphs with negative edge weights?" The passages included the
Bellman-Ford section, which says Dijkstra needs non-negative weights. B1 replied "Not covered
in the notes." instead of correcting the premise. B0 corrected it. B1 did the same on four of
the five false-premise questions: the prompt's rule to say "not covered" wins over the rule to
correct a false premise.

**3. A false premise accepted (unanswerable:u37, B1).** "Why does cosine similarity treat a
user whose ratings are the mirror image of yours as very dissimilar?" B1 agrees and explains
that the cosine is close to -1. The notes give 0.76 for that example: cosine sees the two
users as fairly similar, and only Pearson gives -1.

**4. A retrieval miss (dms:matlab-name, B1).** "What does the name MATLAB stand for?" The
answer, MATrix LABoratory, is in `labs/00-matlab-introduction.md`, but none of the five BM25
passages came from that section, so B1 said "not covered". B0 answered from what the model
knows. This is the kind of miss an embedding or hybrid search should reduce.

**5. A wrong computation (lugd:t1-shrinkage, B1).** Shrinkage with beta = 10 on three
neighbours: B1 uses the right factor |I|/(|I|+10) but multiplies it by 0.95 for every
neighbour instead of each neighbour's own similarity, leaves out the third neighbour and
gives no order. Its second value is 0.76 where the reference has 0.56.

## What the numbers do not tell

Some of the 82 "not covered" answers are faithful: the question comes from a lab preparation
set whose answer is not in the notes (for example `lsim` in DMS lab 2). Grading against the
reference counts those as wrong, so B1 is slightly underrated. We have not yet separated the
retrieval misses from the questions the notes do not cover.

## Next

- Run the embedding and the hybrid search with the same model, prompt and split.
- On the dev unanswerable questions, change the prompt so a false premise is corrected rather
  than answered with "not covered", and rerun B1 on dev.
- Mark which dev questions the notes actually answer, so a faithful "not covered" is not
  counted as wrong.
