#!/usr/bin/env python3
"""Inspect analysis task state stored in Redis."""

import json
import os
import sys
from typing import Any


IMPORTANT_FIELDS = [
    "status",
    "error",
    "error_message",
    "message",
    "failed_reason",
    "failed_step",
    "current_step",
    "current_step_name",
    "progress",
    "progress_percentage",
    "llm_provider",
    "quick_model",
    "deep_model",
    "quick_analysis_model",
    "deep_analysis_model",
    "data_source",
    "market_type",
    "stock_code",
    "stock_symbol",
    "symbol",
    "analysts",
    "selected_analysts",
    "enable_sentiment",
    "enable_risk",
    "include_sentiment",
    "include_risk",
]


def redis_client():
    import redis

    return redis.Redis(
        host=os.getenv("REDIS_HOST", "redis"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        password=os.getenv("REDIS_PASSWORD", "tradingagents123"),
        db=int(os.getenv("REDIS_DB", "0")),
        decode_responses=True,
    )


def maybe_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not stripped or stripped[0] not in "[{":
        return value
    try:
        return json.loads(stripped)
    except Exception:
        return value


def pretty(value: Any) -> str:
    value = maybe_json(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    return str(value)


def collect_fields(value: Any, found: dict) -> None:
    value = maybe_json(value)
    if isinstance(value, dict):
        for key, item in value.items():
            if key in IMPORTANT_FIELDS:
                found[key] = item
            collect_fields(item, found)
    elif isinstance(value, list):
        for item in value:
            collect_fields(item, found)


def read_key(client, key: str) -> bool:
    key_type = client.type(key)
    if not key_type or key_type == "none":
        return False

    print(f"\n=== {key} ({key_type}) ===")
    content: Any
    if key_type == "string":
        content = client.get(key)
    elif key_type == "hash":
        content = client.hgetall(key)
    elif key_type == "list":
        content = client.lrange(key, 0, -1)
    elif key_type == "stream":
        content = client.xrange(key, "-", "+")
    elif key_type == "set":
        content = sorted(client.smembers(key))
    elif key_type == "zset":
        content = client.zrange(key, 0, -1, withscores=True)
    else:
        content = f"<unsupported redis type: {key_type}>"

    print(pretty(content))
    fields = {}
    collect_fields(content, fields)
    if fields:
        print("\n--- important fields ---")
        print(pretty(fields))
    return True


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python scripts/debug_analysis_task.py <task_id>")
        return 2

    task_id = sys.argv[1].strip()
    client = redis_client()
    client.ping()

    keys = [
        f"progress:{task_id}",
        f"task:{task_id}",
        f"analysis:{task_id}",
        f"analysis_task:{task_id}",
        f"result:{task_id}",
    ]

    found = False
    for key in keys:
        found = read_key(client, key) or found

    matching = sorted(client.scan_iter(f"*{task_id}*", count=200))
    if matching:
        print("\n=== keys containing task_id ===")
        for key in matching:
            print(key)
        for key in matching:
            if key not in keys:
                read_key(client, key)
                found = True

    if not found:
        print(f"No Redis task keys found for {task_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
