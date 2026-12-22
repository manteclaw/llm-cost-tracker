# llm-cost-tracker

A small stdlib-only CLI that logs what your LLM API calls cost, so a daily
budget is a number you watch instead of a surprise on the invoice.

It logs one JSONL line per call (provider, model, tokens in/out, cost), and
`--check` tells you where today stands against your budget — including an
80% warning and a queued alert when the budget is exceeded.

## What it does

- `--log` — record one call: provider, model, tokens in, tokens out
- `--check` — today's spend vs the daily budget, with a by-provider breakdown
- `--report` — last-24h spend, by-provider bars, all-time total

```console
$ python3 cost-tracker.py --log --provider groq --model llama-3.3-70b \
    --tokens-in 1000 --tokens-out 500
Logged: $0.000985 (groq/llama-3.3-70b)

$ python3 cost-tracker.py --check
Daily spend: $0.4120 / $0.50 (82%)
By provider:
  groq: $0.4120

Budget at 80%: $0.4120

$ python3 cost-tracker.py --report
=== Cost Tracker Report ===
Log: /home/you/.local/share/llm-cost-tracker/cost-tracker.jsonl
Budget: $0.50/day

Last 24h: $0.4120

By provider (24h):
  groq            $0.4120 █████████████████████████████████████████░░░░░░░░░

All-time total: $1.2040

Free tier providers: openrouter/free
Paid providers: groq/llama-3.3-70b, cerebras/llama3.1-8b, mistral/mistral-small, cloudflare/llama-3.1-8b, portkey/groq

Costs are estimates for budgeting, not a billing source.
```

## Setup

No dependencies — Python 3.8+ stdlib only.

```console
git clone https://github.com/manteclaw/llm-cost-tracker
cd llm-cost-tracker
python3 cost-tracker.py --check
```

Wire it into whatever makes the calls: after each API call, run one
`--log` with the real provider, model, and token counts (most providers
return usage in the response). Run `--check` from cron for the budget watch:

```cron
*/15 * * * * /usr/bin/python3 /path/to/cost-tracker.py --check
```

When the budget is exceeded, `--check` exits 1 and appends an alert to the
alerts file — point your alert dispatcher at it, or just read it.

## Configuration

Everything is environment variables; copy `.env.example` as a starting point.

| Variable | Default | What it does |
| --- | --- | --- |
| `COST_TRACKER_LOG` | `~/.local/share/llm-cost-tracker/cost-tracker.jsonl` | Where log lines go |
| `COST_TRACKER_ALERTS` | `~/.local/share/llm-cost-tracker/pending-alerts.jsonl` | Budget-breach alert queue |
| `COST_TRACKER_BUDGET` | `0.50` | Daily budget in USD |
| `COST_TRACKER_PRICES` | `prices.json` next to the script | Price table |

## Prices

Rates live in `prices.json`, with separate input/output rates per 1M tokens.
They were checked **2026-11-20**:

| Model | In / 1M | Out / 1M | Status |
| --- | --- | --- | --- |
| Groq `llama-3.3-70b` | $0.59 | $0.79 | Verified |
| Cerebras `llama-3.1-8b` | $0.10 | $0.10 | Verified |
| Mistral `mistral-small` (Small 4) | $0.15 | $0.60 | Verified — the alias now points at Small 4; the older 32K version was $0.10/$0.30 |
| Cloudflare `llama-3.1-8b` | $0.282 | $0.827 | Verified from Cloudflare's Workers AI pricing docs (fp8-fast variant is $0.045/$0.384) |
| OpenRouter `:free` models | $0.00 | $0.00 | Free-tier models only |
| Portkey via Groq | $0.59 | $0.79 | Estimate — gateway billed at Groq rates, not independently verified |

Two honest notes:

- **NVIDIA NIM is missing on purpose.** NVIDIA publishes no stable
  per-token price for the hosted NIM endpoint (preview access is free,
  production access is contract-based), so there is no honest number to put
  in the table. If you pay for it, add your own entry to `prices.json`.
- **Prices move.** The `checked` date in `prices.json` tells you when these
  were last verified. Re-check your providers' pricing pages before trusting
  a budget to them. A model missing from the table logs at a conservative
  $1.00/1M fallback rate and is flagged `"estimated": true` in the log.

## Honest limits

- **Estimates, not a bill.** Cached input, batch discounts, free tiers, and
  provider-specific billing rules are not modelled. The invoice wins.
- **It only knows what you log.** It does not call any provider API itself;
  if a call never gets `--log`ged, it never appears in the totals.
- **Designed as a companion to a failover setup, works standalone.** It was
  written alongside a multi-provider router, but it has no dependency on one
  — it logs whatever you feed it, from one provider or five.

## License

MIT — see `LICENSE`.

---
<!-- manteclaw-funnel -->
**More from Manteclaw:** free MCP server with 100 tools (no API key) — add `https://manteclaw-mcp-lite.fly.dev/mcp` to your MCP client. Paid per-call x402 APIs (signed receipts, five chains): https://manteclaw-x402.fly.dev/ · Offline dev-tool bundles: [Protocol Dev Toolkit](https://payhip.com/b/ek1vQ) and more at https://payhip.com/Manteclaw
