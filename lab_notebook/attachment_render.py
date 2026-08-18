from __future__ import annotations

import os
import csv
import hashlib
import html
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from PySide6.QtCore import QPointF, QSize
from PySide6.QtGui import QFont, QGuiApplication, QImage, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtPdf import QPdfDocument

from .export_options import ExportOptions, attachment_display_name

_APP: QGuiApplication | None = None


def ensure_gui_app() -> None:
    global _APP
    if QGuiApplication.instance() is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _APP = QGuiApplication(["lab-notebook-attachment-render"])


def ref_id(ref: Any) -> str:
    return str(ref["id"] if hasattr(ref, "keys") and "id" in ref.keys() else getattr(ref, "id", ""))


def ref_mime(ref: Any) -> str:
    try:
        return str(ref["mime_type"] or "")
    except Exception:
        return ""


def ref_original_name(ref: Any) -> str:
    try:
        return str(ref["original_name"] or "")
    except Exception:
        return ""


def is_image_ref(ref: Any) -> bool:
    return ref_mime(ref).startswith("image/")


_IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".jfif", ".gif", ".bmp", ".webp",
    ".tif", ".tiff", ".ico", ".svg",
}


def is_image_like(ref: Any, path: Path | None = None) -> bool:
    """Treat a file as a figure even when its stored MIME type is generic.

    Attachments dropped in from some sources land with
    ``application/octet-stream``; keying only on MIME would push a .png down
    the "other file" path and drop it out of the image layout entirely.
    """
    if is_image_ref(ref):
        return True
    suffixes = {Path(ref_original_name(ref)).suffix.lower()}
    if path is not None:
        suffixes.add(path.suffix.lower())
    return bool(suffixes & _IMAGE_EXTENSIONS)


def is_pdf_ref(ref: Any) -> bool:
    return ref_mime(ref) == "application/pdf" or Path(ref_original_name(ref)).suffix.lower() == ".pdf"


_WORD_EXTENSIONS = {".doc", ".docx", ".docm", ".dot", ".dotx", ".dotm", ".rtf"}
_WORD_MIME_TYPES = {
    "application/msword",
    "application/rtf",
    "text/rtf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
    "application/vnd.ms-word.document.macroenabled.12",
    "application/vnd.ms-word.template.macroenabled.12",
}


def is_word_ref(ref: Any, path: Path | None = None) -> bool:
    suffixes = {Path(ref_original_name(ref)).suffix.lower()}
    if path is not None:
        suffixes.add(path.suffix.lower())
    if suffixes & _WORD_EXTENSIONS:
        return True
    mime = ref_mime(ref).lower()
    return mime in _WORD_MIME_TYPES or "wordprocessingml" in mime or "msword" in mime


_EXCEL_EXTENSIONS = {".xls", ".xlsx", ".xlsm", ".xlt", ".xltx", ".xltm", ".csv", ".tsv"}
_EXCEL_MIME_TYPES = {
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template",
    "application/vnd.ms-excel.sheet.macroenabled.12",
    "application/vnd.ms-excel.template.macroenabled.12",
    "text/csv",
    "text/tab-separated-values",
}


def is_excel_ref(ref: Any, path: Path | None = None) -> bool:
    suffixes = {Path(ref_original_name(ref)).suffix.lower()}
    if path is not None:
        suffixes.add(path.suffix.lower())
    if suffixes & _EXCEL_EXTENSIONS:
        return True
    mime = ref_mime(ref).lower()
    return mime in _EXCEL_MIME_TYPES or "spreadsheetml" in mime


def is_presentable_document_ref(ref: Any, path: Path | None = None) -> bool:
    return is_pdf_ref(ref) or is_word_ref(ref, path) or is_excel_ref(ref, path)


def presentation_label(ref: Any, path: Path | None = None) -> str:
    if is_pdf_ref(ref):
        return "PDF"
    if is_word_ref(ref, path):
        return "Word -> PDF"
    if is_excel_ref(ref, path):
        return "Excel -> PDF"
    return ""


def export_attachment_name(ref: Any, options: ExportOptions) -> str:
    configured = options.attachment_names_by_ref.get(ref_id(ref), "")
    return configured.strip() or attachment_display_name(ref)


def attachment_pdf_path(path: Path, ref: Any, options: ExportOptions | None = None) -> Path | None:
    if not path.exists():
        return None
    if is_pdf_ref(ref) or path.suffix.lower() == ".pdf":
        return path
    if is_word_ref(ref, path) or is_excel_ref(ref, path):
        return convert_office_to_pdf(path, ref, options)
    return None


def attachment_page_count(path: Path, ref: Any, options: ExportOptions | None = None) -> int:
    pdf_path = attachment_pdf_path(path, ref, options)
    return pdf_page_count(pdf_path) if pdf_path else 0


def pdf_page_count(path: Path) -> int:
    ensure_gui_app()
    document = QPdfDocument()
    status = document.load(str(path))
    if status != QPdfDocument.Error.None_:
        return 0
    return max(0, int(document.pageCount()))


def _libreoffice_executable() -> str:
    """Path of a usable LibreOffice CLI, or "" when none is installed.

    Shared by the converter and by ``office_converter_status`` so the note the
    user reads before exporting cannot disagree with what actually runs.
    """
    candidates = ["soffice", "libreoffice"]
    if os.name == "nt":
        candidates.extend(
            [
                r"C:\Program Files\LibreOffice\program\soffice.exe",
                r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
            ]
        )
    return next((candidate for candidate in candidates if shutil.which(candidate) or Path(candidate).exists()), "")


def _com_app_installed(prog_id: str) -> bool:
    """Is an Office COM automation server registered on this machine?

    Reads the local registry only — launching the app to find out costs
    seconds and pops a process, which is unacceptable for a UI hint.
    """
    if os.name != "nt":
        return False
    try:
        import winreg
    except ImportError:  # pragma: no cover - non-Windows
        return False
    for key in (rf"{prog_id}\CLSID", prog_id):
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, key):
                return True
        except OSError:
            continue
    return False


_CONVERTER_STATUS: dict[str, Any] = {}


def office_converter_status(refresh: bool = False) -> dict[str, Any]:
    """What will convert Word/Excel attachments on this machine.

    Purely local probing: a CLI lookup on PATH plus two registry reads. No
    network, no telemetry, nothing leaves the computer.

    ``engine`` names the converter that will actually run first, matching the
    priority order in :func:`convert_office_to_pdf`.
    """
    if _CONVERTER_STATUS and not refresh:
        return dict(_CONVERTER_STATUS)
    libreoffice = _libreoffice_executable()
    word = _com_app_installed("Word.Application")
    excel = _com_app_installed("Excel.Application")
    if libreoffice:
        engine = "libreoffice"
    elif word or excel:
        engine = "office"
    else:
        engine = "none"
    status = {
        "engine": engine,
        "libreoffice": bool(libreoffice),
        "libreoffice_path": libreoffice,
        "word": word,
        "excel": excel,
        "high_fidelity": engine != "none",
    }
    _CONVERTER_STATUS.clear()
    _CONVERTER_STATUS.update(status)
    return dict(status)


def convert_office_to_pdf(path: Path, ref: Any | None = None, options: ExportOptions | None = None) -> Path | None:
    if not path.exists():
        return None
    target = _converted_pdf_path(path, ref, options)
    if target.exists() and target.stat().st_size > 0:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_suffix(".tmp.pdf")
    if ref is not None and is_excel_ref(ref, path):
        if _excel_range_value(ref, options):
            converters = (_render_excel_fallback_pdf, _convert_excel_via_com, _render_excel_placeholder_pdf)
        else:
            converters = (_convert_office_via_libreoffice, _convert_excel_via_com, _render_excel_fallback_pdf, _render_excel_placeholder_pdf)
    else:
        converters = (_convert_office_via_libreoffice, _convert_word_via_com, _render_word_fallback_pdf)
    for converter in converters:
        try:
            if converter(path, tmp_target, ref, options) and tmp_target.exists() and tmp_target.stat().st_size > 0:
                if target.exists():
                    target.unlink()
                tmp_target.replace(target)
                return target
        except Exception:
            try:
                if tmp_target.exists():
                    tmp_target.unlink()
            except Exception:
                pass
    return target if target.exists() and target.stat().st_size > 0 else None


def convert_word_to_pdf(path: Path) -> Path | None:
    return convert_office_to_pdf(path)


def _converted_pdf_path(path: Path, ref: Any | None = None, options: ExportOptions | None = None) -> Path:
    try:
        stat = path.stat()
        range_key = _excel_range_value(ref, options) if ref is not None else ""
        key = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{range_key}"
    except OSError:
        key = str(path)
    digest = hashlib.sha256(key.encode("utf-8", errors="ignore")).hexdigest()[:24]
    safe_stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in path.stem)[:48] or "word"
    return _attachment_render_root() / "converted" / f"{safe_stem}-{digest}.pdf"


def _attachment_render_root() -> Path:
    path = Path(tempfile.gettempdir()) / "LabNotebookAttachmentRender"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _convert_office_via_libreoffice(
    source: Path,
    target: Path,
    _ref: Any | None = None,
    _options: ExportOptions | None = None,
) -> bool:
    exe = _libreoffice_executable()
    if not exe:
        return False
    with tempfile.TemporaryDirectory(prefix="LabNotebookOffice-") as tmp_name:
        tmp_dir = Path(tmp_name)
        command = [exe, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_dir), str(source)]
        kwargs: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": 45, "check": False}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(command, **kwargs)
        if result.returncode != 0:
            return False
        converted = tmp_dir / f"{source.stem}.pdf"
        if not converted.exists():
            matches = list(tmp_dir.glob("*.pdf"))
            converted = matches[0] if matches else converted
        if not converted.exists():
            return False
        shutil.copy2(converted, target)
        return True


def _convert_word_via_com(
    source: Path,
    target: Path,
    _ref: Any | None = None,
    _options: ExportOptions | None = None,
) -> bool:
    if os.name != "nt":
        return False
    with tempfile.TemporaryDirectory(prefix="LabNotebookWordCom-") as tmp_name:
        script = Path(tmp_name) / "convert-word.ps1"
        script.write_text(
            "\n".join(
                [
                    "param([string]$Source, [string]$Target)",
                    "$ErrorActionPreference = 'Stop'",
                    "$word = New-Object -ComObject Word.Application",
                    "$word.Visible = $false",
                    "$doc = $null",
                    "try {",
                    "  $doc = $word.Documents.Open($Source, $false, $true)",
                    "  $doc.ExportAsFixedFormat($Target, 17)",
                    "} finally {",
                    "  if ($doc -ne $null) { $doc.Close($false) | Out-Null }",
                    "  $word.Quit() | Out-Null",
                    "}",
                ]
            ),
            encoding="utf-8",
        )
        command = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            str(source),
            str(target),
        ]
        kwargs: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": 60, "check": False}
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(command, **kwargs)
        return result.returncode == 0 and target.exists() and target.stat().st_size > 0


def _convert_excel_via_com(
    source: Path,
    target: Path,
    ref: Any | None = None,
    options: ExportOptions | None = None,
) -> bool:
    if os.name != "nt":
        return False
    sheet_name, range_address = _split_excel_range_spec(_excel_range_value(ref, options))
    with tempfile.TemporaryDirectory(prefix="LabNotebookExcelCom-") as tmp_name:
        script = Path(tmp_name) / "convert-excel.ps1"
        script.write_text(
            "\n".join(
                [
                    "param([string]$Source, [string]$Target, [string]$SheetName, [string]$RangeAddress)",
                    "$ErrorActionPreference = 'Stop'",
                    "$excel = New-Object -ComObject Excel.Application",
                    "$excel.Visible = $false",
                    "$excel.DisplayAlerts = $false",
                    "$book = $null",
                    "try {",
                    "  $book = $excel.Workbooks.Open($Source, 0, $true)",
                    "  if ($RangeAddress) {",
                    "    if ($SheetName) { $sheet = $book.Worksheets.Item($SheetName) } else { $sheet = $book.Worksheets.Item(1) }",
                    "    $range = $sheet.Range($RangeAddress)",
                    "    $sheet.PageSetup.PrintArea = $range.Address($true, $true)",
                    "    $sheet.ExportAsFixedFormat(0, $Target)",
                    "  } else {",
                    "    $book.ExportAsFixedFormat(0, $Target)",
                    "  }",
                    "} finally {",
                    "  if ($book -ne $null) { $book.Close($false) | Out-Null }",
                    "  $excel.Quit() | Out-Null",
                    "}",
                ]
            ),
            encoding="utf-8",
        )
        command = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            str(source),
            str(target),
            sheet_name,
            range_address,
        ]
        kwargs: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": 60, "check": False}
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(command, **kwargs)
        return result.returncode == 0 and target.exists() and target.stat().st_size > 0


def _render_word_fallback_pdf(
    source: Path,
    target: Path,
    _ref: Any | None = None,
    _options: ExportOptions | None = None,
) -> bool:
    ensure_gui_app()
    suffix = source.suffix.lower()
    if suffix in {".docx", ".docm", ".dotx", ".dotm"}:
        text = _extract_docx_text(source)
    elif suffix == ".rtf":
        text = _decode_text_file(source)
    else:
        text = ""
    if not text.strip():
        text = (
            f"Word attachment: {source.name}\n\n"
            "Unable to convert this Word file automatically. Install Microsoft Word or LibreOffice "
            "to export the full document content."
        )
    writer = QPdfWriter(str(target))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setResolution(96)
    document = QTextDocument()
    document.setDefaultFont(QFont("Microsoft YaHei", 10))
    document.setPlainText(text)
    document.print_(writer)
    return target.exists() and target.stat().st_size > 0


def _render_excel_fallback_pdf(
    source: Path,
    target: Path,
    ref: Any | None = None,
    options: ExportOptions | None = None,
) -> bool:
    ensure_gui_app()
    suffix = source.suffix.lower()
    range_spec = _excel_range_value(ref, options)
    if suffix in {".xlsx", ".xlsm", ".xltx", ".xltm"}:
        tables = _extract_xlsx_tables(source, range_spec)
    elif suffix in {".csv", ".tsv"}:
        tables = _extract_delimited_tables(source, "\t" if suffix == ".tsv" else ",", range_spec)
    else:
        tables = []
    if not tables:
        return False
    writer = QPdfWriter(str(target))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setResolution(96)
    document = QTextDocument()
    document.setDefaultFont(QFont("Microsoft YaHei", 9))
    document.setHtml(_excel_tables_html(source.name, tables, range_spec))
    document.print_(writer)
    return target.exists() and target.stat().st_size > 0


def _render_excel_placeholder_pdf(
    source: Path,
    target: Path,
    ref: Any | None = None,
    options: ExportOptions | None = None,
) -> bool:
    ensure_gui_app()
    range_spec = _excel_range_value(ref, options)
    range_line = f"\nSelected range: {range_spec}" if range_spec else ""
    text = (
        f"Excel attachment: {source.name}{range_line}\n\n"
        "Unable to convert this Excel file automatically. Install Microsoft Excel or LibreOffice "
        "to export the original spreadsheet layout."
    )
    writer = QPdfWriter(str(target))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setResolution(96)
    document = QTextDocument()
    document.setDefaultFont(QFont("Microsoft YaHei", 10))
    document.setPlainText(text)
    document.print_(writer)
    return target.exists() and target.stat().st_size > 0


ExcelTable = tuple[str, list[list[str]]]


def _excel_range_value(ref: Any | None, options: ExportOptions | None = None) -> str:
    if ref is None or options is None:
        return ""
    return options.excel_range_for(ref_id(ref))


def _split_excel_range_spec(spec: str) -> tuple[str, str]:
    spec = str(spec or "").strip().replace("：", ":").replace("！", "!")
    if not spec:
        return "", ""
    if "!" not in spec:
        return "", spec.upper()
    sheet, address = spec.rsplit("!", 1)
    sheet = sheet.strip().strip("'").strip('"')
    return sheet, address.strip().upper()


_CELL_REF_RE = re.compile(r"^([A-Z]+)([0-9]+)$", re.IGNORECASE)
_CELL_RANGE_RE = re.compile(r"^([A-Z]+[0-9]+)(?::([A-Z]+[0-9]+))?$", re.IGNORECASE)


def _parse_cell_ref(cell_ref: str) -> tuple[int, int] | None:
    match = _CELL_REF_RE.match(cell_ref.strip())
    if not match:
        return None
    column, row = match.groups()
    column_index = 0
    for char in column.upper():
        column_index = column_index * 26 + (ord(char) - ord("A") + 1)
    return int(row), column_index


def _parse_range_bounds(range_address: str) -> tuple[int, int, int, int] | None:
    if not range_address:
        return None
    match = _CELL_RANGE_RE.match(range_address.strip())
    if not match:
        return None
    start = _parse_cell_ref(match.group(1))
    end = _parse_cell_ref(match.group(2) or match.group(1))
    if not start or not end:
        return None
    start_row, start_col = start
    end_row, end_col = end
    if start_row > end_row:
        start_row, end_row = end_row, start_row
    if start_col > end_col:
        start_col, end_col = end_col, start_col
    return start_row, start_col, end_row, end_col


def _extract_delimited_tables(source: Path, delimiter: str, range_spec: str) -> list[ExcelTable]:
    _sheet_name, range_address = _split_excel_range_spec(range_spec)
    bounds = _parse_range_bounds(range_address)
    text = _decode_text_file(source)
    if not text:
        return []
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    if bounds:
        start_row, start_col, end_row, end_col = bounds
        selected = []
        for row_index in range(start_row - 1, min(end_row, len(rows))):
            row = rows[row_index]
            selected.append(row[start_col - 1 : end_col])
        rows = selected
    normalized = _trim_table(rows)
    return [(source.stem, normalized)] if normalized else []


def _extract_xlsx_tables(source: Path, range_spec: str) -> list[ExcelTable]:
    try:
        with zipfile.ZipFile(source, "r") as zf:
            shared_strings = _read_xlsx_shared_strings(zf)
            sheets = _read_xlsx_sheet_map(zf)
            requested_sheet, range_address = _split_excel_range_spec(range_spec)
            bounds = _parse_range_bounds(range_address)
            tables: list[ExcelTable] = []
            for sheet_name, sheet_path in sheets:
                if requested_sheet and sheet_name.casefold() != requested_sheet.casefold():
                    continue
                rows = _read_xlsx_sheet(zf, sheet_path, shared_strings, bounds)
                rows = _trim_table(rows)
                if rows:
                    tables.append((sheet_name, rows))
            return tables
    except Exception:
        return []


def _read_xlsx_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except Exception:
        return []
    strings: list[str] = []
    for item in root.findall("{*}si"):
        parts = [node.text or "" for node in item.iter() if node.tag.rsplit("}", 1)[-1] == "t"]
        strings.append("".join(parts))
    return strings


def _read_xlsx_sheet_map(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_targets: dict[str, str] = {}
    for rel in rels:
        rel_id = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "")
        if rel_id and target:
            clean_target = target.lstrip("/")
            rel_targets[rel_id] = clean_target if clean_target.startswith("xl/") else f"xl/{clean_target}"
    sheets: list[tuple[str, str]] = []
    for sheet in workbook.findall(".//{*}sheet"):
        name = sheet.attrib.get("name", "Sheet")
        rel_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
        target = rel_targets.get(rel_id, "")
        if target:
            sheets.append((name, target))
    return sheets


def _read_xlsx_sheet(
    zf: zipfile.ZipFile,
    sheet_path: str,
    shared_strings: list[str],
    bounds: tuple[int, int, int, int] | None,
) -> list[list[str]]:
    root = ET.fromstring(zf.read(sheet_path))
    values: dict[tuple[int, int], str] = {}
    max_row = 0
    max_col = 0
    for cell in root.findall(".//{*}sheetData/{*}row/{*}c"):
        cell_ref = cell.attrib.get("r", "")
        parsed = _parse_cell_ref(cell_ref)
        if not parsed:
            continue
        row_index, col_index = parsed
        if bounds:
            start_row, start_col, end_row, end_col = bounds
            if row_index < start_row or row_index > end_row or col_index < start_col or col_index > end_col:
                continue
        value = _xlsx_cell_text(cell, shared_strings)
        if value:
            values[(row_index, col_index)] = value
            max_row = max(max_row, row_index)
            max_col = max(max_col, col_index)
    if not values:
        return []
    if bounds:
        start_row, start_col, end_row, end_col = bounds
    else:
        start_row = min(row for row, _col in values)
        start_col = min(col for _row, col in values)
        end_row = max_row
        end_col = max_col
    rows: list[list[str]] = []
    for row_index in range(start_row, end_row + 1):
        rows.append([values.get((row_index, col_index), "") for col_index in range(start_col, end_col + 1)])
    return rows


def _xlsx_cell_text(cell: ET.Element, shared_strings: list[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    if cell_type == "inlineStr":
        return "".join(node.text or "" for node in cell.iter() if node.tag.rsplit("}", 1)[-1] == "t").strip()
    value_node = cell.find("{*}v")
    value = value_node.text if value_node is not None and value_node.text is not None else ""
    if cell_type == "s":
        try:
            return shared_strings[int(value)].strip()
        except Exception:
            return ""
    if cell_type == "b":
        return "TRUE" if value == "1" else "FALSE" if value == "0" else value.strip()
    return value.strip()


def _trim_table(rows: list[list[str]]) -> list[list[str]]:
    normalized = [[str(cell or "").strip() for cell in row] for row in rows]
    while normalized and not any(normalized[-1]):
        normalized.pop()
    if not normalized:
        return []
    max_width = max((index + 1 for row in normalized for index, cell in enumerate(row) if cell), default=0)
    if max_width <= 0:
        return []
    return [row[:max_width] + [""] * max(0, max_width - len(row)) for row in normalized]


def _excel_tables_html(source_name: str, tables: list[ExcelTable], range_spec: str) -> str:
    range_text = f"<p class='range'>Range: {html.escape(range_spec)}</p>" if range_spec else "<p class='range'>Range: all used cells</p>"
    parts = [
        "<html><head><meta charset='utf-8'><style>",
        "body{font-family:'Microsoft YaHei','Segoe UI',sans-serif;font-size:9pt;color:#111827;}",
        "h1{font-size:15pt;margin:0 0 6px;} h2{font-size:11pt;margin:14px 0 6px;}",
        ".range{color:#6b7280;margin:0 0 10px;}",
        "table{border-collapse:collapse;width:100%;page-break-inside:auto;margin-bottom:12px;}",
        "td{border:1px solid #cbd5e1;padding:4px 5px;vertical-align:top;}",
        "tr:first-child td{background:#eef2ff;font-weight:bold;}",
        "</style></head><body>",
        f"<h1>{html.escape(source_name)}</h1>",
        range_text,
    ]
    for sheet_name, rows in tables:
        parts.append(f"<h2>{html.escape(sheet_name)}</h2>")
        parts.append("<table>")
        for row in rows:
            parts.append("<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>")
        parts.append("</table>")
    parts.append("</body></html>")
    return "".join(parts)


def _decode_text_file(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "gb18030", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def _extract_docx_text(path: Path) -> str:
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    try:
        with zipfile.ZipFile(path, "r") as zf:
            document_xml = zf.read("word/document.xml")
    except Exception:
        return ""
    try:
        root = ET.fromstring(document_xml)
    except ET.ParseError:
        return ""
    body = root.find("w:body", namespace)
    if body is None:
        return ""
    lines: list[str] = []
    for child in list(body):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = _docx_text_from_node(child).strip()
            if text:
                lines.append(text)
        elif tag == "tbl":
            for row in child.findall(".//w:tr", namespace):
                cells = [_docx_text_from_node(cell).strip() for cell in row.findall("w:tc", namespace)]
                cells = [cell for cell in cells if cell]
                if cells:
                    lines.append(" | ".join(cells))
            lines.append("")
    return "\n".join(lines).strip()


def _docx_text_from_node(node: ET.Element) -> str:
    parts: list[str] = []
    for child in node.iter():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "t" and child.text:
            parts.append(child.text)
        elif tag in {"tab"}:
            parts.append("\t")
        elif tag in {"br", "cr"}:
            parts.append("\n")
    return "".join(parts)


def render_pdf_attachment_pages(
    path: Path,
    ref: Any,
    options: ExportOptions,
    output_dir: Path,
    target_width_px: int = 1240,
) -> list[tuple[int, int, Path]]:
    ensure_gui_app()
    document = QPdfDocument()
    status = document.load(str(path))
    if status != QPdfDocument.Error.None_:
        return []
    page_count = max(0, int(document.pageCount()))
    if page_count <= 0:
        return []
    rid = ref_id(ref)
    start_page, end_page = options.pdf_page_range_for(rid, page_count)
    crop_left, crop_top, crop_right, crop_bottom = options.pdf_crop_for(rid)
    output_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[tuple[int, int, Path]] = []
    for page_number in range(start_page, end_page + 1):
        page_index = page_number - 1
        page_size = document.pagePointSize(page_index)
        if page_size.width() <= 0 or page_size.height() <= 0:
            continue
        target_height_px = max(1, int(target_width_px * page_size.height() / page_size.width()))
        image = document.render(page_index, QSize(target_width_px, target_height_px))
        if image.isNull():
            continue
        width = image.width()
        height = image.height()
        left = int(width * crop_left / 100)
        top = int(height * crop_top / 100)
        right = int(width * crop_right / 100)
        bottom = int(height * crop_bottom / 100)
        crop_width = max(1, width - left - right)
        crop_height = max(1, height - top - bottom)
        if crop_width < width or crop_height < height:
            image = image.copy(left, top, crop_width, crop_height)
        crop_key = f"{crop_left}-{crop_top}-{crop_right}-{crop_bottom}"
        target = output_dir / f"{rid}-{page_number}-{crop_key}.png"
        image.save(str(target), "PNG")
        rendered.append((page_number, page_count, target))
    return rendered


def render_attachment_pages(
    path: Path,
    ref: Any,
    options: ExportOptions,
    output_dir: Path,
    target_width_px: int = 1240,
) -> list[tuple[int, int, Path]]:
    pdf_path = attachment_pdf_path(path, ref, options)
    if not pdf_path:
        return []
    return render_pdf_attachment_pages(pdf_path, ref, options, output_dir, target_width_px)


def extract_pdf_attachment_text_pages(path: Path, ref: Any, options: ExportOptions) -> list[tuple[int, int, str]]:
    ensure_gui_app()
    document = QPdfDocument()
    status = document.load(str(path))
    if status != QPdfDocument.Error.None_:
        return []
    page_count = max(0, int(document.pageCount()))
    if page_count <= 0:
        return []
    rid = ref_id(ref)
    start_page, end_page = options.pdf_page_range_for(rid, page_count)
    crop_left, crop_top, crop_right, crop_bottom = options.pdf_crop_for(rid)
    pages: list[tuple[int, int, str]] = []
    for page_number in range(start_page, end_page + 1):
        page_index = page_number - 1
        page_size = document.pagePointSize(page_index)
        if page_size.width() <= 0 or page_size.height() <= 0:
            continue
        if crop_left or crop_top or crop_right or crop_bottom:
            left = page_size.width() * crop_left / 100
            top = page_size.height() * crop_top / 100
            right = page_size.width() * (100 - crop_right) / 100
            bottom = page_size.height() * (100 - crop_bottom) / 100
            selection = document.getSelection(page_index, QPointF(left, top), QPointF(right, bottom))
        else:
            selection = document.getAllText(page_index)
        text = selection.text() if selection.isValid() else ""
        text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()
        if text:
            pages.append((page_number, page_count, text))
    return pages


def extract_attachment_text_pages(path: Path, ref: Any, options: ExportOptions) -> list[tuple[int, int, str]]:
    pdf_path = attachment_pdf_path(path, ref, options)
    if not pdf_path:
        return []
    return extract_pdf_attachment_text_pages(pdf_path, ref, options)


def render_pdf_attachment_preview(
    path: Path,
    ref: Any,
    options: ExportOptions,
    page_number: int,
    target_width_px: int = 520,
) -> QImage:
    ensure_gui_app()
    document = QPdfDocument()
    status = document.load(str(path))
    if status != QPdfDocument.Error.None_:
        return QImage()
    page_count = max(0, int(document.pageCount()))
    if page_count <= 0:
        return QImage()
    page_number = max(1, min(page_count, int(page_number or 1)))
    page_index = page_number - 1
    page_size = document.pagePointSize(page_index)
    if page_size.width() <= 0 or page_size.height() <= 0:
        return QImage()
    target_height_px = max(1, int(target_width_px * page_size.height() / page_size.width()))
    image = document.render(page_index, QSize(target_width_px, target_height_px))
    if image.isNull():
        return image
    crop_left, crop_top, crop_right, crop_bottom = options.pdf_crop_for(ref_id(ref))
    width = image.width()
    height = image.height()
    left = int(width * crop_left / 100)
    top = int(height * crop_top / 100)
    right = int(width * crop_right / 100)
    bottom = int(height * crop_bottom / 100)
    crop_width = max(1, width - left - right)
    crop_height = max(1, height - top - bottom)
    if crop_width < width or crop_height < height:
        image = image.copy(left, top, crop_width, crop_height)
    return image


def render_attachment_preview(
    path: Path,
    ref: Any,
    options: ExportOptions,
    page_number: int,
    target_width_px: int = 520,
) -> QImage:
    pdf_path = attachment_pdf_path(path, ref, options)
    if not pdf_path:
        return QImage()
    return render_pdf_attachment_preview(pdf_path, ref, options, page_number, target_width_px)
