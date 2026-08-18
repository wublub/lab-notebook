from __future__ import annotations

import os
import shutil
import html
from datetime import date
from pathlib import Path

from .attachment_render import (
    export_attachment_name,
    is_image_like,
    is_presentable_document_ref,
    render_attachment_pages,
)
from .export_options import ExportOptions, FigureCounter, attachment_display_name
from .storage import LabStorage, content_json, tags_to_text


def _display_title(record) -> str:
    return record["title"] or "Untitled / 未命名"


def _records_chronological(storage: LabStorage, project_id: str, options: ExportOptions) -> list:
    """Exports read like a notebook: oldest entry first, not last-edited first."""
    records = [
        record
        for record in storage.list_records(project_id)
        if options.allows_record(record)
        and (not options.final_results_only or storage.record_has_final_result(record["id"]))
    ]
    records.sort(key=lambda r: (r["record_date"] or "", r["created_at"] or ""))
    return records


def _record_meta_lines(record) -> list[str]:
    """Markdown metadata bullet lines shared by record and project exports."""
    lines: list[str] = []
    if record["entry_no"]:
        lines.append(f"- Entry No.: {record['entry_no']}")
    lines.append(f"- Date: {record['record_date']}")
    lines.append(f"- Status: {record['status']}")
    if record["recorder"]:
        lines.append(f"- Recorder: {record['recorder']}")
    if record["reviewer"]:
        lines.append(f"- Reviewer: {record['reviewer']}")
    lines.append(f"- Tags: {tags_to_text(record['tags_json'])}")
    return lines


def _reviewed_date(record) -> str:
    reviewed = record["reviewed_at"] if "reviewed_at" in record.keys() else ""
    return reviewed[:10] if reviewed else "__________"


def _signature_lines(record) -> list[str]:
    """A signature block for sign-off (recorder / reviewer / date)."""
    recorder = record["recorder"] or "________"
    reviewer = record["reviewer"] or "________"
    return [
        "",
        "---",
        "",
        f"记录人 / Recorder: {recorder}    签名 / Signature: ____________    日期 / Date: __________",
        f"复核人 / Reviewer: {reviewer}    签名 / Signature: ____________    日期 / Date: {_reviewed_date(record)}",
        "",
    ]


class _AssetBundle:
    """Copies attachment blobs into an assets folder beside the export."""

    def __init__(self, storage: LabStorage, output_path: Path, enabled: bool) -> None:
        self.storage = storage
        self.enabled = enabled
        self.assets_dir = output_path.parent / f"{output_path.stem}_assets"
        self._copied: dict[str, str] = {}

    def link_for(self, ref) -> str:
        target = self.storage.data_dir / ref["stored_path"]
        if not self.enabled:
            return os.path.relpath(target, self.assets_dir.parent).replace("\\", "/")
        stored = str(ref["stored_path"])
        cached = self._copied.get(stored)
        if cached:
            return cached
        stem = sanitize_filename(Path(ref["original_name"]).stem) or "attachment"
        suffix = Path(stored).suffix
        name = f"{stem}-{Path(stored).stem[:8]}{suffix}"
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.copy2(target, self.assets_dir / name)
        rel = f"{self.assets_dir.name}/{name}"
        self._copied[stored] = rel
        return rel

    def rendered_pages_dir(self) -> Path:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        return self.assets_dir

    def rel_for_export_file(self, path: Path) -> str:
        return os.path.relpath(path, self.assets_dir.parent).replace("\\", "/")


def export_record_markdown(
    storage: LabStorage,
    record_id: str,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    record = storage.get_record(record_id)
    if not record:
        raise ValueError("Record not found")
    project = storage.db.execute("SELECT * FROM projects WHERE id = ?", (record["project_id"],)).fetchone()
    if output_path is None:
        safe_title = sanitize_filename(record["title"])
        output_path = storage.data_dir / "exports" / "markdown" / f"{safe_title}-{record_id[:8]}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = _AssetBundle(storage, output_path, options.bundle_assets)
    figures = FigureCounter()

    lines = [
        f"# {_display_title(record)}",
        "",
        f"- Project: {project['name'] if project else ''}",
        *_record_meta_lines(record),
        "",
    ]
    lines.extend(render_blocks(storage, record_id, bundle, options=options, figures=figures))
    if options.include_signature:
        lines.extend(_signature_lines(record))
    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    storage.audit("export", "record", record_id, f"Markdown: {output_path}")
    storage.db.commit()
    return output_path


def export_project_markdown(
    storage: LabStorage,
    project_id: str,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    project = storage.db.execute("SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)).fetchone()
    if not project:
        raise ValueError("Project not found")
    if output_path is None:
        safe_name = sanitize_filename(project["name"])
        output_path = storage.data_dir / "exports" / "markdown" / f"{safe_name}-{project_id[:8]}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = _AssetBundle(storage, output_path, options.bundle_assets)
    figures = FigureCounter()

    lines = [f"# {project['name']}", "", f"- Status: {project['status']}", f"- Tags: {tags_to_text(project['tags_json'])}", ""]
    for record in _records_chronological(storage, project_id, options):
        lines.extend([f"## {_display_title(record)}", "", *_record_meta_lines(record), ""])
        lines.extend(render_blocks(storage, record["id"], bundle, level=3, options=options, figures=figures))
        if options.include_signature:
            lines.extend(_signature_lines(record))
        lines.append("")
    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    storage.audit("export", "project", project_id, f"Markdown: {output_path}")
    storage.db.commit()
    return output_path


def export_all_projects_markdown(
    storage: LabStorage,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    if output_path is None:
        stamp = date.today().isoformat()
        output_path = storage.data_dir / "exports" / "markdown" / f"all-projects-{stamp}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = _AssetBundle(storage, output_path, options.bundle_assets)
    figures = FigureCounter()

    lines = [f"# Lab Notebook Export", ""]
    for project in storage.list_projects():
        records = _records_chronological(storage, project["id"], options)
        if not records:
            continue
        lines.extend([f"## {project['name']}", "", f"- Status: {project['status']}", f"- Tags: {tags_to_text(project['tags_json'])}", ""])
        for record in records:
            lines.extend([f"### {_display_title(record)}", "", *_record_meta_lines(record), ""])
            lines.extend(render_blocks(storage, record["id"], bundle, level=4, options=options, figures=figures))
            if options.include_signature:
                lines.extend(_signature_lines(record))
            lines.append("")
    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    storage.audit("export", "all_projects", "all", f"Markdown: {output_path}")
    storage.db.commit()
    return output_path


def render_blocks(
    storage: LabStorage,
    record_id: str,
    bundle: _AssetBundle,
    level: int = 2,
    options: ExportOptions | None = None,
    figures: FigureCounter | None = None,
) -> list[str]:
    options = options or ExportOptions()
    figures = figures or FigureCounter()
    lines: list[str] = []
    for block in storage.list_blocks(record_id):
        content = content_json(block)
        title = block["title"] or block["type"]
        is_final_result = bool(content.get("final_result"))
        if options.final_results_only and not is_final_result:
            continue
        prefix = "#" * level
        if block["type"] == "heading" and not is_final_result:
            text = content.get("text") or title
            if text or options.include_empty:
                lines.extend([f"{prefix} {text}", ""])
        elif block["type"] == "text" or is_final_result:
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            attachments = render_block_attachments(storage, block["id"], bundle, options, figures)
            if text or rows or content.get("final_result") or attachments or options.include_empty:
                lines.extend([f"{prefix} {title}", ""])
                if content.get("final_result"):
                    lines.extend(["**最终实验结果 / Final Experiment Result**", ""])
                if text:
                    lines.extend([text, ""])
                elif rows:
                    lines.extend(render_table(rows))
                    lines.append("")
                lines.extend(attachments)
        elif block["type"] == "table":
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            if text or rows or options.include_empty:
                lines.extend([f"{prefix} {title}", ""])
                if text:
                    lines.extend([text, ""])
                elif rows:
                    lines.extend(render_table(rows))
                    lines.append("")
        elif block["type"] == "todo":
            if not options.include_todos:
                continue
            todo_title = content.get("title") or title
            note = content.get("note") or ""
            done = "x" if content.get("done") else " "
            due = f" due: {content.get('due_date')}" if content.get("due_date") else ""
            lines.append(f"- [{done}] {todo_title}{due}")
            if note:
                lines.append(f"  - {note}")
            lines.append("")
        elif block["type"] == "attachment":
            if not options.include_attachments:
                continue
            ref_id = content.get("ref_id")
            caption = content.get("caption") or title
            if ref_id:
                ref = storage.get_attachment_ref(ref_id)
                if ref and options.allows_attachment(str(ref["id"])):
                    caption = export_attachment_name(ref, options)
                    if is_image_like(ref, storage.data_dir / ref["stored_path"]):
                        rel = bundle.link_for(ref)
                        lines.extend(render_image_grid([(str(ref["id"]), rel, figures.caption(caption))], options))
                    elif is_presentable_document_ref(ref, storage.data_dir / ref["stored_path"]):
                        lines.extend(render_presentable_attachment_markdown(storage, ref, bundle, caption, options))
                    else:
                        rel = bundle.link_for(ref)
                        lines.extend([f"- [{caption}]({rel})", ""])
            elif caption.strip():
                lines.extend([f"{prefix} {caption}", ""])
    return lines


def render_block_attachments(
    storage: LabStorage,
    block_id: str,
    bundle: _AssetBundle,
    options: ExportOptions,
    figures: FigureCounter,
) -> list[str]:
    if not options.include_attachments:
        return []
    lines: list[str] = []
    images: list[ImageExportItem] = []
    for ref in storage.list_block_attachments(block_id):
        if not options.allows_attachment(str(ref["id"])):
            continue
        caption = export_attachment_name(ref, options)
        if is_image_like(ref, storage.data_dir / ref["stored_path"]):
            rel = bundle.link_for(ref)
            images.append((str(ref["id"]), rel, figures.caption(caption)))
        else:
            if images:
                lines.extend(render_image_grid(images, options))
                images = []
            if is_presentable_document_ref(ref, storage.data_dir / ref["stored_path"]):
                lines.extend(render_presentable_attachment_markdown(storage, ref, bundle, caption, options))
            else:
                rel = bundle.link_for(ref)
                lines.extend([f"- [{caption}]({rel})", ""])
    if images:
        lines.extend(render_image_grid(images, options))
    return lines


def render_presentable_attachment_markdown(
    storage: LabStorage,
    ref,
    bundle: _AssetBundle,
    caption: str,
    options: ExportOptions,
) -> list[str]:
    path = storage.data_dir / ref["stored_path"]
    rendered = render_attachment_pages(path, ref, options, bundle.rendered_pages_dir())
    if not rendered:
        rel = bundle.link_for(ref)
        return [f"- [{caption}]({rel})", ""]
    lines: list[str] = []
    for page_number, page_count, image_path in rendered:
        title = f"{caption} - {page_number}/{page_count}"
        rel = bundle.rel_for_export_file(image_path)
        lines.extend(
            [
                '<div align="center">',
                f'<img src="{html.escape(rel, quote=True)}" alt="{html.escape(title, quote=True)}" style="max-width:100%; height:auto;">',
                f"<br><em>{html.escape(title)}</em>",
                "</div>",
                "",
            ]
        )
    return lines


ImageExportItem = tuple[str, str, str]
_MARKDOWN_IMAGE_GAP_PX = 12


def render_image_grid(images: list[ImageExportItem], options: ExportOptions) -> list[str]:
    if not images:
        return []
    images_by_id = {ref_id: (rel, caption) for ref_id, rel, caption in images}
    normalized_widths = options.normalized_widths_by_row([ref_id for ref_id, _rel, _caption in images], _MARKDOWN_IMAGE_GAP_PX)
    lines = ['<table style="width:100%; border-collapse:collapse;">', "<tbody>"]
    for row_ids in options.image_rows_for([ref_id for ref_id, _rel, _caption in images]):
        row_images = [(ref_id, *images_by_id[ref_id]) for ref_id in row_ids if ref_id in images_by_id]
        if not row_images:
            continue
        row_widths = [normalized_widths.get(ref_id, options.normalized_image_width_px(ref_id)) for ref_id, _rel, _caption in row_images]
        width_total = max(1, sum(row_widths))
        lines.append("<tr>")
        for (ref_id, rel, caption), width in zip(row_images, row_widths):
            cell_width = f"{width * 100 / width_total:.3f}%"
            lines.append(
                f"<td align=\"center\" style=\"width:{cell_width}; text-align:center; vertical-align:top;\">"
                f"<img src=\"{html.escape(rel, quote=True)}\" alt=\"{html.escape(caption, quote=True)}\" "
                f"width=\"{width}\" style=\"max-width:100%; height:auto;\"><br>"
                f"<em>{html.escape(caption)}</em>"
                "</td>"
            )
        lines.append("</tr>")
    lines.extend(["</tbody>", "</table>", ""])
    return lines


def render_table(rows: list[list[str]]) -> list[str]:
    if not rows:
        return []
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    header = normalized[0]
    lines = [
        "| " + " | ".join(escape_cell(cell) for cell in header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in normalized[1:] or [[""] * width]:
        lines.append("| " + " | ".join(escape_cell(cell) for cell in row) + " |")
    return lines


def escape_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def sanitize_filename(name: str) -> str:
    invalid = '<>:"/\\|?*'
    clean = "".join("_" if ch in invalid else ch for ch in name).strip()
    return clean[:80] or "export"
