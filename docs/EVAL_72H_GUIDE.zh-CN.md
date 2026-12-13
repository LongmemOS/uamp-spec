# 72 小时评测指南 · 十道合成题

[English](EVAL_72H_GUIDE.md) · [日本語](EVAL_72H_GUIDE.ja.md) · [简体中文](EVAL_72H_GUIDE.zh-CN.md)

**先选测试目标。** [十题演练脚本](../examples/eval_10q_walkthrough.py)适用于旧版评测网关，健康检查会核对 UAMP 0.2.0 版本及预定构建标识。验收 [UAMP 1.0.0](../spec/openapi.uamp-v1.0.yaml) 请按[仓库导览](../README.md)启动本地参考服务和一致性测试仪。本地一致性测试无需模型或托管账户。

## 演练能验证什么

**模型与框架可换，业务记忆仍可追溯到原文。** 更换客户端前，先保存授权范围、事件标识、UTF-8 字节区间和摘要。在同等授权下复查相同证据。验真成功只说明字节匹配，回答是否正确仍需另行判断。

[随附样例](../examples/fixtures/uamp_walkthrough_10q.json)包含七次虚构会话，共 140 轮对话。十道题用于协议演练，不能据此推断生产环境表现。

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

## 发起请求前

使用 Python 3.9 以上版本及标准库，从仓库根目录运行。保留断言，不启用优化模式。向运营方申请独立范围和评测窗口，确认实际有效期、配额及保留策略。更换样例版本后使用新的范围和状态文件。

通过受控环境和凭据管理工具配置下表。命令行参数只传服务地址，地址中不得包含身份信息、查询串或片段。回环以外使用 TLS。脚本不预设服务地址。

| 阶段 | 所需配置 | 发送的数据 |
|---|---|---|
| 存储与验真 | `LMOS_EVAL_URL` 或 `--url`，受限的 `LMOS_EVAL_KEY` | 对话、问题、范围、证据标识、区间及摘要 |
| 可选的回答生成 | `READER_BASE_URL` 或 `--reader-url`、`READER_MODEL`、`READER_API_KEY` | 问题、最多 20 条原文片段及事件标识 |
| 可选的判分 | `JUDGE_BASE_URL` 或 `--judge-url`、`JUDGE_MODEL`、`JUDGE_API_KEY` | 问题、待评答案及已有的参考答案 |

本机启动脚本仍会把上表数据发送给配置的服务。自带数据须先获批，并逐一核对三个目的地及各自的授权。回答与判分可能产生费用。脚本在请求返回后估算成本，硬性额度请在服务提供方设置。

## 逐步执行

以下命令适用于 Shell 和 PowerShell。各步共用同一个状态文件。每次都写明 `--step`，默认的 `all` 会执行两个模型步骤。

```sh
python examples/eval_10q_walkthrough.py --step health
python examples/eval_10q_walkthrough.py --step ingest
python examples/eval_10q_walkthrough.py --step recall-verify
python examples/eval_10q_walkthrough.py --step exception-checks
```

| 步骤 | 继续前要检查什么 |
|---|---|
| `health` | 应返回 HTTP 200，版本与构建标识一致，未授权查询应返回 401。任一不符即停止。 |
| `ingest` | 每轮对话应有独立回执。核对原文字节摘要与 `payload_sha256`。 |
| `recall-verify` | 每题请求 `top_k=20`，脚本只对**第一条**结果调用服务验真并在本地复算 SHA-256。查看 `verify_ok` 与 `sha256_match`。引用其他片段前须单独核对。 |
| `exception-checks` | 会多写一条演练数据。未提供或使用无效身份时应返回 401。相同内容同键重试应返回 200 且 `idempotency_replayed` 为真。改动内容后复用原键应返回 409。 |

无需模型时在此停止。若已批准使用模型服务，再运行下面两步。

```sh
python examples/eval_10q_walkthrough.py --step reader
python examples/eval_10q_walkthrough.py --step judge
```

5. **回答生成。** 核对实际返回的模型标识。检查缺少依据时是否明确拒答。
6. **判分。** 对照样例逐项复核结果，尤其关注争议题。另做受控对比时统一使用**认知-on / 认知-off**（Cognition-On / Cognition-Off）。本脚本只运行启用检索的一组。

## 结束与撤权

请运营方撤销授权。原身份仍在当前进程环境中时运行下列命令，完成后移除身份。

```sh
python examples/eval_10q_walkthrough.py --step check-revoked
```

401 只能证明这次请求被拒绝。数据保留或清理结果须另向运营方核实。`.eval_cache/walkthrough_state.json` 及 `--audit-out` 输出可能包含片段、答案和参考信息，须限制访问并按制度清理。

## 异常排查

- 正常请求返回 401 时，先检查授权窗口、服务地址和范围。工单中不要粘贴凭据或完整响应。
- 遇到 409 时，核查原始载荷和重试键。完全相同的请求沿用原键，新写入使用新键。
- 验真失败时停止演练。按左闭右开的字节区间核对 UTF-8 原文，保留空白、换行及 Unicode 形式。
- 使用 `--fixture` 指定与样例同结构、含 `sessions` 和 `questions` 的 JSON 对象，用 `--state-file` 隔离运行状态并记录样例摘要。迁入真实数据前请先阅读[兼容与离线退场政策](../spec/SEMVER_AND_COMPATIBILITY.md)。
