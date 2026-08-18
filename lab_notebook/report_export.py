from __future__ import annotations

import html
import html.parser
import os
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QMarginsF, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QImage, QImageReader, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument

try:
    from pypdf import PdfReader, PdfWriter, Transformation
    from pypdf._page import PageObject
except Exception:  # pragma: no cover - optional dependency fallback
    PdfReader = None  # type: ignore[assignment]
    PdfWriter = None  # type: ignore[assignment]
    Transformation = None  # type: ignore[assignment]
    PageObject = None  # type: ignore[assignment]

from .attachment_render import (
    attachment_pdf_path,
    export_attachment_name,
    is_image_like,
    extract_attachment_text_pages,
    ref_id as attachment_ref_id,
    render_attachment_pages,
)
from .export_options import (
    EXPORT_A4_IMAGE_WIDTH_PX,
    ExportOptions,
    FigureCounter,
    attachment_display_name,
)
from .markdown_export import sanitize_filename
from .markdown_utils import markdown_to_html_fragment, markdown_to_plain_text
from .storage import LabStorage, content_json, tags_to_text

# Doc "lines" are (kind, text) or ("img", ref_id, absolute_path, caption) tuples.
DocLine = tuple

_PDF_APP: QGuiApplication | None = None
_A4_WIDTH_PT = 595.275590551
_A4_HEIGHT_PT = 841.88976378
_PDF_MARGIN_PT = 36.0
_PDF_HEADER_SPACE_PT = 30.0


@dataclass
class PdfHtmlSegment:
    body_html: str


@dataclass
class PdfAttachmentSegment:
    ref: Any
    path: Path
    caption: str
    options: ExportOptions


PdfSegment = PdfHtmlSegment | PdfAttachmentSegment


def _display_title(record) -> str:
    return record["title"] or "Untitled / 未命名"


def _records_chronological(storage: LabStorage, project_id: str, options: ExportOptions) -> list:
    records = [
        record
        for record in storage.list_records(project_id)
        if options.allows_record(record)
        and (not options.final_results_only or storage.record_has_final_result(record["id"]))
    ]
    records.sort(key=lambda r: (r["record_date"] or "", r["created_at"] or ""))
    return records


def export_record_pdf(
    storage: LabStorage,
    record_id: str,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    record = storage.get_record(record_id)
    if not record:
        raise ValueError("Record not found")
    if output_path is None:
        output_path = storage.data_dir / "exports" / f"{sanitize_filename(record['title'])}-{record_id[:8]}.pdf"
    write_pdf_segments(render_record_pdf_segments(storage, record_id, options), output_path)
    storage.audit("export", "record", record_id, f"PDF: {output_path}")
    storage.db.commit()
    return output_path


def export_project_pdf(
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
        output_path = storage.data_dir / "exports" / f"{sanitize_filename(project['name'])}-{project_id[:8]}.pdf"
    write_pdf_segments(render_project_pdf_segments(storage, project_id, options), output_path)
    storage.audit("export", "project", project_id, f"PDF: {output_path}")
    storage.db.commit()
    return output_path


def export_record_docx(
    storage: LabStorage,
    record_id: str,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    record = storage.get_record(record_id)
    if not record:
        raise ValueError("Record not found")
    if output_path is None:
        output_path = storage.data_dir / "exports" / f"{sanitize_filename(record['title'])}-{record_id[:8]}.docx"
    write_docx(record_to_doc_lines(storage, record_id, options=options), output_path, options)
    storage.audit("export", "record", record_id, f"DOCX: {output_path}")
    storage.db.commit()
    return output_path


def export_project_docx(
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
        output_path = storage.data_dir / "exports" / f"{sanitize_filename(project['name'])}-{project_id[:8]}.docx"
    lines: list[DocLine] = [("h1", project["name"]), ("p", f"Status: {project['status']}"), ("p", f"Tags: {tags_to_text(project['tags_json'])}")]
    figures = FigureCounter()
    for record in _records_chronological(storage, project_id, options):
        lines.extend(record_to_doc_lines(storage, record["id"], heading_level="h2", options=options, figures=figures))
    write_docx(lines, output_path, options)
    storage.audit("export", "project", project_id, f"DOCX: {output_path}")
    storage.db.commit()
    return output_path


def export_all_projects_pdf(
    storage: LabStorage,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    if output_path is None:
        output_path = storage.data_dir / "exports" / f"all-projects-{date.today().isoformat()}.pdf"
    write_pdf_segments(render_all_projects_pdf_segments(storage, options), output_path)
    storage.audit("export", "all_projects", "all", f"PDF: {output_path}")
    storage.db.commit()
    return output_path


def export_all_projects_docx(
    storage: LabStorage,
    output_path: Path | None = None,
    options: ExportOptions | None = None,
) -> Path:
    options = options or ExportOptions()
    if output_path is None:
        output_path = storage.data_dir / "exports" / f"all-projects-{date.today().isoformat()}.docx"
    lines: list[DocLine] = [("h1", "Lab Notebook Export")]
    figures = FigureCounter()
    for project in storage.list_projects():
        records = _records_chronological(storage, project["id"], options)
        if not records:
            continue
        lines.extend([("h2", project["name"]), ("p", f"Status: {project['status']}"), ("p", f"Tags: {tags_to_text(project['tags_json'])}")])
        for record in records:
            lines.extend(record_to_doc_lines(storage, record["id"], heading_level="h3", options=options, figures=figures))
    write_docx(lines, output_path, options)
    storage.audit("export", "all_projects", "all", f"DOCX: {output_path}")
    storage.db.commit()
    return output_path


def write_pdf(html_text: str, output_path: Path) -> None:
    ensure_pdf_app()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = QPdfWriter(str(output_path))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setResolution(96)
    writer.setPageMargins(
        QMarginsF(_PDF_MARGIN_PT, _PDF_MARGIN_PT, _PDF_MARGIN_PT, _PDF_MARGIN_PT),
        QPageLayout.Point,
    )
    document = QTextDocument()
    document.setDocumentMargin(0)
    document.setPageSize(writer.pageLayout().paintRectPixels(writer.resolution()).size())
    _preload_html_images(document, html_text)
    document.setHtml(html_text)
    document.print_(writer)


def write_pdf_segments(segments: list[PdfSegment], output_path: Path) -> None:
    if not any(isinstance(segment, PdfAttachmentSegment) for segment in segments) or PdfReader is None or PdfWriter is None:
        write_pdf(_segments_to_html(segments), output_path)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    with tempfile.TemporaryDirectory(prefix="LabNotebookPdfExport-") as tmp_name:
        tmp_dir = Path(tmp_name)
        html_index = 0
        for segment in segments:
            if isinstance(segment, PdfHtmlSegment):
                if not segment.body_html.strip():
                    continue
                html_index += 1
                html_pdf = tmp_dir / f"html-{html_index}.pdf"
                write_pdf(html_shell(segment.body_html), html_pdf)
                _append_pdf_file(writer, html_pdf)
                continue
            _append_cropped_pdf_attachment(writer, segment, tmp_dir)
    if len(writer.pages) == 0:
        write_pdf(_segments_to_html(segments), output_path)
        return
    with output_path.open("wb") as handle:
        writer.write(handle)


def _segments_to_html(segments: list[PdfSegment]) -> str:
    body: list[str] = []
    for segment in segments:
        if isinstance(segment, PdfHtmlSegment):
            body.append(segment.body_html)
        else:
            body.extend(render_pdf_attachment_html(segment.ref, segment.path, segment.caption, segment.options))
    return html_shell("\n".join(body))


def _append_pdf_file(writer, path: Path) -> None:
    reader = PdfReader(str(path))
    for page in reader.pages:
        writer.add_page(page)


def _append_cropped_pdf_attachment(writer, segment: PdfAttachmentSegment, tmp_dir: Path) -> None:
    if PageObject is None or Transformation is None:
        return
    try:
        reader = PdfReader(str(segment.path))
    except Exception:
        return
    page_count = len(reader.pages)
    if page_count <= 0:
        return
    rid = attachment_ref_id(segment.ref)
    start_page, end_page = segment.options.pdf_page_range_for(rid, page_count)
    crop_left, crop_top, crop_right, crop_bottom = segment.options.pdf_crop_for(rid)
    for page_number in range(start_page, end_page + 1):
        source = reader.pages[page_number - 1]
        cropped = _cropped_pdf_page(source, crop_left, crop_top, crop_right, crop_bottom)
        fitted = _fit_pdf_page_to_a4(cropped)
        title = f"{segment.caption} - {page_number}/{page_count}"
        header_pdf = tmp_dir / f"header-{len(writer.pages) + 1}.pdf"
        write_pdf(_pdf_header_overlay_html(title), header_pdf)
        header_reader = PdfReader(str(header_pdf))
        if header_reader.pages:
            fitted.merge_page(header_reader.pages[0])
        writer.add_page(fitted)


def _cropped_pdf_page(source, crop_left: int, crop_top: int, crop_right: int, crop_bottom: int):
    box = source.cropbox
    width = float(box.right) - float(box.left)
    height = float(box.top) - float(box.bottom)
    left = float(box.left) + width * crop_left / 100
    right = float(box.right) - width * crop_right / 100
    bottom = float(box.bottom) + height * crop_bottom / 100
    top = float(box.top) - height * crop_top / 100
    crop_width = max(1.0, right - left)
    crop_height = max(1.0, top - bottom)
    cropped = PageObject.create_blank_page(width=crop_width, height=crop_height)
    cropped.merge_transformed_page(source, Transformation().translate(-left, -bottom))
    return cropped


def _fit_pdf_page_to_a4(source):
    target = PageObject.create_blank_page(width=_A4_WIDTH_PT, height=_A4_HEIGHT_PT)
    width = max(1.0, float(source.mediabox.width))
    height = max(1.0, float(source.mediabox.height))
    usable_width = _A4_WIDTH_PT - _PDF_MARGIN_PT * 2
    usable_height = _A4_HEIGHT_PT - _PDF_MARGIN_PT * 2 - _PDF_HEADER_SPACE_PT
    scale = min(usable_width / width, usable_height / height)
    fitted_width = width * scale
    fitted_height = height * scale
    x = _PDF_MARGIN_PT + (usable_width - fitted_width) / 2
    y = _PDF_MARGIN_PT + (usable_height - fitted_height) / 2
    target.merge_transformed_page(source, Transformation().scale(scale).translate(x, y))
    return target


def _pdf_header_overlay_html(title: str) -> str:
    return (
        "<html><body>"
        "<div style='text-align:right;font-family:Microsoft YaHei,Segoe UI,sans-serif;"
        "font-size:9pt;color:#555555;margin-top:0;'>"
        f"{esc(title)}"
        "</div>"
        "</body></html>"
    )


def _attachment_render_dir() -> Path:
    path = Path(tempfile.gettempdir()) / "LabNotebookAttachmentRender"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _pdf_image_uri(path: Path, ref_id: str) -> str:
    if not path.exists():
        return ""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        return path.resolve().as_uri()
    normalized = image.convertToFormat(QImage.Format_ARGB32)
    flattened = QImage(normalized.size(), QImage.Format_RGB32)
    flattened.fill(QColor("white"))
    painter = QPainter(flattened)
    painter.drawImage(0, 0, normalized)
    painter.end()
    output_dir = _attachment_render_dir() / "images"
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_ref = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(ref_id or "image"))[:80] or "image"
    digest = f"{path.stat().st_mtime_ns:x}-{path.stat().st_size:x}"
    target = output_dir / f"{safe_ref}-{digest}.png"
    if not target.exists():
        flattened.save(str(target), "PNG")
    return target.resolve().as_uri()


def _preload_html_images(document: QTextDocument, html_text: str) -> None:
    for src in _html_image_sources(html_text):
        url = QUrl(src)
        path = Path(url.toLocalFile()) if url.isLocalFile() else Path(src)
        if not path.exists():
            continue
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if not image.isNull():
            document.addResource(QTextDocument.ImageResource, url, image)


def _html_image_sources(html_text: str) -> list[str]:
    parser = _ImageSourceParser()
    parser.feed(html_text)
    parser.close()
    return parser.sources


class _ImageSourceParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "img":
            return
        for name, value in attrs:
            if name.lower() == "src" and value:
                self.sources.append(html.unescape(value))
                break


def ensure_pdf_app() -> None:
    """Guarantee a QGuiApplication before Qt's PDF backend runs.

    The QPA platform decides whether the export has selectable text. Under
    "offscreen", ``QTextDocument.print_()`` paints every glyph as a bitmap
    instead of embedding font programs: measured on Qt 6.11 the same record
    exports with 5 embedded fonts and 600 extractable characters natively, but
    1 font and 91 characters offscreen. The GUI already owns an application
    object, so this only fires for CLI/headless exports — and there we still
    want the native platform on Windows, which always has a window station.
    """
    global _PDF_APP
    if QGuiApplication.instance() is not None:
        return
    if os.name != "nt":
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _PDF_APP = QGuiApplication(["lab-notebook-export"])


def pdf_text_rendering_degraded() -> bool:
    """True when the running QPA rasterizes text instead of embedding fonts.

    Callers use it to warn *before* an export that the PDF would contain
    pictures of words rather than copyable text.
    """
    app = QGuiApplication.instance()
    return bool(app) and app.platformName() == "offscreen"


def record_meta_html(record, project=None) -> str:
    """Meta table shared by every PDF scope — the EXP number, recorder and
    reviewer must survive project-wide archives, not just single exports."""
    rows = []
    if project is not None:
        rows.append(f"<tr><td>Project</td><td>{esc(project['name'])}</td></tr>")
    if record["entry_no"]:
        rows.append(f"<tr><td>Entry No.</td><td>{esc(record['entry_no'])}</td></tr>")
    rows.append(f"<tr><td>Date</td><td>{esc(record['record_date'])}</td></tr>")
    rows.append(f"<tr><td>Status</td><td>{esc(record['status'])}</td></tr>")
    if record["recorder"]:
        rows.append(f"<tr><td>Recorder</td><td>{esc(record['recorder'])}</td></tr>")
    if record["reviewer"]:
        rows.append(f"<tr><td>Reviewer</td><td>{esc(record['reviewer'])}</td></tr>")
    rows.append(f"<tr><td>Tags</td><td>{esc(tags_to_text(record['tags_json']))}</td></tr>")
    return "<table class='meta'>" + "".join(rows) + "</table>"


def render_record_pdf_segments(
    storage: LabStorage,
    record_id: str,
    options: ExportOptions | None = None,
) -> list[PdfSegment]:
    options = options or ExportOptions()
    record = storage.get_record(record_id)
    if not record:
        return []
    project = storage.db.execute("SELECT * FROM projects WHERE id = ?", (record["project_id"],)).fetchone()
    figures = FigureCounter()
    body = [
        f"<h1>{esc(_display_title(record))}</h1>",
        record_meta_html(record, project),
    ]
    segments: list[PdfSegment] = []
    _append_record_blocks_pdf_segments(segments, body, storage, record_id, "h2", options, figures)
    if options.include_signature:
        body.append(signature_html(record))
    _flush_pdf_body_segment(segments, body)
    return segments


def render_project_pdf_segments(
    storage: LabStorage,
    project_id: str,
    options: ExportOptions | None = None,
) -> list[PdfSegment]:
    options = options or ExportOptions()
    project = storage.db.execute("SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)).fetchone()
    if not project:
        return []
    figures = FigureCounter()
    body = [f"<h1>{esc(project['name'])}</h1>", f"<p>Status: {esc(project['status'])}</p>"]
    segments: list[PdfSegment] = []
    for record in _records_chronological(storage, project_id, options):
        body.append(f"<h2>{esc(_display_title(record))}</h2>")
        body.append(record_meta_html(record))
        _append_record_blocks_pdf_segments(segments, body, storage, record["id"], "h3", options, figures)
        if options.include_signature:
            body.append(signature_html(record))
    _flush_pdf_body_segment(segments, body)
    return segments


def render_all_projects_pdf_segments(storage: LabStorage, options: ExportOptions | None = None) -> list[PdfSegment]:
    options = options or ExportOptions()
    figures = FigureCounter()
    body = ["<h1>Lab Notebook Export</h1>"]
    segments: list[PdfSegment] = []
    for project in storage.list_projects():
        records = _records_chronological(storage, project["id"], options)
        if not records:
            continue
        body.append(f"<h2>{esc(project['name'])}</h2>")
        body.append(f"<p>Status: {esc(project['status'])}</p>")
        body.append(f"<p>Tags: {esc(tags_to_text(project['tags_json']))}</p>")
        for record in records:
            body.append(f"<h3>{esc(_display_title(record))}</h3>")
            body.append(record_meta_html(record))
            _append_record_blocks_pdf_segments(segments, body, storage, record["id"], "h4", options, figures)
            if options.include_signature:
                body.append(signature_html(record))
    _flush_pdf_body_segment(segments, body)
    return segments


def _flush_pdf_body_segment(segments: list[PdfSegment], body: list[str]) -> None:
    if body:
        segments.append(PdfHtmlSegment("\n".join(body)))
        body.clear()


def _append_pdf_block_attachments_segments(
    segments: list[PdfSegment],
    body: list[str],
    storage: LabStorage,
    block_id: str,
    options: ExportOptions,
    figures: FigureCounter,
) -> bool:
    if not options.include_attachments:
        return False
    wrote_any = False
    images: list[HtmlImageExportItem] = []
    for ref in storage.list_block_attachments(block_id):
        if not options.allows_attachment(str(ref["id"])):
            continue
        path = storage.data_dir / ref["stored_path"]
        caption = export_attachment_name(ref, options)
        if is_image_like(ref, path):
            image_uri = _pdf_image_uri(path, str(ref["id"]))
            if image_uri:
                images.append((str(ref["id"]), image_uri, figures.caption(caption)))
            continue
        if images:
            body.extend(render_image_grid_html(images, options))
            wrote_any = True
            images = []
        pdf_path = attachment_pdf_path(path, ref, options)
        if pdf_path:
            _flush_pdf_body_segment(segments, body)
            segments.append(PdfAttachmentSegment(ref, pdf_path, caption, options))
        else:
            body.append(render_file_attachment_html(path, caption))
        wrote_any = True
    if images:
        body.extend(render_image_grid_html(images, options))
        wrote_any = True
    return wrote_any


def _append_record_blocks_pdf_segments(
    segments: list[PdfSegment],
    body: list[str],
    storage: LabStorage,
    record_id: str,
    heading: str,
    options: ExportOptions,
    figures: FigureCounter,
) -> None:
    for block in storage.list_blocks(record_id):
        content = content_json(block)
        title = block["title"] or block["type"]
        is_final_result = bool(content.get("final_result"))
        if options.final_results_only and not is_final_result:
            continue
        if block["type"] == "heading" and not is_final_result:
            text = (content.get("text") or "").strip() or title
            if text or options.include_empty:
                body.append(f"<{heading}>{esc(text)}</{heading}>")
        elif block["type"] == "text" or is_final_result:
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            attachments = list(storage.list_block_attachments(block["id"])) if options.include_attachments else []
            visible_attachments = [ref for ref in attachments if options.allows_attachment(str(ref["id"]))]
            if text or rows or content.get("final_result") or visible_attachments or options.include_empty:
                body.append(f"<{heading}>{esc(title)}</{heading}>")
                if content.get("final_result"):
                    body.append("<p><b>最终实验结果 / Final Experiment Result</b></p>")
                if text:
                    body.append(markdown_to_html_fragment(text))
                elif rows:
                    body.append(render_html_table(rows))
                _append_pdf_block_attachments_segments(segments, body, storage, block["id"], options, figures)
        elif block["type"] == "table":
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            if text or rows or options.include_empty:
                body.append(f"<{heading}>{esc(title)}</{heading}>")
                if text:
                    body.append(markdown_to_html_fragment(text))
                elif rows:
                    body.append(render_html_table(rows))
        elif block["type"] == "todo":
            if not options.include_todos:
                continue
            done = "Done" if content.get("done") else "Todo"
            due = f" due {content.get('due_date')}" if content.get("due_date") else ""
            text = content.get("title") or title
            body.append(f"<p><b>[{done}]</b> {esc(text)}{esc(due)}</p>")
            if content.get("note"):
                body.append(f"<p>{esc(content['note'])}</p>")
        elif block["type"] == "attachment":
            if not options.include_attachments:
                continue
            block_ref_id = content.get("ref_id")
            ref = storage.get_attachment_ref(block_ref_id) if block_ref_id else None
            if not ref or not options.allows_attachment(str(ref["id"])):
                continue
            path = storage.data_dir / ref["stored_path"]
            caption = export_attachment_name(ref, options)
            if is_image_like(ref, path):
                image_uri = _pdf_image_uri(path, str(ref["id"]))
                if image_uri:
                    body.extend(render_image_grid_html([(str(ref["id"]), image_uri, figures.caption(caption))], options))
            else:
                pdf_path = attachment_pdf_path(path, ref, options)
                if pdf_path:
                    _flush_pdf_body_segment(segments, body)
                    segments.append(PdfAttachmentSegment(ref, pdf_path, caption, options))
                else:
                    body.append(render_file_attachment_html(path, caption))


def render_record_html(storage: LabStorage, record_id: str, options: ExportOptions | None = None) -> str:
    options = options or ExportOptions()
    record = storage.get_record(record_id)
    if not record:
        return ""
    project = storage.db.execute("SELECT * FROM projects WHERE id = ?", (record["project_id"],)).fetchone()
    figures = FigureCounter()
    body = [
        f"<h1>{esc(_display_title(record))}</h1>",
        record_meta_html(record, project),
    ]
    body.extend(render_blocks_html(storage, record_id, options=options, figures=figures))
    if options.include_signature:
        body.append(signature_html(record))
    return html_shell("\n".join(body))


def render_project_html(storage: LabStorage, project_id: str, options: ExportOptions | None = None) -> str:
    options = options or ExportOptions()
    project = storage.db.execute("SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)).fetchone()
    if not project:
        return ""
    figures = FigureCounter()
    body = [f"<h1>{esc(project['name'])}</h1>", f"<p>Status: {esc(project['status'])}</p>"]
    for record in _records_chronological(storage, project_id, options):
        body.append(f"<h2>{esc(_display_title(record))}</h2>")
        body.append(record_meta_html(record))
        body.extend(render_blocks_html(storage, record["id"], heading="h3", options=options, figures=figures))
        if options.include_signature:
            body.append(signature_html(record))
    return html_shell("\n".join(body))


def render_all_projects_html(storage: LabStorage, options: ExportOptions | None = None) -> str:
    options = options or ExportOptions()
    body = ["<h1>Lab Notebook Export</h1>"]
    figures = FigureCounter()
    for project in storage.list_projects():
        records = _records_chronological(storage, project["id"], options)
        if not records:
            continue
        body.append(f"<h2>{esc(project['name'])}</h2>")
        body.append(f"<p>Status: {esc(project['status'])}</p>")
        body.append(f"<p>Tags: {esc(tags_to_text(project['tags_json']))}</p>")
        for record in records:
            body.append(f"<h3>{esc(_display_title(record))}</h3>")
            body.append(record_meta_html(record))
            body.extend(render_blocks_html(storage, record["id"], heading="h4", options=options, figures=figures))
            if options.include_signature:
                body.append(signature_html(record))
    return html_shell("\n".join(body))


def render_blocks_html(
    storage: LabStorage,
    record_id: str,
    heading: str = "h2",
    options: ExportOptions | None = None,
    figures: FigureCounter | None = None,
) -> list[str]:
    options = options or ExportOptions()
    figures = figures or FigureCounter()
    out: list[str] = []
    for block in storage.list_blocks(record_id):
        content = content_json(block)
        title = block["title"] or block["type"]
        is_final_result = bool(content.get("final_result"))
        if options.final_results_only and not is_final_result:
            continue
        if block["type"] == "heading" and not is_final_result:
            # Legacy heading blocks carry their text as the heading itself.
            text = (content.get("text") or "").strip() or title
            if text or options.include_empty:
                out.append(f"<{heading}>{esc(text)}</{heading}>")
        elif block["type"] == "text" or is_final_result:
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            attachments = render_block_attachments_html(storage, block["id"], options, figures)
            if text or rows or content.get("final_result") or attachments or options.include_empty:
                out.append(f"<{heading}>{esc(title)}</{heading}>")
                if content.get("final_result"):
                    out.append("<p><b>最终实验结果 / Final Experiment Result</b></p>")
                if text:
                    out.append(markdown_to_html_fragment(text))
                elif rows:
                    out.append(render_html_table(rows))
                out.extend(attachments)
        elif block["type"] == "table":
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            if text or rows or options.include_empty:
                out.append(f"<{heading}>{esc(title)}</{heading}>")
                if text:
                    out.append(markdown_to_html_fragment(text))
                elif rows:
                    out.append(render_html_table(rows))
        elif block["type"] == "todo":
            if not options.include_todos:
                continue
            done = "Done" if content.get("done") else "Todo"
            due = f" due {content.get('due_date')}" if content.get("due_date") else ""
            text = content.get("title") or title
            out.append(f"<p><b>[{done}]</b> {esc(text)}{esc(due)}</p>")
            if content.get("note"):
                out.append(f"<p>{esc(content['note'])}</p>")
        elif block["type"] == "attachment":
            if not options.include_attachments:
                continue
            ref_id = content.get("ref_id")
            if ref_id:
                ref = storage.get_attachment_ref(ref_id)
                if ref and options.allows_attachment(str(ref["id"])):
                    path = storage.data_dir / ref["stored_path"]
                    caption = export_attachment_name(ref, options)
                    if is_image_like(ref, path):
                        image_uri = _pdf_image_uri(path, str(ref["id"]))
                        if image_uri:
                            out.extend(render_image_grid_html([(str(ref["id"]), image_uri, figures.caption(caption))], options))
                    elif attachment_pdf_path(path, ref, options):
                        out.extend(render_pdf_attachment_html(ref, path, caption, options))
                    else:
                        out.append(render_file_attachment_html(path, caption))
    return out


def render_block_attachments_html(
    storage: LabStorage,
    block_id: str,
    options: ExportOptions,
    figures: FigureCounter,
) -> list[str]:
    if not options.include_attachments:
        return []
    out: list[str] = []
    images: list[HtmlImageExportItem] = []
    for ref in storage.list_block_attachments(block_id):
        if not options.allows_attachment(str(ref["id"])):
            continue
        path = storage.data_dir / ref["stored_path"]
        caption = export_attachment_name(ref, options)
        if is_image_like(ref, path):
            image_uri = _pdf_image_uri(path, str(ref["id"]))
            if image_uri:
                images.append((str(ref["id"]), image_uri, figures.caption(caption)))
        else:
            if images:
                out.extend(render_image_grid_html(images, options))
                images = []
            if attachment_pdf_path(path, ref, options):
                out.extend(render_pdf_attachment_html(ref, path, caption, options))
                continue
            out.append(render_file_attachment_html(path, caption))
    if images:
        out.extend(render_image_grid_html(images, options))
    return out


HtmlImageExportItem = tuple[str, str, str]
_PDF_FIGURE_GAP_PX = 12


def render_image_grid_html(images: list[HtmlImageExportItem], options: ExportOptions) -> list[str]:
    if not images:
        return []
    images_by_id = {ref_id: (src, caption) for ref_id, src, caption in images}
    normalized_widths = options.normalized_widths_by_row([ref_id for ref_id, _src, _caption in images], _PDF_FIGURE_GAP_PX)
    out: list[str] = []
    for row_ids in options.image_rows_for([ref_id for ref_id, _src, _caption in images]):
        row_images = [(ref_id, *images_by_id[ref_id]) for ref_id in row_ids if ref_id in images_by_id]
        if not row_images:
            continue
        row_gap_total = _PDF_FIGURE_GAP_PX * max(0, len(row_images) - 1)
        row_widths = [normalized_widths.get(ref_id, options.normalized_image_width_px(ref_id)) for ref_id, _src, _caption in row_images]
        row_width_total = min(EXPORT_A4_IMAGE_WIDTH_PX, max(1, sum(row_widths) + row_gap_total))
        out.append("<div class='figure-row' align='center'>")
        out.append(
            f"<table class='figures' align='center' width='{row_width_total}' "
            f"style='width:{row_width_total}px; margin-left:auto; margin-right:auto;' "
            "cellspacing='0' cellpadding='0'><tbody><tr>"
        )
        for index, ((ref_id, src, caption), width) in enumerate(zip(row_images, row_widths)):
            if index > 0:
                out.append(
                    f"<td class='figure-gap' width='{_PDF_FIGURE_GAP_PX}' "
                    f"style='width:{_PDF_FIGURE_GAP_PX}px;'>&nbsp;</td>"
                )
            out.append(
                f"<td class='figure-cell' width='{width}' style='width:{width}px;'>"
                f"<img src='{esc(src)}' width='{width}' style='width:{width}px;max-width:100%;height:auto;' alt='{esc(caption)}'>"
                f"<div class='figure-caption'>{esc(caption)}</div>"
                "</td>"
            )
        out.append("</tr></tbody></table></div>")
    return out


def _pdf_text_html(text: str) -> str:
    return f"<div class='pdf-text-content'><pre>{esc(text)}</pre></div>"


def render_pdf_attachment_html(ref, path: Path, caption: str, options: ExportOptions) -> list[str]:
    text_by_page = {
        page_number: (page_count, text)
        for page_number, page_count, text in extract_attachment_text_pages(path, ref, options)
    }
    rendered = render_attachment_pages(path, ref, options, _attachment_render_dir())
    image_by_page = {page_number: (page_count, image_path) for page_number, page_count, image_path in rendered}
    out: list[str] = []
    for page_number in sorted(set(text_by_page) | set(image_by_page)):
        text_page = text_by_page.get(page_number)
        if text_page is not None:
            page_count, text = text_page
            title = f"{caption} - {page_number}/{page_count}"
            out.append("<div class='pdf-page attachment-page'>")
            out.append(f"<div class='pdf-header'>{esc(title)}</div>")
            out.append(_pdf_text_html(text))
            out.append("</div>")
            continue
        page_count, image_path = image_by_page[page_number]
        title = f"{caption} - {page_number}/{page_count}"
        out.append("<div class='pdf-page attachment-page'>")
        out.append(f"<div class='pdf-header'>{esc(title)}</div>")
        out.append(f"<img src='{esc(image_path.as_uri())}' alt='{esc(title)}'>")
        out.append("</div>")
    if not out:
        out.append(f"<div class='attachment-page'><div class='pdf-header'>{esc(caption)}</div><p>Attachment: {esc(path.name)}</p></div>")
    return out


def render_file_attachment_html(path: Path, caption: str) -> str:
    return (
        "<div class='attachment-page'>"
        f"<div class='pdf-header'>{esc(caption)}</div>"
        f"<p>Attachment file: {esc(path.name)}</p>"
        "</div>"
    )


def signature_html(record) -> str:
    recorder = esc(record["recorder"]) or "________"
    reviewer = esc(record["reviewer"]) or "________"
    reviewed = record["reviewed_at"] if "reviewed_at" in record.keys() else ""
    reviewed_date = esc(reviewed[:10]) if reviewed else "__________"
    return (
        "<table class='sign'>"
        f"<tr><td>记录人 / Recorder: {recorder}</td><td>签名 / Signature: ____________</td>"
        "<td>日期 / Date: __________</td></tr>"
        f"<tr><td>复核人 / Reviewer: {reviewer}</td><td>签名 / Signature: ____________</td>"
        f"<td>日期 / Date: {reviewed_date}</td></tr>"
        "</table>"
    )


def render_html_table(rows: list[list[str]]) -> str:
    trs = []
    for row in rows:
        cells = "".join(f"<td>{esc(cell)}</td>" for cell in row)
        trs.append(f"<tr>{cells}</tr>")
    return "<table>" + "".join(trs) + "</table>"


def html_shell(body: str) -> str:
    return f"""
    <html>
    <head>
    <meta charset="utf-8">
    <style>
    body {{ font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; font-size: 10pt; }}
    h1 {{ font-size: 22pt; margin-bottom: 12px; }}
    h2 {{ font-size: 15pt; margin-top: 18px; }}
    h3 {{ font-size: 12pt; margin-top: 14px; }}
    h4 {{ font-size: 11pt; margin-top: 12px; }}
    table {{ border-collapse: collapse; width: 100%; margin: 8px 0; }}
    td {{ border: 1px solid #cccccc; padding: 5px; vertical-align: top; }}
    table.meta td:first-child {{ width: 110px; font-weight: bold; background: #f2f2f2; }}
    table.sign {{ margin-top: 26px; }}
    table.sign td {{ border: none; padding: 8px 16px 8px 0; color: #333333; }}
    .figure-row {{ width: 100%; text-align: center; margin: 10px 0 12px; }}
    table.figures {{ border-collapse: collapse; margin: 0 auto; table-layout: fixed; width: auto; }}
    table.figures td {{ border: none; text-align: center; vertical-align: top; padding: 0; }}
    table.figures td.figure-gap {{ font-size: 1px; line-height: 1px; }}
    table.figures img {{ display: block; max-width: 100%; height: auto; margin: 0 auto; }}
    .pdf-page {{ page-break-inside: avoid; margin: 12px 0 18px; }}
    .attachment-page {{ page-break-before: always; }}
    .pdf-header {{ text-align: right; font-size: 9pt; color: #555555; margin-bottom: 4px; }}
    .pdf-text-content {{ border: 1px solid #dddddd; padding: 10px 12px; }}
    .pdf-text-content pre {{ margin: 0; white-space: pre-wrap; font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; font-size: 9.5pt; }}
    .pdf-page img {{ width: 100%; max-width: 100%; height: auto; border: 1px solid #dddddd; }}
    .figure-caption {{ margin-top: 6px; color: #4b5563; font-size: 8.5pt; line-height: 1.35; text-align: center; }}
</style>
    </head>
    <body>{body}</body>
    </html>
    """


def record_to_doc_lines(
    storage: LabStorage,
    record_id: str,
    heading_level: str = "h1",
    options: ExportOptions | None = None,
    figures: FigureCounter | None = None,
) -> list[DocLine]:
    options = options or ExportOptions()
    figures = figures or FigureCounter()
    record = storage.get_record(record_id)
    if not record:
        return []
    sub_heading = {"h1": "h2", "h2": "h3", "h3": "h4"}.get(heading_level, "h3")
    lines: list[DocLine] = [(heading_level, _display_title(record))]
    if record["entry_no"]:
        lines.append(("p", f"Entry No.: {record['entry_no']}"))
    lines.append(("p", f"Date: {record['record_date']}"))
    lines.append(("p", f"Status: {record['status']}"))
    if record["recorder"]:
        lines.append(("p", f"Recorder: {record['recorder']}"))
    if record["reviewer"]:
        lines.append(("p", f"Reviewer: {record['reviewer']}"))
    lines.append(("p", f"Tags: {tags_to_text(record['tags_json'])}"))

    def attachment_lines(refs) -> list[DocLine]:
        out: list[DocLine] = []
        for ref in refs:
            caption = attachment_display_name(ref)
            path = storage.data_dir / ref["stored_path"]
            if not options.allows_attachment(str(ref["id"])):
                continue
            caption = export_attachment_name(ref, options)
            if is_image_like(ref, path) and path.exists():
                out.append(("img", str(ref["id"]), str(path), figures.caption(caption)))
            elif attachment_pdf_path(path, ref, options):
                out.extend(pdf_attachment_doc_lines(ref, path, caption, options))
            else:
                out.append(("page_break", ""))
                out.append(("pdf_header", caption))
                out.append(("p", f"Attachment: {caption}"))
        return out

    for block in storage.list_blocks(record_id):
        content = content_json(block)
        title = block["title"] or block["type"]
        is_final_result = bool(content.get("final_result"))
        if options.final_results_only and not is_final_result:
            continue
        if block["type"] == "heading" and not is_final_result:
            text = (content.get("text") or "").strip() or title
            if text or options.include_empty:
                lines.append((sub_heading, text))
        elif block["type"] == "text" or is_final_result:
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            attachments = list(storage.list_block_attachments(block["id"])) if options.include_attachments else []
            visible_attachments = [ref for ref in attachments if options.allows_attachment(str(ref["id"]))]
            if text or rows or content.get("final_result") or visible_attachments or options.include_empty:
                lines.append((sub_heading, title))
                if content.get("final_result"):
                    lines.append(("p", "最终实验结果 / Final Experiment Result"))
                if text:
                    lines.append(("p", markdown_to_plain_text(text)))
                elif rows:
                    for row in rows:
                        lines.append(("p", " | ".join(str(cell) for cell in row)))
                lines.extend(attachment_lines(visible_attachments))
        elif block["type"] == "table":
            text = (content.get("text") or "").strip()
            rows = content.get("rows") or []
            if text or rows or options.include_empty:
                lines.append((sub_heading, title))
                if text:
                    lines.append(("p", markdown_to_plain_text(text)))
                else:
                    for row in rows:
                        lines.append(("p", " | ".join(str(cell) for cell in row)))
        elif block["type"] == "todo":
            if not options.include_todos:
                continue
            done = "Done" if content.get("done") else "Todo"
            lines.append(("p", f"[{done}] {content.get('title') or title} {content.get('due_date') or ''}"))
        elif block["type"] == "attachment":
            if not options.include_attachments:
                continue
            ref_id = content.get("ref_id")
            ref = storage.get_attachment_ref(ref_id) if ref_id else None
            if ref:
                caption = export_attachment_name(ref, options)
                path = storage.data_dir / ref["stored_path"]
                if not options.allows_attachment(str(ref["id"])):
                    continue
                caption = export_attachment_name(ref, options)
                if is_image_like(ref, path) and path.exists():
                    lines.append(("img", str(ref["id"]), str(path), figures.caption(caption)))
                elif attachment_pdf_path(path, ref, options):
                    lines.extend(pdf_attachment_doc_lines(ref, path, caption, options))
                else:
                    lines.append(("page_break", ""))
                    lines.append(("pdf_header", caption))
                    lines.append(("p", f"Attachment: {caption}"))
    if options.include_signature:
        recorder = record["recorder"] or "________"
        reviewer = record["reviewer"] or "________"
        reviewed = record["reviewed_at"] if "reviewed_at" in record.keys() else ""
        reviewed_date = reviewed[:10] if reviewed else "__________"
        lines.append(("p", ""))
        lines.append(("p", f"记录人 / Recorder: {recorder}    签名 / Signature: ____________    日期 / Date: __________"))
        lines.append(("p", f"复核人 / Reviewer: {reviewer}    签名 / Signature: ____________    日期 / Date: {reviewed_date}"))
    return lines


def pdf_attachment_doc_lines(ref, path: Path, caption: str, options: ExportOptions) -> list[DocLine]:
    lines: list[DocLine] = []
    text_by_page = {
        page_number: (page_count, text)
        for page_number, page_count, text in extract_attachment_text_pages(path, ref, options)
    }
    rendered = render_attachment_pages(path, ref, options, _attachment_render_dir())
    rendered_pages: set[int] = set()
    for page_number, page_count, image_path in rendered:
        rendered_pages.add(page_number)
        lines.append(("page_break", ""))
        if page_number in text_by_page:
            text_page_count, text = text_by_page[page_number]
            lines.append(("pdf_header", f"{caption} - {page_number}/{text_page_count}"))
            lines.append(("p", text))
        else:
            lines.append(("pdf_header", f"{caption} - {page_number}/{page_count}"))
            lines.append(("img", f"{ref['id']}:pdf:{page_number}", str(image_path), ""))
    for page_number, (page_count, text) in sorted(text_by_page.items()):
        if page_number in rendered_pages:
            continue
        lines.append(("page_break", ""))
        lines.append(("pdf_header", f"{caption} - {page_number}/{page_count}"))
        lines.append(("p", text))
    if not rendered and not text_by_page:
        lines.append(("page_break", ""))
        lines.append(("p", f"Attachment: {caption}"))
    return lines


_IMAGE_CONTENT_TYPES = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
    ".bmp": "bmp",
    ".tif": "tiff",
    ".tiff": "tiff",
}

_EMU_PER_PX = 9525  # 914400 EMU/inch at 96 dpi
_DOCX_USABLE_WIDTH_DXA = 9026
_DOCX_USABLE_WIDTH_PX = int(_DOCX_USABLE_WIDTH_DXA / 1440 * 96)
_MAX_WIDTH_EMU = _DOCX_USABLE_WIDTH_DXA * 635
_DOCX_IMAGE_GAP_PX = 12


def _image_xml(rel_id: str, path: str, index: int, target_width_px: int) -> str:
    size = QImageReader(path).size()
    width_px = max(1, size.width())
    height_px = max(1, size.height())
    target_width_px = max(1, min(_DOCX_USABLE_WIDTH_PX, int(target_width_px or EXPORT_A4_IMAGE_WIDTH_PX)))
    source_width_emu = width_px * _EMU_PER_PX
    source_height_emu = height_px * _EMU_PER_PX
    cx = min(target_width_px * _EMU_PER_PX, _MAX_WIDTH_EMU)
    cy = max(1, int(source_height_emu * cx / source_width_emu))
    return (
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
        f'<wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:docPr id="{index}" name="Picture {index}"/>'
        "<a:graphic xmlns:a=\"http://schemas.openxmlformats.org/drawingml/2006/main\">"
        "<a:graphicData uri=\"http://schemas.openxmlformats.org/drawingml/2006/picture\">"
        "<pic:pic xmlns:pic=\"http://schemas.openxmlformats.org/drawingml/2006/picture\">"
        f'<pic:nvPicPr><pic:cNvPr id="{index}" name="Picture {index}"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        "<pic:spPr><a:xfrm><a:off x=\"0\" y=\"0\"/>"
        f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></pic:spPr>"
        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )


def write_docx(lines: list[DocLine], output_path: Path, options: ExportOptions | None = None) -> None:
    options = options or ExportOptions()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    body_parts: list[str] = []
    media: list[tuple[str, Path]] = []  # (zip member name, source path)
    rels: list[str] = []
    extensions: set[str] = set()
    image_index = 0
    image_buffer: list[tuple[str, str, str, str, int]] = []  # ref_id, rel_id, path, caption, docPr index

    def flush_images() -> None:
        if not image_buffer:
            return
        images_by_id = {ref_id: tuple(item) for ref_id, *item in image_buffer}
        for row_ids in options.image_rows_for([ref_id for ref_id, *_item in image_buffer]):
            chunk = [(ref_id, *images_by_id[ref_id]) for ref_id in row_ids if ref_id in images_by_id]
            if chunk:
                body_parts.append(image_table_xml(chunk, options))
        image_buffer.clear()

    for line in lines:
        if line[0] == "img":
            _kind, ref_id, path_str, caption = line
            ext = Path(path_str).suffix.lower()
            if ext not in _IMAGE_CONTENT_TYPES:
                flush_images()
                body_parts.append(paragraph_xml("p", f"Attachment: {caption}"))
                continue
            image_index += 1
            rel_id = f"rIdImg{image_index}"
            member = f"media/image{image_index}{ext}"
            media.append((f"word/{member}", Path(path_str)))
            rels.append(
                f'<Relationship Id="{rel_id}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                f'Target="{member}"/>'
            )
            extensions.add(ext)
            image_buffer.append((str(ref_id), rel_id, path_str, str(caption or ""), image_index))
        else:
            flush_images()
            kind, text = line
            body_parts.append(paragraph_xml(kind, text))
    flush_images()
    body = "\n".join(body_parts)
    document_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
            xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">
  <w:body>
    {body}
    <w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr>
  </w:body>
</w:document>"""
    defaults = "".join(
        f'<Default Extension="{ext.lstrip(".")}" ContentType="image/{_IMAGE_CONTENT_TYPES[ext]}"/>'
        for ext in sorted(extensions)
    )
    content_types = CONTENT_TYPES.replace("<!--EXTRA-->", defaults)
    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rIdStyles" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>\n' + "\n".join(rels) + "\n</Relationships>"
    )
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", RELS)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/_rels/document.xml.rels", document_rels)
        zf.writestr("word/styles.xml", STYLES_XML)
        for member, source in media:
            zf.write(source, member)


def image_table_xml(items: list[tuple[str, str, str, str, int]], options: ExportOptions) -> str:
    if not items:
        return ""
    item_ids = [ref_id for ref_id, _rel_id, _path, _caption, _index in items]
    normalized_widths = options.normalized_widths_by_row(item_ids, _DOCX_IMAGE_GAP_PX, _DOCX_USABLE_WIDTH_PX)
    target_widths = [min(normalized_widths.get(ref_id, options.normalized_image_width_px(ref_id)), _DOCX_USABLE_WIDTH_PX) for ref_id in item_ids]
    width_total = max(1, sum(target_widths))
    cells: list[str] = []
    for (_ref_id, rel_id, path_str, caption, image_index), target_width_px in zip(items, target_widths):
        cell_width = max(1, int(_DOCX_USABLE_WIDTH_DXA * target_width_px / width_total))
        cells.append(
            "<w:tc>"
            f'<w:tcPr><w:tcW w:w="{cell_width}" w:type="dxa"/></w:tcPr>'
            f"{_image_xml(rel_id, path_str, image_index, target_width_px)}"
            f"{paragraph_xml('caption', caption, align='center') if caption else ''}"
            "</w:tc>"
        )
    return (
        "<w:tbl>"
        '<w:tblPr><w:tblW w:w="0" w:type="auto"/><w:jc w:val="center"/>'
        '<w:tblBorders><w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/>'
        '<w:right w:val="nil"/><w:insideH w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders>'
        "</w:tblPr>"
        "<w:tr>"
        + "".join(cells)
        + "</w:tr></w:tbl>"
    )


def paragraph_xml(kind: str, text: str, align: str = "") -> str:
    styles = {"h1": "Heading1", "h2": "Heading2", "h3": "Heading3", "h4": "Heading4", "caption": "Caption", "pdf_header": "PdfHeader"}
    ppr_parts: list[str] = []
    if kind == "page_break":
        return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    if kind in styles:
        ppr_parts.append(f'<w:pStyle w:val="{styles[kind]}"/>')
    if align:
        ppr_parts.append(f'<w:jc w:val="{align}"/>')
    style = f"<w:pPr>{''.join(ppr_parts)}</w:pPr>" if ppr_parts else ""
    escaped = esc(text)
    escaped = escaped.replace("\n", "</w:t><w:br/><w:t>")
    return f'<w:p>{style}<w:r><w:t xml:space="preserve">{escaped}</w:t></w:r></w:p>'


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <!--EXTRA-->
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def _heading_style(style_id: str, name: str, size_half_pt: int) -> str:
    return (
        f'<w:style w:type="paragraph" w:styleId="{style_id}">'
        f'<w:name w:val="{name}"/><w:basedOn w:val="Normal"/>'
        "<w:pPr><w:spacing w:before=\"240\" w:after=\"120\"/><w:outlineLvl w:val=\"0\"/></w:pPr>"
        f'<w:rPr><w:b/><w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/></w:rPr>'
        "</w:style>"
    )


STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
    '<w:name w:val="Normal"/>'
    '<w:rPr><w:rFonts w:ascii="Calibri" w:eastAsia="Microsoft YaHei" w:hAnsi="Calibri"/>'
    '<w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr>'
    "</w:style>"
    + _heading_style("Heading1", "heading 1", 36)
    + _heading_style("Heading2", "heading 2", 30)
    + _heading_style("Heading3", "heading 3", 26)
    + _heading_style("Heading4", "heading 4", 24)
    + '<w:style w:type="paragraph" w:styleId="Caption">'
    '<w:name w:val="caption"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:i/><w:sz w:val="18"/><w:szCs w:val="18"/><w:color w:val="666666"/></w:rPr>'
    "</w:style>"
    + '<w:style w:type="paragraph" w:styleId="PdfHeader">'
    '<w:name w:val="pdf header"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:jc w:val="right"/><w:spacing w:before="120" w:after="60"/></w:pPr>'
    '<w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/><w:color w:val="555555"/></w:rPr>'
    "</w:style>"
    "</w:styles>"
)
