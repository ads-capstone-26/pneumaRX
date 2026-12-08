# PneumaRX

PneumaRX is a clinical data query workflow built on Pneuma-Seeker: retrieve relevant tables → construct an IntentSpec → generate and execute read-only SQL → review the results. By default, it uses multi-query BM25 retrieval with an initial top-5 selection, bounded retrieval of related tables, one additional lookup before refusing a question, and a hybrid reviewer. It supports MIMIC-III and explicitly configured datasets.

## Local setup and launch

Python 3.12+ and uv are required. After obtaining the repository, run the following commands from its root directory. The application does not depend on the original Seeker UI or require Node/npm.

### 1. Install dependencies

```bash
cd /path/to/pneumaRX
uv sync --frozen --all-packages --extra live
```

### 2. Configure `.env`

For the initial setup, copy the template. If `.env` already exists, edit it instead of overwriting it:

```bash
cp .env.example .env
```

All local settings are stored in the root `.env` file. For example, to use OpenAI:

```dotenv
USE_AZURE_LLM=false
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://api.openai.com/v1
LLM_PATH=gpt-6.1-terra
PNEUMARX_UI_PORT=8765
PNEUMARX_DB=data/mimic_iii/mimic_iii.db
PNEUMARX_DATASET=mimic_iii
PNEUMARX_DATASET_CONFIG=
PNEUMARX_QUERY_TIMEOUT=600
```

Replace `OPENAI_API_KEY` with your own key and set `LLM_PATH` to a model available to your team account. For Azure, set `USE_AZURE_LLM=true` and fill in the Azure key, endpoint, and API version from the template. Use the Azure deployment name for `LLM_PATH`.

Git ignores `.env`. Share `.env.example` with teammates and keep each person's `.env` private. Only the backend reads credentials; the frontend has no separate environment file and requires no API key configuration.

**Configuration precedence: command-line arguments > exported environment variables > `.env` > built-in defaults.** Existing terminal variables such as `OPENAI_API_KEY`, `USE_AZURE_LLM`, `LLM_PATH`, or the legacy experiment variable `FIGURE3_LLM_MODEL` may override `.env`. Within the environment configuration, `FIGURE3_LLM_MODEL` takes precedence over `LLM_PATH`. To use the settings in `.env`, first run:

```bash
unset OPENAI_API_KEY OPENAI_BASE_URL USE_AZURE_LLM LLM_PATH FIGURE3_LLM_MODEL
```

Check the effective model, database path, port, and whether the key comes from the environment or `.env`:

```bash
sh ui/start.sh --check-config
```

This command does not print the key, call the model, or query the database. Restart the service after changing `.env`.

### 3. Prepare the database

The database is not distributed with the Git repository. If you already have one, set `PNEUMARX_DB` in `.env` to its path. Relative paths are resolved from the repository root; quote paths that contain spaces.

To create the default database from local MIMIC-III CSV files:

```bash
uv run python main.py data-processing all \
  --mimic-dir /path/to/MIMIC_III \
  --db data/mimic_iii/mimic_iii.db --output runs/preparation.json
```

For other datasets, set both `PNEUMARX_DATASET` and `PNEUMARX_DATASET_CONFIG`; see `examples/datasets/` for the configuration format. The UI launcher reads the `PNEUMARX_*` runtime settings. When invoking a component's CLI directly, pass the database and dataset through arguments such as `--db` and `--dataset`.

### 4. Start the frontend and backend

```bash
sh ui/start.sh
```

Open <http://127.0.0.1:8765>, adjusting the address if you changed the port. Keep the terminal open and press Ctrl+C to stop the service.

| Component | File / address | How it starts |
| --- | --- | --- |
| English frontend with a gray-and-white theme | `ui/index.html`, `ui/app.js`, `ui/style.css` | The same `sh ui/start.sh` command |
| Backend API | `ui/server.py`, `POST /api/query` | The same `sh ui/start.sh` command |
| Query workflow | `main.py run` | Invoked automatically when the backend receives a question |

Live mode sends the context needed for the query to the model service configured in `.env`; use a team-approved endpoint. The frontend and API share the same origin, so no additional CORS or frontend API URL configuration is needed.

For a first query, try `How many distinct hospital admissions are recorded?`, then inspect the result, View SQL, and Review details. Each question runs independently.

### Offline demo and troubleshooting

You can try a complete example with fictional data without a key or database:

```bash
sh ui/start.sh --demo --port 8766
```

Open <http://127.0.0.1:8766>, keep the prefilled question, and click Run query. Offline mode supports only this question and does not call a model.

- **Port already in use:** use the running page, stop the existing service with Ctrl+C in its terminal, or run `sh ui/start.sh --port 8767`.
- **Configuration changes have no effect:** restart the service and inspect `--check-config`. Check that old terminal variables are not overriding `.env`.
- **Database not found:** check `PNEUMARX_DB` or run data import first. The repository does not include a database.
- **Model call fails:** check the key, model access, provider, and endpoint. For Azure, the model name is the deployment name.
- **Editing the interface:** refresh the browser after HTML/CSS/JS changes; restart the service after Python or `.env` changes.

See [ui/README.md](ui/README.md) for the legacy Open WebUI connection and additional options.

## Command-line usage without the UI

The command-line components also read model credentials from the root `.env`:

```bash
uv run python main.py demo --output runs/demo.json
uv run python main.py run \
  --question 'How many distinct hospital admissions are recorded?' \
  --db data/mimic_iii/mimic_iii.db \
  --allow-private-llm --output runs/answer.json
```

Use `--model` to select the model, `--table-top-k` to adjust the number of retrieved tables, `--table-retrieval all` to use all tables, and `--reviewer sanity|llm|hybrid|pending` to select the review mode. Run `python main.py <component> --help` for available arguments.

## Code structure

- `apps/data-processing/`: data import, quality checks, and schema definitions.
- `apps/intent-understanding/`: table retrieval, terminology resolution, and IntentSpec construction.
- `apps/query-execution/`: SQL planning, validation, read-only execution, and one repair attempt.
- `apps/result-validation/`: evidence review and result presentation policy.
- `apps/pipeline/`: component orchestration and runtime resources.
- `src/pneumarx/`: shared configuration, database/model adapters, and data contracts.
- `docs/mimic3/*.json`: schema information and query conventions loaded at runtime.

User-facing output is in `presentation`; `execution_result` retains the raw execution evidence. Passing review means that the checks performed found no inconsistency, not that the answer is guaranteed to be correct. See [interfaces.md](docs/interfaces.md) for the interfaces.

## Code updates

Query semantics and output contracts are shared across IntentSpec, SQL planning/execution, and review. Updates include ICU and drug dictionary lookup, recovery of related tables, and distinctions between empty results, NULL values, missing data, and missing parameters. They also add continuous time-difference and date-precision checks and align scalar column names, dictionary names, and case-sensitivity metadata. Full hybrid review and bounded repair remain in place.

Use `--intent-strategy single|hypotheses|joint|joint_shadow` to select an intent strategy; `single` remains the default. Candidate interpretations require evidence from the actual question, schema, or dictionaries. Experimental weights and support scores are not probability-calibrated and should not be interpreted as accuracy.

## Experimental results

In the eight newly sampled EHRSQL 2024 MIMIC-IV demo questions evaluated on 2026-11-30, strict native-result accuracy on the six answerable questions was 4/6 (66.7%) for RX and 2/6 (33.3%) for Seeker. LLM token usage for the reported runs was 157,560 versus 422,377, a 62.7% reduction for RX. Answers were not extracted manually, RX retained full review, and reference answers were kept separate from model execution.

Both systems satisfied all verified intent/plan constraints on 6/8 questions. The observed advantage mainly concerned output contracts and cost; it did not establish that explicit IntentSpec improved intent recognition. RX incorrectly refused 1/6 answerable questions, compared with 0/6 for Seeker. See the [evaluation summary](docs/evaluation.md) for scoring details, historical results, and limitations.

This branch distributes only runtime code, required configuration, and brief documentation. Tests, evaluation scripts, full process reports, data, and run artifacts remain local and are excluded by `.gitignore`.
