# Model latency probes for local account pools

Use this reference when the user asks whether pool models can really work, or asks for first-token latency across all models.

## What to measure

For OpenAI-compatible local pool endpoints, first clarify which latency the user means; do not collapse these into one number:

1. **Client → local pool entry**: measure `/v1/models` or a cheap local endpoint. This is usually milliseconds and does not prove upstream model speed.
2. **End-to-end streaming first token**: client → pool → official upstream → pool → client, measured with `/v1/chat/completions stream=true`.
3. **Pool → official upstream estimate**: end-to-end first token minus local pool-entry median. This is an estimate because the proxy does not expose an internal upstream timestamp, but local entry overhead is usually small enough to show whether the bottleneck is upstream.

Report separately:
- listed model count from `/v1/models`
- local pool entry latency if the user asks “到号池/本机到号池”
- usable text models with end-to-end first token latency
- pool→official upstream estimated first-token latency when the user asks “号池到官方”
- models that are listed but reject chat completions
- exact error class/message summary, without printing API keys or raw account data

## Safe probe shape

1. Read local access config from `~/.antigravity_cockpit/codex_local_access.json`.
2. Use `port` and `apiKey` only in-process; never print them.
3. Fetch `GET http://127.0.0.1:<port>/v1/models`.
4. For each listed model, call `POST /v1/chat/completions` with:
   - `stream: true`
   - tiny prompt such as `Reply exactly: OK`
   - `max_tokens: 8`
   - `temperature: 0`
5. Parse SSE lines. Record:
   - `ttfb_s`: first received line
   - `first_token_s`: first non-empty `choices[].delta.content`
   - `total_s`
   - short reply preview
6. Timeouts should be bounded; this is a low-cost probe, not a stress test.

## Reporting style

Keep the user-facing result short and mobile-readable. Label the latency path explicitly:

```text
本机→号池入口：median 4.8ms

号池→官方估算｜首 token
- gpt-x: 1.23s

端到端｜首 token
- gpt-x: 1.24s

不可用/当前账号不支持
- model-y: unsupported with ChatGPT account
```

Do not call a model “usable” just because it appears in `/v1/models`. A successful streaming chat completion is the minimum proof. If the user corrects “不是到号池，是号池到官方”， acknowledge the metric mismatch and recompute/relable instead of defending the previous number.

## Session-derived pitfall

Cockpit can list models that are not actually supported by the current ChatGPT/Codex account path. In one probe, several `*-codex*` and image models appeared in `/v1/models` but returned HTTP 400 with messages like `model is not supported when using Codex with a ChatGPT account`. Treat these as listed-but-unusable and show them separately.

## Gemini API side note

When probing direct Gemini API keys, distinguish:
- model list access (`/v1beta/models`) only proves key validity
- `generateContent` proves non-streaming response
- `streamGenerateContent?alt=sse` proves first-token behavior

For Gemini 2.5 Flash family, `thinkingConfig: {"thinkingBudget": 0}` can reduce empty/hidden-thinking delay for small probes. Keep this as a probe option, not a universal production rule.
