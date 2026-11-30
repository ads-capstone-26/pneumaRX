# PneumaRX minimal UI

英文灰白色界面：输入完整问题，查看结果、SQL、意图和核查详情。直接调用现有 `main.py run`，保留默认 BM25、single intent 和 hybrid review。

## 安装和配置

首次安装、`.env` 模板、数据准备和常见问题见 [根 README](../README.md#队友本地配置与启动)。无需 Node/npm 或前端构建。

在仓库根目录运行：

```bash
# 查看生效配置及 key 来源，不显示密钥、不调用模型
sh ui/start.sh --check-config

# 根据根 .env 启动前端与 API
sh ui/start.sh

# 无 key、无数据库的离线演示
sh ui/start.sh --demo --port 8766
```

真实模式默认地址 <http://127.0.0.1:8765>；上述演示地址 <http://127.0.0.1:8766>。启动器只监听本机，终端保持开启，Ctrl+C 停止。

## 配置和命令行覆盖

优先级为命令行参数 > 已导出的环境变量 > `.env` > 默认值。

| `.env` 变量 | 命令行参数 | 默认值 |
| --- | --- | --- |
| `LLM_PATH` | `--model` | `gpt-6.1-terra` |
| `PNEUMARX_UI_PORT` | `--port` | `8765` |
| `PNEUMARX_DB` | `--db` | `data/mimic_iii/mimic_iii.db` |
| `PNEUMARX_DATASET` | `--dataset` | `mimic_iii` |
| `PNEUMARX_DATASET_CONFIG` | `--dataset-config` | 内置 MIMIC-III schema |
| `PNEUMARX_QUERY_TIMEOUT` | `--timeout` | `600` 秒 |

保留兼容旧实验变量 `FIGURE3_LLM_MODEL`，其优先于环境中的 `LLM_PATH`。不需要时请 unset，以免覆盖模型设置。

可以用 `sh ui/start.sh --env-file /path/to/team.env` 显式选择配置文件，此时不合并根 `.env`；所有相对配置路径均以仓库根目录为基准。修改 `.env` 或 Python 后重启服务；修改前端文件后刷新页面。

模型凭据和服务商由共享后端配置读取。API key 不发给前端。运行真实查询会沿用后端的 `--allow-private-llm`，请使用已批准端点。

## 页面行为

每次问题独立执行；澄清时把补充信息加入完整问题后重新提交。历史只存在当前页面，刷新即清空。一次执行一个查询，超时后终止该查询子进程。

结果只按 `presentation` 展示：被 withheld 的执行结果不显示为答案。超过 100 行时页面只展示前 100 行，JSON 下载保留完整的可展示结果。离线演示只接受预填示例问题。

## 连接旧 Open WebUI

本服务同时提供 `/v1/models`、`/v1/chat/completions`。在原 Open WebUI 的连接设置中添加：

- Base URL：`http://127.0.0.1:8765/v1`（根据实际端口修改）。
- Model：`pneumarx`。
- API key：本地适配器不校验，可填 `local`；真正的模型 key 留在 PneumaRX 的 `.env`。

要求 Open WebUI 后端直接运行在同一台电脑上。Docker 中的 `127.0.0.1` 指向容器，本服务未开放网络监听。

兼容接口只取最后一条 user 文本为独立完整问题，不支持多模态、工具调用或对话记忆。支持普通 JSON 和 SSE 格式；SSE 在完整 pipeline 结束后一次返回答案，并非逐 token 输出。完整核查可能需要数分钟。
