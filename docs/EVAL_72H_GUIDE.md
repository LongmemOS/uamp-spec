# 72-hour evaluation guide · ten synthetic questions

[English](EVAL_72H_GUIDE.md) · [日本語](EVAL_72H_GUIDE.ja.md) · [简体中文](EVAL_72H_GUIDE.zh-CN.md)

**Choose the right test.** This [walkthrough](../examples/eval_10q_walkthrough.py) targets the earlier evaluation gateway. Its health check requires that gateway’s UAMP 0.2.0 version and pinned build identity. For the [UAMP 1.0.0 contract](../spec/openapi.uamp-v1.0.yaml) use the [local reference service and conformance suite](../README.md) instead. The local suite does not require a model or hosted account.

## What this exercise checks

Models and frameworks can change while business records remain traceable to the original text. Save the scope, event identifier, UTF-8 byte interval and digest before switching clients. Repeat the checks with equivalent permissions. A matching digest says which bytes were retrieved. It does not establish answer quality.

The [fixture](../examples/fixtures/uamp_walkthrough_10q.json) contains 140 fictional turns in seven sessions. It is a protocol exercise. Do not extrapolate a score from ten questions to a production workload.

| # | `item_id` | Category | Verification Focus |
|---:|---|---|---|
| 1 | `uamp_q01` | `factual-id` | Exact audit ticket ID & compliance standard (`SEC-4829`, `SOC 2 Type II`) |
| 2 | `uamp_q02` | `factual-id` | Exact edge sensor SKU & firmware version (`HZN-420B`, `v3.4.2`) |
| 3 | `uamp_q03` | `temporal` | Relative weekday-to-date resolution (`2026-03-23`) |
| 4 | `uamp_q04` | `temporal` | Rescheduled cutover date resolution (`2026-05-04`) |
| 5 | `uamp_q05` | `state-update` | Superseding region change tracking (`eu-central-1` Frankfurt) |
| 6 | `uamp_q06` | `state-update` | Superseding retention policy change (`30 days`) |
| 7 | `uamp_q07` | `multi-cue` | Multi-constraint synthesis across budget & dietary sessions |
| 8 | `uamp_q08` | `multi-cue` | Cross-session multi-region budget aggregation (`$12,000/month`) |
| 9 | `uamp_q09` | `abstention` | False-premise / unmentioned salary bonus abstention |
| 10 | `uamp_q10` | `abstention` | False-premise / unmentioned travel booking abstention |

## Before the first request

Use Python 3.9+ with the standard library. Run from the repository root without optimization so assertions remain active. Request a disposable scope and an evaluation window from the operator. Confirm the actual expiry, quotas and retention policy. Use a fresh scope and state file for each fixture revision.

Set the following variables using your approved environment and secret manager. Pass only service addresses via flags, with no embedded credentials, query or fragment. Use TLS outside loopback. No service address is selected automatically.

| Stage | Configuration | Data sent |
|---|---|---|
| Storage and verification | `LMOS_EVAL_URL` or `--url`, scoped `LMOS_EVAL_KEY` | Dialogue turns, queries, scope, evidence identifiers, ranges and hashes |
| Optional reader | `READER_BASE_URL` or `--reader-url`, `READER_MODEL` and `READER_API_KEY` | Question and up to 20 excerpts with event identifiers |
| Optional judge | `JUDGE_BASE_URL` or `--judge-url`, `JUDGE_MODEL` and `JUDGE_API_KEY` | Question, proposed answer and reference answer when available |

The reader and judge use chat completion services. Each receives the data shown above even when the script runs locally. Confirm all destinations before introducing custom data. Keep each identity separate. Model steps can incur charges. The cost check is an estimate after requests, so set any hard limit at the provider.

## Run one step at a time

Run the following commands in a shell or PowerShell. Keep the same state file for these steps. Always specify `--step` because the default `all` includes both model calls.

```sh
python examples/eval_10q_walkthrough.py --step health
python examples/eval_10q_walkthrough.py --step ingest
python examples/eval_10q_walkthrough.py --step recall-verify
python examples/eval_10q_walkthrough.py --step exception-checks
```

| Step | What to check before continuing |
|---|---|
| `health` | Expect HTTP 200, the expected build and a 401 response to an unauthenticated query. Stop on a mismatch. |
| `ingest` | Confirm one receipt per turn. Compare each original byte digest with `payload_sha256`. |
| `recall-verify` | For each question the script requests `top_k=20`. It verifies the **first** hit with the service and recomputes its SHA-256 locally. Inspect `verify_ok` and `sha256_match`. Check other excerpts individually before citing them. |
| `exception-checks` | Uses one extra test write. Missing and invalid credentials should return 401. Replaying an identical write should return 200 with `idempotency_replayed`. A changed body with the same key should return 409. |

Stop here for a model-free walkthrough. To evaluate generated answers with approved endpoints, run the next two steps.

```sh
python examples/eval_10q_walkthrough.py --step reader
python examples/eval_10q_walkthrough.py --step judge
```

5. **Reader.** Check the returned model identifier and inspect unsupported answers. The prompt asks the model to abstain when facts are missing.
6. **Judge.** Compare decisions with the fixture and review each disagreement. For a separate controlled comparison label the conditions **Cognition-On / Cognition-Off** (认知-on / 认知-off). This script runs the retrieval condition only.

## Close the evaluation

Ask the operator to revoke the grant. With the former identity still in the process environment, run the check below, then remove it.

```sh
python examples/eval_10q_walkthrough.py --step check-revoked
```

A 401 response confirms denial for the tested request. Confirm retention or deletion separately with the operator. A local state file can contain excerpts, answers and references. Protect `.eval_cache/walkthrough_state.json` and any `--audit-out` file, then dispose of them under your policy.

## Troubleshooting

- If a valid call returns 401, check the grant window, destination and scope before retrying. Avoid including credentials or raw responses in support requests.
- For a 409 response, compare the original payload and key. Reuse the key only for an identical retry. Use a new key for a new write.
- For an evidence mismatch, stop the run. Compare the original UTF-8 bytes with the returned half-open interval. Preserve spaces, line endings and Unicode form.
- For a custom run, pass `--fixture` with a JSON object following the bundled file, including `sessions` and `questions`. Use `--state-file` to isolate it. Record the fixture digest. Review [compatibility and offline exit](../spec/SEMVER_AND_COMPATIBILITY.md) before moving real data.
