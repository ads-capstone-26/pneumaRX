# PneumaRX

PneumaRX 是基于 Pneuma-Seeker 的临床数据查询工作流：检索相关表 → 生成 IntentSpec → 生成并只读执行 SQL → 核查结果。默认使用多路 BM25 top-5 初选、限量关联补表及一次拒答前补查，并使用 hybrid reviewer，支持 MIMIC-III 及显式配置的数据集。

## 安装与运行

需要 Python 3.12+ 和 uv。在仓库根目录执行：

```bash
uv sync --frozen --all-packages --extra live
cp .env.example .env
```

在 `.env` 中设置模型与 API key。离线示例使用虚构数据，不调用模型：

```bash
uv run python main.py demo --output runs/demo.json
```

准备本地 MIMIC-III 数据：

```bash
uv run python main.py data-processing all \
  --mimic-dir /path/to/MIMIC_III \
  --db data/mimic_iii/mimic_iii.db --output runs/preparation.json
```

使用已批准的数据处理端点运行真实查询：

```bash
uv run python main.py run \
  --question 'How many distinct hospital admissions are recorded?' \
  --db data/mimic_iii/mimic_iii.db \
  --allow-private-llm --output runs/answer.json
```

`--model` 指定模型；`--table-top-k` 调整检索数量；`--table-retrieval all` 使用全表；`--reviewer sanity|llm|hybrid|pending` 选择复核方式。各组件的参数见 `python main.py <组件> --help`。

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
