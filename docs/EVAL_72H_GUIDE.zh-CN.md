# 72 小时隔离黑盒盲测使用指南（`eval.longmemos.com`）

**协议版本：** UAMP `v0.2.0`（`OpenAPI 3.1.0`） · **网关地址：** `https://eval.longmemos.com` · **冻结核指纹前缀：** `6fe5dc92`（完整 SHA-256：`6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`）

> **语言：** [English](./EVAL_72H_GUIDE.md) | [日本語](./EVAL_72H_GUIDE.ja.md) | 简体中文（当前）

本指南面向外部独立验真者，提供基于自包含公开验证夹具（[`examples/fixtures/uamp_walkthrough_10q.json`](../examples/fixtures/uamp_walkthrough_10q.json)）、零第三方 Python 依赖、且严格执行 **Stage-S / Stage-A / Stage-J 物理隔离** 的 10 题端到端实机复现流程。

> **口径说明：** 内置 10 题夹具（`uamp-protocol-walkthrough-v1`，共 140 轮，无需下载外部数据集）**仅用于 3 分钟全流程协议、S/A/J 物理 Key 隔离与 SHA-256 验真演练**（原生单次 `top_k=20`，无客户端查询扩展）；完整 10,957 题长程基准成绩请见 [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks) 仓库。外部验真者亦可通过 `--fixture <path>` 传入自定义 JSON/JSONL 评测集完成端到端实测。

---

## 1. 零信任架构：S / A / J 物理分离与 Key 隔离分工

LongMemOS 将确定性记忆读写与检索（**Stage-S**）与下游大模型作答（**Stage-A**）、判分（**Stage-J**）彻底物理拆离：

| 阶段 | 运行位置 | 访问端点 | 使用凭据 | 网络与数据边界 |
| :--- | :--- | :--- | :--- | :--- |
| **Stage-S**（写入、召回与 SHA-256 验真） | 东京隔离沙盒（`eval.longmemos.com`） | `https://eval.longmemos.com/v2/memories/*` | `LMOS_EVAL_KEY`（72 小时限时隔离 Key） | 写入与索引主链路 **0 LLM 调用 / 0 向量模型**；容器无外网出站能力；72h 到期或手动吊销后物理粉碎为 `0` 字节。 |
| **Stage-A**（Reader 作答推理） | **验真者自己本机** | 验真者自备模型端点（如 `deepseek-v4.1-flash-1017` 或兼容端点） | `READER_API_KEY`（验真者自有 Key） | **永远不离开验真者本机**。仅在本地读取 Stage-S 召回的纯文本对话轮次并直连验真者自己的 Reader API。 |
| **Stage-J**（Judge 裁判打分） | **验真者自己本机** | 验真者自备裁判端点（`gpt-4o-2024-08-06`） | `JUDGE_API_KEY`（验真者自有 Key） | **永远不离开验真者本机**。仅在本地比对参考答案并评分。 |

**为什么不分发核心源码或裸二进制，却仍可完整验真：**
- 商业闭源检索核心（`6fe5dc92554adaad94128f44d566c826a95f0dedc332d929e6d3e09f3ab6baba`）部署在只读隔离沙盒后方。
- 每次请求 `/v2/health` 均实时声明 `"core_binary_sha256_prefix": "6fe5dc92"`、`"embedded_models": false` 与 `"write_path_llm_calls": 0`。
- 每条召回结果均附带不可变原文 `sha256_digest` 与 `utf8_byte_span`，可通过 `/v2/memories/verify` 并在本地独立重算 SHA-256，密码学验证零篡改。

---

## 2. 自包含协议验证夹具与 10 题固定清单

全部 **140 条逐轮对话**（覆盖虚构工程协作项目 `Project Horizon` 的 7 个会话）与 10 道标准验证题已内置于 [`examples/fixtures/uamp_walkthrough_10q.json`](../examples/fixtures/uamp_walkthrough_10q.json)（`fixture_id: uamp-protocol-walkthrough-v1`，零外部下载）：

| 序号 | `item_id` | 类别 | 验真侧重点 |
|---:|---|---|---|
| 1 | `uamp_q01` | `factual-id` | 审计工单编号与合规标准精确召回（`SEC-4829`、`SOC 2 Type II`） |
| 2 | `uamp_q02` | `factual-id` | 硬件 SKU 与固件版本精确召回（`HZN-420B`、`v3.4.2`） |
| 3 | `uamp_q03` | `temporal` | 相对星期表达换算具体日期（`2026-03-23`） |
| 4 | `uamp_q04` | `temporal` | 延期改期后最终生产割接日期确认（`2026-05-04`） |
| 5 | `uamp_q05` | `state-update` | 跨会话状态覆盖追踪（最终主区域 `eu-central-1` 法兰克福） |
| 6 | `uamp_q06` | `state-update` | 策略变更覆盖追踪（最终原始遥测日志保留期 `30 days`） |
| 7 | `uamp_q07` | `multi-cue` | 跨会话预算上限与饮食禁忌多约束筛选 |
| 8 | `uamp_q08` | `multi-cue` | 跨会话多区域云算力月度总预算汇总（`$12,000/month`） |
| 9 | `uamp_q09` | `abstention` | 虚假前提/未提及绩效奖金拒答（Abstention） |
| 10 | `uamp_q10` | `abstention` | 虚假前提/未提及差旅航班拒答（Abstention） |

---

## 3. 运行准备（仅依赖 Python 3.9+ 标准库）

复现脚本 [`examples/eval_10q_walkthrough.py`](../examples/eval_10q_walkthrough.py) **仅使用 Python 标准库**，无需安装任何第三方 `pip` 依赖。

配置向 `eval@longmemos.com` 申请的评测 Key 与您自己的 Reader / Judge Key：

```bash
python -m venv .venv
export LMOS_EVAL_KEY="lmos_eval_***REDACTED***"
export READER_BASE_URL="https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
export READER_MODEL="deepseek-v4.1-flash-1017"
export READER_API_KEY="sk-***REDACTED***"
export JUDGE_BASE_URL="https://aihubmix.com/v1"
export JUDGE_MODEL="gpt-4o-2024-08-06"
export JUDGE_API_KEY="sk-***REDACTED***"
```

```powershell
python -m venv .venv
$env:LMOS_EVAL_KEY = "lmos_eval_***REDACTED***"
$env:READER_BASE_URL = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
$env:READER_MODEL = "deepseek-v4.1-flash-1017"
$env:READER_API_KEY = "sk-***REDACTED***"
$env:JUDGE_BASE_URL = "https://aihubmix.com/v1"
$env:JUDGE_MODEL = "gpt-4o-2024-08-06"
$env:JUDGE_API_KEY = "sk-***REDACTED***"
```

*（可替换为任意 OpenAI 兼容 `READER_BASE_URL` / `JUDGE_BASE_URL` 端点；脚本会严格校验上游响应的 `model` 字段与您请求的模型名一致。）*

---

## 4. 六步实机端到端演练

### Step 1｜匿名健康探活、冻结核指纹核验与 `401` 门禁

验证 TLS 1.3 加密传输、核对 `uamp_spec_version: "0.2.0"`、`core_binary_sha256_prefix: "6fe5dc92"`、`embedded_models: false`、`write_path_llm_calls: 0`，并确认无 Key 访问被立即 `HTTP 401` 拒绝：

```bash
curl -sS https://eval.longmemos.com/v2/health | python -m json.tool
python examples/eval_10q_walkthrough.py --step health
```

```powershell
curl.exe -sS https://eval.longmemos.com/v2/health | python -m json.tool
python examples/eval_10q_walkthrough.py --step health
```

![Step 1 健康探活与 401 门禁](./assets/eval-walkthrough/01_health_and_401_guard.png)

---

### Step 2｜Stage-S 逐轮写入（140 轮对话，`0`-LLM 落盘）

读取内置 `uamp_walkthrough_10q.json` 夹具（或通过 `--fixture <path>` 指定自定义 JSON/JSONL 数据集），将 `Project Horizon` 全部 **140 条对话轮次**（覆盖 7 个会话，保留每轮原始 RFC3339 会话时间与说话人）以 `X-LMOS-Consistency: strong` 与确定性 `Idempotency-Key` 写入 `https://eval.longmemos.com/v2/memories/ingest`：

```bash
python examples/eval_10q_walkthrough.py --step ingest
```

```powershell
python examples/eval_10q_walkthrough.py --step ingest
```

![Step 2 Stage-S 逐轮写入](./assets/eval-walkthrough/02_stage_s_ingest.png)

---

### Step 3｜Stage-S 原生召回（`top_k=20`）与双重 SHA-256 验真

逐题调用原生单次 `/v2/memories/recall`（`top_k=20`），并调用 `/v2/memories/verify` 与本地重算核对双重 SHA-256（实测 `10/10 verify_ok=true sha256_match=true`，服务端召回 `P50=63.84 ms`、`P95=69.03 ms`）：

```bash
python examples/eval_10q_walkthrough.py --step recall-verify
```

```powershell
python examples/eval_10q_walkthrough.py --step recall-verify
```

![Step 3 Stage-S 召回与双重 SHA-256 验真](./assets/eval-walkthrough/03_stage_s_recall_and_verify.png)

---

### Step 4｜零信任边界展示：Stage-A 本地 Reader（`deepseek-v4.1-flash-1017`）

脚本在本机读取 Step 3 召回的纯文本轮次，**直接请求验真者自备的 Reader API 端点**（`READER_BASE_URL` + `READER_API_KEY`，响应核验真实模型为 `deepseek-v4.1-flash-1017`），大模型 Key 全程绝不发往 `eval.longmemos.com`：

```bash
python examples/eval_10q_walkthrough.py --step reader
```

```powershell
python examples/eval_10q_walkthrough.py --step reader
```

![Step 4 Stage-A 本地 Reader 直连](./assets/eval-walkthrough/04_stage_a_local_reader.png)

---

### Step 5｜Stage-J 本地 Judge（`gpt-4o-2024-08-06`）评分与 10 题汇总

脚本在本机调用 `gpt-4o-2024-08-06` 逐题评分（无客户端扩展的原生 `top_k=20` 实测 `10/10 = 100.0%`，`10/10` 双重 SHA-256 验真，Stage-A + Stage-J 合计本地模型费用 `$0.01485`）：

```bash
python examples/eval_10q_walkthrough.py --step judge
```

```powershell
python examples/eval_10q_walkthrough.py --step judge
```

![Step 5 Stage-J 本地评分与汇总](./assets/eval-walkthrough/05_stage_j_judge_and_summary.png)

---

### Step 6｜测试结束吊销 Key、0 字节清盘与复验 `401` 失效

评测完成（或达到 72 小时有效期）后，网关侧执行吊销并物理粉碎该沙盒数据至 `0` 字节；客户端立即用同一枚评测 Key 复测 `/v2/memories/recall`，返回 `HTTP 401` 确认彻底失效：

```bash
python examples/eval_10q_walkthrough.py --step check-revoked
```

```powershell
python examples/eval_10q_walkthrough.py --step check-revoked
```

![Step 6 吊销清盘与 401 复验](./assets/eval-walkthrough/06_revoke_purge_401_check.png)

---

## 5. 常见异常路径实测与排查（`401` 与 `409`）

可直接运行脚本内置异常路径测试：

```bash
python examples/eval_10q_walkthrough.py --step exception-checks
```

```powershell
python examples/eval_10q_walkthrough.py --step exception-checks
```

### A. 漏传或传错 `Authorization` 头（`HTTP 401`）

未携带 `Authorization: Bearer <LMOS_EVAL_KEY>` 或携带无效/已吊销 Token 时，网关严格返回 RFC 7807 `application/problem+json`（`error_code: "AUTH_INVALID_TOKEN"`）：

```bash
curl -sS -X POST https://eval.longmemos.com/v2/memories/recall \
  -H "Content-Type: application/json" \
  -d '{"query":"auth probe","top_k":1}' | python -m json.tool
```

```powershell
'{"query":"auth probe","top_k":1}' | curl.exe -sS -X POST https://eval.longmemos.com/v2/memories/recall -H "Content-Type: application/json" --data-binary "@-" | python -m json.tool
```

实际响应体（`401 Unauthorized`）：

```json
{
  "detail": "missing or malformed bearer token",
  "error_code": "AUTH_INVALID_TOKEN",
  "instance": "/v2/memories/recall",
  "status": 401,
  "title": "Unauthorized",
  "type": "https://uamp.longmemos.com/errors/auth-invalid-token"
}
```

### B. 重复写入同 `Idempotency-Key` 载荷冲突（`HTTP 409`）

- 相同 `Idempotency-Key` + **完全一致**载荷重试时，返回 `HTTP 200`（`"idempotency_replayed": true`）与原写入回执；
- 相同 `Idempotency-Key` + **不同**载荷写入时，返回 `HTTP 409`（`IDEMPOTENCY_PAYLOAD_CONFLICT`）：

```json
{
  "detail": "Idempotency-Key reused with different payload",
  "error_code": "IDEMPOTENCY_PAYLOAD_CONFLICT",
  "instance": "/v2/memories/ingest",
  "status": 409,
  "title": "Idempotency Conflict",
  "type": "https://uamp.longmemos.com/errors/idempotency-payload-conflict"
}
```

**处理建议：** 将 `Idempotency-Key` 绑定为 `(scope, turn_id, sha256(raw_payload)[:12])` 等内容确定性摘要；一旦正文修改，必须生成新的 `Idempotency-Key`。

---

## 6. 申请 72 小时 Key 与常见问题（FAQ）

- **如何申请 72 小时评测 Key？** 发送邮件至 **`eval@longmemos.com`**，说明机构/项目代号与预计测试时段，即可获发 72 小时独立隔离 `LMOS_EVAL_KEY`（默认限额：`50,000` 条事件、`200 MiB` 存储、`20 QPS`、`top_k <= 100`）。
- **是否支持自带私有盲测数据集或直接用 `curl` / 自写脚本接入？** 支持。可通过 `--fixture <path>` 传入符合夹具 Schema 的自定义 JSON/JSONL 数据集完成端到端实测；全部端点严格遵循 [`uamp-spec/openapi.yaml`](../uamp-spec/openapi.yaml) 契约，亦可直接使用 `curl`、`sdks/` 下的零依赖 Python / TypeScript SDK 或自研评测脚本接入。完整 10,957 题长程基准成绩见 [`LongmemOS/longmemos-benchmarks`](https://github.com/LongmemOS/longmemos-benchmarks) 仓。
- **如何抓包自证本地大模型 API Key 绝对不会外传？** 可在运行 Step 2–5 时开启 `tcpdump`、Wireshark 或本地代理（`HTTPS_PROXY`）：携带 `LMOS_EVAL_KEY` 的流量仅发往 `eval.longmemos.com`，携带 `READER_API_KEY` / `JUDGE_API_KEY` 的流量仅直连您指定的 LLM 服务商域名。
- **72 小时后测试数据如何清理？** 网关每小时自动巡检清理过期租户，也可随时联系吊销并执行 0 字节物理粉碎清盘。
