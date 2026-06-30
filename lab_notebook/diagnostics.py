from __future__ import annotations

import json
import platform
import zipfile
from pathlib import Path

from . import __version__
from .markdown_export import sanitize_filename
from .storage import LabStorage, now_iso


def export_diagnostic_zip(storage: LabStorage, config_summary: dict[str, object]) -> Path:
    target = storage.data_dir / "exports" / f"diagnostic-{sanitize_filename(now_iso())}.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    for table in [
        "projects",
        "records",
        "blocks",
        "attachment_blobs",
        "attachment_refs",
        "samples",
        "resources",
        "ai_logs",
        "audit_log",
    ]:
        row = storage.db.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()
        counts[table] = row["count"]
    audit = [
        {
            "event_type": row["event_type"],
            "entity_type": row["entity_type"],
            "summary": "[redacted]",
            "created_at": row["created_at"],
        }
        for row in storage.db.execute(
            "SELECT event_type, entity_type, summary, created_at FROM audit_log ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
    ]
    summary = {
        "version": __version__,
        "created_at": now_iso(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "data_dir": "[redacted]",
        "config": redact_config(config_summary),
        "counts": counts,
        "recent_audit": audit,
    }
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("diagnostic_summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    storage.audit("export", "diagnostic", "diagnostic", str(target))
    storage.db.commit()
    return target


def redact_config(config: dict[str, object]) -> dict[str, object]:
    redacted = dict(config)
    for key in ["ai_api_key", "ai_api_key_protected", "data_dir", "last_project_id", "last_record_id"]:
        if redacted.get(key):
            redacted[key] = "[redacted]"
    return redacted
