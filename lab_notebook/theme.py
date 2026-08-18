"""Visual design system for Lab Notebook — "Pro Slate" dual theme.

Provides design tokens for a dark (primary) and a light theme, a QPalette
builder so every default Qt widget inherits the theme (no grey leftovers),
a full QSS stylesheet parameterized by the user's base font size, runtime
generated indicator assets (combo arrows, checkbox check), and small
helpers for status badges / chips.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from string import Template

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap

# --- design tokens -------------------------------------------------------

DARK: dict[str, str] = {
    "bg": "#0e1318",
    "surface": "#171d24",
    "surface_alt": "#1f2730",
    "elevated": "#232c36",
    "field": "#0e141a",
    "border": "#2a333d",
    "border_strong": "#3b4754",
    "text": "#e7eef5",
    "text_muted": "#93a0ad",
    "text_faint": "#616e7b",
    "accent": "#4c8dff",
    "accent_hover": "#6ba0ff",
    "accent_fg": "#ffffff",
    "danger": "#ff6b6b",
    "selection": "#21364f",
    "warn_bg": "#3d3115",
    "warn_fg": "#ffd479",
    "ok_fg": "#7ee0a7",
    "ok_bg": "#163a28",
    "info_fg": "#7fb4ff",
    "info_bg": "#16314f",
    "danger_bg": "#43201f",
}

LIGHT: dict[str, str] = {
    "bg": "#f3f5f8",
    "surface": "#ffffff",
    "surface_alt": "#eceff4",
    "elevated": "#f6f8fb",
    "field": "#ffffff",
    "border": "#e3e7ed",
    "border_strong": "#cdd4dd",
    "text": "#1b2733",
    "text_muted": "#5b6776",
    "text_faint": "#8a94a0",
    "accent": "#2f6df0",
    "accent_hover": "#1f5be0",
    "accent_fg": "#ffffff",
    "danger": "#d64545",
    "selection": "#d7e5ff",
    "warn_bg": "#fff1cf",
    "warn_fg": "#9a6b00",
    "ok_fg": "#1f7a45",
    "ok_bg": "#dff3e6",
    "info_fg": "#1f5be0",
    "info_bg": "#e2ecff",
    "danger_bg": "#fde3e1",
}

# Status badge colors as (foreground, background) per theme.
STATUS_COLORS: dict[str, dict[str, tuple[str, str]]] = {
    "dark": {
        "draft": ("#aab4c0", "#2a323c"),
        "active": ("#7fb4ff", "#16314f"),
        "review": ("#ffd479", "#3d3115"),
        "confirmed": ("#7ee0a7", "#163a28"),
        "problem": ("#ff9b9b", "#43201f"),
    },
    "light": {
        "draft": ("#5b6776", "#eceff3"),
        "active": ("#1f5be0", "#e2ecff"),
        "review": ("#9a6b00", "#fff1cf"),
        "confirmed": ("#1f7a45", "#dff3e6"),
        "problem": ("#c0392b", "#fde3e1"),
    },
}


def is_dark(theme: str) -> bool:
    return theme == "dark"


def tokens(theme: str) -> dict[str, str]:
    return DARK if is_dark(theme) else LIGHT


def status_palette(theme: str, status: str) -> tuple[str, str]:
    table = STATUS_COLORS["dark" if is_dark(theme) else "light"]
    return table.get(status, table["draft"])


def _small_pt(base_pt: int) -> int:
    return max(8, base_pt - 2)


def badge_style(theme: str, status: str, base_pt: int = 10) -> str:
    fg, bg = status_palette(theme, status)
    return (
        f"background:{bg}; color:{fg}; border-radius:9px;"
        f" padding:2px 10px; font-size:{_small_pt(base_pt)}pt; font-weight:700;"
    )


def chip_style(theme: str, base_pt: int = 10) -> str:
    t = tokens(theme)
    return (
        f"background:{t['surface_alt']}; color:{t['text_muted']};"
        f" border:1px solid {t['border']}; border-radius:9px;"
        f" padding:2px 10px; font-size:{_small_pt(base_pt)}pt; font-weight:600;"
    )


def warn_chip_style(theme: str, base_pt: int = 10) -> str:
    """Chip variant for warnings, e.g. entry number / date year mismatch."""
    t = tokens(theme)
    return (
        f"background:{t['warn_bg']}; color:{t['warn_fg']};"
        f" border:1px solid {t['border']}; border-radius:9px;"
        f" padding:2px 10px; font-size:{_small_pt(base_pt)}pt; font-weight:600;"
    )


def build_palette(theme: str) -> QPalette:
    """A QPalette so unstyled / default widgets still match the theme."""
    t = tokens(theme)
    role = QPalette.ColorRole
    group = QPalette.ColorGroup
    p = QPalette()

    def c(key: str) -> QColor:
        return QColor(t[key])

    p.setColor(role.Window, c("bg"))
    p.setColor(role.WindowText, c("text"))
    p.setColor(role.Base, c("field"))
    p.setColor(role.AlternateBase, c("surface_alt"))
    p.setColor(role.Text, c("text"))
    p.setColor(role.Button, c("surface_alt"))
    p.setColor(role.ButtonText, c("text"))
    p.setColor(role.BrightText, c("danger"))
    p.setColor(role.Highlight, c("accent"))
    p.setColor(role.HighlightedText, c("accent_fg"))
    p.setColor(role.ToolTipBase, c("surface"))
    p.setColor(role.ToolTipText, c("text"))
    p.setColor(role.PlaceholderText, c("text_faint"))
    p.setColor(role.Link, c("accent"))
    for disabled_role in (role.Text, role.WindowText, role.ButtonText):
        p.setColor(group.Disabled, disabled_role, c("text_faint"))
    return p


# --- runtime indicator assets --------------------------------------------
#
# QSS cannot draw arrows or checkmarks without image files, and the default
# Qt indicator images are dark and nearly invisible on the dark theme.
# These tiny PNGs are rendered once per theme into the temp dir.

_ASSET_CACHE: dict[str, dict[str, str]] = {}


def _paint_arrow(path: Path, color: str, direction: str, size: int = 12) -> None:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.6)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    mid = size / 2
    span = size * 0.21
    if direction == "down":
        pts = [QPointF(mid - span, mid - span / 2), QPointF(mid, mid + span / 2), QPointF(mid + span, mid - span / 2)]
    else:
        pts = [QPointF(mid - span, mid + span / 2), QPointF(mid, mid - span / 2), QPointF(mid + span, mid + span / 2)]
    painter.drawPolyline(pts)
    painter.end()
    pixmap.save(str(path), "PNG")


def _paint_check(path: Path, color: str, size: int = 12) -> None:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    s = size
    painter.drawPolyline(
        [QPointF(s * 0.24, s * 0.52), QPointF(s * 0.43, s * 0.72), QPointF(s * 0.78, s * 0.3)]
    )
    painter.end()
    pixmap.save(str(path), "PNG")


def runtime_assets(theme: str) -> dict[str, str]:
    """Generate (once per theme per session) the QSS indicator images.

    Returns a mapping of template keys to url-ready forward-slash paths.
    Requires a QGuiApplication to exist.
    """
    if theme in _ASSET_CACHE:
        return _ASSET_CACHE[theme]
    t = tokens(theme)
    root = Path(tempfile.gettempdir()) / "LabNotebookAssets" / theme
    root.mkdir(parents=True, exist_ok=True)
    arrow_down = root / "arrow-down.png"
    arrow_up = root / "arrow-up.png"
    check = root / "check.png"
    _paint_arrow(arrow_down, t["text_muted"], "down")
    _paint_arrow(arrow_up, t["text_muted"], "up")
    _paint_check(check, t["accent_fg"])
    assets = {
        "arrow_down": arrow_down.as_posix(),
        "arrow_up": arrow_up.as_posix(),
        "check": check.as_posix(),
    }
    _ASSET_CACHE[theme] = assets
    return assets


_QSS = Template(
    r"""
QToolTip {
    background: $surface; color: $text; border: 1px solid $border_strong;
    padding: 4px 7px; border-radius: 6px;
}
QMainWindow, QDialog { background: $bg; }

/* regions */
#sidebar { background: $surface; border-right: 1px solid $border; }
#header  { background: $surface; border-bottom: 1px solid $border; }
#workspace, #entryPane, #editorPane, #dashboard { background: $bg; }
#editorScrollHost, #entryScrollHost, #dashScrollHost { background: $bg; }

/* cards */
QFrame#card, QFrame#entryCard, QFrame#blockCard, QFrame#calendarCard, QFrame#todoRow {
    background: $surface; border: 1px solid $border; border-radius: 12px;
}
QFrame#entryCard:hover { border: 1px solid $border_strong; background: $elevated; }
QFrame#entryCard:focus { border: 1px solid $accent; }
QFrame#entryCard[selected="true"] { border: 1px solid $accent; background: $surface_alt; }
QFrame#blockCard { border-radius: 10px; }
QFrame#calendarCard { border-radius: 10px; }
#calendarGrid { background: $border; }
QFrame#calendarDay { background: $surface; border: none; border-radius: 0; }
QFrame#calendarDay:hover { background: $elevated; }
QFrame#calendarDay[outsideMonth="true"] { background: $field; }
QFrame#calendarDay[selected="true"] { background: $selection; }
QFrame#inlineAttachment {
    background: $surface_alt; border: 1px solid $border; border-radius: 8px;
}
QFrame#blockFindBar {
    background: $surface_alt; border: 1px solid $border; border-radius: 8px;
}
QFrame#hline { background: $border; border: none; max-height: 1px; min-height: 1px; }
QFrame#lockBanner {
    background: $warn_bg; border: 1px solid $border; border-radius: 8px;
}
QLabel#lockBannerText { color: $warn_fg; font-weight: 600; }
QLabel#findStatus { color: $text_faint; font-size: ${pt_small}pt; min-width: 48px; }

/* typography helpers */
#brand { font-size: ${pt_brand}pt; font-weight: 700; color: $text; }
#display { font-size: ${pt_display}pt; font-weight: 700; color: $text; }
#sectionTitle { color: $text_muted; font-size: ${pt_small}pt; font-weight: 700; }
#muted { color: $text_muted; }
#faint { color: $text_faint; font-size: ${pt_small}pt; }
#monthHeader { color: $text_muted; font-size: ${pt_small}pt; font-weight: 700; padding: 12px 4px 4px 4px; }
#cardTitle { font-size: ${pt_base}pt; font-weight: 700; color: $text; }
#entryTitle { font-size: ${pt_entry}pt; font-weight: 600; color: $text; }
QLabel#entryTitle[done="true"] { color: $text_faint; font-weight: 400; text-decoration: line-through; }
#blockType { color: $text_faint; font-size: ${pt_small}pt; font-weight: 700; }
#calendarMonth { font-size: ${pt_month}pt; font-weight: 700; color: $text; }
#calendarWeekday { color: $text_faint; font-size: ${pt_small}pt; font-weight: 700; }
#calendarDayNumber { color: $text; font-size: ${pt_base}pt; font-weight: 700; }
QLabel#calendarDayNumber[outsideMonth="true"] { color: $text_faint; }
QLabel#calendarDayNumber[today="true"] { color: $accent; }
#calendarTodo {
    border-radius: 5px; padding: 2px 5px; font-size: ${pt_small}pt; font-weight: 600;
    background: $selection; color: $text;
}
#calendarTodo[priority="high"] { background: $warn_bg; color: $warn_fg; }
#calendarTodo[priority="normal"] { background: $selection; color: $text; }
#calendarTodo[priority="low"] { background: $surface_alt; color: $text_muted; }
#calendarTodo[priority="done"] { background: $surface_alt; color: $text_faint; }
#calendarMore { color: $text_faint; font-size: ${pt_small}pt; padding-left: 4px; }
#saveState[state="dirty"] { color: $warn_fg; font-size: ${pt_small}pt; }
#saveState[state="saved"] { color: $text_faint; font-size: ${pt_small}pt; }
#saveState[state="error"] { color: $danger; font-size: ${pt_small}pt; font-weight: 700; }

/* inputs */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit, QSpinBox, QKeySequenceEdit {
    background: $field; color: $text;
    border: 1px solid $border; border-radius: 8px;
    padding: 6px 9px;
    selection-background-color: $accent; selection-color: $accent_fg;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus,
QDateEdit:focus, QSpinBox:focus, QKeySequenceEdit:focus { border: 1px solid $accent; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QTextEdit:disabled { color: $text_faint; }
QLineEdit[readOnly="true"] { background: $surface_alt; color: $text_muted; }
QComboBox::drop-down, QDateEdit::drop-down, QSpinBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow, QDateEdit::down-arrow {
    image: url($arrow_down); width: 12px; height: 12px;
}
QSpinBox::up-button, QSpinBox::down-button { border: none; width: 18px; }
QSpinBox::up-arrow { image: url($arrow_up); width: 12px; height: 12px; }
QSpinBox::down-arrow { image: url($arrow_down); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background: $surface; color: $text; border: 1px solid $border_strong; border-radius: 8px;
    selection-background-color: $accent; selection-color: $accent_fg; outline: 0; padding: 3px;
}

/* calendar popup (QDateEdit) */
QCalendarWidget QWidget#qt_calendar_navigationbar { background: $surface_alt; }
QCalendarWidget QToolButton {
    background: transparent; color: $text; border-radius: 6px; padding: 4px 8px;
}
QCalendarWidget QToolButton:hover { background: $selection; }
QCalendarWidget QMenu { background: $surface; color: $text; }
QCalendarWidget QSpinBox { background: $field; color: $text; }
QCalendarWidget QAbstractItemView {
    background: $surface; color: $text; outline: 0;
    selection-background-color: $accent; selection-color: $accent_fg;
}
QCalendarWidget QAbstractItemView:disabled { color: $text_faint; }

/* borderless title fields */
QLineEdit#titleEdit {
    background: transparent; border: none; border-bottom: 2px solid transparent;
    border-radius: 0; padding: 2px 0;
    font-size: ${pt_title}pt; font-weight: 700;
}
QLineEdit#titleEdit:focus { border-bottom: 2px solid $accent; }
QLineEdit#titleEdit[readOnly="true"] { background: transparent; color: $text; }
QLineEdit#blockTitle {
    background: transparent; border: none; border-bottom: 1px solid transparent;
    padding: 2px 0; font-size: ${pt_base}pt; font-weight: 700;
}
QLineEdit#blockTitle:focus { border-bottom: 1px solid $accent; }
QLineEdit#blockTitle[readOnly="true"] { background: transparent; color: $text; }
QLineEdit#searchEdit { padding-left: 12px; }

/* buttons */
QPushButton {
    background: $surface_alt; color: $text;
    border: 1px solid $border; border-radius: 8px; padding: 7px 14px; font-weight: 600;
}
QPushButton:hover { background: $elevated; border: 1px solid $border_strong; }
QPushButton:pressed { background: $border; }
QPushButton:disabled { color: $text_faint; border: 1px solid $border; }
QPushButton:focus { border: 1px solid $accent; }
QPushButton#primary { background: $accent; color: $accent_fg; border: 1px solid $accent; }
QPushButton#primary:hover { background: $accent_hover; border: 1px solid $accent_hover; }
QPushButton#ghost { background: transparent; border: 1px solid transparent; color: $text_muted; }
QPushButton#ghost:hover { background: $surface_alt; color: $text; }
QPushButton#danger { background: transparent; border: 1px solid transparent; color: $danger; }
QPushButton#danger:hover { background: $surface_alt; }
QPushButton::menu-indicator { width: 0; image: none; }

/* tool buttons */
QToolButton {
    background: transparent; color: $text_muted; border: 1px solid transparent;
    border-radius: 7px; padding: 4px 7px;
}
QToolButton:hover { background: $surface_alt; color: $text; }
QToolButton:pressed { background: $border; }
QToolButton:checked { background: $selection; color: $text; }
QToolButton::menu-indicator { image: none; }
QToolButton#calendarAdd {
    background: transparent; color: $text_faint; border: none;
    padding: 0 4px; border-radius: 6px;
}
QToolButton#calendarAdd:hover { background: $selection; color: $text; }

/* lists */
QListWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { color: $text; padding: 8px 10px; border-radius: 8px; }
QListWidget::item:hover { background: $surface_alt; }
QListWidget::item:selected { background: $selection; color: $text; }

/* tables */
QTableWidget, QTableView {
    background: $field; alternate-background-color: $surface_alt;
    gridline-color: $border; border: 1px solid $border; border-radius: 8px;
}
QTableWidget::item:selected, QTableView::item:selected { background: $selection; color: $text; }
QHeaderView::section {
    background: $surface_alt; color: $text_muted; padding: 6px; border: none;
    border-right: 1px solid $border; border-bottom: 1px solid $border; font-weight: 600;
}
QTableCornerButton::section { background: $surface_alt; border: none; }

/* checkbox */
QCheckBox { spacing: 7px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid $border_strong;
    border-radius: 4px; background: $field;
}
QCheckBox::indicator:hover { border: 1px solid $accent; }
QCheckBox::indicator:checked {
    background: $accent; border: 1px solid $accent; image: url($check);
}

/* scrollbars */
QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
QScrollBar::handle:vertical { background: $border_strong; min-height: 30px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: $text_faint; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border_strong; min-width: 30px; border-radius: 5px; }
QScrollBar::handle:horizontal:hover { background: $text_faint; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* scroll areas */
QScrollArea, QAbstractScrollArea { background: transparent; border: none; }

/* menus */
QMenu { background: $surface; color: $text; border: 1px solid $border_strong; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 22px 6px 12px; border-radius: 6px; }
QMenu::item:selected { background: $accent; color: $accent_fg; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }

/* status bar + splitter */
QStatusBar { background: $surface; color: $text_muted; border-top: 1px solid $border; }
QStatusBar::item { border: none; }
QSplitter::handle { background: transparent; }
QSplitter::handle:horizontal { width: 5px; }
QSplitter::handle:vertical { height: 5px; }
QSplitter::handle:hover { background: $selection; }
QTabWidget::pane { border: 1px solid $border; border-radius: 8px; padding: 6px; }
QTabBar::tab { background: transparent; color: $text_muted; padding: 7px 14px; border-radius: 7px; margin: 2px; }
QTabBar::tab:selected { background: $surface_alt; color: $text; }
QTabBar::tab:hover { color: $text; }

/* sidebar navigation + dashboard rows + header */
#headerTitle { font-size: ${pt_header}pt; font-weight: 700; color: $text; }
QPushButton#navItem {
    text-align: left; background: transparent; border: 1px solid transparent;
    border-left: 3px solid transparent;
    border-radius: 8px; padding: 9px 11px 9px 9px; color: $text_muted; font-weight: 600;
}
QPushButton#navItem:hover { background: $surface_alt; color: $text; }
QPushButton#navItem:checked {
    background: $selection; color: $text; border-left: 3px solid $accent;
}
QLabel#navBadge {
    background: $accent; color: $accent_fg; border-radius: 8px;
    padding: 1px 7px; font-size: ${pt_small}pt; font-weight: 700;
}
QPushButton#sidebarAction {
    text-align: left; background: transparent; border: 1px solid transparent;
    border-radius: 8px; padding: 8px 11px; color: $text_muted; font-weight: 600;
}
QPushButton#sidebarAction:hover { background: $surface_alt; color: $text; }
QPushButton#dashEntry {
    text-align: left; background: transparent; border: 1px solid transparent;
    border-radius: 8px; padding: 7px 9px; color: $text; font-weight: 500;
}
QPushButton#dashEntry:hover { background: $surface_alt; }
QPushButton#dashItem {
    text-align: left; background: transparent; border: 1px solid transparent;
    border-radius: 8px; padding: 5px 9px; color: $text_muted; font-weight: 500;
}
QPushButton#dashItem:hover { background: $surface_alt; color: $text; }
QPushButton#dashItem[overdue="true"] { color: $danger; font-weight: 600; }
QLabel#overdue { color: $danger; font-weight: 700; }

/* ------------------------------------------------------------------ */
/* dialog composition: header + grouped form cards + footer            */
/* Shared by the export, migration and options dialogs so every        */
/* decision surface reads the same way.                                */
QLabel#dialogTitle { font-size: ${pt_dialog}pt; font-weight: 700; color: $text; }
QLabel#dialogSubtitle { color: $text_muted; font-size: ${pt_small}pt; }
QFrame#formCard {
    background: $surface; border: 1px solid $border; border-radius: 12px;
}
QLabel#formCardTitle {
    color: $text_muted; font-size: ${pt_small}pt; font-weight: 700;
}
QFrame#dialogFooter { background: transparent; border-top: 1px solid $border; }
QLabel[mono="true"] { font-family: "Cascadia Code", "Consolas", monospace; }

/* segmented control (scope pickers) */
QFrame#segmented {
    background: $surface_alt; border: 1px solid $border; border-radius: 10px;
}
QPushButton#segment {
    background: transparent; border: 1px solid transparent; border-radius: 8px;
    color: $text_muted; padding: 6px 12px; font-weight: 600;
}
QPushButton#segment:hover { background: $elevated; color: $text; }
QPushButton#segment:checked {
    background: $surface; color: $text; border: 1px solid $border_strong;
}
QPushButton#segment:disabled { color: $text_faint; }

/* choice tiles (format / scope / import mode) */
QPushButton#formatTile {
    text-align: left; background: $field; color: $text;
    border: 1px solid $border; border-radius: 10px;
    padding: 10px 12px; font-weight: 600;
}
QPushButton#formatTile:hover { background: $elevated; border: 1px solid $border_strong; }
QPushButton#formatTile:checked { background: $selection; border: 1px solid $accent; }
QPushButton#formatTile:disabled { background: $surface_alt; color: $text_faint; }
QLabel#tileHint { color: $text_muted; font-size: ${pt_small}pt; }
QLabel#tileHint[muted="true"] { color: $text_faint; }

/* note card — states an outcome before the user commits */
QFrame#noteCard {
    background: $surface_alt; border: 1px solid $border; border-radius: 10px;
}
QFrame#noteCard[level="ok"] { background: $ok_bg; border: 1px solid $ok_fg; }
QFrame#noteCard[level="warn"] { background: $warn_bg; border: 1px solid $warn_fg; }
QFrame#noteCard[level="info"] { background: $info_bg; border: 1px solid $info_fg; }
QLabel#noteText { color: $text; }
QFrame#noteCard[level="ok"] > QLabel#noteText { color: $ok_fg; }
QFrame#noteCard[level="warn"] > QLabel#noteText { color: $warn_fg; }
QFrame#noteCard[level="info"] > QLabel#noteText { color: $info_fg; }

/* per-filter reset affordance */
QToolButton#filterReset {
    background: transparent; border: none; color: $text_faint;
    padding: 0 4px; border-radius: 6px; font-weight: 700;
}
QToolButton#filterReset:hover { background: $surface_alt; color: $text; }

/* summary line under a scope picker */
QLabel#scopeSummary { color: $text_muted; font-size: ${pt_small}pt; }
QLabel#scopeSummary[level="warn"] { color: $warn_fg; font-weight: 600; }

/* trees (migration picker).                                           */
/* Must come AFTER the QAbstractScrollArea rule above: QTreeWidget is  */
/* an QAbstractScrollArea, equal selector weight means last one wins,  */
/* and a transparent viewport renders as an unpainted black box.       */
QTreeWidget, QTreeView {
    background: $field; color: $text;
    border: 1px solid $border; border-radius: 8px; outline: 0;
}
QTreeWidget::viewport, QTreeView::viewport { background: $field; }
QTreeWidget::item, QTreeView::item {
    color: $text; padding: 5px 4px; border-radius: 6px;
}
QTreeWidget::item:hover, QTreeView::item:hover { background: $surface_alt; }
QTreeWidget::item:selected, QTreeView::item:selected { background: $selection; color: $text; }
QTreeWidget::indicator, QTreeView::indicator {
    width: 15px; height: 15px; border: 1px solid $border_strong;
    border-radius: 4px; background: $field;
}
QTreeWidget::indicator:hover, QTreeView::indicator:hover { border: 1px solid $accent; }
QTreeWidget::indicator:checked, QTreeView::indicator:checked {
    background: $accent; border: 1px solid $accent; image: url($check);
}
QTreeWidget::indicator:indeterminate, QTreeView::indicator:indeterminate {
    background: $selection; border: 1px solid $accent;
}
"""
)


def stylesheet(theme: str, base_pt: int = 10) -> str:
    """Build the QSS for a theme scaled around the configured font size.

    All type sizes derive from ``base_pt`` so the font-size setting actually
    takes effect (a fixed px font on QWidget would override QFont).
    """
    base_pt = max(8, min(22, int(base_pt or 10)))
    values = dict(tokens(theme))
    values.update(runtime_assets(theme))
    values.update(
        {
            "pt_base": str(base_pt),
            "pt_small": str(_small_pt(base_pt)),
            "pt_entry": str(base_pt + 1),
            "pt_header": str(base_pt + 1),
            "pt_brand": str(base_pt + 2),
            "pt_month": str(base_pt + 4),
            "pt_display": str(base_pt + 7),
            "pt_title": str(base_pt + 6),
            "pt_dialog": str(base_pt + 4),
        }
    )
    return _QSS.substitute(values)
