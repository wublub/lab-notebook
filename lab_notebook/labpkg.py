from __future__ import annotations

import json
import mimetypes
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .export_options import attachment_base_name
from .markdown_export import sanitize_filename
from .storage import LabStorage, content_json, hash_file, new_id, now_iso


PACKAGE_VERSION = 1


def _check_package_version(manifest: dict[str, Any]) -> None:
    found = int(manifest.get("package_version", 0) or 0)
    if found > PACKAGE_VERSION:
        raise ValueError(
            f"Package format v{found} is newer than this app supports (v{PACKAGE_VERSION}). "
            "Update the app or re-export from an older version."
        )


def export_labpkg(
    storage: LabStorage,
    project_id: str,
    output_path: Path | None = None,
    include_resources: bool = True,
    record_ids: list[str] | None = None,
    block_ids_by_record: dict[str, list[str]] | None = None,
    include_samples: bool = True,
    project_ids: list[str] | None = None,
) -> Path:
    """Write a .labpkg carrying one or several projects.

    ``project_ids`` packs multiple projects into one file; each keeps its own
    identity so the import side can restore them as separate projects instead
    of a flattened blob. Record/block filters only apply to a single-project
    export — narrowing a whole-notebook package would silently lose data.
    """
    targets = [pid for pid in (project_ids or [project_id]) if pid]
    if not targets:
        raise ValueError("Project not found")
    multi_project = len(targets) > 1
    projects = []
    for pid in targets:
        row = storage.db.execute(
            "SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", (pid,)
        ).fetchone()
        if not row:
            raise ValueError("Project not found")
        projects.append(row)
    project = projects[0]
    if output_path is None:
        stem = "LabNotebook-All-Projects" if multi_project else f"{sanitize_filename(project['name'])}-{targets[0][:8]}"
        output_path = storage.data_dir / "exports" / f"{stem}.labpkg"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    records = []
    attachment_refs = []
    attachment_files: dict[str, Path] = {}
    selected_full_records = set(record_ids or [])
    selected_blocks = {record_id: set(block_ids) for record_id, block_ids in (block_ids_by_record or {}).items()}
    filtered_export = not multi_project and (record_ids is not None or block_ids_by_record is not None)
    for target_project in projects:
        for record in storage.list_records(target_project["id"]):
            all_blocks = [dict(row) for row in storage.list_blocks(record["id"])]
            if not filtered_export:
                blocks = all_blocks
            elif record["id"] in selected_full_records:
                blocks = all_blocks
            elif record["id"] in selected_blocks:
                wanted = selected_blocks[record["id"]]
                blocks = [block for block in all_blocks if block["id"] in wanted]
            else:
                continue
            if filtered_export and not blocks and record["id"] not in selected_full_records:
                continue
            block_ids = {block["id"] for block in blocks}
            refs = storage.db.execute(
                """
                SELECT r.*, blob.stored_path, blob.original_name, blob.mime_type, blob.size_bytes, blob.sha256
                FROM attachment_refs r
                JOIN attachment_blobs blob ON blob.id = r.blob_id
                JOIN blocks blk ON blk.id = r.block_id
                WHERE r.record_id = ? AND r.deleted_at IS NULL AND blk.deleted_at IS NULL
                ORDER BY blk.sort_order ASC, r.sort_order ASC, r.created_at ASC, r.id ASC
                """,
                (record["id"],),
            ).fetchall()
            for ref in refs:
                if ref["block_id"] not in block_ids:
                    continue
                ref_dict = dict(ref)
                ref_dict.pop("source_path", None)
                ref_dict["upload_name"] = attachment_base_name(ref)
                stored_path = normalize_stored_path(str(ref_dict["stored_path"]))
                abs_path = storage.data_dir / stored_path
                if not abs_path.exists():
                    raise ValueError(f"Attachment file missing: {stored_path}")
                if hash_file(abs_path) != ref_dict.get("sha256"):
                    raise ValueError(f"Attachment file hash mismatch: {stored_path}")
                ref_dict["stored_path"] = stored_path
                attachment_refs.append(ref_dict)
                attachment_files[stored_path] = abs_path
            records.append({"record": dict(record), "blocks": blocks})

    samples = []
    if include_samples:
        for target_project in projects:
            samples.extend(dict(row) for row in storage.list_samples(target_project["id"]))
    resources = [dict(row) for row in storage.list_resources()] if include_resources else []
    if multi_project:
        selection_scope = "all_projects"
    elif filtered_export:
        selection_scope = "selected"
    else:
        selection_scope = "project"
    payload = {
        "manifest": {
            "package_version": PACKAGE_VERSION,
            "exported_at": now_iso(),
            "project_id": targets[0],
            "project_name": project["name"] if not multi_project else ", ".join(p["name"] for p in projects),
            "project_count": len(projects),
            "records": len(records),
            "blocks": sum(len(item["blocks"]) for item in records),
            "attachments": len(attachment_refs),
            "samples": len(samples),
            "resources": len(resources),
            "resources_scope": "global" if include_resources else "none",
            "selection_scope": selection_scope,
        },
        "project": dict(project),
        "projects": [dict(row) for row in projects],
        "records": records,
        "attachment_refs": attachment_refs,
        "samples": samples,
        "resources": resources,
    }

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(payload["manifest"], ensure_ascii=False, indent=2))
        zf.writestr("project.json", json.dumps(payload, ensure_ascii=False, indent=2))
        for stored_path, abs_path in attachment_files.items():
            zf.write(abs_path, attachment_member_name(stored_path))

    for target_project in projects:
        storage.audit("export", "project", target_project["id"], f"LABPKG: {output_path}")
    storage.db.commit()
    return output_path


def payload_projects(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Every project inside a package.

    Packages written before multi-project support only carry ``project``; the
    two shapes must import through exactly one code path.
    """
    projects = [dict(item) for item in (payload.get("projects") or []) if item]
    if projects:
        return projects
    single = payload.get("project")
    return [dict(single)] if single else []


def inspect_labpkg(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    _check_package_version(manifest)
    return manifest


def preview_labpkg(path: Path) -> str:
    manifest = inspect_labpkg(path)
    return (
        f"Project: {manifest.get('project_name', '')}\n"
        f"Records: {manifest.get('records', 0)}\n"
        f"Attachments: {manifest.get('attachments', 0)}\n"
        f"Samples: {manifest.get('samples', 0)}\n"
        f"Resources: {manifest.get('resources', 0)}\n"
        f"Exported: {manifest.get('exported_at', '')}"
    )


def import_labpkg_as_copy(storage: LabStorage, path: Path) -> str:
    with zipfile.ZipFile(path, "r") as zf:
        payload = json.loads(zf.read("project.json").decode("utf-8"))
        _check_package_version(payload.get("manifest", {}))
        with tempfile.TemporaryDirectory(prefix="LabNotebookImport-") as tmp:
            tmp_path = Path(tmp)
            extract_labpkg_files(zf, payload, tmp_path)
            validate_payload_files(payload, tmp_path)
            return _import_payload(storage, payload, tmp_path)


def merge_labpkg_append(storage: LabStorage, path: Path, target_project_id: str) -> str:
    with zipfile.ZipFile(path, "r") as zf:
        payload = json.loads(zf.read("project.json").decode("utf-8"))
        _check_package_version(payload.get("manifest", {}))
        if len(payload_projects(payload)) > 1:
            # Merging several packaged projects into one target would destroy
            # exactly the boundaries the package exists to carry across.
            raise ValueError("A multi-project package cannot be merged into a single project.")
        with tempfile.TemporaryDirectory(prefix="LabNotebookImport-") as tmp:
            tmp_path = Path(tmp)
            extract_labpkg_files(zf, payload, tmp_path)
            validate_payload_files(payload, tmp_path)
            return _import_payload(storage, payload, tmp_path, target_project_id=target_project_id)


def extract_labpkg_files(zf: zipfile.ZipFile, payload: dict[str, Any], extracted_dir: Path) -> None:
    allowed_members = {"manifest.json", "project.json"}
    allowed_members.update(attachment_member_name(ref.get("stored_path", "")) for ref in payload.get("attachment_refs", []))
    for info in zf.infolist():
        if info.is_dir():
            continue
        member = normalize_member_name(info.filename)
        if member not in allowed_members:
            raise ValueError(f"Unexpected package file: {info.filename}")
        target = safe_join(extracted_dir, member)
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as source, target.open("wb") as dest:
            shutil.copyfileobj(source, dest)


def validate_payload_files(payload: dict[str, Any], extracted_dir: Path) -> None:
    for ref in payload.get("attachment_refs", []):
        stored_path = normalize_stored_path(ref.get("stored_path", ""))
        packaged = safe_join(extracted_dir, attachment_member_name(stored_path))
        if not packaged.exists():
            raise ValueError(f"Package attachment missing: {stored_path}")
        expected = ref.get("sha256")
        if not expected:
            raise ValueError(f"Package attachment hash missing: {stored_path}")
        if hash_file(packaged) != expected:
            raise ValueError(f"Package attachment hash mismatch: {stored_path}")


def attachment_member_name(stored_path: str) -> str:
    return f"attachments/{normalize_stored_path(stored_path)}"


def normalize_stored_path(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Invalid package attachment path.")
    if "\\" in value:
        raise ValueError(f"Invalid package attachment path: {value}")
    path = PurePosixPath(value)
    parts = path.parts
    if path.is_absolute() or any(part in {"", ".", ".."} for part in parts) or any(":" in part for part in parts):
        raise ValueError(f"Invalid package attachment path: {value}")
    normalized = path.as_posix()
    if not normalized.startswith("attachments/"):
        raise ValueError(f"Invalid package attachment path: {value}")
    return normalized


def normalize_member_name(value: str) -> str:
    if "\\" in value:
        raise ValueError(f"Invalid package file path: {value}")
    path = PurePosixPath(value)
    parts = path.parts
    if path.is_absolute() or any(part in {"", ".", ".."} for part in parts) or any(":" in part for part in parts):
        raise ValueError(f"Invalid package file path: {value}")
    return path.as_posix()


def safe_join(root: Path, member: str) -> Path:
    root_resolved = root.resolve()
    target = (root_resolved / normalize_member_name(member)).resolve()
    if root_resolved != target and root_resolved not in target.parents:
        raise ValueError(f"Package path escapes extraction directory: {member}")
    return target


def _import_payload(
    storage: LabStorage,
    payload: dict[str, Any],
    extracted_dir: Path,
    target_project_id: str | None = None,
) -> str:
    old_projects = payload_projects(payload)
    if not old_projects:
        raise ValueError("Package contains no project.")
    if target_project_id and len(old_projects) > 1:
        raise ValueError("A multi-project package cannot be merged into a single project.")
    id_map: dict[str, str] = {}
    ts = now_iso()
    suffix = datetime.now().strftime("%Y-%m-%d %H:%M")
    project_ids: list[str] = []
    for old_project in old_projects:
        new_project_id = target_project_id or new_id()
        id_map[old_project["id"]] = new_project_id
        project_ids.append(new_project_id)
    first_project_id = project_ids[0]

    def project_for(old_project_id: object) -> str:
        """Local project a packaged row belongs to.

        Legacy single-project packages may carry rows whose project_id was
        never remapped; those still belong to the one project in the package.
        """
        return id_map.get(str(old_project_id or ""), first_project_id)

    with storage.transaction():
        if not target_project_id:
            for old_project in old_projects:
                new_project_id = id_map[old_project["id"]]
                storage.db.execute(
                    """
                    INSERT INTO projects(id, name, description, status, tags_json, created_at, updated_at, deleted_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        new_project_id,
                        f"{old_project['name']} (Imported {suffix})",
                        old_project.get("description", ""),
                        old_project.get("status", "active"),
                        old_project.get("tags_json", "[]"),
                        ts,
                        ts,
                    ),
                )
                storage.audit("import", "project", new_project_id, "labpkg copy")
        else:
            storage.audit("merge", "project", first_project_id, "labpkg append")

        for item in payload.get("records", []):
            old_record = item["record"]
            new_record_id = new_id()
            record_project_id = target_project_id or project_for(old_record.get("project_id"))
            id_map[old_record["id"]] = new_record_id
            entry_no = str(old_record.get("entry_no", "") or "")
            if entry_no:
                taken = storage.db.execute(
                    "SELECT 1 FROM records WHERE entry_no = ? AND deleted_at IS NULL LIMIT 1",
                    (entry_no,),
                ).fetchone()
                if taken:
                    # Experiment numbers must stay unique; keep the original
                    # in the audit trail and allocate a fresh local one.
                    new_no = storage._next_entry_no(old_record.get("record_date", ""))
                    storage.audit("import", "record", new_record_id, f"renumbered from {entry_no} to {new_no}")
                    entry_no = new_no
            storage.db.execute(
                """
                INSERT INTO records(id, project_id, title, status, tags_json, record_date,
                                    recorder, reviewer, entry_no, created_at, updated_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    new_record_id,
                    record_project_id,
                    old_record["title"],
                    old_record.get("status", "draft"),
                    old_record.get("tags_json", "[]"),
                    old_record.get("record_date", ""),
                    old_record.get("recorder", ""),
                    old_record.get("reviewer", ""),
                    entry_no,
                    ts,
                    ts,
                ),
            )
            _bump_entry_seq(storage, entry_no)
            for old_block in item.get("blocks", []):
                new_block_id = new_id()
                id_map[old_block["id"]] = new_block_id
                storage.db.execute(
                    """
                    INSERT INTO blocks(id, record_id, type, sort_order, title, content_json, collapsed, created_at, updated_at, deleted_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        new_block_id,
                        new_record_id,
                        old_block["type"],
                        old_block["sort_order"],
                        old_block.get("title", ""),
                        old_block.get("content_json", "{}"),
                        old_block.get("collapsed", 0),
                        ts,
                        ts,
                    ),
                )

        for sample in payload.get("samples", []):
            sample_project_id = target_project_id or project_for(sample.get("project_id"))
            if target_project_id:
                # Merging into an existing project: don't duplicate samples
                # that are already there (re-imports of the same package).
                exists = storage.db.execute(
                    """
                    SELECT 1 FROM samples
                    WHERE project_id = ? AND sample_no = ? AND name = ? AND deleted_at IS NULL
                    LIMIT 1
                    """,
                    (sample_project_id, sample.get("sample_no", ""), sample.get("name", "")),
                ).fetchone()
                if exists:
                    continue
            sample_id = new_id()
            storage.db.execute(
                """
                INSERT INTO samples(id, project_id, sample_no, name, sample_type, source, sample_date, status, tags_json, note, created_at, updated_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    sample_id,
                    sample_project_id,
                    sample.get("sample_no", ""),
                    sample.get("name", ""),
                    sample.get("sample_type", ""),
                    sample.get("source", ""),
                    sample.get("sample_date", ""),
                    sample.get("status", "active"),
                    sample.get("tags_json", "[]"),
                    sample.get("note", ""),
                    ts,
                    ts,
                ),
            )

        if not target_project_id:
            for resource in payload.get("resources", []):
                # The resource library is global: re-importing a package must
                # not clone every reagent again.
                exists = storage.db.execute(
                    """
                    SELECT 1 FROM resources
                    WHERE resource_type = ? AND name = ? AND code = ? AND deleted_at IS NULL
                    LIMIT 1
                    """,
                    (resource.get("resource_type", ""), resource.get("name", ""), resource.get("code", "")),
                ).fetchone()
                if exists:
                    continue
                storage.db.execute(
                    """
                    INSERT INTO resources(id, resource_type, name, code, vendor, spec, expires_at, location, tags_json, note, created_at, updated_at, deleted_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        new_id(),
                        resource.get("resource_type", ""),
                        resource.get("name", ""),
                        resource.get("code", ""),
                        resource.get("vendor", ""),
                        resource.get("spec", ""),
                        resource.get("expires_at", ""),
                        resource.get("location", ""),
                        resource.get("tags_json", "[]"),
                        resource.get("note", ""),
                        ts,
                        ts,
                    ),
                )

        for ref in payload.get("attachment_refs", []):
            old_record_id = ref["record_id"]
            old_block_id = ref.get("block_id")
            if old_record_id not in id_map or old_block_id not in id_map:
                continue
            stored_path = normalize_stored_path(ref.get("stored_path", ""))
            packaged = safe_join(extracted_dir, attachment_member_name(stored_path))
            if not packaged.exists():
                raise ValueError(f"Package attachment missing: {stored_path}")
            ref_id = add_imported_attachment_ref(
                storage,
                id_map[old_record_id],
                id_map[old_block_id],
                packaged,
                ref,
                ts,
            )
            block = storage.db.execute("SELECT * FROM blocks WHERE id = ?", (id_map[old_block_id],)).fetchone()
            if block and block["type"] == "attachment":
                content = content_json(block)
                content["ref_id"] = ref_id
                if ref.get("caption"):
                    content["caption"] = ref["caption"]
                storage.db.execute(
                    "UPDATE blocks SET content_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(content, ensure_ascii=False), ts, block["id"]),
                )

    # Selecting a project after import needs a single id; the first packaged
    # project is the one the user was looking at when they exported.
    return first_project_id


def _bump_entry_seq(storage: LabStorage, entry_no: str) -> None:
    """Advance the per-year counter past an imported EXP-YYYY-NNN number.

    Without this, the next locally created entry would re-issue a number the
    import just brought in. Must run inside the import transaction.
    """
    parts = entry_no.split("-")
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return
    year, seq = parts[1], int(parts[2])
    key = f"entry_seq_{year}"
    row = storage.db.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
    current = int(row["value"]) if row and str(row["value"]).isdigit() else 0
    if seq > current:
        storage.db.execute(
            "INSERT INTO app_state(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(seq)),
        )


def add_imported_attachment_ref(
    storage: LabStorage,
    record_id: str,
    block_id: str,
    packaged: Path,
    ref: dict[str, Any],
    ts: str,
) -> str:
    sha = str(ref.get("sha256") or "")
    if not sha:
        raise ValueError(f"Package attachment hash missing: {ref.get('stored_path', '')}")
    ext = packaged.suffix.lower()
    stored_rel = f"attachments/{sha[:2]}/{sha}{ext}"
    stored_abs = storage.data_dir / stored_rel
    blob = storage.db.execute("SELECT * FROM attachment_blobs WHERE sha256 = ?", (sha,)).fetchone()
    if blob:
        blob_id = blob["id"]
        stored_rel = blob["stored_path"]
        # Self-heal: the blob row may have survived a database-only restore
        # while its file is gone; the package has the bytes, put them back.
        blob_abs = storage.data_dir / stored_rel
        if not blob_abs.exists():
            blob_abs.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(packaged, blob_abs)
    else:
        blob_id = new_id()
        stored_abs.parent.mkdir(parents=True, exist_ok=True)
        if not stored_abs.exists():
            shutil.copy2(packaged, stored_abs)
        original_name = str(ref.get("original_name") or packaged.name)
        mime_type = str(ref.get("mime_type") or mimetypes.guess_type(original_name)[0] or "")
        storage.db.execute(
            "INSERT INTO attachment_blobs VALUES (?, ?, ?, ?, ?, ?, ?)",
            (blob_id, sha, original_name, stored_rel, mime_type, packaged.stat().st_size, ts),
        )
    ref_id = new_id()
    if ref.get("is_primary"):
        storage.db.execute("UPDATE attachment_refs SET is_primary = 0 WHERE block_id = ? AND deleted_at IS NULL", (block_id,))
    order_value = ref.get("sort_order")
    if not isinstance(order_value, int):
        order_row = storage.db.execute(
            "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM attachment_refs WHERE block_id = ?",
            (block_id,),
        ).fetchone()
        order_value = int(order_row["next_order"] if order_row else 0)
    storage.db.execute(
        """
        INSERT INTO attachment_refs(
            id, blob_id, record_id, block_id, caption, is_primary, source_path, sort_order, created_at, deleted_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            ref_id,
            blob_id,
            record_id,
            block_id,
            str(ref.get("caption") or ""),
            int(bool(ref.get("is_primary"))),
            str(ref.get("upload_name") or ref.get("source_path") or ref.get("original_name") or packaged.name),
            order_value,
            ts,
        ),
    )
    storage.audit("attach", "attachment", ref_id, str(ref.get("original_name") or packaged.name))
    return ref_id
