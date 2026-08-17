from __future__ import annotations

import argparse
import html
import json
import sqlite3
import struct
import sys
import time
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lab_notebook.config import protect_secret, unprotect_secret
from lab_notebook.diagnostics import export_diagnostic_zip
from lab_notebook.export_options import ExportOptions
from lab_notebook.attachment_render import _extract_xlsx_tables, attachment_page_count
from lab_notebook.labpkg import export_labpkg, import_labpkg_as_copy, inspect_labpkg
from lab_notebook.markdown_export import export_project_markdown, export_record_markdown, render_image_grid
from lab_notebook.report_export import export_record_docx, export_record_pdf, render_image_grid_html
from lab_notebook.storage import LabStorage, StorageError, now_iso

from pypdf import PdfReader


def main() -> int:
    parser = argparse.ArgumentParser(description="Run release-level data safety smoke checks.")
    parser.add_argument("--data-root", default="", help="Directory used for temporary smoke data.")
    args = parser.parse_args()
    root = Path(args.data_root) if args.data_root else Path(".tmp") / f"ReleaseSecurity-{int(time.time())}"
    root.mkdir(parents=True, exist_ok=True)

    secret = "release-smoke-secret"
    assert unprotect_secret(protect_secret(secret)) == secret
    assert unprotect_secret("plain:not-base64") == ""
    assert unprotect_secret("dpapi:not-base64") == ""

    storage = LabStorage(root / "LabData")
    storage.open()
    try:
        project_id = storage.create_project("Release Project")
        record_id = storage.create_record(project_id, "Release Result")
        source = root / "source" / "evidence.txt"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("release evidence", encoding="utf-8")
        block_id = storage.add_block(record_id, "attachment", "Evidence", {"ref_id": "", "caption": ""})
        result = storage.add_attachment(record_id, block_id, source, "Evidence")
        storage.update_block(block_id, "Evidence", {"ref_id": result.ref_id, "caption": "Evidence"}, False)
        todo_id = storage.add_block(record_id, "todo", "Follow up", {"title": "Follow up", "done": False})
        storage.update_block(todo_id, "Follow up", {"title": "Follow up", "done": False, "due_date": "", "priority": "normal", "note": ""}, False)
        old_record_id = storage.create_record(project_id, "Old Result")
        storage.update_record(old_record_id, "Old Result", "draft", [], "2000-01-01")
        storage.create_resource("reagent", "Shared Buffer", "B-1")

        package_path = export_labpkg(storage, project_id, output_path=root / "with-resources.labpkg", include_resources=True)
        with zipfile.ZipFile(package_path, "r") as zf:
            payload_text = zf.read("project.json").decode("utf-8")
            assert "source_path" not in payload_text
            payload = json.loads(payload_text)
            assert payload["attachment_refs"][0]["sha256"]
            assert payload["resources"], "resource-including package should contain resources"
        package_without_resources = export_labpkg(
            storage,
            project_id,
            output_path=root / "without-resources.labpkg",
            include_resources=False,
        )
        assert inspect_labpkg(package_without_resources)["resources"] == 0
        selected_block_package = export_labpkg(
            storage,
            project_id,
            output_path=root / "selected-block.labpkg",
            include_resources=False,
            include_samples=False,
            record_ids=[],
            block_ids_by_record={record_id: [block_id]},
        )
        selected_manifest = inspect_labpkg(selected_block_package)
        assert selected_manifest["selection_scope"] == "selected"
        assert selected_manifest["records"] == 1
        assert selected_manifest["blocks"] == 1
        assert selected_manifest["attachments"] == 1
        with zipfile.ZipFile(selected_block_package, "r") as zf:
            selected_payload = json.loads(zf.read("project.json").decode("utf-8"))
            assert len(selected_payload["records"]) == 1
            assert len(selected_payload["records"][0]["blocks"]) == 1
            assert selected_payload["records"][0]["blocks"][0]["id"] == block_id
            assert selected_payload["attachment_refs"][0]["block_id"] == block_id

        imported_project = import_labpkg_as_copy(storage, package_path)
        assert imported_project != project_id
        selected_import = import_labpkg_as_copy(storage, selected_block_package)
        selected_records = storage.list_records(selected_import)
        assert len(selected_records) == 1
        selected_blocks = storage.list_blocks(selected_records[0]["id"])
        assert len(selected_blocks) == 1
        assert selected_blocks[0]["title"] == "Evidence"
        assert len(storage.list_block_attachments(selected_blocks[0]["id"])) == 1
        markdown = export_project_markdown(
            storage,
            project_id,
            output_path=root / "filtered.md",
            options=ExportOptions(include_attachments=False, include_todos=False, start_date="2026-01-01"),
        )
        markdown_text = markdown.read_text(encoding="utf-8")
        assert "Evidence" not in markdown_text
        assert "Follow up" not in markdown_text
        assert "Old Result" not in markdown_text
        assert_pdf_export_preserves_text(storage, root, record_id)
        assert_image_rows_fit_a4_width(storage, root, record_id)
        assert_word_attachment_presentation(storage, root, record_id)
        assert_excel_attachment_range_export(storage, root, record_id)

        diagnostic = export_diagnostic_zip(
            storage,
            {
                "ai_api_key": "secret",
                "ai_api_key_protected": "dpapi:secret",
                "data_dir": str(root),
            },
        )
        with zipfile.ZipFile(diagnostic, "r") as zf:
            summary = zf.read("diagnostic_summary.json").decode("utf-8")
            assert "secret" not in summary
            assert str(root) not in summary

        assert_literal_search_wildcards(storage, project_id)
        assert_deleted_project_samples_hidden(storage)
        assert_rejects_malicious_package(storage, root)
        assert_rejects_bad_backup(storage, root)
    finally:
        storage.close()

    assert_rejects_future_database(root)
    print(f"RELEASE_SECURITY_OK data_root={root}")
    return 0


def assert_pdf_export_preserves_text(storage: LabStorage, root: Path, record_id: str) -> None:
    source_pdf = root / "source" / "copyable.pdf"
    source_pdf.parent.mkdir(parents=True, exist_ok=True)
    write_minimal_text_pdf(source_pdf, ["COPYABLE_PDF_TEXT_618", "The exported crop must remain selectable."])
    source_reader = PdfReader(str(source_pdf))
    source_text = "\n".join(page.extract_text() or "" for page in source_reader.pages)
    assert "COPYABLE_PDF_TEXT_618" in source_text, "test fixture PDF is not text-selectable"
    block_id = storage.add_block(record_id, "attachment", "PDF Evidence", {"ref_id": "", "caption": ""})
    result = storage.add_attachment(record_id, block_id, source_pdf, "PDF Evidence")
    storage.update_block(block_id, "PDF Evidence", {"ref_id": result.ref_id, "caption": "PDF Evidence"}, False)

    exported = export_record_pdf(
        storage,
        record_id,
        output_path=root / "copyable-cropped.pdf",
        options=ExportOptions(
            include_todos=False,
            include_signature=False,
            attachment_ref_ids=[result.ref_id],
            pdf_pages_by_ref={result.ref_id: "1"},
            pdf_crop_by_ref={result.ref_id: (2, 2, 2, 2)},
        ),
    )
    reader = PdfReader(str(exported))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "COPYABLE_PDF_TEXT_618" in text, "cropped PDF attachment became non-selectable"
    for page in reader.pages:
        assert float(page.mediabox.width) <= 596, "exported PDF page is wider than A4"


def write_minimal_text_pdf(path: Path, lines: list[str]) -> None:
    escaped_lines = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    commands = ["BT", "/F1 24 Tf", "72 720 Td"]
    for index, line in enumerate(escaped_lines):
        if index:
            commands.append("0 -32 Td")
        commands.append(f"({line}) Tj")
    commands.append("ET")
    content = "\n".join(commands).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream",
    ]
    payload = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload.extend(f"{index} 0 obj\n".encode("ascii"))
        payload.extend(obj)
        payload.extend(b"\nendobj\n")
    xref_offset = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    payload.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    path.write_bytes(bytes(payload))


def assert_image_rows_fit_a4_width(storage: LabStorage, root: Path, record_id: str) -> None:
    source = root / "source" / "wide.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    write_test_png(source, width=120, height=80, rgb=(47, 128, 237))
    block_id = storage.add_block(record_id, "text", "Image Row", {"text": "Image row"})
    first = storage.add_attachment(record_id, block_id, source, "First wide")
    second = storage.add_attachment(record_id, block_id, source, "Second wide")
    exported = export_record_markdown(
        storage,
        record_id,
        output_path=root / "image-row.md",
        options=ExportOptions(
            include_todos=False,
            include_signature=False,
            attachment_ref_ids=[first.ref_id, second.ref_id],
            image_widths_by_ref={first.ref_id: 600, second.ref_id: 600},
            image_rows=[[first.ref_id, second.ref_id]],
        ),
    )
    text = exported.read_text(encoding="utf-8")
    assert text.count('width="294"') >= 2, "same-row markdown image widths were not scaled to A4 with row gap"

    html = "\n".join(
        render_image_grid_html(
            [
                (first.ref_id, source.resolve().as_uri(), "图 1. First wide"),
                (second.ref_id, source.resolve().as_uri(), "图 2. Second wide"),
                ("third-wide", source.resolve().as_uri(), "图 3. Third wide"),
            ],
            ExportOptions(
                image_widths_by_ref={first.ref_id: 600, second.ref_id: 600, "third-wide": 600},
                image_rows=[[first.ref_id], [second.ref_id, "third-wide"]],
            ),
        )
    )
    assert html.count("<table class='figures'") == 2, "PDF image rows should render as independent tables"
    assert "width='600'" in html, "single-image PDF row should use the full A4 image width"
    assert html.count("width='294'") >= 2, "two-image PDF row should leave room for the inter-image gap"
    assert "figure-gap" in html, "two-image PDF row should contain a stable inter-image gap"
    assert "figure-caption" in html, "PDF image captions should use the figure caption style"
    three_row_html = "\n".join(
        render_image_grid_html(
            [
                (first.ref_id, source.resolve().as_uri(), "图 1. First wide"),
                (second.ref_id, source.resolve().as_uri(), "图 2. Second wide"),
                ("third-wide", source.resolve().as_uri(), "图 3. Third wide"),
            ],
            ExportOptions(
                image_widths_by_ref={first.ref_id: 600, second.ref_id: 420, "third-wide": 180},
                image_rows=[[first.ref_id, second.ref_id, "third-wide"]],
            ),
        )
    )
    assert three_row_html.count("<td class='figure-cell' width='192'") == 3, "three-image PDF row should split the available width equally"
    markdown_grid = "\n".join(
        render_image_grid(
            [
                (first.ref_id, "first.png", "图 1. First wide"),
                (second.ref_id, "second.png", "图 2. Second wide"),
                ("third-wide", "third.png", "图 3. Third wide"),
            ],
            ExportOptions(
                image_widths_by_ref={first.ref_id: 600, second.ref_id: 420, "third-wide": 180},
                image_rows=[[first.ref_id, second.ref_id, "third-wide"]],
            ),
        )
    )
    assert markdown_grid.count('width="192"') == 3, "three-image Markdown row should split the available width equally"

    pdf = export_record_pdf(
        storage,
        record_id,
        output_path=root / "image-row.pdf",
        options=ExportOptions(
            include_todos=False,
            include_signature=False,
            attachment_ref_ids=[first.ref_id, second.ref_id],
            image_widths_by_ref={first.ref_id: 600, second.ref_id: 600},
            image_rows=[[first.ref_id, second.ref_id]],
        ),
    )
    assert pdf_has_images(pdf), "same-row image PDF export did not embed image resources"
    docx = export_record_docx(
        storage,
        record_id,
        output_path=root / "image-row.docx",
        options=ExportOptions(
            include_todos=False,
            include_signature=False,
            attachment_ref_ids=[first.ref_id, second.ref_id],
            image_widths_by_ref={first.ref_id: 600, second.ref_id: 600},
            image_rows=[[first.ref_id, second.ref_id]],
        ),
    )
    assert docx_contains_images(docx), "same-row image DOCX export did not embed image resources"


def assert_excel_attachment_range_export(storage: LabStorage, root: Path, record_id: str) -> None:
    source = root / "source" / "range-table.xlsx"
    source.parent.mkdir(parents=True, exist_ok=True)
    write_minimal_xlsx(
        source,
        {
            "A1": "Name",
            "B1": "Value",
            "A2": "KEEP_CELL_618",
            "B2": "42",
            "C2": "DROP_CELL_618",
        },
    )
    block_id = storage.add_block(record_id, "text", "Excel Range", {"text": "Excel range export"})
    result = storage.add_attachment(record_id, block_id, source, "Excel Table")
    ref = storage.get_attachment_ref(result.ref_id)
    assert ref is not None
    stored_path = storage.data_dir / ref["stored_path"]
    options = ExportOptions(
        include_todos=False,
        include_signature=False,
        attachment_ref_ids=[result.ref_id],
        excel_ranges_by_ref={result.ref_id: "Sheet1!A1:B2"},
    )
    assert attachment_page_count(stored_path, ref, options) > 0, "xlsx attachment did not render to PDF pages"
    tables = _extract_xlsx_tables(stored_path, "Sheet1!A1:B2")
    flattened = "\n".join(cell for _sheet, rows in tables for row in rows for cell in row)
    assert "KEEP_CELL_618" in flattened, "selected xlsx range text was not parsed"
    assert "DROP_CELL_618" not in flattened, "xlsx range parsing leaked cells outside the selected range"

    pdf = export_record_pdf(storage, record_id, output_path=root / "excel-range.pdf", options=options)
    assert len(PdfReader(str(pdf)).pages) > 0, "xlsx PDF export did not produce pages"

    markdown = export_record_markdown(
        storage,
        record_id,
        output_path=root / "excel-range.md",
        options=ExportOptions(
            include_todos=False,
            include_signature=False,
            bundle_assets=True,
            attachment_ref_ids=[result.ref_id],
            excel_ranges_by_ref={result.ref_id: "Sheet1!A1:B2"},
        ),
    )
    markdown_text = markdown.read_text(encoding="utf-8")
    assert "Excel Table - 1/" in markdown_text, "Markdown export did not render the xlsx page caption"
    assert "excel-range_assets/" in markdown_text and ".png" in markdown_text, "Markdown export did not create xlsx page images"


def assert_word_attachment_presentation(storage: LabStorage, root: Path, record_id: str) -> None:
    source = root / "source" / "word-note.docx"
    source.parent.mkdir(parents=True, exist_ok=True)
    write_minimal_docx(source, "WORD_KEEP_618")
    block_id = storage.add_block(record_id, "text", "Word Attachment", {"text": "Word presentation"})
    result = storage.add_attachment(record_id, block_id, source, "Word Doc")
    ref = storage.get_attachment_ref(result.ref_id)
    assert ref is not None
    stored_path = storage.data_dir / ref["stored_path"]
    options = ExportOptions(
        include_todos=False,
        include_signature=False,
        attachment_ref_ids=[result.ref_id],
    )
    assert attachment_page_count(stored_path, ref, options) > 0, "docx attachment did not render to PDF pages"
    pdf = export_record_pdf(storage, record_id, output_path=root / "word-doc.pdf", options=options)
    assert len(PdfReader(str(pdf)).pages) > 0, "docx PDF export did not produce pages"
    markdown = export_record_markdown(
        storage,
        record_id,
        output_path=root / "word-doc.md",
        options=ExportOptions(
            include_todos=False,
            include_signature=False,
            bundle_assets=True,
            attachment_ref_ids=[result.ref_id],
        ),
    )
    markdown_text = markdown.read_text(encoding="utf-8")
    assert "Word Doc - 1/" in markdown_text, "Markdown export did not render the docx page caption"
    assert "word-doc_assets/" in markdown_text and ".png" in markdown_text, "Markdown export did not create docx page images"


def write_minimal_docx(path: Path, text: str) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "word/document.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>"""
            + html.escape(text)
            + """</w:t></w:r></w:p>
  </w:body>
</w:document>""",
        )


def write_minimal_xlsx(path: Path, cells: dict[str, str]) -> None:
    rows: dict[int, list[tuple[str, str]]] = {}
    for cell_ref, value in cells.items():
        row_number = int("".join(ch for ch in cell_ref if ch.isdigit()))
        rows.setdefault(row_number, []).append((cell_ref.upper(), value))
    sheet_rows = []
    for row_number in sorted(rows):
        row_cells = []
        for cell_ref, value in sorted(rows[row_number], key=lambda item: item[0]):
            row_cells.append(
                f'<c r="{cell_ref}" t="inlineStr"><is><t>{html.escape(value)}</t></is></c>'
            )
        sheet_rows.append(f'<row r="{row_number}">{"".join(row_cells)}</row>')
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>""",
        )
        zf.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>""",
        )
        zf.writestr(
            "xl/workbook.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>
</workbook>""",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>""",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>"""
            + "".join(sheet_rows)
            + """</sheetData>
</worksheet>""",
        )


def pdf_has_images(path: Path) -> bool:
    reader = PdfReader(str(path))
    for page in reader.pages:
        resources = page.get("/Resources") or {}
        xobjects = resources.get("/XObject") or {}
        for obj in xobjects.values():
            try:
                resolved = obj.get_object()
            except Exception:
                continue
            if resolved.get("/Subtype") == "/Image":
                return True
    return False


def docx_contains_images(path: Path) -> bool:
    with zipfile.ZipFile(path, "r") as zf:
        return any(name.startswith("word/media/") for name in zf.namelist())


def write_test_png(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        payload = kind + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def assert_rejects_malicious_package(storage: LabStorage, root: Path) -> None:
    malicious = root / "malicious.labpkg"
    payload = {
        "project": {"id": "p0", "name": "Bad"},
        "records": [],
        "attachment_refs": [{"stored_path": "../evil.txt", "sha256": "0" * 64}],
    }
    with zipfile.ZipFile(malicious, "w") as zf:
        zf.writestr("manifest.json", "{}")
        zf.writestr("project.json", json.dumps(payload))
    try:
        import_labpkg_as_copy(storage, malicious)
    except ValueError:
        return
    raise AssertionError("malicious package path was accepted")


def assert_rejects_bad_backup(storage: LabStorage, root: Path) -> None:
    bad_backup = root / "bad-backup.db"
    bad_backup.write_text("not sqlite", encoding="utf-8")
    try:
        storage.restore_backup(bad_backup)
    except (sqlite3.DatabaseError, StorageError):
        return
    raise AssertionError("bad backup was accepted")


def assert_literal_search_wildcards(storage: LabStorage, project_id: str) -> None:
    storage.create_project("Percent % Project")
    storage.create_sample(project_id, "S-plain", "Control Sample", "cell")
    storage.create_sample(project_id, "S_wild", "Needle_Sample", "cell")
    storage.create_resource("reagent", "Percent % Buffer", "PCT")

    assert {row["name"] for row in storage.list_projects("%")} == {"Percent % Project"}
    assert {row["name"] for row in storage.list_samples(project_id, "_")} == {"Needle_Sample"}
    assert {row["name"] for row in storage.list_resources("%")} == {"Percent % Buffer"}


def assert_deleted_project_samples_hidden(storage: LabStorage) -> None:
    project_id = storage.create_project("Delete Sample Project")
    storage.create_sample(project_id, "S-delete", "Deleted Project Sample", "cell")
    assert storage.list_samples(project_id)

    storage.delete_project(project_id)
    assert storage.list_samples(project_id) == []
    assert all(row["name"] != "Deleted Project Sample" for row in storage.list_samples())

    stale_project_id = storage.create_project("Legacy Deleted Sample Project")
    storage.create_sample(stale_project_id, "S-stale", "Legacy Deleted Project Sample", "cell")
    ts = now_iso()
    storage.db.execute(
        "UPDATE projects SET deleted_at = ?, updated_at = ? WHERE id = ?",
        (ts, ts, stale_project_id),
    )
    storage.db.commit()
    assert storage.list_samples(stale_project_id) == []
    assert all(row["name"] != "Legacy Deleted Project Sample" for row in storage.list_samples())


def assert_rejects_future_database(root: Path) -> None:
    future_dir = root / "FutureData"
    future_dir.mkdir(parents=True, exist_ok=True)
    db_path = future_dir / "lab.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA user_version = 999")
        conn.commit()
    finally:
        conn.close()

    storage = LabStorage(future_dir)
    try:
        storage.open()
    except StorageError:
        return
    finally:
        storage.close()
    raise AssertionError("future database version was accepted")


if __name__ == "__main__":
    raise SystemExit(main())
