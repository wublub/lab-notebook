from __future__ import annotations

import ctypes
import csv
import hashlib
import json
import mimetypes
import os
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from .templates import DEFAULT_TEMPLATE_ID, template_blocks


class StorageError(RuntimeError):
    pass


class DataDirLockError(StorageError):
    pass


SCHEMA_VERSION = 6


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def parse_iso(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def new_id() -> str:
    return uuid.uuid4().hex


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def _like_pattern(search: str) -> str:
    """LIKE pattern for a user search, escaping wildcards with backslash."""
    text = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{text}%"


# Searchable user-visible text inside a block's content_json. Searching the
# raw JSON would match key names ('text', 'final_result') in every record.
_BLOCK_TEXT_SQL = (
    "(COALESCE(json_extract(b.content_json,'$.text'),'') || ' ' || "
    "COALESCE(json_extract(b.content_json,'$.title'),'') || ' ' || "
    "COALESCE(json_extract(b.content_json,'$.note'),'') || ' ' || "
    "COALESCE(json_extract(b.content_json,'$.caption'),''))"
)


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


@dataclass
class AttachmentResult:
    ref_id: str
    blob_id: str
    stored_path: str
    original_name: str
    mime_type: str


class LabStorage:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir).resolve()
        self.db_path = self.data_dir / "lab.db"
        self.lock_path = self.data_dir / ".lock"
        self.conn: sqlite3.Connection | None = None
        self._lock_owned = False

    def open(self) -> None:
        try:
            self.ensure_layout()
            self.acquire_lock()
            self.conn = sqlite3.connect(self.db_path)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.initialize()
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
        self.release_lock()

    def ensure_layout(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for rel in [
            "attachments",
            "exports/markdown",
            "backups/daily",
            "backups/manual",
            "logs",
            "temp",
        ]:
            (self.data_dir / rel).mkdir(parents=True, exist_ok=True)
        probe = self.data_dir / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)

    def acquire_lock(self) -> None:
        payload = _json_dumps(
            {
                "pid": os.getpid(),
                "created_at": now_iso(),
                "executable": os.path.abspath(sys_executable()),
                "data_dir": str(self.data_dir),
            }
        )
        for _attempt in range(2):
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                lock = _json_loads(self.lock_path.read_text(encoding="utf-8", errors="ignore"), {})
                pid = int(lock.get("pid") or 0)
                if pid != os.getpid() and _pid_exists(pid):
                    raise DataDirLockError(f"LabData is locked by process {pid}.")
                self.lock_path.unlink(missing_ok=True)
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            self._lock_owned = True
            return
        raise DataDirLockError("Could not acquire LabData lock.")

    def release_lock(self) -> None:
        if self._lock_owned:
            self.lock_path.unlink(missing_ok=True)
            self._lock_owned = False

    def force_unlock(self) -> None:
        """Remove the data-dir lock file regardless of ownership (stale-lock recovery)."""
        self.lock_path.unlink(missing_ok=True)
        self._lock_owned = False

    @property
    def db(self) -> sqlite3.Connection:
        if self.conn is None:
            raise StorageError("Storage is not open.")
        return self.conn

    @contextmanager
    def transaction(self) -> Iterable[sqlite3.Connection]:
        try:
            yield self.db
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def initialize(self) -> None:
        current_version = self.get_schema_version()
        if current_version > SCHEMA_VERSION:
            raise StorageError(
                f"LabData database version {current_version} is newer than this app supports ({SCHEMA_VERSION})."
            )
        schema = """
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            tags_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS records (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            tags_json TEXT NOT NULL DEFAULT '[]',
            record_date TEXT NOT NULL,
            recorder TEXT NOT NULL DEFAULT '',
            reviewer TEXT NOT NULL DEFAULT '',
            entry_no TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT,
            reviewed_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS blocks (
            id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL REFERENCES records(id),
            type TEXT NOT NULL,
            sort_order INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            content_json TEXT NOT NULL DEFAULT '{}',
            collapsed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS todos (
            id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL REFERENCES records(id),
            block_id TEXT REFERENCES blocks(id),
            title TEXT NOT NULL,
            done INTEGER NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'normal',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS calendar_todos (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            due_date TEXT NOT NULL,
            done INTEGER NOT NULL DEFAULT 0,
            priority TEXT NOT NULL DEFAULT 'normal',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS attachment_blobs (
            id TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            mime_type TEXT NOT NULL DEFAULT '',
            size_bytes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS attachment_refs (
            id TEXT PRIMARY KEY,
            blob_id TEXT NOT NULL REFERENCES attachment_blobs(id),
            record_id TEXT NOT NULL REFERENCES records(id),
            block_id TEXT REFERENCES blocks(id),
            caption TEXT NOT NULL DEFAULT '',
            is_primary INTEGER NOT NULL DEFAULT 0,
            source_path TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS quick_notes (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            content_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            converted_record_id TEXT,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS audit_log (
            id TEXT PRIMARY KEY,
            event_type TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS backups (
            id TEXT PRIMARY KEY,
            backup_path TEXT NOT NULL,
            created_at TEXT NOT NULL,
            kind TEXT NOT NULL,
            status TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS samples (
            id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(id),
            sample_no TEXT NOT NULL,
            name TEXT NOT NULL,
            sample_type TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            sample_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            tags_json TEXT NOT NULL DEFAULT '[]',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS resources (
            id TEXT PRIMARY KEY,
            resource_type TEXT NOT NULL,
            name TEXT NOT NULL,
            code TEXT NOT NULL DEFAULT '',
            vendor TEXT NOT NULL DEFAULT '',
            spec TEXT NOT NULL DEFAULT '',
            expires_at TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            tags_json TEXT NOT NULL DEFAULT '[]',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS ai_logs (
            id TEXT PRIMARY KEY,
            record_id TEXT REFERENCES records(id),
            feature TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            context_summary TEXT NOT NULL DEFAULT '',
            result TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS record_versions (
            id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL REFERENCES records(id),
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            record_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            recorder TEXT NOT NULL DEFAULT '',
            reviewer TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS block_versions (
            id TEXT PRIMARY KEY,
            block_id TEXT NOT NULL REFERENCES blocks(id),
            record_id TEXT NOT NULL REFERENCES records(id),
            type TEXT NOT NULL,
            title TEXT NOT NULL,
            content_json TEXT NOT NULL,
            collapsed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS app_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_records_project ON records(project_id, deleted_at);
        CREATE INDEX IF NOT EXISTS idx_blocks_record ON blocks(record_id, deleted_at, sort_order);
        CREATE INDEX IF NOT EXISTS idx_calendar_todos_due ON calendar_todos(due_date, deleted_at, done);
        CREATE INDEX IF NOT EXISTS idx_attachment_refs_block ON attachment_refs(block_id, deleted_at);
        CREATE INDEX IF NOT EXISTS idx_samples_project ON samples(project_id, deleted_at);
        CREATE INDEX IF NOT EXISTS idx_resources_expiry ON resources(expires_at, deleted_at);
        CREATE INDEX IF NOT EXISTS idx_ai_logs_record ON ai_logs(record_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_record_versions_record ON record_versions(record_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_block_versions_block ON block_versions(block_id, created_at);
        """
        self.db.executescript(schema)
        self.apply_migrations(current_version)
        self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self.db.commit()

    def get_schema_version(self) -> int:
        row = self.db.execute("PRAGMA user_version").fetchone()
        return int(row[0] if row else 0)

    def apply_migrations(self, current_version: int) -> None:
        # ensure_column is idempotent and runs after the schema script, so it
        # is safe for fresh databases and for restored pre-versioning backups.
        self.ensure_column("blocks", "collapsed INTEGER NOT NULL DEFAULT 0")
        self.ensure_column("attachment_refs", "source_path TEXT NOT NULL DEFAULT ''")
        self.ensure_column("attachment_refs", "sort_order INTEGER NOT NULL DEFAULT 0")
        self.ensure_column("resources", "vendor TEXT NOT NULL DEFAULT ''")
        self.ensure_column("resources", "spec TEXT NOT NULL DEFAULT ''")
        self.ensure_column("records", "recorder TEXT NOT NULL DEFAULT ''")
        self.ensure_column("records", "reviewer TEXT NOT NULL DEFAULT ''")
        self.ensure_column("records", "entry_no TEXT NOT NULL DEFAULT ''")
        self.ensure_column("records", "reviewed_at TEXT NOT NULL DEFAULT ''")
        self.ensure_column("record_versions", "recorder TEXT NOT NULL DEFAULT ''")
        self.ensure_column("record_versions", "reviewer TEXT NOT NULL DEFAULT ''")
        self.backfill_attachment_sort_order()

    def ensure_column(self, table: str, column_definition: str) -> None:
        column = column_definition.split()[0]
        columns = {
            row["name"]
            for row in self.db.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in columns:
            self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column_definition}")

    def backfill_attachment_sort_order(self) -> None:
        rows = self.db.execute(
            """
            SELECT id, block_id, sort_order
            FROM attachment_refs
            WHERE block_id IS NOT NULL
            ORDER BY block_id, is_primary DESC, created_at ASC, id ASC
            """
        ).fetchall()
        by_block: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            by_block.setdefault(str(row["block_id"]), []).append(row)
        for block_rows in by_block.values():
            if len(block_rows) <= 1 or any(int(row["sort_order"] or 0) != 0 for row in block_rows):
                continue
            for order, row in enumerate(block_rows):
                self.db.execute("UPDATE attachment_refs SET sort_order = ? WHERE id = ?", (order, row["id"]))

    def audit(self, event_type: str, entity_type: str, entity_id: str, summary: str = "") -> None:
        self.db.execute(
            "INSERT INTO audit_log VALUES (?, ?, ?, ?, ?, ?)",
            (new_id(), event_type, entity_type, entity_id, summary, now_iso()),
        )

    def list_projects(self, search: str = "") -> list[sqlite3.Row]:
        pattern = _like_pattern(search)
        return self.db.execute(
            """
            SELECT * FROM projects
            WHERE deleted_at IS NULL AND (? = '%%' OR name LIKE ? ESCAPE '\\')
            ORDER BY updated_at DESC, name COLLATE NOCASE
            """,
            (pattern, pattern),
        ).fetchall()

    def create_project(self, name: str) -> str:
        project_id = new_id()
        ts = now_iso()
        with self.transaction():
            self.db.execute(
                "INSERT INTO projects VALUES (?, ?, '', 'active', '[]', ?, ?, NULL)",
                (project_id, name.strip() or "Untitled Project", ts, ts),
            )
            self.audit("create", "project", project_id, name)
        return project_id

    def update_project(self, project_id: str, name: str, tags: list[str] | None = None) -> None:
        with self.transaction():
            self.db.execute(
                "UPDATE projects SET name = ?, tags_json = ?, updated_at = ? WHERE id = ?",
                (name.strip() or "Untitled Project", _json_dumps(tags or []), now_iso(), project_id),
            )
            self.audit("update", "project", project_id, name)

    def delete_project(self, project_id: str) -> None:
        ts = now_iso()
        with self.transaction():
            self.db.execute("UPDATE projects SET deleted_at = ?, updated_at = ? WHERE id = ?", (ts, ts, project_id))
            self.db.execute("UPDATE records SET deleted_at = ?, updated_at = ? WHERE project_id = ?", (ts, ts, project_id))
            self.db.execute(
                """
                UPDATE blocks
                SET deleted_at = ?, updated_at = ?
                WHERE record_id IN (SELECT id FROM records WHERE project_id = ?)
                  AND deleted_at IS NULL
                """,
                (ts, ts, project_id),
            )
            self.db.execute(
                """
                UPDATE attachment_refs
                SET deleted_at = ?
                WHERE record_id IN (SELECT id FROM records WHERE project_id = ?)
                  AND deleted_at IS NULL
                """,
                (ts, project_id),
            )
            self.db.execute(
                """
                UPDATE samples
                SET deleted_at = ?, updated_at = ?
                WHERE project_id = ? AND deleted_at IS NULL
                """,
                (ts, ts, project_id),
            )
            self.audit("delete", "project", project_id, "soft delete")

    def list_records(self, project_id: str, search: str = "") -> list[sqlite3.Row]:
        if not search.strip():
            return self.db.execute(
                """
                SELECT * FROM records
                WHERE project_id = ? AND deleted_at IS NULL
                ORDER BY updated_at DESC, record_date DESC
                """,
                (project_id,),
            ).fetchall()
        pattern = _like_pattern(search)
        return self.db.execute(
            f"""
            SELECT DISTINCT r.*
            FROM records r
            LEFT JOIN blocks b ON b.record_id = r.id AND b.deleted_at IS NULL
            WHERE r.project_id = ? AND r.deleted_at IS NULL
              AND (r.title LIKE ? ESCAPE '\\' OR r.entry_no LIKE ? ESCAPE '\\'
                   OR b.title LIKE ? ESCAPE '\\' OR {_BLOCK_TEXT_SQL} LIKE ? ESCAPE '\\')
            ORDER BY r.updated_at DESC, r.record_date DESC
            """,
            (project_id, pattern, pattern, pattern, pattern),
        ).fetchall()

    def get_record(self, record_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM records WHERE id = ? AND deleted_at IS NULL", (record_id,)).fetchone()

    def create_record(
        self,
        project_id: str,
        title: str,
        template_id: str = DEFAULT_TEMPLATE_ID,
        recorder: str = "",
        record_date: str = "",
    ) -> str:
        record_id = new_id()
        ts = now_iso()
        rec_date = record_date or date.today().isoformat()
        with self.transaction():
            entry_no = self._next_entry_no(rec_date)
            self.db.execute(
                """
                INSERT INTO records(id, project_id, title, status, tags_json, record_date,
                                    recorder, reviewer, entry_no, created_at, updated_at, deleted_at)
                VALUES (?, ?, ?, 'draft', '[]', ?, ?, '', ?, ?, ?, NULL)
                """,
                (record_id, project_id, title.strip(), rec_date, recorder, entry_no, ts, ts),
            )
            for order, (block_type, block_title, content) in enumerate(template_blocks(template_id)):
                self.db.execute(
                    "INSERT INTO blocks VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, NULL)",
                    (new_id(), record_id, block_type, order, block_title, _json_dumps(content), ts, ts),
                )
            self.audit("create", "record", record_id, title)
        return record_id

    def _next_entry_no(self, record_date: str) -> str:
        """Allocate the next experiment number (EXP-YYYY-NNN) for the date's year.

        Uses a per-year counter in app_state so numbers never reuse even after
        deletions. Must run inside an open transaction (no separate commit).
        """
        year = (record_date or date.today().isoformat())[:4]
        key = f"entry_seq_{year}"
        row = self.db.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
        current = int(row["value"]) if row and str(row["value"]).isdigit() else 0
        seq = current + 1
        self.db.execute(
            "INSERT INTO app_state(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(seq)),
        )
        return f"EXP-{year}-{seq:03d}"

    def update_record(
        self,
        record_id: str,
        title: str,
        status: str,
        tags: list[str],
        record_date: str,
        recorder: str = "",
        reviewer: str = "",
    ) -> None:
        with self.transaction():
            self._update_record_inner(record_id, title, status, tags, record_date, recorder, reviewer)

    def move_record_to_project(self, record_id: str, target_project_id: str) -> bool:
        record = self.get_record(record_id)
        if not record:
            return False
        target = self.db.execute(
            "SELECT id FROM projects WHERE id = ? AND deleted_at IS NULL",
            (target_project_id,),
        ).fetchone()
        if not target:
            return False
        source_project_id = record["project_id"]
        if source_project_id == target_project_id:
            return False
        ts = now_iso()
        with self.transaction():
            self.db.execute(
                "UPDATE records SET project_id = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                (target_project_id, ts, record_id),
            )
            self.db.execute(
                "UPDATE projects SET updated_at = ? WHERE id IN (?, ?)",
                (ts, source_project_id, target_project_id),
            )
            self.audit("move", "record", record_id, f"{source_project_id} -> {target_project_id}")
        return True

    def _update_record_inner(
        self,
        record_id: str,
        title: str,
        status: str,
        tags: list[str],
        record_date: str,
        recorder: str = "",
        reviewer: str = "",
    ) -> None:
        """Record update without its own transaction (see save_record_snapshot)."""
        old = self.get_record(record_id)
        if not old:
            return
        new_title = title.strip()
        new_tags = _json_dumps(tags)
        changed = (
            old["title"] != new_title
            or old["status"] != status
            or old["tags_json"] != new_tags
            or old["record_date"] != record_date
            or old["recorder"] != recorder
            or old["reviewer"] != reviewer
        )
        if not changed:
            return
        # Always snapshot mutations of a signed-off record; otherwise debounce.
        if old["status"] == "confirmed" or not self._recent_version_exists("record_versions", "record_id", record_id):
            self.db.execute(
                """
                INSERT INTO record_versions(id, record_id, title, status, tags_json, record_date,
                                            created_at, reason, recorder, reviewer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    record_id,
                    old["title"],
                    old["status"],
                    old["tags_json"],
                    old["record_date"],
                    now_iso(),
                    "before update",
                    old["recorder"],
                    old["reviewer"],
                ),
            )
        reviewed_at = old["reviewed_at"] if "reviewed_at" in old.keys() else ""
        if status == "confirmed" and old["status"] != "confirmed":
            reviewed_at = now_iso()
        elif status != "confirmed":
            reviewed_at = ""
        self.db.execute(
            """
            UPDATE records
            SET title = ?, status = ?, tags_json = ?, record_date = ?, recorder = ?, reviewer = ?,
                reviewed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_title,
                status,
                new_tags,
                record_date,
                recorder,
                reviewer,
                reviewed_at,
                now_iso(),
                record_id,
            ),
        )
        if old["status"] != status:
            self.audit("status", "record", record_id, f"{old['status']} -> {status} by {reviewer or recorder}")
        else:
            self.audit("update", "record", record_id, new_title)

    def delete_record(self, record_id: str) -> None:
        # Blocks/attachment_refs are intentionally left unstamped: every query
        # that reaches them joins through records filtered on r.deleted_at IS
        # NULL, and this keeps restore_deleted_record a perfect one-line undo
        # (individually deleted blocks stay deleted after a restore).
        ts = now_iso()
        with self.transaction():
            self.db.execute("UPDATE records SET deleted_at = ?, updated_at = ? WHERE id = ?", (ts, ts, record_id))
            self.audit("delete", "record", record_id, "soft delete")

    def list_deleted_records(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.db.execute(
            """
            SELECT r.*, p.name AS project_name
            FROM records r JOIN projects p ON p.id = r.project_id
            WHERE r.deleted_at IS NOT NULL AND p.deleted_at IS NULL
            ORDER BY r.deleted_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    def restore_deleted_record(self, record_id: str) -> bool:
        with self.transaction():
            row = self.db.execute(
                "SELECT id FROM records WHERE id = ? AND deleted_at IS NOT NULL", (record_id,)
            ).fetchone()
            if not row:
                return False
            self.db.execute(
                "UPDATE records SET deleted_at = NULL, updated_at = ? WHERE id = ?",
                (now_iso(), record_id),
            )
            self.audit("restore", "record", record_id, "restore deleted record")
        return True

    def list_blocks(self, record_id: str, include_deleted: bool = False) -> list[sqlite3.Row]:
        if include_deleted:
            return self.db.execute(
                "SELECT * FROM blocks WHERE record_id = ? ORDER BY deleted_at IS NOT NULL, sort_order",
                (record_id,),
            ).fetchall()
        return self.db.execute(
            "SELECT * FROM blocks WHERE record_id = ? AND deleted_at IS NULL ORDER BY sort_order",
            (record_id,),
        ).fetchall()

    def record_has_final_result(self, record_id: str) -> bool:
        for block in self.list_blocks(record_id):
            if _json_loads(block["content_json"], {}).get("final_result"):
                return True
        return False

    def add_block(self, record_id: str, block_type: str, title: str = "", content: dict[str, Any] | None = None) -> str:
        block_id = new_id()
        order = self.next_block_order(record_id)
        ts = now_iso()
        with self.transaction():
            self.db.execute(
                "INSERT INTO blocks VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, NULL)",
                (block_id, record_id, block_type, order, title, _json_dumps(content or {}), ts, ts),
            )
            self.audit("create", "block", block_id, block_type)
        return block_id

    def next_block_order(self, record_id: str) -> int:
        row = self.db.execute(
            "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM blocks WHERE record_id = ?",
            (record_id,),
        ).fetchone()
        return int(row["next_order"])

    def update_block(self, block_id: str, title: str, content: dict[str, Any], collapsed: bool) -> None:
        with self.transaction():
            self._update_block_inner(block_id, title, content, collapsed)

    def _update_block_inner(self, block_id: str, title: str, content: dict[str, Any], collapsed: bool) -> None:
        """Block update without its own transaction (see save_record_snapshot)."""
        new_content = _json_dumps(content)
        old = self.db.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()
        if not old:
            return
        content_changed = old["title"] != title or old["content_json"] != new_content
        collapsed_changed = int(old["collapsed"]) != int(collapsed)
        if not content_changed and not collapsed_changed:
            return  # autosave tick with nothing new: avoid rewriting the row
        if content_changed:
            # Coalesce typing bursts (15s window), but always snapshot before a
            # large shrink so select-all+delete / paste-over stays recoverable.
            old_len = len(old["content_json"])
            big_shrink = old_len > 200 and len(new_content) < old_len // 2
            if big_shrink or not self._recent_version_exists("block_versions", "block_id", block_id, seconds=15):
                self.db.execute(
                    "INSERT INTO block_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        new_id(),
                        block_id,
                        old["record_id"],
                        old["type"],
                        old["title"],
                        old["content_json"],
                        old["collapsed"],
                        now_iso(),
                        "before update",
                    ),
                )
        self.db.execute(
            "UPDATE blocks SET title = ?, content_json = ?, collapsed = ?, updated_at = ? WHERE id = ?",
            (title, new_content, int(collapsed), now_iso(), block_id),
        )

    def save_record_snapshot(
        self,
        record_id: str,
        title: str,
        status: str,
        tags: list[str],
        record_date: str,
        recorder: str,
        reviewer: str,
        blocks: list[tuple[str, str, dict[str, Any], bool]],
    ) -> None:
        """Persist the record header and all blocks atomically (one commit)."""
        with self.transaction():
            self._update_record_inner(record_id, title, status, tags, record_date, recorder, reviewer)
            for block_id, block_title, content, collapsed in blocks:
                self._update_block_inner(block_id, block_title, content, collapsed)

    def delete_block(self, block_id: str) -> None:
        ts = now_iso()
        with self.transaction():
            self.db.execute("UPDATE blocks SET deleted_at = ?, updated_at = ? WHERE id = ?", (ts, ts, block_id))
            self.db.execute("UPDATE attachment_refs SET deleted_at = ? WHERE block_id = ? AND deleted_at IS NULL", (ts, block_id))
            self.audit("delete", "block", block_id, "soft delete")

    def restore_last_deleted_block(self, record_id: str) -> bool:
        rows = self.list_deleted_blocks(record_id)
        if not rows:
            return False
        return self.restore_deleted_blocks([rows[0]["id"]]) > 0

    def list_deleted_blocks(self, record_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            """
            SELECT * FROM blocks
            WHERE record_id = ? AND deleted_at IS NOT NULL
            ORDER BY deleted_at DESC, sort_order
            """,
            (record_id,),
        ).fetchall()

    def restore_deleted_blocks(self, block_ids: list[str]) -> int:
        restored = 0
        if not block_ids:
            return restored
        ts = now_iso()
        with self.transaction():
            for block_id in block_ids:
                row = self.db.execute(
                    "SELECT id, deleted_at FROM blocks WHERE id = ? AND deleted_at IS NOT NULL",
                    (block_id,),
                ).fetchone()
                if not row:
                    continue
                self.db.execute("UPDATE blocks SET deleted_at = NULL, updated_at = ? WHERE id = ?", (ts, block_id))
                # Only refs cascade-deleted together with the block come back;
                # attachments the user removed earlier carry a different stamp.
                self.db.execute(
                    "UPDATE attachment_refs SET deleted_at = NULL WHERE block_id = ? AND deleted_at = ?",
                    (block_id, row["deleted_at"]),
                )
                self.audit("restore", "block", block_id, "restore deleted block")
                restored += 1
        return restored

    def move_block(self, block_id: str, direction: int) -> None:
        block = self.db.execute("SELECT * FROM blocks WHERE id = ? AND deleted_at IS NULL", (block_id,)).fetchone()
        if not block:
            return
        op = "<" if direction < 0 else ">"
        order = "DESC" if direction < 0 else "ASC"
        other = self.db.execute(
            f"""
            SELECT * FROM blocks
            WHERE record_id = ? AND deleted_at IS NULL AND sort_order {op} ?
            ORDER BY sort_order {order} LIMIT 1
            """,
            (block["record_id"], block["sort_order"]),
        ).fetchone()
        if not other:
            return
        with self.transaction():
            self.db.execute("UPDATE blocks SET sort_order = ? WHERE id = ?", (other["sort_order"], block["id"]))
            self.db.execute("UPDATE blocks SET sort_order = ? WHERE id = ?", (block["sort_order"], other["id"]))

    def add_attachment(
        self,
        record_id: str,
        block_id: str,
        source_path: str | Path,
        caption: str = "",
        is_primary: bool = False,
    ) -> AttachmentResult:
        source = Path(source_path).resolve()
        if not source.exists() or not source.is_file():
            raise StorageError(f"Attachment not found: {source}")
        sha = hash_file(source)
        mime_type = mimetypes.guess_type(str(source))[0] or ""
        size = source.stat().st_size
        ext = source.suffix.lower()
        stored_rel = f"attachments/{sha[:2]}/{sha}{ext}"
        stored_abs = self.data_dir / stored_rel
        ts = now_iso()

        with self.transaction():
            blob = self.db.execute("SELECT * FROM attachment_blobs WHERE sha256 = ?", (sha,)).fetchone()
            if blob:
                blob_id = blob["id"]
                stored_rel = blob["stored_path"]
                # Self-heal: after a database-only restore the blob row can
                # exist while the file is gone; re-attaching the same file
                # must put it back instead of silently doing nothing.
                blob_abs = self.data_dir / stored_rel
                if not blob_abs.exists():
                    blob_abs.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, blob_abs)
            else:
                blob_id = new_id()
                stored_abs.parent.mkdir(parents=True, exist_ok=True)
                if not stored_abs.exists():
                    shutil.copy2(source, stored_abs)
                self.db.execute(
                    "INSERT INTO attachment_blobs VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (blob_id, sha, source.name, stored_rel, mime_type, size, ts),
                )
            ref_id = new_id()
            if is_primary:
                self.db.execute(
                    "UPDATE attachment_refs SET is_primary = 0 WHERE block_id = ? AND deleted_at IS NULL",
                    (block_id,),
                )
            order_row = self.db.execute(
                "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM attachment_refs WHERE block_id = ?",
                (block_id,),
            ).fetchone()
            sort_order = int(order_row["next_order"] if order_row else 0)
            self.db.execute(
                """
                INSERT INTO attachment_refs(
                    id, blob_id, record_id, block_id, caption, is_primary, source_path, sort_order, created_at, deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (ref_id, blob_id, record_id, block_id, caption, int(is_primary), str(source), sort_order, ts),
            )
            self.audit("attach", "attachment", ref_id, source.name)
        return AttachmentResult(ref_id, blob_id, stored_rel, source.name, mime_type)

    def get_attachment_ref(self, ref_id: str) -> sqlite3.Row | None:
        return self.db.execute(
            """
            SELECT r.*, b.stored_path, b.original_name, b.mime_type, b.size_bytes
            FROM attachment_refs r
            JOIN attachment_blobs b ON b.id = r.blob_id
            WHERE r.id = ? AND r.deleted_at IS NULL
            """,
            (ref_id,),
        ).fetchone()

    def list_block_attachments(self, block_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            """
            SELECT r.*, b.stored_path, b.original_name, b.mime_type, b.size_bytes
            FROM attachment_refs r
            JOIN attachment_blobs b ON b.id = r.blob_id
            WHERE r.block_id = ? AND r.deleted_at IS NULL
            ORDER BY r.sort_order ASC, r.created_at ASC, r.id ASC
            """,
            (block_id,),
        ).fetchall()

    def move_attachment_ref(self, ref_id: str, target_ref_id: str, after: bool = False) -> None:
        source = self.get_attachment_ref(ref_id)
        target = self.get_attachment_ref(target_ref_id)
        if not source or not target or source["block_id"] != target["block_id"] or ref_id == target_ref_id:
            return
        block_id = source["block_id"]
        with self.transaction():
            refs = self.list_block_attachments(block_id)
            ordered = [row["id"] for row in refs if row["id"] != ref_id]
            if target_ref_id not in ordered:
                return
            index = ordered.index(target_ref_id) + (1 if after else 0)
            ordered.insert(index, ref_id)
            for sort_order, current_ref_id in enumerate(ordered):
                self.db.execute(
                    "UPDATE attachment_refs SET sort_order = ? WHERE id = ?",
                    (sort_order, current_ref_id),
                )
            self.audit("reorder", "attachment", ref_id, "move attachment")

    def update_attachment_caption(self, ref_id: str, caption: str) -> None:
        with self.transaction():
            self.db.execute("UPDATE attachment_refs SET caption = ? WHERE id = ? AND deleted_at IS NULL", (caption, ref_id))
            self.audit("update", "attachment", ref_id, "caption")

    def delete_attachment_ref(self, ref_id: str) -> None:
        ts = now_iso()
        with self.transaction():
            self.db.execute("UPDATE attachment_refs SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL", (ts, ref_id))
            self.audit("delete", "attachment", ref_id, "soft delete ref")

    def set_primary_attachment(self, ref_id: str) -> None:
        ref = self.get_attachment_ref(ref_id)
        if not ref:
            return
        with self.transaction():
            self.db.execute(
                "UPDATE attachment_refs SET is_primary = 0 WHERE block_id = ? AND deleted_at IS NULL",
                (ref["block_id"],),
            )
            self.db.execute("UPDATE attachment_refs SET is_primary = 1 WHERE id = ?", (ref_id,))

    def attachment_abs_path(self, ref_id: str) -> Path | None:
        ref = self.get_attachment_ref(ref_id)
        if not ref:
            return None
        return self.data_dir / ref["stored_path"]

    def search_records(self, text: str, limit: int = 200) -> list[sqlite3.Row]:
        """Cross-project search over titles, entry numbers and block text."""
        if not text.strip():
            return []
        pattern = _like_pattern(text)
        return self.db.execute(
            f"""
            SELECT DISTINCT r.*, p.name AS project_name
            FROM records r
            JOIN projects p ON p.id = r.project_id
            LEFT JOIN blocks b ON b.record_id = r.id AND b.deleted_at IS NULL
            WHERE r.deleted_at IS NULL AND p.deleted_at IS NULL
              AND (r.title LIKE ? ESCAPE '\\' OR r.entry_no LIKE ? ESCAPE '\\'
                   OR b.title LIKE ? ESCAPE '\\' OR {_BLOCK_TEXT_SQL} LIKE ? ESCAPE '\\')
            ORDER BY r.updated_at DESC
            LIMIT ?
            """,
            (pattern, pattern, pattern, pattern, limit),
        ).fetchall()

    def get_or_create_inbox_project(self) -> str:
        row = self.db.execute(
            "SELECT id FROM projects WHERE name = 'Inbox' AND deleted_at IS NULL LIMIT 1"
        ).fetchone()
        if row:
            return row["id"]
        return self.create_project("Inbox")

    def create_quick_capture(self, text: str, attachment_paths: list[str] | None = None) -> str:
        project_id = self.get_or_create_inbox_project()
        title = text.strip().splitlines()[0][:60] if text.strip() else "Quick Capture"
        record_id = self.create_record(project_id, title, template_id="quick")
        blocks = self.list_blocks(record_id)
        first_text = next((b for b in blocks if b["type"] == "text"), None)
        if first_text:
            content = _json_loads(first_text["content_json"], {})
            content["text"] = text
            self.update_block(first_text["id"], first_text["title"], content, bool(first_text["collapsed"]))
        for path in attachment_paths or []:
            if first_text:
                self.add_attachment(record_id, first_text["id"], path)
            else:
                block_id = self.add_block(record_id, "text", Path(path).name, {"text": "", "attachments": [], "final_result": False})
                self.add_attachment(record_id, block_id, path)
        return record_id

    def set_state(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO app_state(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.db.commit()

    def get_state(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def create_basic_backup(self, kind: str = "manual") -> Path:
        target_dir = self.data_dir / "backups" / kind
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = target_dir / f"lab-{stamp}.db"
        self.db.commit()
        dest = sqlite3.connect(backup)
        try:
            self.db.backup(dest)
        finally:
            dest.close()
        with self.transaction():
            self.db.execute(
                "INSERT INTO backups VALUES (?, ?, ?, ?, 'ok', ?)",
                (new_id(), str(backup), now_iso(), kind, "database only"),
            )
        return backup

    def create_daily_backup_if_needed(self) -> Path | None:
        today = date.today().isoformat()
        pattern = f"%{today.replace('-', '')}%"
        row = self.db.execute(
            """
            SELECT id FROM backups
            WHERE kind = 'daily' AND status = 'ok' AND backup_path LIKE ?
            LIMIT 1
            """,
            (pattern,),
        ).fetchone()
        if row:
            return None
        return self.create_basic_backup("daily")

    def restore_backup(self, backup_path: Path) -> None:
        source_path = Path(backup_path)
        if not source_path.exists():
            raise StorageError(f"Backup not found: {source_path}")
        source = sqlite3.connect(source_path)
        try:
            result = source.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise StorageError(f"Backup integrity check failed: {source_path}")
            row = source.execute("PRAGMA user_version").fetchone()
            if row and int(row[0]) > SCHEMA_VERSION:
                raise StorageError(
                    f"Backup database version {int(row[0])} is newer than this app supports ({SCHEMA_VERSION})."
                )
            source.backup(self.db)
            self.db.commit()
        finally:
            source.close()
        # Re-run schema setup so a backup made by an older app version gains
        # the current columns immediately (the live connection stays open).
        self.initialize()
        self.audit("restore", "backup", "database", str(source_path))
        self.db.commit()

    def list_samples(self, project_id: str = "", search: str = "") -> list[sqlite3.Row]:
        pattern = _like_pattern(search)
        if project_id:
            return self.db.execute(
                """
                SELECT s.* FROM samples s
                WHERE s.deleted_at IS NULL AND s.project_id = ?
                  AND EXISTS (
                      SELECT 1 FROM projects p
                      WHERE p.id = s.project_id AND p.deleted_at IS NULL
                  )
                  AND (? = '%%' OR s.sample_no LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\'
                       OR s.sample_type LIKE ? ESCAPE '\\')
                ORDER BY s.updated_at DESC
                """,
                (project_id, pattern, pattern, pattern, pattern),
            ).fetchall()
        return self.db.execute(
            """
            SELECT s.* FROM samples s
            WHERE s.deleted_at IS NULL
              AND (
                  s.project_id IS NULL
                  OR EXISTS (
                      SELECT 1 FROM projects p
                      WHERE p.id = s.project_id AND p.deleted_at IS NULL
                  )
              )
              AND (? = '%%' OR s.sample_no LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\'
                   OR s.sample_type LIKE ? ESCAPE '\\')
            ORDER BY s.updated_at DESC
            """,
            (pattern, pattern, pattern, pattern),
        ).fetchall()

    def create_sample(self, project_id: str, sample_no: str, name: str, sample_type: str = "", note: str = "") -> str:
        sample_id = new_id()
        ts = now_iso()
        with self.transaction():
            self.db.execute(
                """
                INSERT INTO samples(id, project_id, sample_no, name, sample_type, note, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sample_id, project_id or None, sample_no, name, sample_type, note, ts, ts),
            )
            self.audit("create", "sample", sample_id, name)
        return sample_id

    def list_resources(self, search: str = "") -> list[sqlite3.Row]:
        pattern = _like_pattern(search)
        return self.db.execute(
            """
            SELECT * FROM resources
            WHERE deleted_at IS NULL
              AND (? = '%%' OR name LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\'
                   OR resource_type LIKE ? ESCAPE '\\')
            ORDER BY CASE WHEN expires_at = '' THEN 1 ELSE 0 END, expires_at ASC, updated_at DESC
            """,
            (pattern, pattern, pattern, pattern),
        ).fetchall()

    def create_resource(
        self,
        resource_type: str,
        name: str,
        code: str = "",
        expires_at: str = "",
        location: str = "",
        note: str = "",
    ) -> str:
        resource_id = new_id()
        ts = now_iso()
        with self.transaction():
            self.db.execute(
                """
                INSERT INTO resources(id, resource_type, name, code, expires_at, location, note, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (resource_id, resource_type, name, code, expires_at, location, note, ts, ts),
            )
            self.audit("create", "resource", resource_id, name)
        return resource_id

    def record_preview(self, record_id: str, limit: int = 90) -> str:
        """First non-empty text-block content, collapsed to a single line."""
        rows = self.db.execute(
            "SELECT content_json FROM blocks WHERE record_id = ? AND type = 'text' AND deleted_at IS NULL ORDER BY sort_order",
            (record_id,),
        ).fetchall()
        for row in rows:
            text = _json_loads(row["content_json"], {}).get("text", "").strip()
            if text:
                text = " ".join(text.split())
                return text[:limit] + ("…" if len(text) > limit else "")
        return ""

    def record_previews_for_project(self, project_id: str, limit: int = 90) -> dict[str, str]:
        """Previews for all live records of a project in one query (no N+1)."""
        rows = self.db.execute(
            """
            SELECT b.record_id, b.content_json
            FROM blocks b JOIN records r ON r.id = b.record_id
            WHERE r.project_id = ? AND r.deleted_at IS NULL
              AND b.type = 'text' AND b.deleted_at IS NULL
            ORDER BY b.record_id, b.sort_order
            """,
            (project_id,),
        ).fetchall()
        previews: dict[str, str] = {}
        for row in rows:
            record_id = row["record_id"]
            if record_id in previews:
                continue
            text = _json_loads(row["content_json"], {}).get("text", "")
            text = " ".join(str(text or "").split())
            if text:
                previews[record_id] = text[:limit] + ("…" if len(text) > limit else "")
        return previews

    def distinct_people(self, column: str) -> list[str]:
        """Distinct non-empty recorder/reviewer names for autocompletion."""
        if column not in {"recorder", "reviewer"}:
            return []
        rows = self.db.execute(
            f"SELECT DISTINCT {column} AS name FROM records WHERE deleted_at IS NULL AND {column} != '' ORDER BY name"
        ).fetchall()
        return [row["name"] for row in rows]

    def sign_off_record(self, record_id: str, reviewer: str) -> bool:
        """Mark an entry confirmed with a reviewer name (review-queue approve)."""
        record = self.get_record(record_id)
        if not record:
            return False
        with self.transaction():
            self._update_record_inner(
                record_id,
                record["title"],
                "confirmed",
                _json_loads(record["tags_json"], []),
                record["record_date"],
                record["recorder"],
                reviewer or record["reviewer"],
            )
        return True

    def unlock_record(self, record_id: str) -> bool:
        """Reopen a confirmed entry for editing; it returns to the review queue."""
        record = self.get_record(record_id)
        if not record or record["status"] != "confirmed":
            return False
        with self.transaction():
            self._update_record_inner(
                record_id,
                record["title"],
                "review",
                _json_loads(record["tags_json"], []),
                record["record_date"],
                record["recorder"],
                record["reviewer"],
            )
            self.audit("unlock", "record", record_id, f"reviewer was {record['reviewer']}")
        return True

    def reissue_entry_no(self, record_id: str) -> str:
        """Allocate a fresh entry number matching the record's current date.

        The old number is preserved in the audit trail and its counter slot is
        never reused (numbers may already exist on labels/exports).
        """
        record = self.get_record(record_id)
        if not record:
            return ""
        with self.transaction():
            new_no = self._next_entry_no(record["record_date"])
            self.db.execute(
                "UPDATE records SET entry_no = ?, updated_at = ? WHERE id = ?",
                (new_no, now_iso(), record_id),
            )
            self.audit("renumber", "record", record_id, f"{record['entry_no']} -> {new_no}")
        return new_no

    def recent_records(self, limit: int = 8) -> list[sqlite3.Row]:
        return self.db.execute(
            """
            SELECT r.*, p.name AS project_name
            FROM records r JOIN projects p ON p.id = r.project_id
            WHERE r.deleted_at IS NULL AND p.deleted_at IS NULL
            ORDER BY r.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    def records_on_date(self, day: str) -> list[sqlite3.Row]:
        return self.db.execute(
            """
            SELECT r.*, p.name AS project_name
            FROM records r JOIN projects p ON p.id = r.project_id
            WHERE r.deleted_at IS NULL AND p.deleted_at IS NULL AND r.record_date = ?
            ORDER BY r.updated_at DESC
            """,
            (day,),
        ).fetchall()

    def records_for_review(self) -> list[sqlite3.Row]:
        """All entries across projects whose status is 'review' (awaiting sign-off)."""
        return self.db.execute(
            """
            SELECT r.*, p.name AS project_name
            FROM records r JOIN projects p ON p.id = r.project_id
            WHERE r.deleted_at IS NULL AND p.deleted_at IS NULL AND r.status = 'review'
            ORDER BY r.record_date DESC, r.updated_at DESC
            """
        ).fetchall()

    def count_for_review(self) -> int:
        row = self.db.execute(
            """
            SELECT COUNT(*) AS c
            FROM records r JOIN projects p ON p.id = r.project_id
            WHERE r.deleted_at IS NULL AND p.deleted_at IS NULL AND r.status = 'review'
            """
        ).fetchone()
        return int(row["c"]) if row else 0

    def project_tags(self, project_id: str) -> list[str]:
        """Sorted distinct tags across a project's (non-deleted) entries."""
        tags: set[str] = set()
        for row in self.db.execute(
            "SELECT tags_json FROM records WHERE project_id = ? AND deleted_at IS NULL",
            (project_id,),
        ).fetchall():
            for tag in _json_loads(row["tags_json"], []):
                text = str(tag).strip()
                if text:
                    tags.add(text)
        return sorted(tags)

    def create_calendar_todo(self, title: str, due_date: str, priority: str = "normal", note: str = "") -> str:
        todo_id = new_id()
        ts = now_iso()
        due = due_date or date.today().isoformat()
        with self.transaction():
            self.db.execute(
                """
                INSERT INTO calendar_todos(id, title, due_date, done, priority, note, created_at, updated_at, deleted_at)
                VALUES (?, ?, ?, 0, ?, ?, ?, ?, NULL)
                """,
                (todo_id, title.strip() or "Untitled Todo", due, priority or "normal", note, ts, ts),
            )
            self.audit("create", "calendar_todo", todo_id, title)
        return todo_id

    def update_calendar_todo(
        self,
        todo_id: str,
        title: str,
        due_date: str,
        done: bool = False,
        priority: str = "normal",
        note: str = "",
    ) -> None:
        with self.transaction():
            self.db.execute(
                """
                UPDATE calendar_todos
                SET title = ?, due_date = ?, done = ?, priority = ?, note = ?, updated_at = ?
                WHERE id = ? AND deleted_at IS NULL
                """,
                (
                    title.strip() or "Untitled Todo",
                    due_date or date.today().isoformat(),
                    int(done),
                    priority or "normal",
                    note,
                    now_iso(),
                    todo_id,
                ),
            )
            self.audit("update", "calendar_todo", todo_id, title)

    def set_calendar_todo_done(self, todo_id: str, done: bool) -> None:
        with self.transaction():
            self.db.execute(
                "UPDATE calendar_todos SET done = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                (int(done), now_iso(), todo_id),
            )
            self.audit("update", "calendar_todo", todo_id, "done" if done else "open")

    def delete_calendar_todo(self, todo_id: str) -> None:
        ts = now_iso()
        with self.transaction():
            self.db.execute(
                "UPDATE calendar_todos SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                (ts, ts, todo_id),
            )
            self.audit("delete", "calendar_todo", todo_id, "soft delete")

    def calendar_todos_for_month(self, year: int, month: int) -> list[sqlite3.Row]:
        start = date(year, month, 1)
        if month == 12:
            end = date(year + 1, 1, 1)
        else:
            end = date(year, month + 1, 1)
        return self.db.execute(
            """
            SELECT * FROM calendar_todos
            WHERE deleted_at IS NULL AND due_date >= ? AND due_date < ?
            ORDER BY due_date ASC, done ASC, priority DESC, updated_at DESC
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchall()

    def calendar_todos_for_date(self, day: str) -> list[sqlite3.Row]:
        return self.db.execute(
            """
            SELECT * FROM calendar_todos
            WHERE deleted_at IS NULL AND due_date = ?
            ORDER BY done ASC,
                CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END,
                updated_at DESC
            """,
            (day,),
        ).fetchall()

    def list_calendar_todos(self, include_done: bool = True) -> list[sqlite3.Row]:
        if include_done:
            return self.db.execute(
                """
                SELECT * FROM calendar_todos
                WHERE deleted_at IS NULL
                ORDER BY due_date ASC, done ASC, updated_at DESC
                """
            ).fetchall()
        return self.db.execute(
            """
            SELECT * FROM calendar_todos
            WHERE deleted_at IS NULL AND done = 0
            ORDER BY due_date ASC, updated_at DESC
            """
        ).fetchall()

    def due_todos(self) -> list[dict[str, str]]:
        today = date.today().isoformat()
        rows = self.db.execute(
            """
            SELECT * FROM calendar_todos
            WHERE deleted_at IS NULL AND done = 0 AND due_date != '' AND due_date <= ?
            ORDER BY due_date ASC, updated_at DESC
            """
            ,
            (today,),
        ).fetchall()
        due: list[dict[str, str]] = []
        for row in rows:
            due.append(
                {
                    "id": row["id"],
                    "project": "",
                    "record": "",
                    "title": row["title"],
                    "due_date": row["due_date"],
                    "priority": row["priority"],
                    "note": row["note"],
                }
            )
        return due

    def export_calendar_todos_csv(self, output_path: Path | None = None) -> Path:
        target = output_path or self.data_dir / "exports" / f"calendar-todos-{date.today().isoformat()}.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self.list_calendar_todos(include_done=True)
        with target.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["date", "done", "priority", "title", "note", "created_at", "updated_at"])
            for row in rows:
                writer.writerow(
                    [
                        row["due_date"],
                        "yes" if row["done"] else "no",
                        row["priority"],
                        row["title"],
                        row["note"],
                        row["created_at"],
                        row["updated_at"],
                    ]
                )
        self.audit("export", "calendar_todo", "all", f"CSV: {target}")
        self.db.commit()
        return target

    def expiring_resources(self, days: int = 30) -> list[sqlite3.Row]:
        today = date.today()
        limit = date.fromordinal(today.toordinal() + days).isoformat()
        return self.db.execute(
            """
            SELECT * FROM resources
            WHERE deleted_at IS NULL AND expires_at != '' AND expires_at <= ?
            ORDER BY expires_at ASC
            """,
            (limit,),
        ).fetchall()

    def create_ai_log(self, record_id: str, feature: str, model: str, context_summary: str, result: str) -> str:
        log_id = new_id()
        with self.transaction():
            self.db.execute(
                "INSERT INTO ai_logs VALUES (?, ?, ?, ?, ?, ?, ?)",
                (log_id, record_id, feature, model, context_summary, result, now_iso()),
            )
            self.audit("ai", "record", record_id, feature)
        return log_id

    def record_context_text(self, record_id: str) -> str:
        record = self.get_record(record_id)
        if not record:
            return ""
        parts = []
        if record["entry_no"]:
            parts.append(f"Entry No: {record['entry_no']}")
        parts.extend([f"Title: {record['title']}", f"Date: {record['record_date']}", f"Status: {record['status']}"])
        if record["recorder"]:
            parts.append(f"Recorder: {record['recorder']}")
        for block in self.list_blocks(record_id):
            content = content_json(block)
            if block["type"] in {"heading", "text"} and content.get("text"):
                parts.append(f"{block['title']}:\n{content['text']}")
            elif block["type"] == "table":
                if content.get("text"):
                    parts.append(f"{block['title']}:\n{content['text']}")
                elif content.get("rows"):
                    rows = ["\t".join(map(str, row)) for row in content["rows"]]
                    parts.append(f"{block['title']}:\n" + "\n".join(rows))
            elif block["type"] == "todo":
                parts.append(f"Todo: {content.get('title') or block['title']} due {content.get('due_date') or ''}")
        return "\n\n".join(parts)

    def list_block_versions(self, block_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM block_versions WHERE block_id = ? ORDER BY created_at DESC",
            (block_id,),
        ).fetchall()

    def list_record_versions(self, record_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM record_versions WHERE record_id = ? ORDER BY created_at DESC",
            (record_id,),
        ).fetchall()

    def restore_record_version(self, version_id: str) -> bool:
        version = self.db.execute("SELECT * FROM record_versions WHERE id = ?", (version_id,)).fetchone()
        if not version:
            return False
        current = self.get_record(version["record_id"])
        if not current:
            return False
        with self.transaction():
            self.db.execute(
                """
                INSERT INTO record_versions(id, record_id, title, status, tags_json, record_date,
                                            created_at, reason, recorder, reviewer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    current["id"],
                    current["title"],
                    current["status"],
                    current["tags_json"],
                    current["record_date"],
                    now_iso(),
                    "before restore",
                    current["recorder"],
                    current["reviewer"],
                ),
            )
            self.db.execute(
                """
                UPDATE records
                SET title = ?, status = ?, tags_json = ?, record_date = ?, recorder = ?, reviewer = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    version["title"],
                    version["status"],
                    version["tags_json"],
                    version["record_date"],
                    version["recorder"] if "recorder" in version.keys() else current["recorder"],
                    version["reviewer"] if "reviewer" in version.keys() else current["reviewer"],
                    now_iso(),
                    version["record_id"],
                ),
            )
            self.audit("restore", "record", version["record_id"], "restore version")
        return True

    def get_block(self, block_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()

    def restore_block_version(self, version_id: str) -> bool:
        version = self.db.execute("SELECT * FROM block_versions WHERE id = ?", (version_id,)).fetchone()
        if not version:
            return False
        current = self.get_block(version["block_id"])
        if not current:
            return False
        with self.transaction():
            self.db.execute(
                "INSERT INTO block_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id(),
                    current["id"],
                    current["record_id"],
                    current["type"],
                    current["title"],
                    current["content_json"],
                    current["collapsed"],
                    now_iso(),
                    "before restore",
                ),
            )
            self.db.execute(
                """
                UPDATE blocks
                SET title = ?, content_json = ?, collapsed = ?, updated_at = ?, deleted_at = NULL
                WHERE id = ?
                """,
                (version["title"], version["content_json"], version["collapsed"], now_iso(), version["block_id"]),
            )
            self.audit("restore", "block", version["block_id"], "restore version")
        return True

    def _recent_version_exists(self, table: str, column: str, entity_id: str, seconds: int = 300) -> bool:
        row = self.db.execute(
            f"SELECT created_at FROM {table} WHERE {column} = ? AND reason = 'before update' ORDER BY created_at DESC LIMIT 1",
            (entity_id,),
        ).fetchone()
        if not row:
            return False
        created = parse_iso(row["created_at"])
        if not created:
            return False
        return (datetime.now() - created).total_seconds() < seconds


def default_template_blocks() -> list[tuple[str, str, dict[str, Any]]]:
    return template_blocks(DEFAULT_TEMPLATE_ID)


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sys_executable() -> str:
    import sys

    return sys.executable


def parse_tags(raw: str) -> list[str]:
    if not raw.strip():
        return []
    return [part.strip() for part in raw.replace("，", ",").split(",") if part.strip()]


def tags_to_text(value: str | list[str]) -> str:
    if isinstance(value, str):
        tags = _json_loads(value, [])
    else:
        tags = value
    return ", ".join(tags)


def content_json(row: sqlite3.Row) -> dict[str, Any]:
    return _json_loads(row["content_json"], {})
