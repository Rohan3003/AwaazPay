"""Keep a record of every voice request so we can see what users asked for."""
import json
import threading
from datetime import datetime, timezone

from . import config

_lock = threading.Lock()


def record(entry: dict) -> dict:
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), **entry}
    config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _lock, config.LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def recent(limit: int = 50) -> list[dict]:
    if not config.LOG_FILE.exists():
        return []
    with _lock:
        lines = config.LOG_FILE.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in reversed(lines[-limit:])]
