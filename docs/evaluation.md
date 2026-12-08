# Evaluation summary

## 2026-11-30: Small-sample comparison of native Seeker and current RX

Eight questions (six answerable and two unanswerable) were selected by stratified sampling from the local official EHRSQL 2024 MIMIC-IV demo materials, excluding exact questions and exact templates used in earlier runs. This was not a complete holdout of template families and did not include EHRAgent. Both systems used gpt-6.1-terra, seed 42, the same database snapshot, and the same public background information. RX used the default `single` strategy with full hybrid review; Seeker used its native conductor/materializer workflow. Reference answers and intent labels were withheld during model execution.

| Metric | Seeker | RX |
|---|---:|---:|
| Strict native-answer correctness on answerable questions | 2/6 (33.3%) | 4/6 (66.7%) |
| All verified intent constraints satisfied in the first main plan | 6/8 | 6/8 |
| All verified intent constraints satisfied in the final state | 6/8 | 6/8 |
| Incorrect refusals on answerable questions | 0/6 | 1/6 |
| Correct answerability judgments on unanswerable questions (offline semantic review) | 2/2 | 2/2 |
| LLM calls in the reported runs | 60 | 31 |
| LLM tokens in the reported runs | 422,377 | 157,560 |

RX's strict answer accuracy was 33.3 percentage points higher, with 62.70% fewer LLM tokens and 48.3% fewer calls in the reported runs. Strict scoring compared native results directly using a frozen comparator, without dropping extra columns or manually extracting values from the final text. The two questions answered correctly only by RX mainly reflected the output contract for scalar or single-column time results, rather than an advantage in intent understanding. The paired outcomes were two RX-only wins and zero Seeker-only wins, with exact McNemar p=0.50; the sample does not support a statistically significant improvement.

Intent results used 41 semantic requirements frozen before execution and an offline review assisted by a single reviewer, without independent adjudication by two reviewers. Individual requirements passed were 39/41 for Seeker and 35/41 for RX; RX also had three mismatches and three requirements without verifiable evidence after early refusal. Seeker may perform an `assumption_check` before its first main plan, and the systems use different retrieval mechanisms. This comparison therefore was not a causal ablation that changed only IntentSpec, and it did not validate the experimental joint strategy or the team's probability formula.

Remaining RX issues included an incorrect refusal caused by linking cost events; both systems also failed to follow the benchmark's tied-ranking convention. The frozen refusal regex missed a passive construction in one Seeker answer, yielding an original automatic score of 1/2. The 2/2 in the table comes explicitly from a separate offline semantic review, so the parser miss is not counted as an RX advantage. Some correct results retained `insufficient_evidence` and limitations rather than being forced to `passed`.

Usage records were complete for all 91 LLM calls across the 16 reported results. Seeker also used 248 query-embedding tokens; historical indexing costs were not included. Infrastructure interruptions and network timeouts incurred another 32,724 known tokens, while three additional calls lacked usage records. These were logged separately, excluded from the reported performance table, and not assumed to be free. Full records are stored locally in `output/intent-seeker-rx-pilot-20261130/` and are not distributed with this minimal branch.

## Regression checks on development questions after general fixes

The following checks used selected, known development questions, not new independent test sets. They compare RX before and after fixes and should not be combined with the Seeker comparison.

| Fix scope | Strict native-answer correctness: before → after | Other results |
|---|---:|---|
| Retrieval omissions and incorrect review blocking, six questions | 0/6 → 6/6 | Incorrect refusals 6/6 → 0/6; tokens 102,154 → 124,223; review passed on 5/6 |
| Date/time and empty-result output, four questions | 0/4 → 4/4 | No manual extraction; tokens 125,986 → 130,578; three retained `insufficient_evidence` |
| Continuous time differences, column names, and case-sensitivity metadata, six questions, default single strategy | 5/6 → 6/6 | Initial intent constraints satisfied on 5/6 → 6/6; tokens 165,693 → 182,462 |
| The same six questions, experimental joint strategy | 3/6 → 5/6 | Initial intent constraints satisfied on 6/6 → 4/6; incorrect refusals remained at 1/6; tokens 165,487 → 201,573 |

These results cannot be pooled into an overall accuracy, and the improvement in final answers under the joint strategy should not be described as improved intent recognition. The general fixes do not use question-ID-specific rules. Production logic does not read reference answers and retains review and bounded repair. The local offline regression suite passed 328 tests before that commit.

## 2026-11-08: Historical controlled development experiment with 24 questions

Experiment date: 2026-11-08. Model: gpt-6.1-terra. Native Seeker, Direct SQL, and controlled RX each ran once on 24 targeted EHRSQL-style questions (18 answerable and six unanswerable), for 72 runs in total. Reference results were independently cross-checked with SQL and Pandas, keeping questions, data, and candidate evidence consistent.

| System | Correct answers delivered /18 | Correct refusals /6 | LLM tokens | Mean time per question |
|---|---:|---:|---:|---:|
| Seeker | 16 (strict format/precision) | 6 | 1,371,006 | 22.98 seconds |
| Direct, without IntentSpec | 18 | 6 | 171,664 | 3.13 seconds |
| RX, before review | 18 | 6 | 348,338 | 22.21 seconds |
| RX, after review | 18 | 6 | 449,401 | 32.64 seconds |

The RX before-review and after-review entries are two stages of the same execution; their costs must not be added together. Token counts cover all questions, including refusals, but exclude embeddings and startup failures.

**Effect of fixes:** After fixing metadata loss for tables with identical structures and interference from evaluation-format instructions, RX recovered from 16/18 to 18/18. Token usage including review increased from 437,587 to 449,401 (+2.7%). Simple queries, multi-table queries, and temporal aggregation each reached 6/6; the multi-table group had previously scored 4/6.

**Cost and accuracy:** RX used 67.2% fewer tokens than Seeker but 2.62 times as many as Direct. Direct also answered every question correctly, so these results did not establish that IntentSpec improved generation accuracy.

**Seeker scoring:** Native text answers were checked through local offline transcription, without filling in values from intermediate results. The two strict mismatches involved extra diagnosis columns and rounding in the final answer. Both computed values were correct when checked against the explicitly requested columns. If only the requested computed values were scored, all three systems would reach 18/18; formatting differences should not be interpreted as an RX advantage in SQL semantics.

**Review:** All 18 correct candidates passed review, with 0/18 incorrectly blocked and an additional 101,063 tokens used. There were no naturally incorrect candidates, so an error-detection rate could not be estimated. A separate pre-fix check used 16 correct or deliberately erroneous inputs: it blocked 8/8 errors and incorrectly blocked 0/8 correct results. This was a historical supplementary experiment, not repeated in this run, and does not establish a general 100% error-detection rate.

**Scope and traceability:** This was a regression check on the same development questions, not an official EHRSQL evaluation or validation on unseen questions. Controlled RX used frozen candidates with UMLS, memory, and upstream adjustment disabled, while retaining one SQL repair attempt and the hybrid reviewer. Costs, timing, and model output may vary across runs. Full requests, SQL, results, source/input hashes, and token accounting records remain local and are not distributed with this branch.

**Additional cost accounting:** The reported runs used 1,992,071 LLM tokens; retries after local registration failures added 17,337, and embeddings added 822, for a recorded total of 2,010,230. Sandbox connection failures without usage records were logged separately and were not assumed to incur zero charges.
