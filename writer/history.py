"""生成履歴をローカルの JSON ファイルに保存する（DB なし）。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

HISTORY_FILE = Path(__file__).resolve().parent.parent / "data" / "history.json"
MAX_ENTRIES = 200


def load_all() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def _save_all(entries: list[dict]) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries[:MAX_ENTRIES], ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(HISTORY_FILE)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def upsert(conv_id: str, tool_id: str, tool_name: str, title: str, model: str, messages: list[dict]) -> None:
    entries = [e for e in load_all() if e["id"] != conv_id]
    entries.insert(0, {
        "id": conv_id,
        "tool_id": tool_id,
        "tool_name": tool_name,
        "title": title,
        "model": model,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "messages": messages,
    })
    _save_all(entries)


def delete(conv_id: str) -> None:
    _save_all([e for e in load_all() if e["id"] != conv_id])


def get(conv_id: str) -> dict | None:
    return next((e for e in load_all() if e["id"] == conv_id), None)
