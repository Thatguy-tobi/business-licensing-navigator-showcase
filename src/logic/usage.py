"""Usage reports: what the agent used, per day, model, tool and conversation.

Built from local_data/logs/usage.jsonl (written by src.agent.hooks.UsageLog), one line per user message.
Nothing here calls a model or the database.

Cost estimates use Anthropic's list prices for the model in each log line (see LIST_PRICES), with
cached reads and writes priced as such. Claude on Amazon Bedrock is billed by AWS and can differ;
to use your own prices for every model, set both in .env (US dollars per million tokens):
  NAVIGATOR_PRICE_INPUT_PER_MTOK, NAVIGATOR_PRICE_OUTPUT_PER_MTOK
"""

import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .. import config

RECENT = 20   # messages in the "recent" list


def usage_log_file() -> Path:
    return Path(os.environ.get("NAVIGATOR_USAGE_LOG", config.LOGS_DIR / "usage.jsonl"))


def read_usage(path: Path | None = None) -> list[dict]:
    path = path or usage_log_file()
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except ValueError:   # a blank line, or a line still being written
            continue
    return records


def prices() -> tuple[float, float] | None:
    try:
        return (float(os.environ["NAVIGATOR_PRICE_INPUT_PER_MTOK"]),
                float(os.environ["NAVIGATOR_PRICE_OUTPUT_PER_MTOK"]))
    except (KeyError, ValueError):
        return None


# Anthropic's list prices in US dollars per million tokens (input, output), used for the estimate when
# no prices are set in .env. Claude on Amazon Bedrock is billed by AWS and can differ: the pages say
# "estimate at Anthropic list prices". Cached prompt reads cost 0.1x the input price, writes 1.25x.
LIST_PRICES = {"haiku-5-5": (0.10, 0.50), "sonnet-5-5": (2.00, 10.00)}
CACHE_READ, CACHE_WRITE = 0.1, 1.25


def price_for(model: str | None) -> tuple[tuple[float, float] | None, str]:
    """(input, output) dollars per million tokens for a model, and where the price comes from."""
    configured = prices()
    if configured:
        return configured, "prices set in .env"
    for key, value in LIST_PRICES.items():
        if key in (model or ""):
            return value, "Anthropic list prices (Bedrock may differ)"
    return None, "no price known for this model"


def cost(record: dict) -> float | None:
    """Estimated dollars for one logged message, with cached reads and writes priced as such."""
    price, _ = price_for(record.get("model"))
    if not price:
        return None
    read, write = record.get("cache_read_tokens", 0), record.get("cache_write_tokens", 0)
    plain = max(record.get("input_tokens", 0) - read - write, 0)
    return (plain + read * CACHE_READ + write * CACHE_WRITE) / 1e6 * price[0] + record.get("output_tokens", 0) / 1e6 * price[1]


def session_usage(records: list[dict], session: str) -> dict:
    """One conversation's usage, message by message, for the chat page's usage panel."""
    rows = sorted((r for r in records if r.get("session") == session), key=lambda r: r["time"])
    costs = [cost(r) for r in rows]
    known = [c for c in costs if c is not None]
    return {
        "session": session,
        "messages": [{"time": r["time"], "input_tokens": r.get("input_tokens", 0),
                      "output_tokens": r.get("output_tokens", 0), "cache_read_tokens": r.get("cache_read_tokens", 0),
                      "seconds": r.get("seconds", 0), "tools": [c["tool"] for c in r.get("tools", [])],
                      "stop_reason": r.get("stop_reason"), "cost_usd": c} for r, c in zip(rows, costs)],
        "totals": {key: sum(r.get(key, 0) for r in rows)
                   for key in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "model_calls")},
        "cost_usd": round(sum(known), 6) if known else None,
        "price_source": price_for(rows[-1].get("model") if rows else None)[1],
        "model": rows[-1].get("model") if rows else None,
    }


def _day(record: dict) -> date:
    return datetime.fromisoformat(record["time"]).astimezone(timezone.utc).date()


def summarise(records: list[dict], days: int, today: date | None = None) -> dict:
    """Totals, a row for every day in the range (empty days included), and the breakdowns."""
    today = today or datetime.now(timezone.utc).date()
    first = today - timedelta(days=days - 1)
    rows = sorted((r for r in records if first <= _day(r) <= today), key=lambda r: r["time"])

    by_day = {first + timedelta(days=n): {"messages": 0, "input_tokens": 0, "output_tokens": 0}
              for n in range(days)}
    by_model: dict[str, dict] = defaultdict(lambda: {"messages": 0, "input_tokens": 0, "output_tokens": 0})
    tools: dict[str, dict] = defaultdict(lambda: {"calls": 0, "errors": 0})
    for r in rows:
        for bucket in (by_day[_day(r)], by_model[r.get("model") or "unknown"]):
            bucket["messages"] += 1
            bucket["input_tokens"] += r.get("input_tokens", 0)
            bucket["output_tokens"] += r.get("output_tokens", 0)
        for call in r.get("tools", []):
            tools[call["tool"]]["calls"] += 1
            tools[call["tool"]]["errors"] += not call.get("ok", True)

    input_tokens = sum(r.get("input_tokens", 0) for r in rows)
    output_tokens = sum(r.get("output_tokens", 0) for r in rows)
    costs = [c for c in (cost(r) for r in rows) if c is not None]
    return {
        "days": days, "start": first.isoformat(), "end": today.isoformat(),
        "totals": {
            "messages": len(rows),
            "conversations": len({r.get("session") for r in rows}),
            "users": len({r.get("user") for r in rows}),
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "cache_read_tokens": sum(r.get("cache_read_tokens", 0) for r in rows),
            "model_calls": sum(r.get("model_calls", 0) for r in rows),
            "tool_calls": sum(t["calls"] for t in tools.values()),
            "tool_errors": sum(t["errors"] for t in tools.values()),
            "errors": sum(r.get("stop_reason") == "error" for r in rows),
            "average_seconds": round(sum(r.get("seconds", 0) for r in rows) / len(rows), 1) if rows else 0,
        },
        "estimated_cost_usd": round(sum(costs), 4) if costs else None,
        "price_source": price_for(rows[-1].get("model") if rows else None)[1],
        "by_day": [{"date": d.isoformat(), **v} for d, v in by_day.items()],
        "by_model": sorted(({"model": m, **v} for m, v in by_model.items()),
                           key=lambda m: m["input_tokens"] + m["output_tokens"], reverse=True),
        "tools": sorted(({"tool": t, **v} for t, v in tools.items()), key=lambda t: t["calls"], reverse=True),
        "recent": [{"time": r["time"], "user": r.get("user"), "session": r.get("session"), "model": r.get("model"),
                    "input_tokens": r.get("input_tokens", 0), "output_tokens": r.get("output_tokens", 0),
                    "seconds": r.get("seconds", 0), "tools": [c["tool"] for c in r.get("tools", [])],
                    "stop_reason": r.get("stop_reason")}
                   for r in reversed(rows[-RECENT:])],
    }
