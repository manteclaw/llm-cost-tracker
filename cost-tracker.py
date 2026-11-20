#!/usr/bin/env python3
"""llm-cost-tracker — log per-call LLM spend to JSONL, alert on a daily budget.

Stdlib only, no dependencies.

Usage:
    python3 cost-tracker.py --check    # Check today's spend against the budget
    python3 cost-tracker.py --log      # Log a single call (testing / manual entry)
    python3 cost-tracker.py --report   # Show last-24h spend + all-time total

    python3 cost-tracker.py --log --provider groq --model llama-3.3-70b \\
        --tokens-in 1000 --tokens-out 500

Prices live in prices.json next to this script — edit it to add models or
correct rates. Each entry has separate input/output rates per 1M tokens.
Costs are ESTIMATES for budgeting, not a billing source: providers change
rates, and anything logged for a model missing from prices.json uses the
documented fallback rate. Always check your provider invoice.

Configuration (environment variables):
    COST_TRACKER_LOG       Log file (default ~/.local/share/llm-cost-tracker/cost-tracker.jsonl)
    COST_TRACKER_ALERTS    Budget-breach alert queue (default ~/.local/share/llm-cost-tracker/pending-alerts.jsonl)
    COST_TRACKER_BUDGET    Daily budget in USD (default 0.50)
    COST_TRACKER_PRICES    Prices file (default prices.json next to this script)
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DIR = Path.home() / ".local" / "share" / "llm-cost-tracker"
LOG_FILE = Path(os.environ.get("COST_TRACKER_LOG", DEFAULT_DIR / "cost-tracker.jsonl"))
ALERT_FILE = Path(os.environ.get("COST_TRACKER_ALERTS", DEFAULT_DIR / "pending-alerts.jsonl"))
PRICES_FILE = Path(os.environ.get("COST_TRACKER_PRICES", Path(__file__).with_name("prices.json")))

try:
    DAILY_BUDGET = float(os.environ.get("COST_TRACKER_BUDGET", "0.50"))
except ValueError:
    print("warning: COST_TRACKER_BUDGET is not a number; using $0.50", file=sys.stderr)
    DAILY_BUDGET = 0.50

# Fallback rate for models missing from prices.json: $1.00 per 1M tokens
# in and out. Deliberately conservative, and flagged as an estimate in the log.
FALLBACK_PER_1M = {"input_per_1m": 1.0, "output_per_1m": 1.0}


def load_prices():
    """Load prices.json; fall back to an empty table on any read error."""
    try:
        data = json.loads(PRICES_FILE.read_text())
    except FileNotFoundError:
        print(f"warning: {PRICES_FILE} not found; using fallback rates only",
              file=sys.stderr)
        return {"rates": {}, "default_per_1m": FALLBACK_PER_1M}
    except (json.JSONDecodeError, OSError) as exc:
        print(f"warning: could not read {PRICES_FILE}: {exc}; "
              "using fallback rates only", file=sys.stderr)
        return {"rates": {}, "default_per_1m": FALLBACK_PER_1M}
    data.setdefault("rates", {})
    data.setdefault("default_per_1m", FALLBACK_PER_1M)
    return data


PRICES = load_prices()


def rate_for(provider, model):
    """Return (input_rate, output_rate, estimated) per 1M tokens for a model."""
    key = f"{provider}/{model.split(':')[0]}"
    entry = PRICES["rates"].get(key)
    if entry:
        return entry["input_per_1m"], entry["output_per_1m"], False
    default = PRICES["default_per_1m"]
    return default["input_per_1m"], default["output_per_1m"], True


def log_cost(provider, model, tokens_in, tokens_out, task_type=""):
    """Log a single API call cost."""
    in_rate, out_rate, estimated = rate_for(provider, model)
    cost = tokens_in / 1_000_000 * in_rate + tokens_out / 1_000_000 * out_rate

    entry = {
        "t": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "model": model,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "task_type": task_type,
        "cost_usd": round(cost, 6),
        "estimated": estimated,
    }

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")

    return cost, estimated


def _read_entries():
    """Yield parsed log entries, skipping malformed lines."""
    if not LOG_FILE.exists():
        return
    for line in LOG_FILE.read_text().splitlines():
        try:
            yield json.loads(line)
        except (json.JSONDecodeError, AttributeError):
            continue


def get_daily_spend():
    """Sum costs from the last 24h."""
    now = datetime.now(timezone.utc)
    total = 0.0
    for entry in _read_entries():
        try:
            t = datetime.fromisoformat(entry["t"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if (now - t).total_seconds() < 86400:
            total += entry.get("cost_usd", 0)
    return round(total, 4)


def get_provider_breakdown():
    """Show spend by provider for the last 24h."""
    now = datetime.now(timezone.utc)
    breakdown = {}
    for entry in _read_entries():
        try:
            t = datetime.fromisoformat(entry["t"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if (now - t).total_seconds() < 86400:
            p = entry["provider"]
            breakdown[p] = round(breakdown.get(p, 0) + entry.get("cost_usd", 0), 4)
    return breakdown


def check_budget():
    """Check if daily budget exceeded."""
    spent = get_daily_spend()
    pct = (spent / DAILY_BUDGET) * 100 if DAILY_BUDGET > 0 else 0

    print(f"Daily spend: ${spent:.4f} / ${DAILY_BUDGET:.2f} ({pct:.0f}%)")

    breakdown = get_provider_breakdown()
    if breakdown:
        print("By provider:")
        for p, c in sorted(breakdown.items(), key=lambda x: -x[1]):
            print(f"  {p}: ${c:.4f}")

    if spent >= DAILY_BUDGET:
        print(f"\nBUDGET EXCEEDED: ${spent:.4f} > ${DAILY_BUDGET:.2f}")
        # Queue alert for whatever consumes the alerts file.
        ALERT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(ALERT_FILE, "a") as f:
            f.write(json.dumps({
                "t": datetime.now(timezone.utc).isoformat(),
                "msg": f"Daily API spend ${spent:.4f} exceeded ${DAILY_BUDGET:.2f} budget!",
            }) + "\n")
        return 1
    elif spent >= DAILY_BUDGET * 0.8:
        print(f"\nBudget at 80%: ${spent:.4f}")
        return 0
    return 0


def generate_report():
    """Full cost report."""
    print("=== Cost Tracker Report ===")
    print(f"Log: {LOG_FILE}")
    print(f"Budget: ${DAILY_BUDGET:.2f}/day")
    print()

    spent = get_daily_spend()
    print(f"Last 24h: ${spent:.4f}")

    breakdown = get_provider_breakdown()
    if breakdown:
        print("\nBy provider (24h):")
        for p, c in sorted(breakdown.items(), key=lambda x: -x[1]):
            bar_len = min(50, int(c * 100))
            bar = "█" * bar_len + "░" * (50 - bar_len)
            print(f"  {p:15s} ${c:.4f} {bar}")

    # Total all-time
    total = sum(entry.get("cost_usd", 0) for entry in _read_entries())
    print(f"\nAll-time total: ${total:.4f}")

    # Free tier providers (both rates zero in prices.json)
    free = [k for k, v in PRICES["rates"].items()
            if v.get("input_per_1m") == 0 and v.get("output_per_1m") == 0]
    paid = [k for k in PRICES["rates"] if k not in free]
    print(f"\nFree tier providers: {', '.join(free) if free else 'none listed'}")
    print(f"Paid providers: {', '.join(paid) if paid else 'none listed'}")
    print("\nCosts are estimates for budgeting, not a billing source.")


def main():
    parser = argparse.ArgumentParser(
        description="Log per-call LLM spend to JSONL and alert on a daily budget.")
    parser.add_argument("--check", action="store_true", help="Check budget threshold")
    parser.add_argument("--log", action="store_true", help="Log a single call")
    parser.add_argument("--report", action="store_true", help="Full report")
    parser.add_argument("--provider", default="test")
    parser.add_argument("--model", default="test")
    parser.add_argument("--tokens-in", type=int, default=1000)
    parser.add_argument("--tokens-out", type=int, default=500)
    args = parser.parse_args()

    if args.log:
        cost, estimated = log_cost(args.provider, args.model,
                                   args.tokens_in, args.tokens_out)
        flag = " (estimate — model not in prices.json)" if estimated else ""
        print(f"Logged: ${cost:.6f} ({args.provider}/{args.model}){flag}")
        return

    if args.report:
        generate_report()
        return

    # Default: --check
    sys.exit(check_budget())


if __name__ == "__main__":
    main()
