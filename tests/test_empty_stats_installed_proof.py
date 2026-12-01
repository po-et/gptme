"""Exercise the installed gptme-util against real, isolated conversation logs."""

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import tempfile


def read_stats(exe, env, *options):
    result = subprocess.run(
        [exe, "chats", "stats", *options], env=env, text=True,
        capture_output=True, timeout=60,
    )
    if result.returncode:
        raise AssertionError((options, result.returncode, result.stdout, result.stderr))
    return result.stdout.strip()


def check_empty(output, expect, *, since=None):
    text = f"No conversations found since {since}." if since else "No conversations found."
    if expect == "baseline":
        assert output == text, output
        try:
            json.loads(output)
        except json.JSONDecodeError:
            print(f"baseline: exit 0, JSON decode failed for {text!r}")
            return
        raise AssertionError("baseline unexpectedly emitted JSON")

    stats = json.loads(output)
    for key in ("total_conversations", "total_messages", "avg_messages_per_conversation",
                "median_messages_per_conversation", "total_cost", "total_input_tokens",
                "total_output_tokens", "total_cache_read_tokens"):
        assert stats[key] == 0, (key, stats)
    assert stats["oldest"] is None and stats["newest"] is None
    assert stats["by_model"] == {} and stats["by_agent"] == {}
    assert len(stats["by_day"]) == (1 if since else 14)
    assert all(value == 0 for value in stats["by_day"].values())
    if since:
        assert stats["since"] == since
        assert "conversations_last_7d" not in stats
    else:
        assert stats["conversations_last_7d"] == stats["conversations_last_30d"] == 0
    print(f"fixed: exit 0, valid zero-count JSON for {text!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect", choices=("baseline", "fixed"), required=True)
    args = parser.parse_args()
    exe = shutil.which("gptme-util")
    assert exe is not None, "gptme-util must be on PATH"
    root = Path(tempfile.mkdtemp(prefix="gptme-stats-"))
    env = {
        **os.environ,
        "GPTME_LOGS_HOME": str(root / "logs"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_STATE_HOME": str(root / "state"),
        "XDG_CACHE_HOME": str(root / "cache"),
        "NO_COLOR": "1",
    }
    assert read_stats(exe, env) == "No conversations found."
    empty_json = read_stats(exe, env, "--json")

    # The CLI filters by conversation.jsonl mtime, so align both timestamps.
    old = datetime.now(timezone.utc) - timedelta(days=10)
    chat = root / "logs" / "weekly-planning" / "conversation.jsonl"
    chat.parent.mkdir(parents=True)
    row = {"role": "user", "content": "Plan next week", "timestamp": old.isoformat()}
    chat.write_text(json.dumps(row) + "\n", encoding="utf-8")
    os.utime(chat, (old.timestamp(), old.timestamp()))
    positive = json.loads(read_stats(exe, env, "--json"))
    assert positive["total_conversations"] == positive["total_messages"] == 1, positive
    assert positive["by_agent"] == {"interactive": 1}, positive
    print("positive control: exit 0, one persisted conversation and one message")
    assert read_stats(exe, env, "--since", "1d") == "No conversations found since 1d."
    filtered = read_stats(exe, env, "--since", "1d", "--json")
    check_empty(empty_json, args.expect)
    check_empty(filtered, args.expect, since="1d")


if __name__ == "__main__":
    main()


def test_installed_stats_cli(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "argv", ["oracle", "--expect", "baseline"])
    main()
