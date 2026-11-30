# PneumaRX

PneumaRX 是基于 Pneuma-Seeker 的临床数据查询工作流：检索相关表 → 生成 IntentSpec → 生成并只读执行 SQL → 核查结果。默认使用多路 BM25 top-5 初选、限量关联补表及一次拒答前补查，并使用 hybrid reviewer，支持 MIMIC-III 及显式配置的数据集。

## 队友本地配置与启动

需要 Python 3.12+ 和 uv。获取仓库后，在仓库根目录操作；不依赖原来的 Seeker UI，也不需要 Node/npm。

### 1. 安装依赖

```bash
cd /path/to/pneumaRX
uv sync --frozen --all-packages --extra live
```

### 2. 集中配置 `.env`

首次配置时复制模板；已有 `.env` 时直接编辑，不要覆盖：

```bash
cp .env.example .env
```

所有本地配置集中在根目录 `.env`。例如使用 OpenAI：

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

把 `OPENAI_API_KEY` 换成自己的 key，`LLM_PATH` 换成团队账号可访问的模型。Azure 用户设置 `USE_AZURE_LLM=true`，填写模板中的 Azure key、endpoint、API version；`LLM_PATH` 使用 Azure deployment 名称。

`.env` 已被 Git 忽略；队友共享 `.env.example`，各自保管 `.env`。凭据只由后端读取，前端没有独立的 env 文件，也不需要配置 API key。

**配置优先级：命令行参数 > 已导出的环境变量 > `.env` > 内置默认值。** 旧终端中的 `OPENAI_API_KEY`、`USE_AZURE_LLM`、`LLM_PATH` 或旧实验变量 `FIGURE3_LLM_MODEL` 可能覆盖 `.env`；后者在环境配置中优先于 `LLM_PATH`。若要使用 `.env` 中的设置，先在当前终端执行：

```bash
unset OPENAI_API_KEY OPENAI_BASE_URL USE_AZURE_LLM LLM_PATH FIGURE3_LLM_MODEL
```

检查实际生效的模型、数据库路径、端口，以及 key 来自环境还是 `.env`：

```bash
sh ui/start.sh --check-config
```

此命令不会输出 key，也不会调用模型或查询数据库。`.env` 修改后需重启服务。

### 3. 准备数据库

数据库不会随 Git 仓库分发。已有数据库时，在 `.env` 的 `PNEUMARX_DB` 填自己的路径。相对路径以仓库根目录为基准，包含空格时用引号包裹。

从本地 MIMIC-III CSV 创建默认数据库：

```bash
uv run python main.py data-processing all \
  --mimic-dir /path/to/MIMIC_III \
  --db data/mimic_iii/mimic_iii.db --output runs/preparation.json
```

其他数据集需要同时设置 `PNEUMARX_DATASET` 和 `PNEUMARX_DATASET_CONFIG`；配置格式见 `examples/datasets/`。`PNEUMARX_*` 运行参数由 UI 启动器读取；直接使用各组件 CLI 时，数据库和数据集仍通过 `--db`、`--dataset` 等参数传入。

### 4. 启动前端和后端

```bash
sh ui/start.sh
```

打开 <http://127.0.0.1:8765>（修改端口时使用对应地址）。保持终端开启，Ctrl+C 停止服务。

| 部分 | 文件 / 地址 | 启动方式 |
| --- | --- | --- |
| 英文灰白色前端 | `ui/index.html`、`ui/app.js`、`ui/style.css` | 同一条 `sh ui/start.sh` |
| 后端 API | `ui/server.py`，`POST /api/query` | 同一条 `sh ui/start.sh` |
| 查询流程 | `main.py run` | 后端收到问题后自动调用 |

真实模式会将查询所需上下文发送至 `.env` 配置的模型服务，使用团队已批准的端点。前端与 API 同源，不需要额外配置 CORS 或前端 API 地址。

首次可输入 `How many distinct hospital admissions are recorded?`，查看结果、View SQL 和 Review details。每次问题独立执行。

### 离线演示与常见问题

没有 key 或数据库时，也能测试完整的虚构数据示例：

```bash
sh ui/start.sh --demo --port 8766
```

打开 <http://127.0.0.1:8766>，保留预填问题并点击 Run query。离线模式仅支持该题，不调用模型。

- **端口被占用**：使用已运行的页面，或在原终端 Ctrl+C；也可用 `sh ui/start.sh --port 8767`。
- **配置没生效**：重启服务，并用 `--check-config` 检查；确认终端没有旧变量覆盖 `.env`。
- **数据库不存在**：检查 `PNEUMARX_DB`，或先运行数据导入；仓库不包含数据库。
- **模型调用失败**：检查 key、模型访问权限、服务商与 endpoint；Azure 的模型名是 deployment 名称。
- **修改界面**：HTML/CSS/JS 修改后刷新浏览器；Python 或 `.env` 修改后重启。

旧 Open WebUI 连接方式及更多参数见 [ui/README.md](ui/README.md)。

## 不使用 UI：命令行运行

命令行组件也从根 `.env` 读取模型凭据：

```bash
uv run python main.py demo --output runs/demo.json
uv run python main.py run \
  --question 'How many distinct hospital admissions are recorded?' \
  --db data/mimic_iii/mimic_iii.db \
  --allow-private-llm --output runs/answer.json
```

`--model` 指定模型；`--table-top-k` 调整检索数量；`--table-retrieval all` 使用全表；`--reviewer sanity|llm|hybrid|pending` 选择复核方式。参数见 `python main.py <组件> --help`。

## 代码结构

- `apps/data-processing/`：数据导入、质量检查和 schema。
- `apps/intent-understanding/`：表检索、术语解析与 IntentSpec。
- `apps/query-execution/`：SQL 规划、校验、只读执行及一次修复。
- `apps/result-validation/`：证据核查和结果展示策略。
- `apps/pipeline/`：组件编排与运行资源。
- `src/pneumarx/`：共享配置、数据库/模型适配器和数据契约。
- `docs/mimic3/*.json`：运行时读取的 schema 与查询规则。

面向用户的输出在 `presentation`；`execution_result` 保留原始执行证据。复核通过仅表示已执行的检查未发现矛盾，不保证答案普遍正确。接口见 [interfaces.md](docs/interfaces.md)。

## 本轮代码更新

统一 IntentSpec、SQL 规划/执行及复核使用的查询语义和输出契约：补充 ICU/药品字典检索与关联表恢复，区分空结果、NULL、缺数据和缺参数；增加连续时间差与日期精度校验，统一标量列名、字典名称及大小写元数据。完整 hybrid 复核及有限修复流程保留。

可用 `--intent-strategy single|hypotheses|joint|joint_shadow` 选择意图策略，默认仍为 `single`。候选解释需要真实问题、schema 或字典证据；实验性权重/支持分数未经概率校准，不能视作准确率。

## 实验结果

2026-11-30 的 8 道新抽样 EHRSQL 2024 MIMIC-IV demo 题中，6 道可回答题的严格原生结果正确率为 RX 4/6（66.7%）、Seeker 2/6（33.3%）；正式 LLM token 为 157,560 对 422,377，RX 少 62.7%。未人工提取答案，RX 保留完整复核，参考答案与模型运行隔离。

两组全部已核验意图/计划约束通过率均为 6/8；本轮优势主要在输出契约与成本，尚不能证明显式 IntentSpec 提高意图识别。RX 有 1/6 错误拒答，Seeker 为 0/6。详细口径、历史结果及局限见 [实验摘要](docs/evaluation.md)。

本分支只交付运行代码、必要配置及简要文档。测试、评测脚本、完整过程报告、数据和运行产物留在本地，由 `.gitignore` 排除。
