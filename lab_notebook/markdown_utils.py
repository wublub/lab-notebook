from __future__ import annotations

import html
import re

from PySide6.QtGui import QTextDocument, QTextDocumentFragment


MARKDOWN_FEATURES = QTextDocument.MarkdownDialectGitHub
_TABLE_SEPARATOR_RE = re.compile(r":?-+:?")


def markdown_for_render(markdown: str) -> str:
    """Render-friendly Markdown without changing stored source text."""
    if not markdown:
        return ""
    rendered: list[str] = []
    in_fence = False
    fence_marker = ""
    lines = markdown.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.lstrip()
        marker = _fence_marker(stripped)
        if in_fence:
            rendered.append(line)
            if marker and stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            index += 1
            continue
        if marker:
            in_fence = True
            fence_marker = marker
            rendered.append(line)
            index += 1
            continue

        table_end = _table_block_end(lines, index)
        if table_end is not None:
            if rendered and rendered[-1].strip():
                rendered.append("")
            rendered.extend(lines[index:table_end])
            if table_end < len(lines) and lines[table_end].strip():
                rendered.append("")
            index = table_end
            continue
        if line.strip() and not line.endswith(("  ", "\\")):
            rendered.append(line + "  ")
        else:
            rendered.append(line)
        index += 1
    return "\n".join(rendered)


def set_markdown_document(document: QTextDocument, markdown: str) -> None:
    document.setMarkdown(markdown_for_render(markdown), MARKDOWN_FEATURES)


def html_to_markdown_source(html_text: str) -> str:
    if not html_text:
        return ""
    markdown = QTextDocumentFragment.fromHtml(html_text).toMarkdown(MARKDOWN_FEATURES)
    return normalize_markdown_tables(markdown).strip()


def markdown_contains_table(markdown: str) -> bool:
    lines = markdown.splitlines()
    for index in range(max(0, len(lines) - 1)):
        if _looks_like_table_row(lines[index]) and _is_table_separator(lines[index + 1]):
            return True
    return False


def normalize_markdown_tables(markdown: str) -> str:
    if not markdown:
        return ""
    normalized: list[str] = []
    lines = markdown.splitlines()
    index = 0
    while index < len(lines):
        if index + 1 < len(lines) and _looks_like_table_row(lines[index]) and _is_table_separator(lines[index + 1]):
            normalized.append(_format_table_row(lines[index]))
            normalized.append(_format_table_separator(lines[index + 1]))
            index += 2
            while index < len(lines) and lines[index].strip() and _looks_like_table_row(lines[index]):
                normalized.append(_format_table_row(lines[index]))
                index += 1
            continue
        normalized.append(lines[index])
        index += 1
    return "\n".join(normalized)


def markdown_to_html_fragment(markdown: str) -> str:
    if not markdown:
        return ""
    html_text = QTextDocumentFragment.fromMarkdown(markdown_for_render(markdown), MARKDOWN_FEATURES).toHtml()
    fragment = _body_inner(html_text)
    return fragment.replace("<!--StartFragment-->", "").replace("<!--EndFragment-->", "").strip()


def markdown_to_plain_text(markdown: str) -> str:
    if not markdown:
        return ""
    document = QTextDocument()
    set_markdown_document(document, markdown)
    return document.toPlainText()


def markdown_to_fallback_html(markdown: str) -> str:
    return f"<p>{html.escape(markdown or '', quote=True).replace(chr(10), '<br>')}</p>"


def _body_inner(html_text: str) -> str:
    body_start = html_text.find("<body")
    if body_start < 0:
        return html_text
    content_start = html_text.find(">", body_start)
    body_end = html_text.rfind("</body>")
    if content_start < 0:
        return html_text
    if body_end < 0:
        return html_text[content_start + 1 :]
    return html_text[content_start + 1 : body_end]


def _fence_marker(stripped_line: str) -> str:
    if stripped_line.startswith("```"):
        return "```"
    if stripped_line.startswith("~~~"):
        return "~~~"
    return ""


def _table_block_end(lines: list[str], start: int) -> int | None:
    if start + 1 >= len(lines):
        return None
    if not _looks_like_table_row(lines[start]) or not _is_table_separator(lines[start + 1]):
        return None
    end = start + 2
    while end < len(lines) and lines[end].strip() and _looks_like_table_row(lines[end]):
        end += 1
    return end


def _looks_like_table_row(line: str) -> bool:
    return len(_table_cells(line)) >= 2


def _is_table_separator(line: str) -> bool:
    cells = _table_cells(line)
    return len(cells) >= 2 and all(_TABLE_SEPARATOR_RE.fullmatch(cell.strip()) for cell in cells)


def _table_cells(line: str) -> list[str]:
    stripped = line.strip()
    if "|" not in stripped:
        return []
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        stripped = stripped[:-1]
    return re.split(r"(?<!\\)\|", stripped)


def _format_table_row(line: str) -> str:
    return "| " + " | ".join(cell.strip() for cell in _table_cells(line)) + " |"


def _format_table_separator(line: str) -> str:
    return "| " + " | ".join(_canonical_separator_cell(cell) for cell in _table_cells(line)) + " |"


def _canonical_separator_cell(cell: str) -> str:
    stripped = cell.strip()
    left = stripped.startswith(":")
    right = stripped.endswith(":")
    dashes = "---"
    if left and right:
        return f":{dashes}:"
    if left:
        return f":{dashes}"
    if right:
        return f"{dashes}:"
    return dashes
