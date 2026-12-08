# Component interfaces

| Component | Python interface | Inputs and outputs |
|---|---|---|
| Data preparation | `pneumarx_data.main.run(PreparationRequest)` | CSV/configuration → manifest, schema, and quality report |
| Task understanding | `IntentPreparer.prepare(question, dataset_name, ...)` | Question, catalog, and model → IntentSpec / ClarificationNeeded / Unanswerable |
| Query execution | `run_figure3(spec, db, planner, repair)` | Planning view → QueryPlan + ExecutionResult, or a structured failure |
| Result review | `Reviewer.review(ReviewInput)` | Original question, full IntentSpec, plan, and result → ReviewResult |
| Main workflow | `Pipeline.run(question, interactive=True)` | Question → execution trace, review outcome, and presentation |

Shared contracts are defined in `src/pneumarx/contracts/`, and each app's `main.py` provides its CLI/API. `run_figure3` retains its historical function name. The default live workflow uses a hybrid reviewer; constructing a Pipeline directly without injecting a reviewer leaves review pending.

## Table and planning contracts

`IntentSpec.to_figure3_view()` omits fields unrelated to planning while preserving each table's physical path, column descriptions, and limited examples. It does not merge tables with identical structures. The executor supports the legacy `same_layout_tables` format by expanding it before validation and planning. Expansion inherits only column names and types, not descriptions or examples from other tables. Paths, schemas, mappings, and duplicate table names must pass validation.

The live workflow does not send sample rows for task understanding; result review uses the necessary execution results. BM25 retrieves five candidate tables by default, and `retrieval_history` records the retrieval process.

## Statuses and limits

- `needs_clarification` / `unanswerable`: task understanding stops without entering SQL planning.
- `needs_information_adjustment`: requests an upstream adjustment, at most once.
- `success`: SQL execution succeeded. SQL repair is limited to one attempt and counted separately from upstream adjustment.
- `completed`: the reviewer's implemented checks passed.
- `validation_error` / `insufficient_evidence`: an error was detected or the evidence was insufficient.
- `executed_unvalidated`: execution finished with the pending reviewer; the result has not been reviewed.

Review does not automatically trigger SQL repair. `presentation` is the deliverable: results are withheld when an error is detected, and uncertainty is noted when evidence is insufficient. Interpret `answer_validated` together with `validation_scope` and `limitations`. The raw `execution_result` is retained for auditing and does not replace `presentation`.

Full results are kept in memory and local JSON files; previews contain at most 100 rows. Streaming storage for large results and a uniform SQL timeout are not yet implemented.
