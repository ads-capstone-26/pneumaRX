# PneumaRX minimal UI

An English interface with a gray-and-white theme for submitting complete questions and viewing results, SQL, intent, and review details. It calls the existing `main.py run` workflow directly, retaining the default BM25 retrieval, single intent strategy, and hybrid review.

## Installation and configuration

See the [root README](../README.md#local-setup-and-launch) for initial installation, the `.env` template, data preparation, and troubleshooting. No Node/npm or frontend build is required.

Run from the repository root:

```bash
# Show the effective configuration and key source without revealing keys or calling a model
sh ui/start.sh --check-config

# Start the frontend and API using the root .env
sh ui/start.sh

# Run an offline demo without a key or database
sh ui/start.sh --demo --port 8766
```

The default live-mode address is <http://127.0.0.1:8765>; the demo above uses <http://127.0.0.1:8766>. The launcher listens only on the local machine. Keep the terminal open and press Ctrl+C to stop it.

## Configuration and command-line overrides

Precedence is command-line arguments > exported environment variables > `.env` > defaults.

| `.env` variable | Command-line argument | Default |
| --- | --- | --- |
| `LLM_PATH` | `--model` | `gpt-6.1-terra` |
| `PNEUMARX_UI_PORT` | `--port` | `8765` |
| `PNEUMARX_DB` | `--db` | `data/mimic_iii/mimic_iii.db` |
| `PNEUMARX_DATASET` | `--dataset` | `mimic_iii` |
| `PNEUMARX_DATASET_CONFIG` | `--dataset-config` | Built-in MIMIC-III schema |
| `PNEUMARX_QUERY_TIMEOUT` | `--timeout` | `600` seconds |

The legacy experiment variable `FIGURE3_LLM_MODEL` remains supported and takes precedence over `LLM_PATH` in the environment. Unset it when it is not needed to avoid overriding the model setting.

Use `sh ui/start.sh --env-file /path/to/team.env` to select an explicit configuration file; in this case, the root `.env` is not merged. All relative configuration paths are resolved from the repository root. Restart the service after changing `.env` or Python files; refresh the page after changing frontend files.

Model credentials and provider settings come from the shared backend configuration. API keys are not sent to the frontend. Live queries use the backend's `--allow-private-llm` option, so use an approved endpoint.

## Page behavior

Each question runs independently. To clarify a question, add the extra information to the complete question and resubmit it. History exists only on the current page and is cleared on refresh. One query runs at a time; its subprocess is terminated if the timeout is reached.

Results are displayed only through `presentation`: withheld execution results are not shown as answers. For results longer than 100 rows, the page shows only the first 100, while the JSON download retains all results eligible for display. The offline demo accepts only the prefilled example question.

## Connecting the legacy Open WebUI

The service also exposes `/v1/models` and `/v1/chat/completions`. Add the following in the original Open WebUI connection settings:

- Base URL: `http://127.0.0.1:8765/v1`, adjusted to the actual port.
- Model: `pneumarx`.
- API key: the local adapter does not validate it, so `local` is sufficient. Keep the actual model key in PneumaRX's `.env`.

The Open WebUI backend must run directly on the same computer. Inside Docker, `127.0.0.1` refers to the container; this service does not listen on external network interfaces.

The compatibility interface treats only the last user text message as a complete, independent question. It does not support multimodal input, tool calls, or conversation memory. Both ordinary JSON and SSE formats are supported. SSE returns the answer once the full pipeline has finished, rather than streaming individual tokens. Full review may take several minutes.
