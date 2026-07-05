# Quota report data sources and day split

Use this reference when maintaining or explaining the `cockpit-quota-report` output. The approved mobile shape is a compact status card, not a raw tokscale table.

## Approved output shape

```text
额度情况｜MM-DD HH:mm｜Xs

消耗｜总 <total>｜日号池 <pool-day>｜缓存 <day-cache>%
今日｜Hermes <hermes-today>｜Codex <codex-today>
成本｜总 <total-cost>｜号池 <pool-cost>｜其他 <other-cost>
额度｜5小时 <sum-hour>%｜周 <sum-week>%｜账号 N：✅n 🟡n 🔐n

号池｜<pool-total> token
其他平台｜总 <other-total> token｜<other-cost>

其他平台明细｜仅当前在用
- xiaomi：约 <tokens> token｜<cost>
- openrouter：约 <tokens> token｜<cost>

账号
✅ short｜小时99%｜周20%

Kiro额度：
✅ KIRO PRO XXXX｜credits 800/1000｜剩余88%
```

## Key distinctions

- `日号池` is **cockpit local access day usage**, not Hermes-only usage.
- `今日｜Hermes ...｜Codex ...` is the client split from `tokscale --today --json --no-spinner`.
- `其他平台｜总 ...` includes total non-pool historical/local usage from tokscale.
- `其他平台明细｜仅当前在用` must list only providers currently present in live Hermes config as non-pool model/fallback/auxiliary providers. Do not show old/stale platforms such as `opencode_go`, `anthropic`, `custom`, or `openrouter_free` just because tokscale still sees their historical usage.

## Source map

- Header time/latency: script runtime.
- `消耗｜总`: cockpit pool cumulative total + tokscale non-pool total.
- `日号池`: `codex_local_access_stats.json totals.totalTokens` minus `codex_local_access_midnight_baseline.json totals.totalTokens` for today's baseline.
- Day cache percent: same midnight delta, `cachedTokens_delta / totalTokens_delta`.
- `今日｜Hermes/Codex`: tokscale JSON today entries grouped by client (`hermes`, `codex`).
- `成本｜号池`: tokscale rows classified as GPT/account-pool rows.
- `成本｜其他`: tokscale non-pool rows.
- `额度｜5小时/周`: sum of `hourly_percentage` and `weekly_percentage` from cockpit account detail files. These are remaining percentages, not used percentages.
- Account icons: `✅` normal, `🟡` usable but hourly remaining below 20%, `🔐` reauth/refresh-token problem, `⛔` disabled/banned.
- Kiro: `kiro_accounts.json` and `kiro_accounts/*.json`.

## Real-time boundary

The report reads latest local files and runs tokscale live. It does **not** force-refresh every upstream quota API. Account quota is therefore near-real-time according to the latest cockpit refresh, not a guaranteed fresh OpenAI server read. Do not claim actual request availability unless a separate localhost probe is run through `codex_local_access.json` port/apiKey.

## Maintenance pitfalls

- Do not manually rearrange script stdout in the final answer; copy stdout exactly.
- Do not revert `账号` to `账号：` or add Markdown tables.
- Do not use cockpit's own `daily.totals` for day usage unless the midnight baseline is missing/outdated; if fallback is used, say so when asked.
- Do not mix tokscale global client totals with cockpit local-access totals as if they are the same closed ledger; they are two useful lenses over overlapping but different data.