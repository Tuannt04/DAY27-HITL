import json
from pathlib import Path

from pydantic import BaseModel

AUDIT_LOG_PATH = Path(__file__).parent / "audit_log.json"


class AuditEntry(BaseModel):
    """One immutable record of an agent proposal + human decision."""

    timestamp: str
    agent_id: str
    action: str
    confidence: float
    reviewer_id: str
    decision: str


def load_audit_log() -> list[dict]:
    if not AUDIT_LOG_PATH.exists():
        return []
    with open(AUDIT_LOG_PATH, encoding="utf-8") as f:
        content = f.read().strip()
        return json.loads(content) if content else []


def append_audit_entry(entry: AuditEntry) -> None:
    """Read existing history, append the new entry, write the full list back.

    Never overwrite audit_log.json with a single entry - history must survive
    every subsequent write.
    """
    entries = load_audit_log()
    entries.append(entry.model_dump())
    with open(AUDIT_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
