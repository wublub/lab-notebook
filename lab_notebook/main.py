from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import sys
import tempfile
import traceback
from dataclasses import replace as dataclass_replace
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QMimeData, QObject, QDate, QThread, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QDrag,
    QFont,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPixmap,
    QPixmapCache,
    QShortcut,
    QTextDocument,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QDoubleSpinBox,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QKeySequenceEdit,
    QToolButton,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .ai_client import AISettings, generate_lab_draft
from .appicon import app_icon
from .config import ConfigManager
from .diagnostics import export_diagnostic_zip
from .attachment_render import (
    attachment_page_count,
    is_excel_ref,
    is_image_like,
    is_pdf_ref,
    is_presentable_document_ref,
    is_word_ref,
    office_converter_status,
    presentation_label,
    render_attachment_preview,
)
from .export_options import (
    EXPORT_A4_IMAGE_WIDTH_PX,
    ExportOptions,
    attachment_base_name,
    attachment_display_name,
    fit_image_row_widths,
)
from .i18n import Translator
from .icons import icon as themed_icon
from .markdown_export import (
    export_all_projects_markdown,
    export_project_markdown,
    export_record_markdown,
    sanitize_filename,
)
from .labpkg import (
    export_labpkg,
    import_labpkg_as_copy,
    inspect_labpkg,
    merge_labpkg_append,
)
from .markdown_utils import html_to_markdown_source, markdown_contains_table, set_markdown_document
from .report_export import (
    export_all_projects_docx,
    export_all_projects_pdf,
    export_project_docx,
    export_project_pdf,
    export_record_docx,
    export_record_pdf,
    render_record_html,
)
from .startup import is_startup_enabled, set_startup_enabled
from .templates import DEFAULT_TEMPLATE_ID, iter_templates, set_custom_templates
from .theme import badge_style, build_palette, chip_style, stylesheet, tokens, warn_chip_style
from .storage import (
    DataDirLockError,
    LabStorage,
    content_json,
    new_id,
    parse_tags,
    tags_to_text,
)


STATUS_VALUES = ["draft", "active", "review", "confirmed", "problem"]
BLOCK_TYPES = ["text"]
DEFAULT_SHORTCUTS = {
    "new_project": "Ctrl+Shift+N",
    "new_record": "Ctrl+N",
    "quick_capture": "Ctrl+Shift+Q",
    "settings": "Ctrl+,",
    "save": "Ctrl+S",
    "search": "Ctrl+F",
    "global_search": "Ctrl+Shift+F",
    "export": "Ctrl+E",
    "add_text_block": "Ctrl+/",
    "undo_delete_block": "Ctrl+Shift+Z",
    "toggle_all_blocks": "Ctrl+Shift+L",
}
SHORTCUT_LABELS = {key: key for key in DEFAULT_SHORTCUTS}
ATTACHMENT_REF_MIME = "application/x-labnotebook-attachment-ref"
RECORD_ID_MIME = "application/x-labnotebook-record-id"

_EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class ExistingInstanceActivated(RuntimeError):
    pass


def month_label(language: str, ym: str) -> str:
    if not ym or len(ym) < 7:
        return ym or ""
    year = ym[:4]
    try:
        month = int(ym[5:7])
    except ValueError:
        return ym
    if language == "en" and 1 <= month <= 12:
        return f"{_EN_MONTHS[month - 1]} {year}"
    return f"{year}年{month}月"


def record_tags(record: Any) -> list[str]:
    """Tags of a record row as a clean list of strings."""
    try:
        value = json.loads(record["tags_json"] or "[]")
    except (json.JSONDecodeError, TypeError):
        return []
    return [str(tag).strip() for tag in value if str(tag).strip()]


def resolve_theme(config: ConfigManager) -> str:
    value = config.config.get("theme", "dark")
    if value == "system":
        return system_theme()
    return "dark" if value == "dark" else "light"


def system_theme() -> str:
    """Follow the Windows app theme; fall back to light elsewhere."""
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if int(light) else "dark"
        except OSError:
            pass
    return "light"


def base_pt() -> int:
    """Current UI base font size; the QSS type scale derives from it."""
    app = QApplication.instance()
    size = app.font().pointSize() if app else 10
    return max(8, size if size > 0 else 10)


def log_runtime_event(data_dir: Path, message: str) -> None:
    try:
        log_dir = Path(data_dir) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().isoformat(timespec="seconds")
        with (log_dir / "app.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{stamp} pid={os.getpid()} {message}\n")
    except Exception:
        pass


def install_exception_logging(data_dir: Path) -> None:
    def hook(exc_type: type[BaseException], exc_value: BaseException, exc_tb: Any) -> None:
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb)).rstrip()
        log_runtime_event(data_dir, "UNHANDLED_EXCEPTION\n" + details)
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = hook


def discard_widget(widget: QWidget) -> None:
    widget.hide()
    widget.deleteLater()


def _repolish(widget: QWidget) -> None:
    """Re-evaluate QSS attribute selectors after a dynamic property changed.

    Qt caches the resolved stylesheet per widget, so ``setProperty`` alone
    leaves a ``[level="warn"]`` rule unapplied until the widget is re-polished.
    """
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def start_activation_server(data_dir: Path) -> QLocalServer | None:
    name = activation_server_name(data_dir)
    QLocalServer.removeServer(name)
    server = QLocalServer()
    if not server.listen(name):
        log_runtime_event(data_dir, f"activation_server_listen_failed name={name}")
        return None
    log_runtime_event(data_dir, f"activation_server_listening name={name}")
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lab Notebook")
    parser.add_argument("--smoke-test", action="store_true", help="Run non-UI smoke test.")
    parser.add_argument("--ui-smoke-test", action="store_true", help="Launch UI briefly and exit.")
    parser.add_argument("--data-dir", default="", help="Override LabData directory.")
    args = parser.parse_args(argv)

    if args.smoke_test:
        return run_smoke_test(args.data_dir)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    config = ConfigManager(args.data_dir or None)
    translator = Translator(config.config.get("language", "zh"))
    install_exception_logging(config.paths.data_dir)
    log_runtime_event(config.paths.data_dir, f"main_start argv={argv or sys.argv[1:]} frozen={bool(getattr(sys, 'frozen', False))}")
    apply_font(app, config)
    set_custom_templates(config.config.get("custom_templates", []))
    theme = resolve_theme(config)
    app.setPalette(build_palette(theme))
    app.setStyleSheet(stylesheet(theme, base_pt()))

    if config.needs_data_dir_choice():
        QMessageBox.information(None, translator.t("choose_data_dir"), translator.t("data_dir_failed"))
        chosen = QFileDialog.getExistingDirectory(None, translator.t("choose_data_dir"))
        if not chosen:
            return 1
        config.set_data_dir(chosen)

    try:
        storage = open_storage_with_recovery(config, translator)
    except ExistingInstanceActivated:
        return 0
    if storage is None:
        return 3

    activation_server = start_activation_server(config.paths.data_dir)
    window = MainWindow(config, storage, activation_server)
    window.show()
    log_runtime_event(storage.data_dir, f"main_window_shown visible={window.isVisible()} minimized={window.isMinimized()}")
    if args.ui_smoke_test:
        def close_smoke_window() -> None:
            original_size = window.size()
            window.resize(original_size.width() + 96, original_size.height() + 64)
            if window.size() == original_size:
                log_runtime_event(storage.data_dir, "ui_smoke_resize_failed")
                window.force_quit = True
                app.exit(1)
                return
            text_widgets = [
                widget
                for widget in window.block_widgets
                if getattr(widget, "effective_block_type", "") == "text" and hasattr(widget, "markdown_tabs")
            ]
            if text_widgets and any(widget.markdown_tabs.currentWidget() is not widget.markdown_preview for widget in text_widgets):
                log_runtime_event(storage.data_dir, "ui_smoke_markdown_preview_default_failed")
                window.force_quit = True
                app.exit(1)
                return
            if text_widgets:
                find_widget = text_widgets[0]
                find_widget.open_block_find()
                find_widget.find_input.setText("Second")
                if not find_widget.find_in_block():
                    log_runtime_event(storage.data_dir, "ui_smoke_block_find_failed")
                    window.force_quit = True
                    app.exit(1)
                    return
            converted = html_to_markdown_source("<table><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></table>")
            if "| --- | --- |" not in converted or not markdown_contains_table(converted):
                log_runtime_event(storage.data_dir, "ui_smoke_html_table_paste_failed")
                window.force_quit = True
                app.exit(1)
                return
            window.force_quit = True
            window.close()

        QTimer.singleShot(1200, close_smoke_window)
    code = app.exec()
    log_runtime_event(storage.data_dir, f"app_exec_returned code={code}")
    storage.close()
    return code


def open_storage_with_recovery(config: ConfigManager, translator: Translator) -> LabStorage | None:
    reclaimed_stale_lock = False
    while True:
        storage = LabStorage(config.paths.data_dir)
        try:
            storage.open()
            storage.create_daily_backup_if_needed()
            return storage
        except DataDirLockError:
            # Another process holds the data-dir lock. Only defer to it if it is a
            # live, responsive instance we can actually bring to the front.
            if request_existing_instance_activation(config.paths.data_dir):
                raise ExistingInstanceActivated()
            # Nobody answered: the lock is stale (the previous instance crashed or was
            # killed, possibly with its PID since reused by another process). Reclaim it
            # once and retry, so the app does not silently flash-and-exit on every launch.
            if not reclaimed_stale_lock:
                reclaimed_stale_lock = True
                storage.force_unlock()
                continue
            raise ExistingInstanceActivated()
        except Exception as exc:
            answer = QMessageBox.question(
                None,
                translator.t("data_dir_failed"),
                f"{exc}\n\n{translator.t('choose_data_dir')}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
            chosen = QFileDialog.getExistingDirectory(None, translator.t("choose_data_dir"))
            if not chosen:
                return None
            config.set_data_dir(chosen)


def activation_server_name(data_dir: Path) -> str:
    key = str(Path(data_dir).resolve()).lower().encode("utf-8", errors="ignore")
    return "LabNotebook-" + hashlib.sha256(key).hexdigest()[:32]


def request_existing_instance_activation(data_dir: Path, attempts: int = 20, timeout_ms: int = 500) -> bool:
    """Ask an already-running instance (if any) to show itself.

    Returns True only if a live instance actually accepted the connection. Retries a
    few times so a briefly-busy instance is not mistaken for a dead one (which would
    otherwise cause its lock to be wrongly reclaimed)."""
    name = activation_server_name(data_dir)
    for _ in range(attempts):
        socket = QLocalSocket()
        socket.connectToServer(name)
        if socket.waitForConnected(timeout_ms):
            socket.write(b"show\n")
            socket.flush()
            socket.waitForBytesWritten(timeout_ms)
            socket.disconnectFromServer()
            socket.close()
            return True
        socket.abort()
    return False


def dropped_file_paths(mime_data: Any) -> list[str]:
    paths: list[str] = []
    if not mime_data or not mime_data.hasUrls():
        return paths
    for url in mime_data.urls():
        if not url.isLocalFile():
            continue
        path = Path(url.toLocalFile())
        if path.is_file():
            paths.append(str(path))
    return paths


def rows_to_plain_text(rows: Any) -> str:
    if not isinstance(rows, list):
        return ""
    lines: list[str] = []
    for row in rows:
        if isinstance(row, list):
            lines.append("\t".join(str(cell) for cell in row))
        else:
            lines.append(str(row))
    return "\n".join(lines)


def block_plain_text(block_type: str, content: dict[str, Any]) -> str:
    text = content.get("text")
    if isinstance(text, str):
        return text
    if block_type == "table":
        return rows_to_plain_text(content.get("rows"))
    return ""


def markdown_heading_positions(markdown: str) -> list[tuple[str, int]]:
    headings: list[tuple[str, int]] = []
    offset = 0
    in_fence = False
    fence_marker = ""
    for raw_line in markdown.splitlines(True):
        line = raw_line.rstrip("\r\n")
        stripped = line.lstrip()
        marker = ""
        if stripped.startswith("```"):
            marker = "```"
        elif stripped.startswith("~~~"):
            marker = "~~~"
        if marker:
            if in_fence and marker == fence_marker:
                in_fence = False
                fence_marker = ""
            elif not in_fence:
                in_fence = True
                fence_marker = marker
            offset += len(raw_line)
            continue
        if not in_fence and stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            if 1 <= level <= 6 and len(stripped) > level and stripped[level].isspace():
                title = stripped[level:].strip().strip("#").strip()
                if title:
                    headings.append((f"{'  ' * (level - 1)}{title}", offset))
        offset += len(raw_line)
    return headings


def record_drag_payload(mime_data: Any) -> dict[str, str] | None:
    if not mime_data or not mime_data.hasFormat(RECORD_ID_MIME):
        return None
    try:
        payload = json.loads(bytes(mime_data.data(RECORD_ID_MIME)).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    record_id = str(payload.get("record_id") or "").strip()
    source_project_id = str(payload.get("source_project_id") or "").strip()
    if not record_id:
        return None
    return {"record_id": record_id, "source_project_id": source_project_id}


def apply_font(app: QApplication, config: ConfigManager) -> None:
    # Default to a CJK-capable family so Chinese text never falls back to
    # Segoe UI glyph mixing; the QSS no longer pins any font itself.
    family = config.config.get("font_family") or "Microsoft YaHei UI"
    try:
        size = int(config.config.get("font_size") or 10)
    except (TypeError, ValueError):
        size = 10
    size = max(8, min(22, size))
    app.setFont(QFont(family, size))


class ElidedButton(QPushButton):
    """A flat row button that elides its text instead of widening the layout."""

    def __init__(self, full_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = full_text
        self.setToolTip(full_text)
        # Ignored: the layout never reads the text-dependent size hint, so a
        # long Chinese title cannot force the page into horizontal scrolling.
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        width = max(0, self.width() - 24)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, width))


class ProjectListWidget(QListWidget):
    recordDropped = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setDropIndicatorShown(True)

    def dragEnterEvent(self, event: Any) -> None:
        if record_drag_payload(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: Any) -> None:
        payload = record_drag_payload(event.mimeData())
        item = self.itemAt(event.position().toPoint()) if payload else None
        if payload and item and item.data(Qt.UserRole) != payload.get("source_project_id"):
            event.acceptProposedAction()
            return
        if payload:
            event.ignore()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: Any) -> None:
        payload = record_drag_payload(event.mimeData())
        item = self.itemAt(event.position().toPoint()) if payload else None
        if payload and item:
            target_project_id = str(item.data(Qt.UserRole) or "")
            if target_project_id and target_project_id != payload.get("source_project_id"):
                self.recordDropped.emit(payload["record_id"], target_project_id)
                event.acceptProposedAction()
                return
        if payload:
            event.ignore()
            return
        super().dropEvent(event)


def run_smoke_test(data_dir: str) -> int:
    root = Path(data_dir) if data_dir else Path(tempfile.mkdtemp(prefix="LabNotebookSmoke-"))
    storage = LabStorage(root)
    storage.open()
    try:
        project_id = storage.create_project("Smoke Project")
        record_id = storage.create_record(project_id, "Smoke Record")
        blocks = storage.list_blocks(record_id)
        text_block = next(block for block in blocks if block["type"] == "text")
        storage.update_block(
            text_block["id"],
            text_block["title"],
            {"text": "Smoke **text**\nSecond line\n| Col | Value |\n| --- | --- |\n| A | 1 |\n\n- item"},
            False,
        )
        todo_id = storage.create_calendar_todo("Check smoke", QDate.currentDate().toString("yyyy-MM-dd"), "normal", "ok")
        storage.set_calendar_todo_done(todo_id, True)
        source = root / "temp" / "smoke.txt"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("attachment", encoding="utf-8")
        result = storage.add_attachment(record_id, text_block["id"], source, "Smoke Attachment")
        storage.update_attachment_caption(result.ref_id, "Smoke Attachment")
        image_source = root / "temp" / "gel-image.png"
        smoke_image = QImage(2, 2, QImage.Format_RGB32)
        smoke_image.fill(QColor("#2f80ed"))
        if not smoke_image.save(str(image_source), "PNG"):
            raise RuntimeError("Smoke image fixture failed")
        image_result = storage.add_attachment(record_id, text_block["id"], image_source)
        exported = export_record_markdown(storage, record_id)
        if not exported.exists():
            raise RuntimeError("Markdown export failed")
        image_export = export_record_markdown(
            storage,
            record_id,
            output_path=root / "exports" / "markdown" / "smoke-images.md",
            options=ExportOptions(image_width_px=360, images_per_row=2),
        )
        image_export_text = image_export.read_text(encoding="utf-8")
        if "width=\"360\"" not in image_export_text or "图 1. gel-image.png" not in image_export_text:
            raise RuntimeError("Image export options failed")
        html_preview = render_record_html(storage, record_id)
        if (
            "**text**" in html_preview
            or "font-weight" not in html_preview
            or "Second line" not in html_preview
            or "<table" not in html_preview
        ):
            raise RuntimeError("Markdown rendering failed")
        storage.create_basic_backup("manual")
        print(f"SMOKE_OK data_dir={root} markdown={exported}")
        return 0
    finally:
        storage.close()


class MainWindow(QMainWindow):
    def __init__(self, config: ConfigManager, storage: LabStorage, activation_server: QLocalServer | None = None) -> None:
        super().__init__()
        self.config = config
        self.storage = storage
        self.tr = Translator(config.config.get("language", "zh"))
        set_custom_templates(config.config.get("custom_templates", []))
        self.current_project_id = ""
        self.current_record_id = ""
        self.block_widgets: list[BlockWidget] = []
        self.entry_cards: list[EntryCard] = []
        self.block_tools: list[QWidget] = []
        self.dirty = False
        self.tray: QSystemTrayIcon | None = None
        self.ai_thread: QThread | None = None
        self.force_quit = False
        self.action_by_key: dict[str, QAction] = {}
        self.shortcut_objects: list[QShortcut] = []
        self.activation_server: QLocalServer | None = activation_server
        self._saving = False
        self._save_failed = False
        self._restoring_selection = False
        self._current_status = "draft"
        self._icon_widgets: list[tuple[QWidget, str]] = []

        self.save_timer = self.startTimer(1000)
        self.reminder_timer = self.startTimer(60000)
        self.setWindowTitle(f"{self.tr.t('app_title')} {__version__}")
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        size = self.config.config.get("window_size") or [1320, 860]
        try:
            self.resize(int(size[0]), int(size[1]))
        except (TypeError, ValueError, IndexError):
            self.resize(1320, 860)
        self.setMinimumSize(760, 520)
        self.statusBar().setSizeGripEnabled(True)
        self.setWindowIcon(app_icon())
        self.build_ui()
        self.apply_theme()
        self.refresh_projects()
        self.refresh_dashboard()
        self.show_home()
        self.restore_last_selection()
        self.create_shortcuts()
        self.setup_tray()
        if self.config.config.get("window_maximized"):
            self.showMaximized()
        if self.activation_server:
            self.activation_server.setParent(self)
            self.activation_server.newConnection.connect(self.handle_activation_request)
        else:
            self.setup_activation_server()
        QTimer.singleShot(1500, self.check_reminders)

    # --- lifecycle -------------------------------------------------------

    def closeEvent(self, event: Any) -> None:
        log_runtime_event(
            self.storage.data_dir,
            f"close_event force_quit={self.force_quit} tray_visible={bool(self.tray and self.tray.isVisible())} "
            f"visible={self.isVisible()} minimized={self.isMinimized()}",
        )
        self.save_current_record()
        if self.dirty:
            # The save failed; do not let the close (or hide-to-tray) silently
            # discard whatever the user typed since the last successful save.
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(self.tr.t("save_error"))
            box.setText(self.tr.t("save_failed_close"))
            retry = box.addButton(self.tr.t("retry_save"), QMessageBox.AcceptRole)
            discard = box.addButton(self.tr.t("discard_close"), QMessageBox.DestructiveRole)
            box.addButton(self.tr.t("cancel"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is retry:
                self.save_current_record()
                if self.dirty:
                    event.ignore()
                    return
            elif box.clickedButton() is not discard:
                event.ignore()
                return
        self.config.config["window_maximized"] = self.isMaximized()
        if not self.isMaximized():
            self.config.config["window_size"] = [self.width(), self.height()]
        self.config.config["last_project_id"] = self.current_project_id
        self.config.config["last_record_id"] = self.current_record_id
        self.config.save()
        close_to_tray = self.config.config.get("close_to_tray", True)
        if self.tray and self.tray.isVisible() and not self.force_quit and close_to_tray:
            if not self.config.config.get("tray_notice_shown"):
                self.tray.showMessage(
                    self.tr.t("app_title"),
                    self.tr.t("tray_hide_notice"),
                    QSystemTrayIcon.MessageIcon.Information,
                    5000,
                )
                self.config.config["tray_notice_shown"] = True
                self.config.save()
            self.hide()
            event.ignore()
            return
        # Actually quitting: tear down the tray icon, activation server and any
        # running worker thread so the process exits cleanly.
        if self.tray:
            self.tray.hide()
        if self.activation_server:
            self.activation_server.close()
            self.activation_server = None
        self._stop_ai_thread()
        super().closeEvent(event)

    def timerEvent(self, event: Any) -> None:
        if event.timerId() == self.save_timer and self.dirty:
            self.save_current_record(quiet=True)
        elif event.timerId() == self.reminder_timer:
            # The app lives in the tray for weeks; without this, daily backups
            # would only ever run at process start.
            try:
                self.storage.create_daily_backup_if_needed()
            except Exception:
                log_runtime_event(self.storage.data_dir, "daily_backup_failed")
            self.check_reminders()

    def current_theme(self) -> str:
        return resolve_theme(self.config)

    # --- UI construction -------------------------------------------------

    def build_ui(self) -> None:
        self.build_window_actions()
        self._icon_widgets = []
        central = QSplitter(Qt.Horizontal)
        central.setObjectName("workspace")
        central.addWidget(self.build_sidebar())

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self.build_header())
        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_dashboard())
        self.stack.addWidget(self.build_todo_page())
        self.stack.addWidget(self.build_workspace())
        self.stack.addWidget(self.build_review_page())
        right_layout.addWidget(self.stack, 1)
        central.addWidget(right)
        central.setStretchFactor(0, 0)
        central.setStretchFactor(1, 1)
        central.setCollapsible(0, False)
        central.setCollapsible(1, False)
        central.setSizes([252, 1060])

        self.setCentralWidget(central)
        self.statusBar().showMessage(self.tr.t("save_ready"))

    def _icon(self, widget: Any, name: str) -> None:
        """Set a theme-tinted icon now and remember it for theme switches."""
        color = tokens(self.current_theme())["text_muted"]
        widget.setIcon(themed_icon(name, color))
        self._icon_widgets.append((widget, name))

    def _retint_icons(self) -> None:
        color = tokens(self.current_theme())["text_muted"]
        alive: list[tuple[QWidget, str]] = []
        for widget, name in self._icon_widgets:
            try:
                widget.setIcon(themed_icon(name, color))
                alive.append((widget, name))
            except RuntimeError:
                continue  # widget already destroyed
        self._icon_widgets = alive

    def build_window_actions(self) -> None:
        for action in self.action_by_key.values():
            self.removeAction(action)
            action.deleteLater()
        self.action_by_key = {}
        for key, callback in [
            ("new_project", self.new_project),
            ("new_record", self.new_record),
            ("quick_capture", self.quick_capture),
            ("settings", self.open_settings),
            ("export", self.open_export_dialog),
        ]:
            action = self.make_action(self.tr.t(key), callback, self.shortcut(key), key)
            self.addAction(action)

    def make_action(self, text: str, callback: Any, shortcut: str = "", action_key: str = "") -> QAction:
        action = QAction(text, self)
        action.triggered.connect(callback)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if action_key:
            self.action_by_key[action_key] = action
        return action

    def shortcut(self, key: str) -> str:
        shortcuts = self.config.config.get("shortcuts") or {}
        return str(shortcuts.get(key) or DEFAULT_SHORTCUTS.get(key, ""))

    def build_sidebar(self) -> QWidget:
        pane = QWidget()
        pane.setObjectName("sidebar")
        pane.setMinimumWidth(208)
        pane.setMaximumWidth(360)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(14, 16, 14, 14)
        layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        brand_icon = QLabel()
        brand_icon.setPixmap(app_icon().pixmap(22, 22))
        brand = QLabel(self.tr.t("app_title"))
        brand.setObjectName("brand")
        brand_row.addWidget(brand_icon)
        brand_row.addWidget(brand, 1)
        layout.addLayout(brand_row)

        self.home_btn = QPushButton(self.tr.t("home"))
        self.home_btn.setObjectName("navItem")
        self.home_btn.setCheckable(True)
        self.home_btn.clicked.connect(self.show_home)
        self._icon(self.home_btn, "home")
        layout.addWidget(self.home_btn)

        self.review_btn = QPushButton(self.tr.t("review"))
        self.review_btn.setObjectName("navItem")
        self.review_btn.setCheckable(True)
        self.review_btn.clicked.connect(self.show_review)
        self._icon(self.review_btn, "flag")
        badge_row = QHBoxLayout(self.review_btn)
        badge_row.setContentsMargins(0, 0, 10, 0)
        badge_row.addStretch(1)
        self.review_badge = QLabel("")
        self.review_badge.setObjectName("navBadge")
        self.review_badge.setVisible(False)
        badge_row.addWidget(self.review_badge)
        layout.addWidget(self.review_btn)

        self.todo_btn = QPushButton(self.tr.t("todos"))
        self.todo_btn.setObjectName("navItem")
        self.todo_btn.setCheckable(True)
        self.todo_btn.clicked.connect(self.show_todos)
        self._icon(self.todo_btn, "check-square")
        layout.addWidget(self.todo_btn)

        section = QLabel(self.tr.t("projects").upper())
        section.setObjectName("sectionTitle")
        layout.addWidget(section)

        self.project_search = QLineEdit()
        self.project_search.setObjectName("searchEdit")
        self.project_search.setPlaceholderText(self.tr.t("search"))
        self.project_search.textChanged.connect(self.refresh_projects)
        layout.addWidget(self.project_search)

        self.project_list = ProjectListWidget()
        self.project_list.currentItemChanged.connect(self.project_selected)
        self.project_list.itemClicked.connect(lambda _item: self.show_workspace())
        self.project_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.project_list.customContextMenuRequested.connect(self.project_context_menu)
        self.project_list.recordDropped.connect(self.move_record_to_project)
        self.project_list.setToolTip(self.tr.t("drop_record_to_project_hint"))
        layout.addWidget(self.project_list, 1)

        add = QPushButton(self.tr.t("new_project"))
        add.setObjectName("sidebarAction")
        add.clicked.connect(self.new_project)
        self._icon(add, "plus")
        layout.addWidget(add)

        line = QFrame()
        line.setObjectName("hline")
        line.setFixedHeight(1)
        layout.addWidget(line)

        bottom = QHBoxLayout()
        self.theme_btn = QToolButton()
        self.theme_btn.setToolTip(self.tr.t("toggle_theme"))
        self.theme_btn.clicked.connect(self.toggle_theme)
        settings_btn = QToolButton()
        settings_btn.setToolTip(self.tr.t("settings"))
        settings_btn.clicked.connect(self.open_settings)
        self._icon(settings_btn, "gear")
        version = QLabel(__version__)
        version.setObjectName("faint")
        bottom.addWidget(self.theme_btn)
        bottom.addWidget(settings_btn)
        bottom.addStretch(1)
        bottom.addWidget(version)
        layout.addLayout(bottom)
        self.update_theme_button()
        return pane

    def project_context_menu(self, pos: Any) -> None:
        item = self.project_list.itemAt(pos)
        if not item:
            return
        project_id = item.data(Qt.UserRole)
        menu = QMenu(self)
        menu.addAction(self.tr.t("rename_project"), lambda: self.rename_project(project_id))
        menu.addSeparator()
        menu.addAction(self.tr.t("delete_project"), lambda: self.delete_project(project_id))
        menu.exec(self.project_list.mapToGlobal(pos))

    def rename_project(self, project_id: str) -> None:
        row = self.storage.db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            return
        name, ok = QInputDialog.getText(self, self.tr.t("rename_project"), self.tr.t("title"), text=row["name"])
        if ok and name.strip():
            self.storage.update_project(project_id, name.strip(), json.loads(row["tags_json"] or "[]"))
            self.refresh_projects()
            if project_id == self.current_project_id:
                self.show_workspace()

    def build_header(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("header")
        bar.setFixedHeight(56)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(22, 8, 16, 8)
        layout.setSpacing(8)
        self.header_title = QLabel(self.tr.t("overview"))
        self.header_title.setObjectName("headerTitle")
        layout.addWidget(self.header_title)
        layout.addStretch(1)

        new_entry = QPushButton(self.tr.t("new_record"))
        new_entry.setObjectName("primary")
        new_entry.setFixedHeight(34)
        new_entry.clicked.connect(self.new_record)
        new_entry.setIcon(themed_icon("plus", tokens(self.current_theme())["accent_fg"]))
        export_btn = QPushButton(self.tr.t("export"))
        export_btn.setObjectName("ghost")
        export_btn.setFixedHeight(34)
        export_btn.clicked.connect(self.open_export_dialog)
        more_btn = QToolButton()
        more_btn.setToolTip(self.tr.t("more"))
        more_btn.setFixedHeight(34)
        more_btn.setPopupMode(QToolButton.InstantPopup)
        self._icon(more_btn, "dots")
        menu = QMenu(more_btn)
        menu.addAction(self.tr.t("global_search"), self.open_global_search)
        menu.addAction(self.tr.t("quick_capture"), self.quick_capture)
        menu.addSeparator()
        menu.addAction(self.tr.t("samples"), self.open_samples)
        menu.addAction(self.tr.t("resources"), self.open_resources)
        menu.addAction(self.tr.t("manage_templates"), self.open_template_manager)
        menu.addSeparator()
        menu.addAction(self.tr.t("recently_deleted"), self.open_recently_deleted)
        menu.addAction(self.tr.t("backup_now"), self.backup_now)
        menu.addAction(self.tr.t("restore_backup"), self.restore_backup)
        menu.addSeparator()
        menu.addAction(self.tr.t("export_data_package"), self.export_package)
        menu.addAction(self.tr.t("import_package"), self.import_package)
        menu.addAction(self.tr.t("diagnostics"), self.export_diagnostics)
        more_btn.setMenu(menu)
        layout.addWidget(new_entry)
        layout.addWidget(export_btn)
        layout.addWidget(more_btn)
        return bar

    def build_dashboard(self) -> QWidget:
        page = QWidget()
        page.setObjectName("dashboard")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("dashScrollHost")
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("dashScrollHost")
        v = QVBoxLayout(host)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(14)

        self.dash_title = QLabel(self.tr.t("overview"))
        self.dash_title.setObjectName("display")
        v.addWidget(self.dash_title)
        self.dash_date = QLabel("")
        self.dash_date.setObjectName("faint")
        v.addWidget(self.dash_date)

        today_btn = QPushButton(self.tr.t("new_today"))
        today_btn.setObjectName("primary")
        today_btn.setMinimumHeight(42)
        today_btn.clicked.connect(self.new_today)
        today_btn.setIcon(themed_icon("plus", tokens(self.current_theme())["accent_fg"]))
        row = QHBoxLayout()
        row.addWidget(today_btn)
        row.addStretch(1)
        v.addLayout(row)

        grid = QGridLayout()
        grid.setSpacing(16)
        self.card_today, self.card_today_body = self._make_card(self.tr.t("today_entries"))
        self.card_recent, self.card_recent_body = self._make_card(self.tr.t("recent_entries"))
        self.card_due, self.card_due_body = self._make_card(self.tr.t("due_todos_title"))
        self.card_expiring, self.card_expiring_body = self._make_card(self.tr.t("expiring_title"))
        grid.addWidget(self.card_today, 0, 0)
        grid.addWidget(self.card_recent, 0, 1)
        grid.addWidget(self.card_due, 1, 0)
        grid.addWidget(self.card_expiring, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        v.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll)
        return page

    def _make_card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        label = QLabel(title)
        label.setObjectName("cardTitle")
        lay.addWidget(label)
        body = QVBoxLayout()
        body.setSpacing(2)
        lay.addLayout(body)
        lay.addStretch(1)
        return card, body

    def build_todo_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("dashboard")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("dashScrollHost")
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("dashScrollHost")
        v = QVBoxLayout(host)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(12)

        title_row = QHBoxLayout()
        title = QLabel(self.tr.t("todo_calendar"))
        title.setObjectName("display")
        title_row.addWidget(title)
        title_row.addStretch(1)
        add_btn = QPushButton(self.tr.t("add_todo"))
        add_btn.setObjectName("primary")
        add_btn.setIcon(themed_icon("plus", tokens(self.current_theme())["accent_fg"]))
        add_btn.clicked.connect(self.add_calendar_todo)
        export_btn = QPushButton(self.tr.t("export_todos"))
        export_btn.setObjectName("ghost")
        export_btn.clicked.connect(self.export_calendar_todos)
        title_row.addWidget(add_btn)
        title_row.addWidget(export_btn)
        v.addLayout(title_row)

        calendar_card = QFrame()
        calendar_card.setObjectName("calendarCard")
        calendar_layout = QVBoxLayout(calendar_card)
        calendar_layout.setContentsMargins(14, 12, 14, 14)
        calendar_layout.setSpacing(10)
        calendar_header = QHBoxLayout()
        calendar_header.setSpacing(6)
        self.todo_month_label = QLabel("")
        self.todo_month_label.setObjectName("calendarMonth")
        prev_btn = QToolButton()
        prev_btn.setToolTip(self.tr.t("previous_month"))
        prev_btn.clicked.connect(lambda: self.shift_todo_month(-1))
        self._icon(prev_btn, "chevron-left")
        next_btn = QToolButton()
        next_btn.setToolTip(self.tr.t("next_month"))
        next_btn.clicked.connect(lambda: self.shift_todo_month(1))
        self._icon(next_btn, "chevron-right")
        today_nav = QPushButton(self.tr.t("today"))
        today_nav.setObjectName("ghost")
        today_nav.clicked.connect(self.go_today_todos)
        calendar_header.addWidget(prev_btn)
        calendar_header.addWidget(next_btn)
        calendar_header.addWidget(today_nav)
        calendar_header.addStretch(1)
        calendar_header.addWidget(self.todo_month_label)
        calendar_layout.addLayout(calendar_header)
        self.todo_calendar = TodoMonthView(self.tr, self.current_theme(), self)
        self.todo_calendar.dateSelected.connect(self.on_todo_date_selected)
        self.todo_calendar.addRequested.connect(self.add_calendar_todo)
        calendar_layout.addWidget(self.todo_calendar)
        v.addWidget(calendar_card)

        selected_row = QHBoxLayout()
        self.todo_selected_label = QLabel("")
        self.todo_selected_label.setObjectName("sectionTitle")
        selected_row.addWidget(self.todo_selected_label)
        selected_row.addStretch(1)
        selected_add = QPushButton(self.tr.t("add_todo"))
        selected_add.setObjectName("ghost")
        selected_add.clicked.connect(self.add_calendar_todo)
        self._icon(selected_add, "plus")
        selected_row.addWidget(selected_add)
        v.addLayout(selected_row)

        self.todo_list_host = QWidget()
        self.todo_list_layout = QVBoxLayout(self.todo_list_host)
        self.todo_list_layout.setContentsMargins(0, 0, 0, 0)
        self.todo_list_layout.setSpacing(8)
        v.addWidget(self.todo_list_host)
        v.addStretch(1)

        scroll.setWidget(host)
        outer.addWidget(scroll)
        return page

    def build_review_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("dashboard")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("dashScrollHost")
        scroll.setWidgetResizable(True)
        host = QWidget()
        host.setObjectName("dashScrollHost")
        v = QVBoxLayout(host)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(10)
        title = QLabel(self.tr.t("review_queue"))
        title.setObjectName("display")
        v.addWidget(title)
        self.review_container = QWidget()
        self.review_container.setObjectName("dashScrollHost")
        self.review_layout = QVBoxLayout(self.review_container)
        self.review_layout.setAlignment(Qt.AlignTop)
        self.review_layout.setSpacing(8)
        self.review_layout.setContentsMargins(0, 8, 0, 6)
        v.addWidget(self.review_container)
        v.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll)
        return page

    def build_workspace(self) -> QWidget:
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.build_entry_pane())
        splitter.addWidget(self.build_editor_pane())
        splitter.setSizes([360, 840])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        return splitter

    def build_entry_pane(self) -> QWidget:
        pane = QWidget()
        pane.setObjectName("entryPane")
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(14, 14, 8, 14)
        layout.setSpacing(8)

        self.record_search = QLineEdit()
        self.record_search.setObjectName("searchEdit")
        self.record_search.setPlaceholderText(self.tr.t("search"))
        # Debounce: rebuilding the card list per keystroke lags with an IME.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self.refresh_records)
        self.record_search.textChanged.connect(lambda _text: self._search_timer.start())
        layout.addWidget(self.record_search)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.status_filter = QComboBox()
        self.status_filter.addItem(self.tr.t("all_status"), "")
        for status in STATUS_VALUES:
            self.status_filter.addItem(self.tr.t(status), status)
        self.status_filter.currentIndexChanged.connect(self.refresh_records)
        self.period_filter = QComboBox()
        for label, value in [
            (self.tr.t("any_time"), ""),
            (self.tr.t("last7"), "7"),
            (self.tr.t("last30"), "30"),
            (self.tr.t("this_year"), "year"),
        ]:
            self.period_filter.addItem(label, value)
        self.period_filter.currentIndexChanged.connect(self.refresh_records)
        filters.addWidget(self.status_filter, 1)
        filters.addWidget(self._filter_reset(self.status_filter))
        filters.addWidget(self.period_filter, 1)
        filters.addWidget(self._filter_reset(self.period_filter))
        layout.addLayout(filters)

        filters2 = QHBoxLayout()
        filters2.setSpacing(6)
        self.sort_combo = QComboBox()
        for label, value in [
            (self.tr.t("sort_date"), "date"),
            (self.tr.t("sort_status"), "status"),
            (self.tr.t("sort_entry_no"), "entry_no"),
        ]:
            self.sort_combo.addItem(label, value)
        self.sort_combo.currentIndexChanged.connect(self.refresh_records)
        self.tag_filter = QComboBox()
        self.tag_filter.addItem(self.tr.t("all_tags"), "")
        self.tag_filter.currentIndexChanged.connect(self.refresh_records)
        filters2.addWidget(self.sort_combo, 1)
        filters2.addWidget(self._filter_reset(self.sort_combo))
        filters2.addWidget(self.tag_filter, 1)
        filters2.addWidget(self._filter_reset(self.tag_filter))
        layout.addLayout(filters2)

        count_row = QHBoxLayout()
        count_row.setSpacing(6)
        self.entry_count = QLabel("")
        self.entry_count.setObjectName("faint")
        count_row.addWidget(self.entry_count, 1)
        self.clear_filters_btn = QToolButton()
        self.clear_filters_btn.setToolTip(self.tr.t("clear"))
        self.clear_filters_btn.clicked.connect(self.clear_entry_filters)
        self.clear_filters_btn.setVisible(False)
        self._icon(self.clear_filters_btn, "close")
        count_row.addWidget(self.clear_filters_btn)
        layout.addLayout(count_row)

        self.entry_scroll = QScrollArea()
        self.entry_scroll.setObjectName("entryScrollHost")
        self.entry_scroll.setWidgetResizable(True)
        self.entry_container = QWidget()
        self.entry_container.setObjectName("entryScrollHost")
        self.entry_layout = QVBoxLayout(self.entry_container)
        self.entry_layout.setAlignment(Qt.AlignTop)
        self.entry_layout.setSpacing(8)
        self.entry_layout.setContentsMargins(2, 2, 8, 2)
        self.entry_scroll.setWidget(self.entry_container)
        layout.addWidget(self.entry_scroll, 1)
        return pane

    def build_editor_pane(self) -> QWidget:
        pane = QWidget()
        pane.setObjectName("editorPane")
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(22, 16, 22, 12)
        layout.setSpacing(10)

        self.editor_chrome = QWidget()
        chrome = QVBoxLayout(self.editor_chrome)
        chrome.setContentsMargins(0, 0, 0, 0)
        chrome.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("titleEdit")
        self.title_edit.setPlaceholderText(self.tr.t("title"))
        self.title_edit.textChanged.connect(self.mark_dirty)
        self.entry_no_chip = QLabel("")
        self.entry_no_chip.setObjectName("muted")
        self.status_badge = StatusBadge("")
        self.entry_menu_btn = QToolButton()
        self.entry_menu_btn.setToolTip(self.tr.t("more"))
        self.entry_menu_btn.setPopupMode(QToolButton.InstantPopup)
        self._icon(self.entry_menu_btn, "dots")
        entry_menu = QMenu(self.entry_menu_btn)
        entry_menu.addAction(self.tr.t("sign_review"), lambda: self.set_entry_status("review"))
        entry_menu.addAction(self.tr.t("sign_confirm"), lambda: self.set_entry_status("confirmed"))
        self.unlock_action = entry_menu.addAction(self.tr.t("unlock_edit"), self.unlock_current_record)
        entry_menu.addSeparator()
        entry_menu.addAction(self.tr.t("record_history"), self.show_record_history)
        self.reissue_action = entry_menu.addAction(self.tr.t("reissue_entry_no"), self.reissue_entry_no)
        entry_menu.addSeparator()
        entry_menu.addAction(self.tr.t("export_record"), self.export_record)
        entry_menu.addSeparator()
        entry_menu.addAction(self.tr.t("delete_record"), self.delete_record)
        self.entry_menu_btn.setMenu(entry_menu)
        title_row.addWidget(self.title_edit, 1)
        title_row.addWidget(self.entry_no_chip)
        title_row.addWidget(self.status_badge)
        title_row.addWidget(self.entry_menu_btn)
        chrome.addLayout(title_row)

        self.lock_banner = QFrame()
        self.lock_banner.setObjectName("lockBanner")
        lock_layout = QHBoxLayout(self.lock_banner)
        lock_layout.setContentsMargins(12, 8, 12, 8)
        lock_layout.setSpacing(8)
        lock_text = QLabel(self.tr.t("confirmed_locked"))
        lock_text.setObjectName("lockBannerText")
        lock_text.setWordWrap(True)
        unlock_btn = QPushButton(self.tr.t("unlock_edit"))
        unlock_btn.setObjectName("ghost")
        unlock_btn.clicked.connect(self.unlock_current_record)
        lock_layout.addWidget(lock_text, 1)
        lock_layout.addWidget(unlock_btn)
        self.lock_banner.setVisible(False)
        chrome.addWidget(self.lock_banner)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.status_combo = QComboBox()
        for status in STATUS_VALUES:
            self.status_combo.addItem(self.tr.t(status), status)
        self.status_combo.currentIndexChanged.connect(self.on_status_changed)
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.dateChanged.connect(self.mark_dirty)
        self.recorder_edit = QLineEdit()
        self.recorder_edit.textChanged.connect(self.mark_dirty)
        self.recorder_completer = QCompleter([])
        self.recorder_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.recorder_edit.setCompleter(self.recorder_completer)
        self.reviewer_edit = QLineEdit()
        self.reviewer_edit.textChanged.connect(self.mark_dirty)
        self.reviewer_completer = QCompleter([])
        self.reviewer_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.reviewer_edit.setCompleter(self.reviewer_completer)
        self.tags_edit = QLineEdit()
        self.tags_edit.textChanged.connect(self.mark_dirty)
        self._grid_field(grid, 0, 0, self.tr.t("date"), self.date_edit)
        self._grid_field(grid, 0, 2, self.tr.t("status"), self.status_combo)
        self._grid_field(grid, 1, 0, self.tr.t("recorder"), self.recorder_edit)
        self._grid_field(grid, 1, 2, self.tr.t("reviewer"), self.reviewer_edit)
        self._grid_field(grid, 2, 0, self.tr.t("tags"), self.tags_edit, span=3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        chrome.addLayout(grid)

        line = QFrame()
        line.setObjectName("hline")
        line.setFixedHeight(1)
        chrome.addWidget(line)

        nav_controls = QHBoxLayout()
        nav_controls.setSpacing(8)
        jump_label = QLabel(self.tr.t("content_jump"))
        jump_label.setObjectName("faint")
        self.block_jump_combo = QComboBox()
        self.block_jump_combo.setObjectName("blockJump")
        self.block_jump_combo.activated.connect(self.jump_to_block_from_combo)
        self.toggle_all_blocks_btn = QPushButton(self.tr.t("collapse_all"))
        self.toggle_all_blocks_btn.setObjectName("ghost")
        self.toggle_all_blocks_btn.setToolTip(self.tr.t("toggle_all_blocks_hint").format(shortcut=self.shortcut("toggle_all_blocks")))
        self.toggle_all_blocks_btn.clicked.connect(self.toggle_all_blocks)
        self._icon(self.toggle_all_blocks_btn, "chevron-right")
        nav_controls.addWidget(jump_label)
        nav_controls.addWidget(self.block_jump_combo, 1)
        nav_controls.addWidget(self.toggle_all_blocks_btn)
        chrome.addLayout(nav_controls)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        restore = QPushButton(self.tr.t("restore_block"))
        restore.setObjectName("ghost")
        restore.clicked.connect(self.restore_deleted_block)
        self.ai_button = QPushButton(self.tr.t("ai_draft"))
        self.ai_button.setObjectName("ghost")
        self.ai_button.clicked.connect(self.generate_ai_draft)
        self._icon(self.ai_button, "sparkle")
        self.block_tools = [restore, self.ai_button]
        add_label = QLabel(self.tr.t("add_block"))
        add_label.setObjectName("faint")
        controls.addWidget(add_label)
        for block_type in BLOCK_TYPES:
            button = QPushButton(self.tr.t(block_type))
            button.setObjectName("ghost")
            button.setToolTip(self.tr.t(block_type))
            button.clicked.connect(lambda _checked=False, t=block_type: self.add_block(t))
            self._icon(button, "plus")
            self.block_tools.append(button)
            controls.addWidget(button)
        controls.addWidget(restore)
        controls.addWidget(self.ai_button)
        controls.addStretch(1)
        self.save_label = QLabel(self.tr.t("save_ready"))
        self.save_label.setObjectName("saveState")
        self.save_label.setProperty("state", "saved")
        controls.addWidget(self.save_label)
        chrome.addLayout(controls)

        layout.addWidget(self.editor_chrome)

        # Empty state: shown when no entry is selected.
        self.editor_empty = QWidget()
        empty_layout = QVBoxLayout(self.editor_empty)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(12)
        empty_icon = QLabel()
        empty_icon.setPixmap(app_icon().pixmap(56, 56))
        empty_icon.setAlignment(Qt.AlignCenter)
        self.editor_hint = QLabel(self.tr.t("select_or_create"))
        self.editor_hint.setObjectName("muted")
        self.editor_hint.setAlignment(Qt.AlignCenter)
        empty_new = QPushButton(self.tr.t("new_record"))
        empty_new.setObjectName("primary")
        empty_new.clicked.connect(self.new_record)
        empty_row = QHBoxLayout()
        empty_row.addStretch(1)
        empty_row.addWidget(empty_new)
        empty_row.addStretch(1)
        empty_layout.addStretch(1)
        empty_layout.addWidget(empty_icon)
        empty_layout.addWidget(self.editor_hint)
        empty_layout.addLayout(empty_row)
        empty_layout.addStretch(1)
        layout.addWidget(self.editor_empty, 1)

        self.block_container = QWidget()
        self.block_container.setObjectName("editorScrollHost")
        self.block_layout = QVBoxLayout(self.block_container)
        self.block_layout.setAlignment(Qt.AlignTop)
        self.block_layout.setSpacing(10)
        self.block_layout.setContentsMargins(0, 4, 8, 4)
        self.block_scroll = QScrollArea()
        self.block_scroll.setObjectName("editorScrollHost")
        self.block_scroll.setWidgetResizable(True)
        self.block_scroll.setWidget(self.block_container)
        layout.addWidget(self.block_scroll, 1)
        return pane

    def _grid_field(self, grid: QGridLayout, row: int, col: int, label: str, widget: QWidget, span: int = 1) -> None:
        lbl = QLabel(label)
        lbl.setObjectName("faint")
        grid.addWidget(lbl, row, col)
        grid.addWidget(widget, row, col + 1, 1, span)

    def build_add_block_menu(self) -> QMenu:
        menu = QMenu(self)
        for block_type in BLOCK_TYPES:
            action = menu.addAction(self.tr.t(block_type))
            action.triggered.connect(lambda _checked=False, t=block_type: self.add_block(t))
        return menu

    # --- view switching --------------------------------------------------

    def _set_nav(self, active: str) -> None:
        if hasattr(self, "home_btn"):
            self.home_btn.setChecked(active == "home")
        if hasattr(self, "todo_btn"):
            self.todo_btn.setChecked(active == "todos")
        if hasattr(self, "review_btn"):
            self.review_btn.setChecked(active == "review")

    def show_home(self) -> None:
        self.save_current_record()
        self.stack.setCurrentIndex(0)
        self._set_nav("home")
        self.header_title.setText(self.tr.t("overview"))
        self.refresh_dashboard()

    def show_todos(self) -> None:
        self.save_current_record()
        self.stack.setCurrentIndex(1)
        self._set_nav("todos")
        self.header_title.setText(self.tr.t("todo_calendar"))
        self.refresh_todo_marks()
        self.refresh_todo_list()

    def show_workspace(self) -> None:
        self.stack.setCurrentIndex(2)
        self._set_nav("workspace")
        name = ""
        if self.current_project_id:
            row = self.storage.db.execute(
                "SELECT name FROM projects WHERE id = ?", (self.current_project_id,)
            ).fetchone()
            name = row["name"] if row else ""
        self.header_title.setText(name or self.tr.t("records"))

    def show_review(self) -> None:
        self.save_current_record()
        self.stack.setCurrentIndex(3)
        self._set_nav("review")
        self.header_title.setText(self.tr.t("review_queue"))
        self.refresh_review()

    def refresh_review(self) -> None:
        if not hasattr(self, "review_layout"):
            return
        self._clear_layout(self.review_layout)
        records = self.storage.records_for_review()
        self.update_review_badge()
        if not records:
            empty = QLabel(self.tr.t("no_review"), self.review_container)
            empty.setObjectName("faint")
            empty.setAlignment(Qt.AlignCenter)
            self.review_layout.addWidget(empty)
            return
        for record in records:
            preview = self.storage.record_preview(record["id"])
            recorder = record["recorder"] or "—"
            reviewer = record["reviewer"] or self.tr.t("unassigned")
            meta = f"{record['project_name']}  ·  {self.tr.t('recorder')} {recorder}  ·  {self.tr.t('reviewer')} {reviewer}"
            if preview:
                meta += f"\n{preview}"
            row = QWidget(self.review_container)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            card = EntryCard(record, meta, self.tr, self.current_theme(), self.open_entry, row)
            approve = QPushButton(self.tr.t("approve"), row)
            approve.setObjectName("primary")
            approve.clicked.connect(lambda _checked=False, rid=record["id"]: self.approve_from_queue(rid))
            row_layout.addWidget(card, 1)
            row_layout.addWidget(approve, 0, Qt.AlignTop)
            self.review_layout.addWidget(row)
        self.review_layout.addStretch(1)

    def approve_from_queue(self, record_id: str) -> None:
        """One-click sign-off from the review queue, always with a reviewer."""
        record = self.storage.get_record(record_id)
        if not record:
            return
        reviewer = record["reviewer"]
        if not reviewer.strip():
            reviewer, ok = QInputDialog.getText(
                self,
                self.tr.t("reviewer_required_title"),
                self.tr.t("reviewer_required_body"),
                text=self.storage.get_state("last_reviewer", ""),
            )
            if not ok or not reviewer.strip():
                return
            reviewer = reviewer.strip()
            self.storage.set_state("last_reviewer", reviewer)
        if self.storage.sign_off_record(record_id, reviewer):
            # Re-sync the open editor so a later autosave cannot revert the status.
            if record_id == self.current_record_id:
                self.dirty = False
                self.load_record(record_id)
            self.refresh_review()
            self.refresh_records()

    def update_review_badge(self) -> None:
        if not hasattr(self, "review_badge"):
            return
        count = self.storage.count_for_review()
        self.review_badge.setText(str(count))
        self.review_badge.setVisible(bool(count))

    # --- theme -----------------------------------------------------------

    def apply_theme(self) -> None:
        theme = self.current_theme()
        app = QApplication.instance()
        if app:
            app.setPalette(build_palette(theme))
            app.setStyleSheet(stylesheet(theme, base_pt()))
        self.update_theme_button()
        self._retint_icons()

    def toggle_theme(self) -> None:
        self.save_current_record()
        self.config.config["theme"] = "light" if self.current_theme() == "dark" else "dark"
        self.config.save()
        self.apply_theme()
        self.refresh_projects()
        self.refresh_records()
        self.refresh_dashboard()
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_review()
        if self.current_record_id and not self.dirty:
            self.load_record(self.current_record_id)

    def update_theme_button(self) -> None:
        if hasattr(self, "theme_btn"):
            color = tokens(self.current_theme())["text_muted"]
            name = "sun" if self.current_theme() == "dark" else "moon"
            self.theme_btn.setIcon(themed_icon(name, color))

    # --- runtime settings / rebuild -------------------------------------

    def create_shortcuts(self) -> None:
        for shortcut in self.shortcut_objects:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self.shortcut_objects = []
        for key, callback in [
            ("save", self.save_current_record),
            ("search", self.focus_search),
            ("global_search", self.open_global_search),
            ("add_text_block", lambda: self.add_block("text")),
            ("undo_delete_block", self.undo_delete_block),
            ("toggle_all_blocks", self.toggle_all_blocks),
        ]:
            sequence = self.shortcut(key)
            if sequence:
                shortcut = QShortcut(QKeySequence(sequence), self)
                shortcut.activated.connect(callback)
                self.shortcut_objects.append(shortcut)

    def focus_search(self) -> None:
        """Ctrl+F: jump to the workspace search even from other pages."""
        focused_block = self.focused_text_block()
        if focused_block is not None:
            focused_block.open_block_find()
            return
        if not self.current_project_id and self.project_list.count():
            self.project_list.setCurrentRow(0)
        self.show_workspace()
        self.record_search.setFocus()
        self.record_search.selectAll()

    def focused_text_block(self) -> "BlockWidget | None":
        widget = QApplication.focusWidget()
        while widget is not None:
            if isinstance(widget, BlockWidget) and widget.effective_block_type == "text":
                return widget
            widget = widget.parentWidget()
        return None

    def update_action_shortcuts(self) -> None:
        for key, action in self.action_by_key.items():
            action.setShortcut(QKeySequence(self.shortcut(key)))

    def apply_runtime_settings(self, rebuild_ui: bool = False) -> None:
        self.tr = Translator(self.config.config.get("language", "zh"))
        self.setWindowTitle(f"{self.tr.t('app_title')} {__version__}")
        app = QApplication.instance()
        if app:
            apply_font(app, self.config)
        if rebuild_ui:
            self.rebuild_interface()
            return
        self.apply_theme()
        self.update_action_shortcuts()
        self.create_shortcuts()

    def rebuild_interface(self) -> None:
        project_id = self.current_project_id
        record_id = self.current_record_id
        for toolbar in self.findChildren(QToolBar):
            toolbar.hide()
            self.removeToolBar(toolbar)
            toolbar.deleteLater()
        old_central = self.centralWidget()
        if old_central:
            discard_widget(old_central)
        if self.tray:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None
        self.block_widgets = []
        self.entry_cards = []
        self.current_project_id = project_id
        self.current_record_id = record_id
        self.build_ui()
        self.apply_theme()
        self.refresh_projects()
        self.refresh_dashboard()
        if self.current_project_id:
            self.refresh_records()
        if self.current_record_id:
            self.show_workspace()
            self.load_record(self.current_record_id)
            self._highlight_entry(self.current_record_id)
        else:
            self.show_home()
            self.clear_editor()
        self.create_shortcuts()
        self.setup_tray()
        self.setup_activation_server()

    # --- tray + reminders ------------------------------------------------

    def setup_activation_server(self) -> None:
        if self.activation_server:
            self.activation_server.close()
        self.activation_server = QLocalServer(self)
        name = activation_server_name(self.storage.data_dir)
        QLocalServer.removeServer(name)
        if not self.activation_server.listen(name):
            log_runtime_event(self.storage.data_dir, f"activation_server_listen_failed name={name}")
            return
        log_runtime_event(self.storage.data_dir, f"activation_server_listening name={name}")
        self.activation_server.newConnection.connect(self.handle_activation_request)

    def handle_activation_request(self) -> None:
        if not self.activation_server:
            return
        count = 0
        while self.activation_server.hasPendingConnections():
            socket = self.activation_server.nextPendingConnection()
            if socket:
                socket.disconnectFromServer()
                socket.deleteLater()
                count += 1
        log_runtime_event(self.storage.data_dir, f"activation_request count={count}")
        if count:
            self.show_from_tray()

    def setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(app_icon())
        self.tray.setToolTip(self.tr.t("app_title"))
        menu = QMenu()
        menu.addAction(self.tr.t("show_app"), self.show_from_tray)
        menu.addAction(self.tr.t("quick_capture"), self.quick_capture)
        menu.addAction(self.tr.t("settings"), self.open_settings)
        menu.addSeparator()
        exit_action = menu.addAction(self.tr.t("exit"))
        exit_action.triggered.connect(self.exit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_activated)
        self.tray.messageClicked.connect(self.show_from_tray)
        self.tray.show()

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        log_runtime_event(self.storage.data_dir, f"show_from_tray visible={self.isVisible()} minimized={self.isMinimized()}")

    def on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick}:
            self.show_from_tray()

    def exit_from_tray(self) -> None:
        log_runtime_event(self.storage.data_dir, "exit_from_tray")
        self.force_quit = True
        self.close()
        # The window may already be hidden in the tray; closing a hidden window does
        # not trigger quitOnLastWindowClosed, so quit the event loop explicitly.
        QApplication.quit()

    def check_reminders(self) -> None:
        if not self.config.config.get("enable_reminders"):
            return
        due = self.storage.due_todos()
        expiring = self.storage.expiring_resources(30)
        count = len(due) + len(expiring)
        if count <= 0:
            return
        today = QDate.currentDate().toString("yyyy-MM-dd")
        if self.storage.get_state("last_reminder_notice", "") == today:
            return
        self.storage.set_state("last_reminder_notice", today)
        message = self.tr.t("reminder_summary").format(todos=len(due), resources=len(expiring))
        if self.tray and self.tray.isVisible():
            self.tray.showMessage(self.tr.t("due_reminders"), message, QSystemTrayIcon.MessageIcon.Information, 5000)
        else:
            self.statusBar().showMessage(f"{self.tr.t('due_reminders')}: {message}", 8000)

    # --- dashboard -------------------------------------------------------

    def refresh_dashboard(self) -> None:
        if not hasattr(self, "card_today_body"):
            return
        today = QDate.currentDate().toString("yyyy-MM-dd")
        self.dash_date.setText(today)
        for body in (self.card_today_body, self.card_recent_body, self.card_due_body, self.card_expiring_body):
            self._clear_layout(body)

        todays = self.storage.records_on_date(today)
        if todays:
            for record in todays[:8]:
                self.card_today_body.addWidget(self._dash_entry_button(record, self.card_today))
        else:
            self.card_today_body.addWidget(self._dash_empty(self.tr.t("no_entries"), self.card_today))

        recent = self.storage.recent_records(8)
        if recent:
            for record in recent:
                self.card_recent_body.addWidget(self._dash_entry_button(record, self.card_recent))
        else:
            self.card_recent_body.addWidget(self._dash_empty(self.tr.t("no_recent"), self.card_recent))

        due = self.storage.due_todos()
        if due:
            today_iso = today
            for item in due[:10]:
                overdue = bool(item["due_date"] and item["due_date"] < today_iso)
                text = f"{item['due_date']}    {item['title']}   ·   {self.tr.t(item['priority'])}"
                button = ElidedButton(text, self.card_due)
                button.setObjectName("dashItem")
                button.setProperty("overdue", overdue)
                due_date = item["due_date"]
                button.clicked.connect(lambda _checked=False, day=due_date: self.open_todo_date(day))
                self.card_due_body.addWidget(button)
        else:
            self.card_due_body.addWidget(self._dash_empty(self.tr.t("nothing_due"), self.card_due))

        expiring = self.storage.expiring_resources(30)
        if expiring:
            for resource in expiring[:10]:
                button = ElidedButton(f"{resource['expires_at']}    {resource['name']}", self.card_expiring)
                button.setObjectName("dashItem")
                button.clicked.connect(lambda _checked=False: self.open_resources())
                self.card_expiring_body.addWidget(button)
        else:
            self.card_expiring_body.addWidget(self._dash_empty(self.tr.t("nothing_expiring"), self.card_expiring))
        self.update_review_badge()

    def open_todo_date(self, day: str) -> None:
        date = QDate.fromString(day, "yyyy-MM-dd")
        self.show_todos()
        if date.isValid() and hasattr(self, "todo_calendar"):
            self.todo_calendar.set_selected_date(date)
            self.refresh_todo_marks()
            self.refresh_todo_list()

    def refresh_todo_marks(self) -> None:
        if not hasattr(self, "todo_calendar"):
            return
        year = self.todo_calendar.current_month.year()
        month = self.todo_calendar.current_month.month()
        rows = self.storage.calendar_todos_for_month(year, month)
        self.todo_calendar.set_theme(self.current_theme())
        self.todo_calendar.set_todos(rows)
        self.todo_month_label.setText(month_label(self.tr.language, f"{year:04d}-{month:02d}"))

    def refresh_todo_list(self) -> None:
        if not hasattr(self, "todo_list_layout"):
            return
        selected = self.todo_calendar.selected_date.toString("yyyy-MM-dd")
        self.todo_selected_label.setText(selected)
        self._clear_layout(self.todo_list_layout)
        rows = self.storage.calendar_todos_for_date(selected)
        if not rows:
            self.todo_list_layout.addWidget(self._dash_empty(self.tr.t("no_todos"), self.todo_list_host))
            return
        for row in rows:
            self.todo_list_layout.addWidget(self._todo_row(row))
        self.todo_list_layout.addStretch(1)

    def _todo_row(self, row: Any) -> QWidget:
        frame = QFrame(self.todo_list_host)
        frame.setObjectName("todoRow")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        top = QHBoxLayout()
        done = QCheckBox()
        done.setChecked(bool(row["done"]))
        done.stateChanged.connect(lambda _state, todo_id=row["id"], box=done: self.toggle_calendar_todo(todo_id, box.isChecked()))
        title = QLabel(row["title"])
        title.setObjectName("entryTitle")
        title.setProperty("done", bool(row["done"]))
        title.setWordWrap(True)
        priority = QLabel(self.tr.t(row["priority"]))
        priority.setStyleSheet(chip_style(self.current_theme(), base_pt()))
        edit = QPushButton(self.tr.t("edit_todo"))
        edit.setObjectName("ghost")
        edit.clicked.connect(lambda _checked=False, todo_id=row["id"]: self.edit_calendar_todo(todo_id))
        delete = QPushButton(self.tr.t("delete"))
        delete.setObjectName("ghost")
        delete.clicked.connect(lambda _checked=False, todo_id=row["id"]: self.delete_calendar_todo(todo_id))
        top.addWidget(done)
        top.addWidget(title, 1)
        top.addWidget(priority)
        top.addWidget(edit)
        top.addWidget(delete)
        layout.addLayout(top)
        if row["note"]:
            note = QLabel(row["note"])
            note.setObjectName("muted")
            note.setWordWrap(True)
            layout.addWidget(note)
        # Rescheduling is the most common todo action; a context menu beats
        # opening the full edit dialog just to change the date.
        frame.setContextMenuPolicy(Qt.CustomContextMenu)
        todo_id = row["id"]
        title_text = row["title"]

        def show_menu(pos: Any, frame=frame, todo_id=todo_id, title_text=title_text) -> None:
            menu = QMenu(frame)
            menu.addAction(
                self.tr.t("postpone_tomorrow"),
                lambda: self.postpone_todo(todo_id, QDate.currentDate().addDays(1)),
            )
            menu.addAction(
                self.tr.t("postpone_week"),
                lambda: self.postpone_todo(todo_id, QDate.currentDate().addDays(7)),
            )
            menu.addSeparator()
            menu.addAction(self.tr.t("edit_todo"), lambda: self.edit_calendar_todo(todo_id))
            menu.addAction(self.tr.t("delete"), lambda: self.delete_calendar_todo(todo_id))
            menu.exec(frame.mapToGlobal(pos))

        frame.customContextMenuRequested.connect(show_menu)
        return frame

    def postpone_todo(self, todo_id: str, day: QDate) -> None:
        row = self.storage.db.execute(
            "SELECT * FROM calendar_todos WHERE id = ? AND deleted_at IS NULL", (todo_id,)
        ).fetchone()
        if not row:
            return
        self.storage.update_calendar_todo(
            todo_id,
            row["title"],
            day.toString("yyyy-MM-dd"),
            bool(row["done"]),
            row["priority"],
            row["note"],
        )
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_dashboard()

    def on_todo_date_selected(self, day: QDate) -> None:
        self.todo_calendar.set_selected_date(day)
        self.refresh_todo_marks()
        self.refresh_todo_list()

    def shift_todo_month(self, months: int) -> None:
        self.todo_calendar.show_month(self.todo_calendar.current_month.addMonths(months))
        self.refresh_todo_marks()
        self.refresh_todo_list()

    def go_today_todos(self) -> None:
        today = QDate.currentDate()
        self.todo_calendar.show_month(QDate(today.year(), today.month(), 1))
        self.todo_calendar.set_selected_date(today)
        self.refresh_todo_marks()
        self.refresh_todo_list()

    def add_calendar_todo(self, requested_day: QDate | None = None) -> None:
        day = QDate.currentDate()
        if requested_day and requested_day.isValid():
            day = requested_day
            if hasattr(self, "todo_calendar"):
                self.todo_calendar.set_selected_date(day)
        if hasattr(self, "todo_calendar"):
            day = self.todo_calendar.selected_date
        dialog = CalendarTodoDialog(self.tr, day, parent=self)
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        self.storage.create_calendar_todo(values["title"], values["due_date"], values["priority"], values["note"])
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_dashboard()

    def edit_calendar_todo(self, todo_id: str) -> None:
        row = self.storage.db.execute(
            "SELECT * FROM calendar_todos WHERE id = ? AND deleted_at IS NULL",
            (todo_id,),
        ).fetchone()
        if not row:
            return
        dialog = CalendarTodoDialog(self.tr, QDate.fromString(row["due_date"], "yyyy-MM-dd"), row, self)
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        self.storage.update_calendar_todo(
            todo_id,
            values["title"],
            values["due_date"],
            values["done"],
            values["priority"],
            values["note"],
        )
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_dashboard()

    def toggle_calendar_todo(self, todo_id: str, done: bool) -> None:
        self.storage.set_calendar_todo_done(todo_id, done)
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_dashboard()

    def delete_calendar_todo(self, todo_id: str) -> None:
        row = self.storage.db.execute(
            "SELECT title FROM calendar_todos WHERE id = ? AND deleted_at IS NULL", (todo_id,)
        ).fetchone()
        title = row["title"] if row else ""
        if not self._confirm("confirm_delete", self.tr.t("confirm_delete_todo").format(title=title)):
            return
        self.storage.delete_calendar_todo(todo_id)
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_dashboard()

    def export_calendar_todos(self) -> None:
        path = self.storage.export_calendar_todos_csv()
        self.report_export(path)

    def _dash_entry_button(self, record: Any, parent: QWidget | None = None) -> QPushButton:
        title = record["title"] or self.tr.t("untitled")
        button = ElidedButton(f"{record['record_date']}    {title}   ·  {record['project_name']}", parent)
        button.setObjectName("dashEntry")
        record_id = record["id"]
        button.clicked.connect(lambda _checked=False, rid=record_id: self.open_entry(rid))
        return button

    def _dash_text(self, text: str, parent: QWidget | None = None) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName("muted")
        label.setWordWrap(True)
        return label

    def _dash_empty(self, text: str, parent: QWidget | None = None) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName("faint")
        return label

    def _clear_layout(self, layout: Any) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                discard_widget(widget)
            else:
                child = item.layout()
                if child is not None:
                    self._clear_layout(child)

    # --- projects --------------------------------------------------------

    def refresh_projects(self) -> None:
        selected = self.current_project_id
        self.project_list.blockSignals(True)
        self.project_list.clear()
        for project in self.storage.list_projects(self.project_search.text()):
            item = QListWidgetItem(project["name"])
            item.setData(Qt.UserRole, project["id"])
            item.setToolTip(project["name"])
            self.project_list.addItem(item)
            if project["id"] == selected:
                self.project_list.setCurrentItem(item)
        self.project_list.blockSignals(False)

    def select_project(self, project_id: str) -> None:
        for index in range(self.project_list.count()):
            item = self.project_list.item(index)
            if item.data(Qt.UserRole) == project_id:
                self.project_list.setCurrentItem(item)
                break

    def project_selected(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if not self.save_current_record():
            # Saving failed: do not wipe the editor, go back to the old project.
            self.refresh_projects()
            return
        self.current_project_id = current.data(Qt.UserRole) if current else ""
        self.storage.set_state("last_project_id", self.current_project_id)
        self.current_record_id = ""
        if self._restoring_selection:
            return
        # A search left over from another project would make this one look empty.
        if self.record_search.text():
            self.record_search.blockSignals(True)
            self.record_search.clear()
            self.record_search.blockSignals(False)
        self.show_workspace()
        self.refresh_records()
        self.clear_editor()
        if self.entry_cards:
            self.select_record(self.entry_cards[0].record_id)

    def new_project(self) -> None:
        name, ok = TextPrompt.get_text(self, self.tr.t("new_project"), self.tr.t("title"))
        if not ok:
            return
        if not name.strip():
            QMessageBox.warning(self, self.tr.t("new_project"), self.tr.t("project_name_required"))
            return
        project_id = self.storage.create_project(name)
        self.refresh_projects()
        self.select_project(project_id)

    def delete_project(self, project_id: str = "") -> None:
        project_id = project_id or self.current_project_id
        if not project_id:
            return
        row = self.storage.db.execute(
            "SELECT name FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)
        ).fetchone()
        if not row:
            return
        count = len(self.storage.list_records(project_id))
        body = self.tr.t("confirm_delete_project").format(name=row["name"], count=count)
        if not self._confirm("confirm_delete", body):
            return
        self.storage.delete_project(project_id)
        if project_id == self.current_project_id:
            self.current_project_id = ""
            self.current_record_id = ""
            self.dirty = False
            self.refresh_records()
            self.clear_editor()
            self.show_home()
        self.refresh_projects()
        self.refresh_dashboard()

    def move_record_to_project(self, record_id: str, target_project_id: str) -> None:
        record = self.storage.get_record(record_id)
        if not record or record["project_id"] == target_project_id:
            return
        if record_id == self.current_record_id and not self.save_current_record():
            return
        target_project = self.storage.db.execute(
            "SELECT name FROM projects WHERE id = ? AND deleted_at IS NULL",
            (target_project_id,),
        ).fetchone()
        target_name = target_project["name"] if target_project else self.tr.t("projects")
        if not self.storage.move_record_to_project(record_id, target_project_id):
            return
        if record_id == self.current_record_id:
            self.current_project_id = target_project_id
            self.storage.set_state("last_project_id", target_project_id)
            self.storage.set_state("last_record_id", record_id)
            self.refresh_projects()
            self.select_project(target_project_id)
            if self.record_search.text():
                self.record_search.blockSignals(True)
                self.record_search.clear()
                self.record_search.blockSignals(False)
            self.show_workspace()
            self.refresh_records()
            self._ensure_record_visible(record_id)
            self.current_record_id = record_id
            self.load_record(record_id)
            self._highlight_entry(record_id)
        else:
            self.refresh_projects()
            self.refresh_records()
        self.refresh_dashboard()
        self.refresh_review()
        self.statusBar().showMessage(
            self.tr.t("record_moved_to_project").format(project=target_name),
            5000,
        )

    # --- entries (timeline) ---------------------------------------------

    def refresh_records(self) -> None:
        if not hasattr(self, "entry_layout"):
            return
        self._clear_layout(self.entry_layout)
        self.entry_cards = []
        if not self.current_project_id:
            self.entry_count.setText("")
            self._populate_status_counts([])
            self._sync_filter_resets()
            return
        self._populate_tag_filter()
        status_filter = self.status_filter.currentData()
        period = self.period_filter.currentData()
        tag = self.tag_filter.currentData()
        records = list(self.storage.list_records(self.current_project_id, self.record_search.text()))
        total = len(records)
        if tag:
            records = [r for r in records if tag in record_tags(r)]
        cutoff = self._period_cutoff(period)
        if cutoff:
            records = [r for r in records if (r["record_date"] or "") >= cutoff]
        # Status counts are taken here — after search/tag/period, before status
        # — so every dropdown entry truthfully states what picking it yields.
        self._populate_status_counts(records)
        if status_filter:
            records = [r for r in records if r["status"] == status_filter]
        sort_mode = self.sort_combo.currentData() if hasattr(self, "sort_combo") else "date"
        if sort_mode == "status":
            records.sort(key=lambda r: (r["record_date"] or "", r["updated_at"] or ""), reverse=True)
            priority = {s: i for i, s in enumerate(["problem", "review", "active", "draft", "confirmed"])}
            records.sort(key=lambda r: priority.get(r["status"], 99))
        elif sort_mode == "entry_no":
            records.sort(key=lambda r: r["entry_no"] or "", reverse=True)
        else:
            records.sort(key=lambda r: (r["record_date"] or "", r["updated_at"] or ""), reverse=True)

        self._sync_filter_resets()
        active = self._filters_active()
        if hasattr(self, "clear_filters_btn"):
            self.clear_filters_btn.setVisible(active)
            descriptions = self._active_filter_descriptions()
            self.clear_filters_btn.setToolTip(
                self.tr.t("clear") + "\n" + self.tr.t("filters_active") + "\n" + "\n".join(descriptions)
                if descriptions
                else self.tr.t("clear")
            )
        self.entry_count.setText(
            self.tr.t("filter_summary").format(shown=len(records), total=total)
            if active
            else self.tr.t("entries_count").format(count=len(records))
        )
        if not records:
            empty = QLabel(self.tr.t("no_entries"), self.entry_container)
            empty.setObjectName("faint")
            empty.setAlignment(Qt.AlignCenter)
            self.entry_layout.addWidget(empty)
            hint = QLabel(self.tr.t("no_entries_hint"), self.entry_container)
            hint.setObjectName("faint")
            hint.setAlignment(Qt.AlignCenter)
            hint.setWordWrap(True)
            self.entry_layout.addWidget(hint)
            return

        previews = self.storage.record_previews_for_project(self.current_project_id)
        group_by_month = sort_mode == "date"
        current_month: str | None = None
        for record in records:
            if group_by_month:
                ym = (record["record_date"] or "")[:7]
                if ym != current_month:
                    current_month = ym
                    header = QLabel(month_label(self.tr.language, ym), self.entry_container)
                    header.setObjectName("monthHeader")
                    self.entry_layout.addWidget(header)
            card = EntryCard(
                record,
                previews.get(record["id"], ""),
                self.tr,
                self.current_theme(),
                self.on_entry_clicked,
                self.entry_container,
            )
            self.entry_cards.append(card)
            self.entry_layout.addWidget(card)
        if self.current_record_id:
            self._highlight_entry(self.current_record_id)

    def _filters_active(self) -> bool:
        return bool(
            self.record_search.text()
            or self.status_filter.currentData()
            or self.period_filter.currentData()
            or self.tag_filter.currentData()
        )

    def _filter_reset(self, combo: QComboBox) -> QToolButton:
        """A per-filter clear next to each dropdown.

        "Clear all" used to be the only exit from any single filter, so
        dropping the date window also threw away the search text.
        """
        if not hasattr(self, "_filter_resets"):
            self._filter_resets: list[tuple[QComboBox, QToolButton]] = []
        button = QToolButton()
        button.setObjectName("filterReset")
        button.setText("×")
        button.setToolTip(self.tr.t("clear_this_filter"))
        button.setVisible(False)
        button.clicked.connect(lambda _checked=False, target=combo: target.setCurrentIndex(0))
        self._filter_resets.append((combo, button))
        return button

    def _sync_filter_resets(self) -> None:
        for combo, button in getattr(self, "_filter_resets", []):
            button.setVisible(combo.currentIndex() > 0)

    def _populate_status_counts(self, records: list[Any]) -> None:
        """Put the resulting entry count on every status option.

        Users had to select a status to discover it matches nothing; the
        dropdown can just say so.
        """
        counts: dict[str, int] = {}
        for record in records:
            counts[record["status"]] = counts.get(record["status"], 0) + 1
        self.status_filter.blockSignals(True)
        for index in range(self.status_filter.count()):
            value = str(self.status_filter.itemData(index) or "")
            label = self.tr.t("all_status") if not value else self.tr.t(value)
            count = len(records) if not value else counts.get(value, 0)
            self.status_filter.setItemText(index, f"{label} ({count})")
        self.status_filter.blockSignals(False)

    def _active_filter_descriptions(self) -> list[str]:
        """Human-readable lines naming every filter currently narrowing the list."""
        rows: list[str] = []
        if self.record_search.text():
            rows.append(f"{self.tr.t('search')}: {self.record_search.text()}")
        if self.status_filter.currentData():
            rows.append(f"{self.tr.t('status')}: {self.tr.t(str(self.status_filter.currentData()))}")
        period = str(self.period_filter.currentData() or "")
        if period:
            cutoff = self._period_cutoff(period)
            rows.append(f"{self.tr.t('date_range')}: {self.period_filter.currentText()} ({cutoff} →)")
        if self.tag_filter.currentData():
            rows.append(f"{self.tr.t('tags')}: #{self.tag_filter.currentData()}")
        if self.sort_combo.currentIndex() > 0:
            rows.append(f"{self.tr.t('sort_by')}: {self.sort_combo.currentText()}")
        return rows

    def clear_entry_filters(self) -> None:
        for widget in (self.status_filter, self.period_filter, self.tag_filter):
            widget.blockSignals(True)
            widget.setCurrentIndex(0)
            widget.blockSignals(False)
        self.record_search.blockSignals(True)
        self.record_search.clear()
        self.record_search.blockSignals(False)
        self.refresh_records()

    def _ensure_record_visible(self, record_id: str) -> None:
        """Clear leftover filters when they would hide the requested entry."""
        if any(card.record_id == record_id for card in self.entry_cards):
            return
        self.clear_entry_filters()

    def _populate_tag_filter(self) -> None:
        current = self.tag_filter.currentData()
        tags = self.storage.project_tags(self.current_project_id)
        self.tag_filter.blockSignals(True)
        self.tag_filter.clear()
        self.tag_filter.addItem(self.tr.t("all_tags"), "")
        for tag in tags:
            self.tag_filter.addItem("#  " + tag, tag)
        idx = self.tag_filter.findData(current)
        self.tag_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.tag_filter.blockSignals(False)

    def _period_cutoff(self, period: str) -> str:
        if period == "7":
            return QDate.currentDate().addDays(-6).toString("yyyy-MM-dd")
        if period == "30":
            return QDate.currentDate().addDays(-29).toString("yyyy-MM-dd")
        if period == "year":
            return QDate(QDate.currentDate().year(), 1, 1).toString("yyyy-MM-dd")
        return ""

    def on_entry_clicked(self, record_id: str) -> None:
        if record_id == self.current_record_id:
            return
        self.select_record(record_id)

    def select_record(self, record_id: str) -> None:
        if not self.save_current_record():
            return  # keep the unsaved editor instead of overwriting it
        self.current_record_id = record_id
        self.storage.set_state("last_record_id", record_id)
        self.load_record(record_id)
        self._highlight_entry(record_id)

    def _highlight_entry(self, record_id: str) -> None:
        target = None
        for card in self.entry_cards:
            selected = card.record_id == record_id
            card.set_selected(selected)
            if selected:
                target = card
        if target is not None and hasattr(self, "entry_scroll"):
            self.entry_scroll.ensureWidgetVisible(target)

    def update_current_entry_card(self) -> None:
        for card in self.entry_cards:
            if card.record_id == self.current_record_id:
                record = self.storage.get_record(self.current_record_id)
                if record:
                    card.apply(record, self.storage.record_preview(self.current_record_id), self.tr, self.current_theme())
                break

    def restore_last_selection(self) -> None:
        # app_state is written on every selection change; the config copy is
        # only flushed in closeEvent and goes stale after a crash.
        last_project = self.storage.get_state("last_project_id") or self.config.config.get("last_project_id")
        last_record = self.storage.get_state("last_record_id") or self.config.config.get("last_record_id")
        if not last_project:
            return
        self._restoring_selection = True
        try:
            self.select_project(last_project)
            if last_record and self.current_project_id:
                record = self.storage.get_record(last_record)
                if record and record["project_id"] == self.current_project_id:
                    self.current_record_id = last_record
                    self.refresh_records()
                    self.load_record(last_record)
                    self._highlight_entry(last_record)
        finally:
            self._restoring_selection = False
        # Stay on the dashboard at startup; the workspace selection is ready
        # the moment the user clicks through.
        self.show_home()

    def open_entry(self, record_id: str) -> None:
        record = self.storage.get_record(record_id)
        if not record:
            return
        if not self.save_current_record():
            return
        self.current_project_id = record["project_id"]
        self.storage.set_state("last_project_id", self.current_project_id)
        self._restoring_selection = True
        try:
            self.refresh_projects()
            self.select_project(self.current_project_id)
        finally:
            self._restoring_selection = False
        self.show_workspace()
        self.refresh_records()
        self._ensure_record_visible(record_id)
        self.select_record(record_id)
        self.title_edit.setFocus()

    # --- new entry -------------------------------------------------------

    def new_record(self) -> None:
        project_id = self.current_project_id
        if not project_id:
            # First-run friendliness: never dead-end the primary button.
            project_id = self.storage.get_or_create_inbox_project()
            self.refresh_projects()
        dialog = NewEntryDialog(
            self.config,
            self.tr,
            self.config.config.get("default_recorder", ""),
            self.config.config.get("default_template", DEFAULT_TEMPLATE_ID),
            QDate.currentDate(),
            self,
            recorder_history=self.storage.distinct_people("recorder"),
        )
        if dialog.exec() != QDialog.Accepted:
            return
        title, template_id, recorder, date_str = dialog.values()
        record_id = self.storage.create_record(project_id, title, template_id, recorder, date_str)
        self.current_project_id = project_id
        self.select_project(project_id)
        self.show_workspace()
        self.refresh_records()
        self._ensure_record_visible(record_id)
        self.select_record(record_id)
        self.title_edit.setFocus()

    def new_today(self) -> None:
        project_id = self.current_project_id or self.storage.get_or_create_inbox_project()
        today = QDate.currentDate().toString("yyyy-MM-dd")
        # Idempotent "today's page": clicking twice opens the same untitled
        # entry instead of stacking duplicates and burning EXP numbers.
        existing = next(
            (
                row
                for row in self.storage.records_on_date(today)
                if row["project_id"] == project_id and not (row["title"] or "").strip()
            ),
            None,
        )
        if existing:
            self.open_entry(existing["id"])
            return
        record_id = self.storage.create_record(
            project_id,
            "",
            self.config.config.get("default_template", DEFAULT_TEMPLATE_ID),
            self.config.config.get("default_recorder", ""),
            today,
        )
        self.refresh_projects()
        self.open_entry(record_id)

    def delete_record(self) -> None:
        if not self.current_record_id:
            return
        record = self.storage.get_record(self.current_record_id)
        if not record:
            return
        title = record["title"] or self.tr.t("untitled")
        entry_no = f"（{record['entry_no']}）" if record["entry_no"] else ""
        body = self.tr.t("confirm_delete_record").format(title=title, entry_no=entry_no)
        if not self._confirm("confirm_delete", body):
            return
        deleted_id = self.current_record_id
        self.dirty = False  # the entry is gone; nothing left to autosave
        self.storage.delete_record(deleted_id)
        self.current_record_id = ""
        self.refresh_records()
        self.clear_editor()
        if self.entry_cards:
            self.select_record(self.entry_cards[0].record_id)
        self.refresh_dashboard()
        self.update_review_badge()

    # --- editor ----------------------------------------------------------

    def _set_editor_enabled(self, enabled: bool) -> None:
        self.editor_chrome.setVisible(enabled)
        self.block_scroll.setVisible(enabled)
        self.editor_empty.setVisible(not enabled)
        for widget in (
            self.title_edit,
            self.status_combo,
            self.date_edit,
            self.recorder_edit,
            self.reviewer_edit,
            self.tags_edit,
            self.entry_menu_btn,
            self.block_jump_combo,
            self.toggle_all_blocks_btn,
            *self.block_tools,
        ):
            widget.setEnabled(enabled)
        self.status_badge.setVisible(enabled)
        self.entry_no_chip.setVisible(enabled)
        if not enabled:
            self.lock_banner.setVisible(False)

    def _apply_editor_lock(self, locked: bool) -> None:
        """Confirmed (signed-off) entries are read-only until unlocked."""
        for edit in (self.title_edit, self.recorder_edit, self.reviewer_edit, self.tags_edit):
            edit.setReadOnly(locked)
        self.date_edit.setEnabled(not locked)
        self.status_combo.setEnabled(not locked)
        for tool in self.block_tools:
            tool.setEnabled(not locked)
        self.lock_banner.setVisible(locked)
        if hasattr(self, "unlock_action"):
            self.unlock_action.setVisible(locked)
        for widget in self.block_widgets:
            widget.set_locked(locked)

    def unlock_current_record(self) -> None:
        if not self.current_record_id:
            return
        record = self.storage.get_record(self.current_record_id)
        if not record or record["status"] != "confirmed":
            return
        if not self._confirm("unlock_edit", self.tr.t("confirm_unlock")):
            return
        if self.storage.unlock_record(self.current_record_id):
            self.dirty = False
            self.load_record(self.current_record_id)
            self.refresh_records()
            self.update_review_badge()

    def clear_editor(self) -> None:
        for widget in (self.title_edit, self.recorder_edit, self.reviewer_edit, self.tags_edit):
            widget.blockSignals(True)
            widget.setText("")
            widget.blockSignals(False)
        self.date_edit.blockSignals(True)
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.blockSignals(False)
        self.status_combo.blockSignals(True)
        self.status_combo.setCurrentIndex(0)
        self.status_combo.blockSignals(False)
        self.entry_no_chip.setText("")
        self._current_status = "draft"
        self.update_status_badge()
        self.clear_blocks()
        self._set_editor_enabled(False)

    def on_status_changed(self) -> None:
        status = self.status_combo.currentData()
        if status == "confirmed" and not self._ensure_reviewer():
            idx = self.status_combo.findData(self._current_status or "draft")
            self.status_combo.blockSignals(True)
            self.status_combo.setCurrentIndex(max(0, idx))
            self.status_combo.blockSignals(False)
            self.update_status_badge()
            return
        self._current_status = status
        self.mark_dirty()
        self.update_status_badge()

    def _ensure_reviewer(self) -> bool:
        """Sign-off needs an identifiable reviewer; prompt if the field is empty."""
        reviewer = self.reviewer_edit.text().strip()
        if not reviewer:
            reviewer, ok = QInputDialog.getText(
                self,
                self.tr.t("reviewer_required_title"),
                self.tr.t("reviewer_required_body"),
                text=self.storage.get_state("last_reviewer", ""),
            )
            if not ok or not reviewer.strip():
                return False
            reviewer = reviewer.strip()
            self.reviewer_edit.setText(reviewer)
        recorder = self.recorder_edit.text().strip()
        if recorder and reviewer == recorder:
            if not self._confirm("reviewer_required_title", self.tr.t("reviewer_same_as_recorder")):
                return False
        self.storage.set_state("last_reviewer", reviewer)
        return True

    def set_entry_status(self, status: str) -> None:
        """One-click sign-off: move the current entry to a status and save."""
        if not self.current_record_id:
            return
        idx = self.status_combo.findData(status)
        if idx < 0 or self.status_combo.currentIndex() == idx:
            return
        self.status_combo.setCurrentIndex(idx)  # on_status_changed validates
        if self.status_combo.currentData() == status:
            self.save_current_record()
            self.refresh_records()

    def reissue_entry_no(self) -> None:
        if not self.current_record_id:
            return
        record = self.storage.get_record(self.current_record_id)
        if not record or record["status"] in {"review", "confirmed"}:
            return  # signed or under-review numbers must stay stable
        body = self.tr.t("confirm_reissue_entry_no").format(
            date=record["record_date"], old=record["entry_no"] or "—"
        )
        if not self._confirm("reissue_entry_no", body):
            return
        self.save_current_record()
        if self.storage.reissue_entry_no(self.current_record_id):
            self.load_record(self.current_record_id)
            self.refresh_records()

    def show_record_history(self) -> None:
        if not self.current_record_id:
            return
        self.save_current_record()
        dialog = RecordHistoryDialog(self.storage, self.current_record_id, self.tr, self)
        if dialog.exec() == QDialog.Accepted:
            self.dirty = False
            self.load_record(self.current_record_id)
            self.refresh_records()

    def update_status_badge(self) -> None:
        status = self.status_combo.currentData() or "draft"
        self.status_badge.set_status(status, self.tr.t(status), self.current_theme())

    def load_record(self, record_id: str) -> None:
        self.clear_blocks()
        if not record_id:
            self._set_editor_enabled(False)
            return
        record = self.storage.get_record(record_id)
        if not record:
            self._set_editor_enabled(False)
            return
        editors = (self.title_edit, self.status_combo, self.tags_edit, self.date_edit, self.recorder_edit, self.reviewer_edit)
        for widget in editors:
            widget.blockSignals(True)
        self.title_edit.setText(record["title"])
        idx = self.status_combo.findData(record["status"])
        self.status_combo.setCurrentIndex(max(0, idx))
        self.tags_edit.setText(tags_to_text(record["tags_json"]))
        self.date_edit.setDate(QDate.fromString(record["record_date"], "yyyy-MM-dd"))
        self.recorder_edit.setText(record["recorder"])
        self.reviewer_edit.setText(record["reviewer"])
        for widget in editors:
            widget.blockSignals(False)
        self._current_status = record["status"]
        if hasattr(self, "recorder_completer"):
            self.recorder_completer.model().setStringList(self.storage.distinct_people("recorder"))
            self.reviewer_completer.model().setStringList(self.storage.distinct_people("reviewer"))
        entry_no = record["entry_no"] or ""
        if entry_no:
            year_mismatch = len(entry_no) >= 8 and entry_no[4:8] != (record["record_date"] or "")[:4]
            if year_mismatch:
                self.entry_no_chip.setText("⚠ " + entry_no)
                self.entry_no_chip.setStyleSheet(warn_chip_style(self.current_theme(), base_pt()))
                self.entry_no_chip.setToolTip(self.tr.t("entry_no_year_mismatch"))
            else:
                self.entry_no_chip.setText(entry_no)
                self.entry_no_chip.setStyleSheet(chip_style(self.current_theme(), base_pt()))
                self.entry_no_chip.setToolTip("")
        else:
            self.entry_no_chip.setText("")
            self.entry_no_chip.setStyleSheet("")
            self.entry_no_chip.setToolTip("")
        self.update_status_badge()
        reviewed_at = record["reviewed_at"] if "reviewed_at" in record.keys() else ""
        self.status_badge.setToolTip(
            f"{self.tr.t('reviewed_at_label')}: {reviewed_at}" if reviewed_at else ""
        )
        self._set_editor_enabled(True)
        if hasattr(self, "reissue_action"):
            mismatch = bool(entry_no) and len(entry_no) >= 8 and entry_no[4:8] != (record["record_date"] or "")[:4]
            self.reissue_action.setVisible(mismatch and record["status"] in {"draft", "active", "problem"})

        for block in self.storage.list_blocks(record_id):
            widget = BlockWidget(self.storage, record_id, block, self.tr, self.mark_dirty, self.block_command, self.block_container)
            widget.title_edit.textChanged.connect(lambda _text: self.refresh_block_jump())
            self.block_widgets.append(widget)
            self.block_layout.addWidget(widget)
        self.refresh_block_jump()
        self._apply_editor_lock(record["status"] == "confirmed")
        self.dirty = False
        self._set_save_state("saved", self.tr.t("save_ready"))

    def clear_blocks(self) -> None:
        for widget in self.block_widgets:
            discard_widget(widget)
        self.block_widgets = []
        self.refresh_block_jump()

    def add_block(self, block_type: str) -> None:
        if not self.current_record_id:
            self._info("add_block", "no_record")
            return
        if not self.save_current_record():
            return
        block_type = block_type if block_type in BLOCK_TYPES else "text"
        defaults = {
            "text": {"text": ""},
        }
        self.storage.add_block(self.current_record_id, block_type, self.tr.t(block_type), defaults[block_type])
        self.load_record(self.current_record_id)
        if self.block_widgets:
            # Scroll to and focus the new block once the layout has settled.
            widget = self.block_widgets[-1]
            QTimer.singleShot(0, lambda w=widget: self._focus_block(w))

    def _focus_block(self, widget: BlockWidget) -> None:
        try:
            self.block_scroll.ensureWidgetVisible(widget)
            if widget.editor is not None:
                widget.editor.setFocus()
        except RuntimeError:
            pass  # widget destroyed by a concurrent reload

    def refresh_block_jump(self) -> None:
        if not hasattr(self, "block_jump_combo"):
            return
        previous = self.block_jump_combo.currentData()
        self.block_jump_combo.blockSignals(True)
        self.block_jump_combo.clear()
        text_widgets = [widget for widget in self.block_widgets if widget.effective_block_type == "text"]
        if text_widgets:
            self.block_jump_combo.setEnabled(True)
            self.block_jump_combo.addItem(self.tr.t("choose_content_block"), "")
            for index, widget in enumerate(text_widgets, start=1):
                title = widget.title_edit.text().strip() or self.tr.t("text")
                suffix = self.tr.t("collapsed_suffix") if widget.collapsed else ""
                self.block_jump_combo.addItem(f"{index}. {title}{suffix}", widget.block_id)
            if previous:
                idx = self.block_jump_combo.findData(previous)
                if idx >= 0:
                    self.block_jump_combo.setCurrentIndex(idx)
        else:
            self.block_jump_combo.addItem(self.tr.t("no_content_blocks"), "")
            self.block_jump_combo.setEnabled(False)
        self.block_jump_combo.blockSignals(False)
        self.update_toggle_all_blocks_button()

    def jump_to_block_from_combo(self, index: int) -> None:
        block_id = self.block_jump_combo.itemData(index)
        if block_id:
            self.jump_to_block(str(block_id))

    def jump_to_block(self, block_id: str) -> None:
        widget = next((w for w in self.block_widgets if w.block_id == block_id), None)
        if widget is None:
            return
        if widget.collapsed:
            widget.set_collapsed(False)
            self.refresh_block_jump()
        widget.title_edit.setFocus()
        widget.title_edit.setCursorPosition(0)
        QTimer.singleShot(0, lambda w=widget: self.scroll_block_to_top(w))

    def scroll_block_to_top(self, widget: "BlockWidget") -> None:
        try:
            point = widget.mapTo(self.block_container, widget.rect().topLeft())
        except RuntimeError:
            return
        self.block_scroll.verticalScrollBar().setValue(max(0, point.y() - 4))

    def update_toggle_all_blocks_button(self) -> None:
        if not hasattr(self, "toggle_all_blocks_btn"):
            return
        any_expanded = any(not widget.collapsed for widget in self.block_widgets)
        self.toggle_all_blocks_btn.setText(self.tr.t("collapse_all" if any_expanded else "expand_all"))

    def toggle_all_blocks(self) -> None:
        if not self.block_widgets:
            return
        collapse = any(not widget.collapsed for widget in self.block_widgets)
        changed = False
        for widget in self.block_widgets:
            if widget.collapsed != collapse:
                widget.set_collapsed(collapse, notify=False)
                changed = True
        if changed:
            self.mark_dirty()
            self.refresh_block_jump()

    def block_command(self, command: str, block_id: str) -> None:
        if command == "save":
            self.save_current_record()
            return
        if command == "reload":
            self.save_current_record()
            self.dirty = False
            self.load_record(self.current_record_id)
            return
        if command == "refresh_jump":
            self.refresh_block_jump()
            return
        if not self.save_current_record():
            return
        widget = next((w for w in self.block_widgets if w.block_id == block_id), None)
        if command == "delete":
            title = widget.title_edit.text() if widget else ""
            self.storage.delete_block(block_id)
            if widget:
                self.block_widgets.remove(widget)
                discard_widget(widget)
            shortcut = self.shortcut("undo_delete_block") or "Ctrl+Shift+Z"
            self.statusBar().showMessage(
                self.tr.t("block_deleted_hint").format(title=title, shortcut=shortcut), 6000
            )
            self.update_current_entry_card()
            self.refresh_block_jump()
        elif command in {"up", "down"}:
            if not widget:
                return
            index = self.block_widgets.index(widget)
            other = index - 1 if command == "up" else index + 1
            if other < 0 or other >= len(self.block_widgets):
                return
            self.storage.move_block(block_id, -1 if command == "up" else 1)
            # Swap in place: the live editors keep focus, caret and scroll.
            self.block_widgets[index], self.block_widgets[other] = (
                self.block_widgets[other],
                self.block_widgets[index],
            )
            self.block_layout.removeWidget(widget)
            self.block_layout.insertWidget(other, widget)
            self.refresh_block_jump()

    def undo_delete_block(self) -> None:
        if not self.current_record_id:
            return
        if not self.save_current_record():
            return
        if self.storage.restore_last_deleted_block(self.current_record_id):
            self.load_record(self.current_record_id)
            self.statusBar().showMessage(self.tr.t("restore_done").format(count=1), 4000)

    def restore_deleted_block(self) -> None:
        if not self.current_record_id:
            return
        if not self.save_current_record():
            return
        deleted_blocks = self.storage.list_deleted_blocks(self.current_record_id)
        if not deleted_blocks:
            self.statusBar().showMessage(self.tr.t("no_deleted_blocks"), 4000)
            return
        dialog = RestoreDeletedBlocksDialog(deleted_blocks, self.tr, self)
        if dialog.exec() != QDialog.Accepted:
            return
        restored = self.storage.restore_deleted_blocks(dialog.selected_block_ids())
        if restored:
            self.load_record(self.current_record_id)
            self.statusBar().showMessage(self.tr.t("restore_done").format(count=restored), 5000)

    def mark_dirty(self) -> None:
        self.dirty = True
        self._set_save_state("dirty", self.tr.t("save_dirty"))

    def _set_save_state(self, state: str, text: str) -> None:
        self.save_label.setText(text)
        if self.save_label.property("state") != state:
            self.save_label.setProperty("state", state)
            self.save_label.style().unpolish(self.save_label)
            self.save_label.style().polish(self.save_label)

    def save_current_record(self, quiet: bool = False) -> bool:
        """Persist the editor; returns False when the save failed.

        The dirty flag survives a failure so the autosave timer keeps
        retrying and closeEvent can warn instead of silently losing edits.
        """
        if not self.current_record_id or not self.dirty:
            return True
        if self._saving:
            return False  # re-entrant call while a modal error box is open
        self._saving = True
        try:
            self._set_save_state("saving", self.tr.t("save_saving"))
            date_text = self.date_edit.date().toString("yyyy-MM-dd")
            blocks = [
                (widget.block_id, *widget.serialize())
                for widget in self.block_widgets
            ]
            self.storage.save_record_snapshot(
                self.current_record_id,
                self.title_edit.text(),
                self.status_combo.currentData(),
                parse_tags(self.tags_edit.text()),
                date_text,
                self.recorder_edit.text(),
                self.reviewer_edit.text(),
                blocks,
            )
            self.storage.set_state("last_project_id", self.current_project_id)
            self.storage.set_state("last_record_id", self.current_record_id)
            self.dirty = False
            self._save_failed = False
            self._current_status = self.status_combo.currentData()
            self._set_save_state("saved", self.tr.t("save_ready"))
            self.update_current_entry_card()
            self.update_review_badge()
            return True
        except Exception as exc:
            self._set_save_state("error", self.tr.t("save_error"))
            self.statusBar().showMessage(f"{self.tr.t('save_error')}: {exc}", 8000)
            if not self._save_failed and not quiet:
                self._save_failed = True
                QMessageBox.critical(self, self.tr.t("save_error"), str(exc))
            else:
                self._save_failed = True
            return False
        finally:
            self._saving = False

    # --- export / import -------------------------------------------------

    def export_record(self) -> None:
        if not self.current_record_id:
            self._info("export", "no_record")
            return
        self.open_export_dialog("markdown", "record")

    def export_project(self) -> None:
        if not self.current_project_id:
            self._info("export", "no_project")
            return
        self.open_export_dialog("markdown", "project")

    def export_pdf(self) -> None:
        self.open_export_dialog("pdf")

    def export_word(self) -> None:
        self.open_export_dialog("docx")

    def open_export_dialog(self, preferred_format: str = "", preferred_scope: str = "") -> None:
        if not isinstance(preferred_format, str):
            preferred_format = ""
        self.save_current_record()
        if not self.current_project_id and not self.current_record_id and not self.storage.list_projects():
            self._info("export", "no_project")
            return
        dialog = ExportDialog(
            self.tr,
            bool(self.current_record_id),
            bool(self.current_project_id),
            preferred_format,
            preferred_scope,
            self,
            storage=self.storage,
            current_record_id=self.current_record_id or "",
            current_project_id=self.current_project_id or "",
        )
        if dialog.exec() != QDialog.Accepted:
            return
        scope = dialog.scope.currentData()
        fmt = dialog.format.currentData()
        options = dialog.export_options()
        try:
            if fmt == "markdown":
                if scope == "record":
                    path = export_record_markdown(self.storage, self.current_record_id, options=options)
                elif scope == "all_projects":
                    path = export_all_projects_markdown(self.storage, options=options)
                else:
                    path = export_project_markdown(self.storage, self.current_project_id, options=options)
            elif fmt == "pdf":
                if scope == "record":
                    path = export_record_pdf(self.storage, self.current_record_id, options=options)
                elif scope == "all_projects":
                    path = export_all_projects_pdf(self.storage, options=options)
                else:
                    path = export_project_pdf(self.storage, self.current_project_id, options=options)
            elif fmt == "docx":
                if scope == "record":
                    path = export_record_docx(self.storage, self.current_record_id, options=options)
                elif scope == "all_projects":
                    path = export_all_projects_docx(self.storage, options=options)
                else:
                    path = export_project_docx(self.storage, self.current_project_id, options=options)
            else:
                return
            self.report_export(path)
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("export"), str(exc))

    def export_package(self) -> None:
        self.save_current_record()
        if not self.current_project_id and not self.storage.list_projects():
            self._info("export_data_package", "no_project")
            return
        dialog = DataPackageExportDialog(
            self.storage,
            self.tr,
            self.current_project_id,
            self.current_record_id,
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        arguments = dialog.export_arguments()
        target = self._ask_package_destination(arguments["project_ids"])
        if target is None:
            return
        try:
            path = export_labpkg(self.storage, output_path=target, **arguments)
            self.report_export(path)
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("export_data_package"), str(exc))

    def _ask_package_destination(self, project_ids: list[str]) -> Path | None:
        """Let the package land on a USB stick or share, not just in exports/.

        A migration package exists to leave this computer; defaulting it into
        the app's own data folder makes the user hunt for it afterwards.
        """
        if len(project_ids) > 1:
            default_name = "LabNotebook-All-Projects.labpkg"
        else:
            project = self.storage.db.execute(
                "SELECT name FROM projects WHERE id = ?", (project_ids[0] if project_ids else "",)
            ).fetchone()
            name = sanitize_filename(str(project["name"])) if project else "LabNotebook"
            default_name = f"{name}.labpkg"
        default_dir = self.storage.data_dir / "exports"
        default_dir.mkdir(parents=True, exist_ok=True)
        chosen, _filter = QFileDialog.getSaveFileName(
            self,
            self.tr.t("package_choose_location"),
            str(default_dir / default_name),
            self.tr.t("lab_package_filter"),
        )
        if not chosen:
            return None
        target = Path(chosen)
        if target.suffix.lower() != ".labpkg":
            target = target.with_name(target.name + ".labpkg")
        return target

    def import_package(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(self, self.tr.t("import_package"), "", self.tr.t("lab_package_filter"))
        if not path:
            return
        try:
            manifest = inspect_labpkg(Path(path))
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("import_package"), str(exc))
            return
        target_name = ""
        if self.current_project_id:
            row = self.storage.db.execute(
                "SELECT name FROM projects WHERE id = ?", (self.current_project_id,)
            ).fetchone()
            target_name = str(row["name"]) if row else ""
        dialog = DataPackageImportDialog(
            self.tr,
            manifest,
            bool(self.current_project_id),
            target_name,
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            if dialog.selected_mode() == DataPackageImportDialog.MODE_MERGE:
                project_id = merge_labpkg_append(self.storage, Path(path), self.current_project_id)
            else:
                project_id = import_labpkg_as_copy(self.storage, Path(path))
            self.refresh_projects()
            self.select_project(project_id)
            self.statusBar().showMessage(self.tr.t("imported"), 5000)
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("import_package"), str(exc))

    # --- AI --------------------------------------------------------------

    def generate_ai_draft(self) -> None:
        self.save_current_record()
        if not self.current_record_id:
            self._info("ai_draft", "no_record")
            return
        settings = AISettings(
            self.config.config.get("ai_base_url", ""),
            self.config.config.get("ai_api_key", ""),
            self.config.config.get("ai_model", ""),
        )
        if not settings.ready:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Information)
            box.setWindowTitle(self.tr.t("ai_draft"))
            box.setText(self.tr.t("ai_not_ready"))
            open_settings = box.addButton(self.tr.t("settings"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is open_settings:
                self.open_settings()
            return
        if QMessageBox.question(self, self.tr.t("ai_draft"), self.tr.t("ai_context")) != QMessageBox.Yes:
            return
        try:
            context = self.storage.record_context_text(self.current_record_id)
            self.statusBar().showMessage(self.tr.t("ai_generating"))
            self.ai_button.setEnabled(False)
            self.start_ai_worker(settings, context, self.current_record_id)
        except Exception as exc:
            self.ai_button.setEnabled(True)
            QMessageBox.critical(self, self.tr.t("ai_draft"), str(exc))

    def start_ai_worker(self, settings: AISettings, context: str, record_id: str) -> None:
        if self.ai_thread and self.ai_thread.isRunning():
            self._info("ai_draft", "ai_running")
            return
        self.ai_thread = QThread(self)
        worker = AIWorker(settings, context)
        worker.moveToThread(self.ai_thread)
        self.ai_thread.started.connect(worker.run)
        worker.finished.connect(lambda result: self.finish_ai_draft(record_id, settings.model, result))
        worker.error.connect(self.ai_draft_failed)
        worker.finished.connect(self.ai_thread.quit)
        worker.error.connect(self.ai_thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.error.connect(worker.deleteLater)
        self.ai_thread.finished.connect(self.ai_thread.deleteLater)
        self.ai_thread.finished.connect(self.clear_ai_thread)
        self.ai_thread.start()

    def ai_draft_failed(self, message: str) -> None:
        self.ai_button.setEnabled(True)
        self.statusBar().clearMessage()
        QMessageBox.critical(self, self.tr.t("ai_draft"), message)

    def clear_ai_thread(self) -> None:
        self.ai_thread = None

    def _stop_ai_thread(self) -> None:
        if self.ai_thread and self.ai_thread.isRunning():
            self.ai_thread.quit()
            self.ai_thread.wait(2000)

    def finish_ai_draft(self, record_id: str, model: str, result: str) -> None:
        self.ai_button.setEnabled(True)
        self.storage.create_ai_log(record_id, "draft", model, "current record", result)
        if self.current_record_id == record_id:
            self.save_current_record()  # keep in-flight edits before reloading
        self.storage.add_block(record_id, "text", "AI Draft / AI 草稿", {"text": result})
        if self.current_record_id == record_id:
            self.load_record(record_id)
            if self.block_widgets:
                widget = self.block_widgets[-1]
                QTimer.singleShot(0, lambda w=widget: self._focus_block(w))
        self.statusBar().showMessage(self.tr.t("ai_done"), 5000)

    def report_export(self, path: Path) -> None:
        self.statusBar().showMessage(f"{self.tr.t('exported')}: {path}", 8000)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle(self.tr.t("export_done_title"))
        box.setText(str(path))
        open_file = box.addButton(self.tr.t("open_file_btn"), QMessageBox.AcceptRole)
        open_folder = box.addButton(self.tr.t("open_folder_btn"), QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is open_file:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif box.clickedButton() is open_folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    # --- misc tools ------------------------------------------------------

    def quick_capture(self) -> None:
        dialog = QuickCaptureDialog(self.tr, self)
        if dialog.exec() == QDialog.Accepted:
            try:
                record_id = self.storage.create_quick_capture(dialog.text(), dialog.attachments)
                self.refresh_projects()
                self.open_entry(record_id)
            except Exception as exc:
                QMessageBox.critical(self, self.tr.t("quick_capture"), str(exc))

    def open_settings(self) -> None:
        self.save_current_record()
        old_language = self.config.config.get("language", "zh")
        dialog = SettingsDialog(self.config, self.tr, self)
        if dialog.exec() == QDialog.Accepted:
            try:
                dialog.apply()
                self.config.save()
                self.apply_runtime_settings(rebuild_ui=old_language != self.config.config.get("language", "zh"))
                if not self.tray:
                    self.setup_tray()
                self.statusBar().showMessage(self.tr.t("settings_saved"), 5000)
            except Exception as exc:
                QMessageBox.critical(self, self.tr.t("settings"), str(exc))

    def open_samples(self) -> None:
        if not self.current_project_id:
            self._info("samples", "no_project")
            return
        dialog = LibraryDialog(self.storage, self.tr, "samples", self.current_project_id, self)
        dialog.exec()

    def open_resources(self) -> None:
        dialog = LibraryDialog(self.storage, self.tr, "resources", self.current_project_id, self)
        dialog.exec()

    def open_template_manager(self) -> None:
        TemplateManagerDialog(self.config, self.tr, self).exec()

    def export_diagnostics(self) -> None:
        try:
            path = export_diagnostic_zip(self.storage, self.config.config)
            self.report_export(path)
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("diagnostics"), str(exc))

    def backup_now(self) -> None:
        try:
            self.save_current_record()
            path = self.storage.create_basic_backup("manual")
            self.statusBar().showMessage(self.tr.t("backup_done").format(path=path), 8000)
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("backup_now"), str(exc))

    def open_recently_deleted(self) -> None:
        dialog = RecentlyDeletedDialog(self.storage, self.tr, self)
        if dialog.exec() == QDialog.Accepted and dialog.restored_record_id:
            record = self.storage.get_record(dialog.restored_record_id)
            if record:
                self.statusBar().showMessage(
                    self.tr.t("restore_record_done").format(title=record["title"] or self.tr.t("untitled")), 5000
                )
                self.open_entry(dialog.restored_record_id)
            self.refresh_dashboard()

    def open_global_search(self) -> None:
        dialog = GlobalSearchDialog(self.storage, self.tr, self)
        if dialog.exec() == QDialog.Accepted and dialog.selected_record_id:
            self.open_entry(dialog.selected_record_id)

    def _info(self, title_key: str, body_key: str) -> None:
        QMessageBox.information(self, self.tr.t(title_key), self.tr.t(body_key))

    def _confirm(self, title_key: str, body: str) -> bool:
        return (
            QMessageBox.question(
                self,
                self.tr.t(title_key),
                body,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        )

    def restore_backup(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr.t("restore_backup"),
            str(self.storage.data_dir / "backups"),
            "SQLite Backup (*.db)",
        )
        if not path:
            return
        body = self.tr.t("confirm_restore_backup").format(name=Path(path).name)
        if not self._confirm("restore_backup", body):
            return
        self.save_current_record()
        try:
            # Safety snapshot first: the restore overwrites the live database.
            snapshot = self.storage.create_basic_backup("manual")
            self.storage.restore_backup(Path(path))
        except Exception as exc:
            QMessageBox.critical(self, self.tr.t("restore_backup"), str(exc))
            return
        self.dirty = False
        self.current_record_id = ""
        self.current_project_id = ""
        self.refresh_projects()
        self.refresh_records()
        self.refresh_dashboard()
        self.refresh_todo_marks()
        self.refresh_todo_list()
        self.refresh_review()
        self.clear_editor()
        self.statusBar().showMessage(self.tr.t("restore_done_backup").format(path=snapshot), 10000)


class StatusBadge(QLabel):
    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setAlignment(Qt.AlignCenter)

    def set_status(self, status: str, label: str, theme: str) -> None:
        self.setText(label)
        self.setStyleSheet(badge_style(theme, status, base_pt()))


class EntryCard(QFrame):
    def __init__(
        self,
        record: Any,
        preview: str,
        translator: Translator,
        theme: str,
        on_click: Any,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.record_id = record["id"]
        self.source_project_id = record["project_id"]
        self.on_click = on_click
        self._drag_start: Any = None
        self.setObjectName("entryCard")
        self.setProperty("selected", False)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip(translator.t("drag_record_to_project_hint"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(5)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.date_label = QLabel()
        self.date_label.setObjectName("faint")
        self.badge = StatusBadge("")
        top.addWidget(self.date_label)
        top.addStretch(1)
        top.addWidget(self.badge)
        layout.addLayout(top)
        self.title_label = QLabel()
        self.title_label.setObjectName("entryTitle")
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)
        self.meta_label = QLabel()
        self.meta_label.setObjectName("muted")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)
        self.tags_widget = QWidget()
        self.tags_layout = QHBoxLayout(self.tags_widget)
        self.tags_layout.setContentsMargins(0, 2, 0, 0)
        self.tags_layout.setSpacing(5)
        layout.addWidget(self.tags_widget)
        self.apply(record, preview, translator, theme)

    def apply(self, record: Any, preview: str, translator: Translator, theme: str) -> None:
        date = record["record_date"] or ""
        entry_no = record["entry_no"] or ""
        self.date_label.setText(f"{date}    ·    {entry_no}" if entry_no else date)
        self.badge.set_status(record["status"], translator.t(record["status"]), theme)
        self.title_label.setText(record["title"] or translator.t("untitled"))
        self.meta_label.setText(preview or "")
        self.meta_label.setVisible(bool(preview))
        while self.tags_layout.count():
            item = self.tags_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                discard_widget(widget)
        tags = record_tags(record)
        for tag in tags[:3]:
            chip = QLabel("#  " + tag, self.tags_widget)
            chip.setStyleSheet(chip_style(theme, base_pt()))
            self.tags_layout.addWidget(chip)
        if len(tags) > 3:
            more = QLabel(f"+{len(tags) - 3}", self.tags_widget)
            more.setStyleSheet(chip_style(theme, base_pt()))
            more.setToolTip(", ".join(tags[3:]))
            self.tags_layout.addWidget(more)
        self.tags_layout.addStretch(1)
        self.tags_widget.setVisible(bool(tags))

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) != selected:
            self.setProperty("selected", selected)
            self.style().unpolish(self)
            self.style().polish(self)

    def keyPressEvent(self, event: Any) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.on_click(self.record_id)
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_start = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:
        if not (event.buttons() & Qt.LeftButton) or self._drag_start is None:
            super().mouseMoveEvent(event)
            return
        if (event.position().toPoint() - self._drag_start).manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return
        payload = {
            "record_id": self.record_id,
            "source_project_id": self.source_project_id,
        }
        mime = QMimeData()
        mime.setData(RECORD_ID_MIME, json.dumps(payload).encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pixmap = self.grab()
        if not pixmap.isNull():
            drag.setPixmap(pixmap)
            drag.setHotSpot(event.position().toPoint())
        self._drag_start = None
        drag.exec(Qt.MoveAction)

    def mouseReleaseEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton and self._drag_start is not None:
            self._drag_start = None
            self.on_click(self.record_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TodoDayCell(QFrame):
    clicked = Signal(QDate)
    addRequested = Signal(QDate)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.day = QDate.currentDate()
        self.setObjectName("calendarDay")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(4)
        self.day_label = QLabel("")
        self.day_label.setObjectName("calendarDayNumber")
        self.add_btn = QToolButton()
        self.add_btn.setText("+")
        self.add_btn.setObjectName("calendarAdd")
        self.add_btn.setToolTip("")
        self.add_btn.clicked.connect(lambda _checked=False: self.addRequested.emit(self.day))
        top.addWidget(self.day_label)
        top.addStretch(1)
        top.addWidget(self.add_btn)
        layout.addLayout(top)
        self.todo_rows: list[QLabel] = []
        for _ in range(3):
            label = QLabel("")
            label.setObjectName("calendarTodo")
            label.setWordWrap(False)
            label.setVisible(False)
            # Ignored: one long todo title must never widen the whole column.
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            layout.addWidget(label)
            self.todo_rows.append(label)
        self.more_label = QLabel("")
        self.more_label.setObjectName("calendarMore")
        self.more_label.setVisible(False)
        self.more_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        layout.addWidget(self.more_label)
        layout.addStretch(1)

    def apply(self, day: QDate, in_month: bool, selected: bool, today: bool, rows: list[Any], translator: Translator) -> None:
        self.day = day
        self.day_label.setText(str(day.day()))
        self.setProperty("outsideMonth", not in_month)
        self.setProperty("selected", selected)
        self.setProperty("today", today)
        self.day_label.setProperty("outsideMonth", not in_month)
        self.day_label.setProperty("today", today)
        open_rows = [row for row in rows if not row["done"]]
        done_rows = [row for row in rows if row["done"]]
        ordered = open_rows + done_rows
        for label, row in zip(self.todo_rows, ordered[:3]):
            prefix = "●" if not row["done"] else "✓"
            label.setProperty("fullText", f"{prefix} {row['title']}")
            label.setProperty("priority", row["priority"] if not row["done"] else "done")
            label.setToolTip(row["title"])
            label.setVisible(True)
        for label in self.todo_rows[len(ordered[:3]):]:
            label.setProperty("fullText", "")
            label.setText("")
            label.setToolTip("")
            label.setVisible(False)
        remaining = max(0, len(ordered) - 3)
        self.more_label.setText(translator.t("more_todos").format(count=remaining) if remaining else "")
        self.more_label.setVisible(bool(remaining))
        self.add_btn.setToolTip(translator.t("add_todo"))
        self._elide_rows()
        self._refresh_style()

    def _elide_rows(self) -> None:
        width = max(0, self.width() - 26)
        for label in self.todo_rows:
            full = label.property("fullText") or ""
            if full:
                label.setText(label.fontMetrics().elidedText(full, Qt.ElideRight, width))

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._elide_rows()

    def _refresh_style(self) -> None:
        self.style().unpolish(self)
        self.style().polish(self)
        self.day_label.style().unpolish(self.day_label)
        self.day_label.style().polish(self.day_label)
        for label in self.todo_rows:
            label.style().unpolish(label)
            label.style().polish(label)

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.day)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton:
            self.addRequested.emit(self.day)
            return
        super().mouseDoubleClickEvent(event)


class TodoMonthView(QWidget):
    dateSelected = Signal(QDate)
    addRequested = Signal(QDate)

    def __init__(self, translator: Translator, theme: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tr = translator
        self.theme = theme
        today = QDate.currentDate()
        self.current_month = QDate(today.year(), today.month(), 1)
        self.selected_date = today
        self.todos_by_date: dict[str, list[Any]] = {}
        self.setObjectName("todoMonthView")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        weekdays = QHBoxLayout()
        weekdays.setContentsMargins(2, 0, 2, 8)
        weekdays.setSpacing(0)
        weekday_labels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        if self.tr.language == "en":
            weekday_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for text in weekday_labels:
            label = QLabel(text)
            label.setObjectName("calendarWeekday")
            label.setAlignment(Qt.AlignCenter)
            weekdays.addWidget(label, 1)
        layout.addLayout(weekdays)
        grid_host = QWidget()
        grid_host.setObjectName("calendarGrid")
        grid = QGridLayout(grid_host)
        grid.setSpacing(1)
        grid.setContentsMargins(1, 1, 1, 1)
        self.cells: list[TodoDayCell] = []
        for row in range(6):
            grid.setRowStretch(row, 1)
            for col in range(7):
                cell = TodoDayCell(self)
                cell.clicked.connect(self.dateSelected.emit)
                cell.addRequested.connect(self._add_for_day)
                grid.addWidget(cell, row, col)
                grid.setColumnStretch(col, 1)
                self.cells.append(cell)
        layout.addWidget(grid_host, 1)
        self.refresh()

    def set_theme(self, theme: str) -> None:
        self.theme = theme

    def set_todos(self, rows: list[Any]) -> None:
        grouped: dict[str, list[Any]] = {}
        for row in rows:
            grouped.setdefault(row["due_date"], []).append(row)
        self.todos_by_date = grouped
        self.refresh()

    def show_month(self, month: QDate) -> None:
        self.current_month = QDate(month.year(), month.month(), 1)
        month_start = self.current_month
        month_end = month_start.addDays(month_start.daysInMonth() - 1)
        if self.selected_date < month_start or self.selected_date > month_end:
            self.selected_date = month_start
        self.refresh()

    def set_selected_date(self, day: QDate) -> None:
        if not day.isValid():
            return
        self.selected_date = day
        if day.year() != self.current_month.year() or day.month() != self.current_month.month():
            self.current_month = QDate(day.year(), day.month(), 1)
        self.refresh()

    def refresh(self) -> None:
        start = self.current_month.addDays(-(self.current_month.dayOfWeek() - 1))
        today = QDate.currentDate()
        for index, cell in enumerate(self.cells):
            day = start.addDays(index)
            key = day.toString("yyyy-MM-dd")
            cell.apply(
                day,
                day.month() == self.current_month.month(),
                day == self.selected_date,
                day == today,
                self.todos_by_date.get(key, []),
                self.tr,
            )

    def _add_for_day(self, day: QDate) -> None:
        self.set_selected_date(day)
        self.addRequested.emit(day)


class NewEntryDialog(QDialog):
    def __init__(
        self,
        config: ConfigManager,
        translator: Translator,
        default_recorder: str,
        default_template: str,
        default_date: QDate,
        parent: QWidget | None = None,
        recorder_history: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.tr = translator
        self._default_template = default_template
        self.setWindowTitle(translator.t("new_record"))
        self.setMinimumWidth(420)
        layout = QFormLayout(self)
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText(translator.t("title"))
        self.template_combo = QComboBox()
        manage = QToolButton()
        manage.setIcon(themed_icon("gear", QApplication.palette().placeholderText().color().name()))
        manage.setToolTip(translator.t("manage_templates"))
        manage.clicked.connect(self._manage_templates)
        template_row = QHBoxLayout()
        template_row.setContentsMargins(0, 0, 0, 0)
        template_row.setSpacing(6)
        template_row.addWidget(self.template_combo, 1)
        template_row.addWidget(manage)
        template_holder = QWidget()
        template_holder.setLayout(template_row)
        self._reload_templates()
        self.recorder_input = QLineEdit(default_recorder or "")
        if recorder_history:
            completer = QCompleter(recorder_history, self)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            self.recorder_input.setCompleter(completer)
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDate(default_date)
        layout.addRow(translator.t("title"), self.title_input)
        layout.addRow(translator.t("template"), template_holder)
        layout.addRow(translator.t("recorder"), self.recorder_input)
        layout.addRow(translator.t("date"), self.date_input)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.title_input.setFocus()

    def _reload_templates(self) -> None:
        current = self.template_combo.currentData() or self._default_template
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        for template_id, name, is_custom in iter_templates(self.tr):
            label = f"{name}  ·  {self.tr.t('custom')}" if is_custom else name
            self.template_combo.addItem(label, template_id)
        idx = self.template_combo.findData(current)
        self.template_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.template_combo.blockSignals(False)

    def _manage_templates(self) -> None:
        TemplateManagerDialog(self.config, self.tr, self).exec()
        self._reload_templates()

    def values(self) -> tuple[str, str, str, str]:
        return (
            self.title_input.text(),
            self.template_combo.currentData(),
            self.recorder_input.text(),
            self.date_input.date().toString("yyyy-MM-dd"),
        )


class TemplateManagerDialog(QDialog):
    def __init__(self, config: ConfigManager, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.tr = translator
        self.setWindowTitle(translator.t("manage_templates"))
        self.resize(520, 420)
        self.templates = [dict(item) for item in (config.config.get("custom_templates") or [])]
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self.edit_template())
        layout.addWidget(self.list, 1)
        self.empty_hint = QLabel(translator.t("no_custom_templates"))
        self.empty_hint.setObjectName("faint")
        layout.addWidget(self.empty_hint)
        row = QHBoxLayout()
        new_btn = QPushButton(translator.t("new_template"))
        new_btn.setObjectName("primary")
        new_btn.clicked.connect(self.new_template)
        edit_btn = QPushButton(translator.t("edit_template"))
        edit_btn.setObjectName("ghost")
        edit_btn.clicked.connect(self.edit_template)
        del_btn = QPushButton(translator.t("delete"))
        del_btn.setObjectName("ghost")
        del_btn.clicked.connect(self.delete_template)
        close_btn = QPushButton(translator.t("cancel"))
        close_btn.setObjectName("ghost")
        close_btn.clicked.connect(self.accept)
        row.addWidget(new_btn)
        row.addWidget(edit_btn)
        row.addWidget(del_btn)
        row.addStretch(1)
        row.addWidget(close_btn)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        for template in self.templates:
            item = QListWidgetItem(f"{template.get('name', '')}   ·   {len(template.get('sections', []))}")
            item.setData(Qt.UserRole, template.get("id"))
            self.list.addItem(item)
        self.empty_hint.setVisible(not self.templates)
        if self.templates:
            self.list.setCurrentRow(0)

    def _selected_index(self) -> int:
        item = self.list.currentItem()
        if not item:
            return -1
        template_id = item.data(Qt.UserRole)
        for index, template in enumerate(self.templates):
            if template.get("id") == template_id:
                return index
        return -1

    def _persist(self) -> None:
        self.config.config["custom_templates"] = self.templates
        self.config.save()
        set_custom_templates(self.templates)

    def new_template(self) -> None:
        dialog = TemplateEditDialog(self.tr, None, self)
        if dialog.exec() == QDialog.Accepted:
            self.templates.append(dialog.values())
            self._persist()
            self.refresh()

    def edit_template(self) -> None:
        index = self._selected_index()
        if index < 0:
            return
        dialog = TemplateEditDialog(self.tr, self.templates[index], self)
        if dialog.exec() == QDialog.Accepted:
            self.templates[index] = dialog.values()
            self._persist()
            self.refresh()

    def delete_template(self) -> None:
        index = self._selected_index()
        if index < 0:
            return
        name = self.templates[index].get("name", "")
        body = self.tr.t("confirm_delete_template").format(name=name)
        answer = QMessageBox.question(
            self, self.tr.t("confirm_delete"), body, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer == QMessageBox.Yes:
            del self.templates[index]
            self._persist()
            self.refresh()


class TemplateEditDialog(QDialog):
    def __init__(self, translator: Translator, definition: dict[str, Any] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tr = translator
        definition = definition or {}
        self.template_id = definition.get("id") or f"custom_{new_id()[:8]}"
        self.setWindowTitle(translator.t("edit_template") if definition else translator.t("new_template"))
        self.resize(540, 460)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_input = QLineEdit(definition.get("name", ""))
        form.addRow(translator.t("template_name"), self.name_input)
        layout.addLayout(form)
        self.sections: list[dict[str, str]] = [
            {
                "type": s.get("type", "text") if s.get("type", "text") in BLOCK_TYPES else "text",
                "title": s.get("title", ""),
            }
            for s in definition.get("sections", [])
        ]
        if not self.sections:
            self.sections.append({"type": "text", "title": ""})
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([translator.t("section_type"), translator.t("section_title")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)
        controls = QHBoxLayout()
        controls.setSpacing(6)
        for label, callback in [
            (translator.t("add_row"), self.add_section),
            (translator.t("del_row"), self.del_section),
            (translator.t("up"), self.move_up),
            (translator.t("down"), self.move_down),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("ghost")
            btn.clicked.connect(callback)
            controls.addWidget(btn)
        controls.addStretch(1)
        layout.addLayout(controls)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self.table.setRowCount(len(self.sections))
        for row, section in enumerate(self.sections):
            combo = QComboBox()
            for block_type in BLOCK_TYPES:
                combo.addItem(self.tr.t(block_type), block_type)
            combo.setCurrentIndex(max(0, combo.findData(section["type"])))
            self.table.setCellWidget(row, 0, combo)
            self.table.setItem(row, 1, QTableWidgetItem(section["title"]))

    def _sync_from_table(self) -> None:
        result: list[dict[str, str]] = []
        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 0)
            item = self.table.item(row, 1)
            block_type = combo.currentData() if combo else "text"
            result.append({"type": block_type, "title": item.text() if item else ""})
        self.sections = result

    def add_section(self) -> None:
        self._sync_from_table()
        self.sections.append({"type": "text", "title": ""})
        self._rebuild_table()
        self.table.setCurrentCell(len(self.sections) - 1, 1)

    def del_section(self) -> None:
        self._sync_from_table()
        row = self.table.currentRow()
        if 0 <= row < len(self.sections):
            del self.sections[row]
        self._rebuild_table()

    def move_up(self) -> None:
        self._sync_from_table()
        row = self.table.currentRow()
        if row > 0:
            self.sections[row - 1], self.sections[row] = self.sections[row], self.sections[row - 1]
            self._rebuild_table()
            self.table.setCurrentCell(row - 1, 1)

    def move_down(self) -> None:
        self._sync_from_table()
        row = self.table.currentRow()
        if 0 <= row < len(self.sections) - 1:
            self.sections[row + 1], self.sections[row] = self.sections[row], self.sections[row + 1]
            self._rebuild_table()
            self.table.setCurrentCell(row + 1, 1)

    def accept(self) -> None:
        self._sync_from_table()
        if not self.name_input.text().strip():
            QMessageBox.warning(self, self.tr.t("new_template"), self.tr.t("template_name_required"))
            return
        super().accept()

    def values(self) -> dict[str, Any]:
        return {"id": self.template_id, "name": self.name_input.text().strip(), "sections": self.sections}


class AutoHeightTextEdit(QTextEdit):
    """Text area that grows with its content instead of creating inner scrollbars."""

    def __init__(self, parent: QWidget | None = None, min_height: int = 72) -> None:
        super().__init__(parent)
        self._min_height = min_height
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(self._sync_height)

    def _sync_height(self, *_args: Any) -> None:
        height = max(self._min_height, int(self.document().size().height()) + 2 * self.frameWidth() + 8)
        if height != self.height():
            self.setFixedHeight(height)
            parent = self.parentWidget()
            while parent is not None:
                parent.updateGeometry()
                parent = parent.parentWidget()

    def resizeEvent(self, event: Any) -> None:
        # Width changes reflow the text; recompute after the new wrap.
        super().resizeEvent(event)
        self._sync_height()


class AttachmentTextEdit(AutoHeightTextEdit):
    """Text editor that accepts pasted images and stores Markdown source text."""

    def __init__(self, paste_image_callback: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._paste_image_callback = paste_image_callback
        self.setAcceptRichText(False)

    def insertFromMimeData(self, source: Any) -> None:
        if source.hasImage() and self._paste_image_callback():
            return
        if source.hasHtml():
            markdown = html_to_markdown_source(source.html())
            if markdown_contains_table(markdown):
                self._insert_markdown_paste(markdown)
                return
        super().insertFromMimeData(source)

    def _insert_markdown_paste(self, markdown: str) -> None:
        current = self.toPlainText()
        cursor_position = self.textCursor().position()
        before = current[:cursor_position]
        after = current[cursor_position:]
        text = markdown.strip()
        if before.strip() and not before.endswith("\n\n"):
            text = "\n\n" + text
        if after.strip() and not text.endswith("\n\n"):
            text = text + "\n\n"
        self.insertPlainText(text)


class MarkdownPreview(AutoHeightTextEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, min_height=96)
        self.setObjectName("markdownPreview")
        self.setReadOnly(True)
        self.setAcceptDrops(False)

    def set_source_markdown(self, markdown: str) -> None:
        set_markdown_document(self.document(), markdown)
        self._sync_height()


class AttachmentRow(QFrame):
    def __init__(
        self,
        ref_id: str,
        block_id: str,
        on_reorder: Any,
        on_files_drop: Any,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.ref_id = ref_id
        self.block_id = block_id
        self.on_reorder = on_reorder
        self.on_files_drop = on_files_drop
        self._drag_start: Any = None
        self.setAcceptDrops(True)

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_start = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:
        if not (event.buttons() & Qt.LeftButton) or self._drag_start is None:
            super().mouseMoveEvent(event)
            return
        if (event.position().toPoint() - self._drag_start).manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return
        mime = QMimeData()
        payload = {"block_id": self.block_id, "ref_id": self.ref_id}
        mime.setData(ATTACHMENT_REF_MIME, json.dumps(payload).encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)

    def _attachment_drag_payload(self, event: Any) -> dict[str, str] | None:
        if not event.mimeData().hasFormat(ATTACHMENT_REF_MIME):
            return None
        try:
            raw = bytes(event.mimeData().data(ATTACHMENT_REF_MIME)).decode("utf-8")
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
            return None
        if payload.get("block_id") != self.block_id or payload.get("ref_id") == self.ref_id:
            return None
        return {"block_id": str(payload.get("block_id")), "ref_id": str(payload.get("ref_id"))}

    def dragEnterEvent(self, event: Any) -> None:
        if self._attachment_drag_payload(event) or dropped_file_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: Any) -> None:
        if self._attachment_drag_payload(event) or dropped_file_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: Any) -> None:
        payload = self._attachment_drag_payload(event)
        if payload:
            after = event.position().y() >= self.height() / 2
            self.on_reorder(payload["ref_id"], self.ref_id, after)
            event.acceptProposedAction()
            return
        paths = dropped_file_paths(event.mimeData())
        if paths:
            self.on_files_drop(paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)


class BlockWidget(QFrame):
    def __init__(
        self,
        storage: LabStorage,
        record_id: str,
        block: Any,
        translator: Translator,
        on_changed: Any,
        on_command: Any,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage
        self.record_id = record_id
        self.block_id = block["id"]
        self.block_type = block["type"]
        self.effective_block_type = "text" if self.block_type in {"heading", "table"} else self.block_type
        self.tr = translator
        self.on_changed = on_changed
        self.on_command = on_command
        self.collapsed = bool(block["collapsed"])
        self.setObjectName("blockCard")
        self.setAcceptDrops(True)

        self.content = content_json(block)
        self.title_edit = QLineEdit(block["title"] or self.tr.t(self.effective_block_type))
        self.title_edit.setObjectName("blockTitle")
        self.title_edit.textChanged.connect(self.on_changed)

        muted = QApplication.palette().placeholderText().color().name()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(6)
        type_label = QLabel(self.tr.t(self.effective_block_type).upper())
        type_label.setObjectName("blockType")
        header.addWidget(type_label)
        header.addWidget(self.title_edit, 1)
        self._header_buttons: list[QToolButton] = []
        self.collapse_btn = QToolButton()
        self.collapse_btn.setIcon(themed_icon("chevron-right" if self.collapsed else "chevron-down", muted))
        self.collapse_btn.setToolTip(self.tr.t("collapse"))
        self.collapse_btn.clicked.connect(self.toggle_collapsed)
        header.addWidget(self.collapse_btn)
        for icon_name, key, command in [("arrow-up", "up", "up"), ("arrow-down", "down", "down")]:
            btn = QToolButton()
            btn.setIcon(themed_icon(icon_name, muted))
            btn.setToolTip(self.tr.t(key))
            btn.clicked.connect(lambda _checked=False, c=command: self.on_command(c, self.block_id))
            self._header_buttons.append(btn)
            header.addWidget(btn)
        find = QToolButton()
        find.setIcon(themed_icon("search", muted))
        find.setToolTip(self.tr.t("find_in_block"))
        find.clicked.connect(self.open_block_find)
        header.addWidget(find)
        history = QToolButton()
        history.setIcon(themed_icon("history", muted))
        history.setToolTip(self.tr.t("history"))
        history.clicked.connect(self.show_history)
        self._header_buttons.append(history)
        header.addWidget(history)
        delete = QToolButton()
        delete.setIcon(themed_icon("close", muted))
        delete.setToolTip(self.tr.t("delete"))
        delete.clicked.connect(lambda _checked=False: self.on_command("delete", self.block_id))
        self._header_buttons.append(delete)
        header.addWidget(delete)
        layout.addLayout(header)

        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(6)
        self.editor: Any = None
        self._lock_targets: list[QWidget] = []
        self._locked = False
        self.build_body()
        self.body.setVisible(not self.collapsed)
        layout.addWidget(self.body)

    def set_locked(self, locked: bool) -> None:
        """Read-only mode for confirmed (signed-off) entries."""
        self._locked = locked
        self.title_edit.setReadOnly(locked)
        if self.editor is not None:
            self.editor.setReadOnly(locked)
        for btn in self._header_buttons:
            btn.setEnabled(not locked)
        for widget in self._lock_targets:
            widget.setEnabled(not locked)

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self.collapsed)

    def set_collapsed(self, collapsed: bool, notify: bool = True) -> None:
        if self.collapsed == collapsed:
            return
        self.collapsed = collapsed
        self.body.setVisible(not self.collapsed)
        muted = QApplication.palette().placeholderText().color().name()
        self.collapse_btn.setIcon(themed_icon("chevron-right" if self.collapsed else "chevron-down", muted))
        self.collapse_btn.setToolTip(self.tr.t("expand") if self.collapsed else self.tr.t("collapse"))
        if notify:
            self.on_changed()
            self.on_command("refresh_jump", self.block_id)

    def build_body(self) -> None:
        if self.effective_block_type == "text":
            self.markdown_tabs = QTabWidget(self)
            self.markdown_tabs.setObjectName("markdownTabs")
            self.markdown_tabs.setAcceptDrops(False)
            self.markdown_tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.editor = AttachmentTextEdit(self.add_clipboard_image_attachment, self)
            self.editor.setAcceptDrops(False)
            self.editor.setPlainText(block_plain_text(self.block_type, self.content))
            self.editor.textChanged.connect(self.on_changed)
            self.editor.textChanged.connect(self.refresh_markdown_preview_if_visible)
            self.editor.textChanged.connect(self.refresh_heading_jump)
            self.markdown_preview = MarkdownPreview(self)
            self.markdown_preview.set_source_markdown(self.editor.toPlainText())
            self.heading_jump = QComboBox(self)
            self.heading_jump.setObjectName("headingJump")
            self.heading_jump.activated.connect(self.jump_to_heading)
            jump_row = QHBoxLayout()
            jump_row.setSpacing(6)
            jump_label = QLabel(self.tr.t("quick_jump"), self)
            jump_label.setObjectName("sectionTitle")
            jump_row.addWidget(jump_label)
            jump_row.addWidget(self.heading_jump, 1)
            self.body_layout.addLayout(jump_row)
            self.build_find_bar()
            self.markdown_tabs.addTab(self.editor, self.tr.t("markdown_source"))
            self.markdown_tabs.addTab(self.markdown_preview, self.tr.t("preview"))
            self.markdown_tabs.setCurrentWidget(self.markdown_preview)
            self.markdown_tabs.currentChanged.connect(self.markdown_tab_changed)
            self.body_layout.addWidget(self.markdown_tabs)
            self.refresh_heading_jump()
            self.final_result = QCheckBox(self.tr.t("final_result"))
            self.final_result.setChecked(bool(self.content.get("final_result")))
            self.final_result.stateChanged.connect(self.on_changed)
            self._lock_targets.append(self.final_result)
            self.body_layout.addWidget(self.final_result)
            self.build_text_attachments()
        elif self.block_type == "todo":
            self.done = QCheckBox(self.tr.t("done"))
            self.done.setChecked(bool(self.content.get("done")))
            self.has_due = QCheckBox(self.tr.t("due_date"))
            self.has_due.setChecked(bool(self.content.get("due_date")))
            self.todo_title = QLineEdit(self.content.get("title", ""))
            self.due_date = QDateEdit()
            self.due_date.setCalendarPopup(True)
            due = self.content.get("due_date") or ""
            self.due_date.setDate(QDate.fromString(due, "yyyy-MM-dd") if due else QDate.currentDate())
            self.due_date.setEnabled(self.has_due.isChecked())
            self.priority = QComboBox()
            for value in ["low", "normal", "high"]:
                self.priority.addItem(self.tr.t(value), value)
            self.priority.setCurrentIndex(max(0, self.priority.findData(self.content.get("priority") or "normal")))
            self.note = QTextEdit()
            self.note.setMaximumHeight(80)
            self.note.setPlainText(self.content.get("note", ""))
            self.has_due.stateChanged.connect(lambda _state: self.due_date.setEnabled(self.has_due.isChecked()))
            for widget in [self.done, self.has_due, self.todo_title, self.due_date, self.priority, self.note]:
                signal = getattr(widget, "textChanged", None) or getattr(widget, "stateChanged", None) or getattr(widget, "dateChanged", None) or getattr(widget, "currentIndexChanged", None)
                signal.connect(self.on_changed)
            form = QFormLayout()
            form.addRow("", self.done)
            form.addRow(self.tr.t("title"), self.todo_title)
            form.addRow("", self.has_due)
            form.addRow(self.tr.t("date"), self.due_date)
            form.addRow(self.tr.t("priority"), self.priority)
            form.addRow(self.tr.t("note"), self.note)
            self.body_layout.addLayout(form)
        elif self.block_type == "attachment":
            self.caption = QLineEdit(self.content.get("caption", ""))
            self.caption.textChanged.connect(self.on_changed)
            self.preview = QLabel()
            self.preview.setMinimumHeight(80)
            self.preview.setAlignment(Qt.AlignCenter)
            self.preview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            controls = QHBoxLayout()
            controls.setSpacing(6)
            add = QPushButton(self.tr.t("add_file"))
            add.setObjectName("ghost")
            add.clicked.connect(self.add_file)
            open_file = QPushButton(self.tr.t("open_file"))
            open_file.setObjectName("ghost")
            open_file.clicked.connect(self.open_file)
            primary = QPushButton(self.tr.t("primary"))
            primary.setObjectName("ghost")
            primary.clicked.connect(self.set_primary)
            controls.addWidget(add)
            controls.addWidget(open_file)
            controls.addWidget(primary)
            controls.addStretch(1)
            self.body_layout.addWidget(QLabel(self.tr.t("caption")))
            self.body_layout.addWidget(self.caption)
            self.body_layout.addLayout(controls)
            self.body_layout.addWidget(self.preview)
            self.refresh_attachment_preview()

    def markdown_tab_changed(self, _index: int) -> None:
        if getattr(self, "markdown_tabs", None) is not None and self.markdown_tabs.currentWidget() is self.markdown_preview:
            self.refresh_markdown_preview()

    def refresh_markdown_preview_if_visible(self) -> None:
        if getattr(self, "markdown_tabs", None) is not None and self.markdown_tabs.currentWidget() is self.markdown_preview:
            self.refresh_markdown_preview()

    def refresh_markdown_preview(self) -> None:
        if hasattr(self, "markdown_preview") and self.editor is not None:
            self.markdown_preview.set_source_markdown(self.editor.toPlainText())

    def build_find_bar(self) -> None:
        self.find_bar = QFrame(self)
        self.find_bar.setObjectName("blockFindBar")
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(8, 6, 8, 6)
        find_layout.setSpacing(6)
        self.find_input = QLineEdit(self.find_bar)
        self.find_input.setObjectName("searchEdit")
        self.find_input.setPlaceholderText(self.tr.t("find_in_block_placeholder"))
        self.find_input.textChanged.connect(lambda _text: self.find_in_block(reset=True))
        self.find_input.returnPressed.connect(lambda: self.find_in_block())
        find_layout.addWidget(self.find_input, 1)
        self.find_status = QLabel("", self.find_bar)
        self.find_status.setObjectName("findStatus")
        find_layout.addWidget(self.find_status)
        muted = QApplication.palette().placeholderText().color().name()
        for icon_name, tip_key, backward in [
            ("arrow-up", "find_previous", True),
            ("arrow-down", "find_next", False),
        ]:
            btn = QToolButton(self.find_bar)
            btn.setIcon(themed_icon(icon_name, muted))
            btn.setToolTip(self.tr.t(tip_key))
            btn.clicked.connect(lambda _checked=False, b=backward: self.find_in_block(backward=b))
            find_layout.addWidget(btn)
        close = QToolButton(self.find_bar)
        close.setIcon(themed_icon("close", muted))
        close.setToolTip(self.tr.t("close_find"))
        close.clicked.connect(self.close_block_find)
        find_layout.addWidget(close)
        escape = QShortcut(QKeySequence("Esc"), self.find_bar)
        escape.setContext(Qt.WidgetWithChildrenShortcut)
        escape.activated.connect(self.close_block_find)
        self.find_bar.setVisible(False)
        self.body_layout.addWidget(self.find_bar)

    def open_block_find(self) -> None:
        if self.effective_block_type != "text" or not hasattr(self, "find_bar"):
            return
        if self.collapsed:
            self.toggle_collapsed()
        self.find_bar.setVisible(True)
        active_editor = self.active_find_editor()
        selected_text = ""
        if active_editor is not None:
            selected_text = active_editor.textCursor().selectedText().replace("\u2029", "\n").strip()
        if selected_text and not self.find_input.text().strip():
            self.find_input.setText(selected_text)
        else:
            self.find_in_block(reset=not bool(self.find_input.text().strip()))
        self.find_input.setFocus()
        self.find_input.selectAll()

    def close_block_find(self) -> None:
        if hasattr(self, "find_bar"):
            self.find_bar.setVisible(False)
        active_editor = self.active_find_editor()
        if active_editor is not None:
            active_editor.setFocus()

    def active_find_editor(self) -> QTextEdit | None:
        if self.editor is None or not hasattr(self, "markdown_tabs"):
            return None
        if self.markdown_tabs.currentWidget() is self.markdown_preview:
            self.refresh_markdown_preview()
        active = self.markdown_tabs.currentWidget()
        if isinstance(active, QTextEdit):
            return active
        return self.editor

    def find_in_block(self, backward: bool = False, reset: bool = False) -> bool:
        if not hasattr(self, "find_input"):
            return False
        query = self.find_input.text()
        editor = self.active_find_editor()
        if editor is None or not query:
            self.find_status.setText("")
            return False
        text = editor.toPlainText()
        matches = self.find_match_ranges(text, query)
        if not matches:
            self.find_status.setText(self.tr.t("no_results"))
            return False
        cursor = editor.textCursor()
        if reset:
            cursor.setPosition(len(text) if backward else 0)
            editor.setTextCursor(cursor)
        flags = QTextDocument.FindFlag.FindBackward if backward else QTextDocument.FindFlags()
        found = editor.find(query, flags)
        if not found:
            cursor = editor.textCursor()
            cursor.setPosition(len(text) if backward else 0)
            editor.setTextCursor(cursor)
            found = editor.find(query, flags)
        if not found:
            self.find_status.setText(self.tr.t("no_results"))
            return False
        self.update_find_status(editor, matches)
        self.ensure_editor_cursor_visible(editor)
        return True

    def find_match_ranges(self, text: str, query: str) -> list[tuple[int, int]]:
        normalized_text = text.casefold()
        normalized_query = query.casefold()
        if not normalized_query:
            return []
        ranges: list[tuple[int, int]] = []
        start = 0
        while True:
            index = normalized_text.find(normalized_query, start)
            if index < 0:
                break
            end = index + len(query)
            ranges.append((index, end))
            start = end if end > index else index + 1
        return ranges

    def update_find_status(self, editor: QTextEdit, matches: list[tuple[int, int]]) -> None:
        position = editor.textCursor().selectionStart()
        current = 1
        for index, (start, end) in enumerate(matches, start=1):
            if start <= position <= end:
                current = index
                break
        self.find_status.setText(self.tr.t("find_match_count").format(current=current, count=len(matches)))

    def refresh_heading_jump(self) -> None:
        if not hasattr(self, "heading_jump") or self.editor is None:
            return
        headings = markdown_heading_positions(self.editor.toPlainText())
        self.heading_jump.blockSignals(True)
        self.heading_jump.clear()
        if headings:
            self.heading_jump.setEnabled(True)
            self.heading_jump.addItem(self.tr.t("choose_heading"), -1)
            for label, position in headings:
                self.heading_jump.addItem(label, position)
        else:
            self.heading_jump.addItem(self.tr.t("no_headings"), -1)
            self.heading_jump.setEnabled(False)
        self.heading_jump.blockSignals(False)

    def jump_to_heading(self, index: int) -> None:
        if not hasattr(self, "heading_jump") or self.editor is None:
            return
        position = self.heading_jump.itemData(index)
        if not isinstance(position, int) or position < 0:
            return
        if getattr(self, "markdown_tabs", None) is not None:
            self.markdown_tabs.setCurrentWidget(self.editor)
        cursor = self.editor.textCursor()
        cursor.setPosition(min(position, len(self.editor.toPlainText())))
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
        self.editor.ensureCursorVisible()
        self.ensure_heading_visible()

    def ensure_heading_visible(self) -> None:
        self.ensure_editor_cursor_visible(self.editor)

    def ensure_editor_cursor_visible(self, editor: QTextEdit | None) -> None:
        cursor_rect = editor.cursorRect(editor.textCursor()) if editor is not None else None
        if cursor_rect is None:
            return
        editor.ensureCursorVisible()
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if not isinstance(parent, QScrollArea) or parent.widget() is None:
            return
        target = editor.mapTo(parent.widget(), cursor_rect.topLeft())
        parent.verticalScrollBar().setValue(max(0, target.y() - 48))

    def build_text_attachments(self) -> None:
        header = QHBoxLayout()
        header.setSpacing(6)
        label = QLabel(self.tr.t("attachments"), self)
        label.setObjectName("sectionTitle")
        add = QPushButton(self.tr.t("add_file"), self)
        add.setObjectName("ghost")
        add.clicked.connect(self.add_text_attachment)
        self._lock_targets.append(add)
        header.addWidget(label)
        header.addStretch(1)
        header.addWidget(add)
        self.body_layout.addLayout(header)
        self.attachment_rows = QVBoxLayout()
        self.attachment_rows.setSpacing(6)
        self.body_layout.addLayout(self.attachment_rows)
        self.refresh_text_attachments()

    def refresh_text_attachments(self) -> None:
        if not hasattr(self, "attachment_rows"):
            return
        while self.attachment_rows.count():
            item = self.attachment_rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                discard_widget(widget)
        refs = self.storage.list_block_attachments(self.block_id)
        if not refs:
            empty = QLabel(self.tr.t("no_attachments"), self)
            empty.setObjectName("faint")
            self.attachment_rows.addWidget(empty)
            return
        for ref in refs:
            self.attachment_rows.addWidget(self.make_attachment_row(ref))
        if self._locked:
            for widget in self._lock_targets:
                widget.setEnabled(False)

    def _attachment_thumbnail(self, ref: Any) -> QLabel | None:
        """Inline preview for image attachments (gel photos, screenshots)."""
        if not (ref["mime_type"] or "").startswith("image/"):
            return None
        path = self.storage.data_dir / ref["stored_path"]
        cache_key = f"labnb:{ref['stored_path']}"
        pixmap = QPixmap()
        if not QPixmapCache.find(cache_key, pixmap):
            loaded = QPixmap(str(path))
            if loaded.isNull():
                return None
            dpr = self.devicePixelRatioF()
            pixmap = loaded.scaledToHeight(int(140 * dpr), Qt.SmoothTransformation)
            pixmap.setDevicePixelRatio(dpr)
            QPixmapCache.insert(cache_key, pixmap)
        if pixmap.isNull():
            return None
        thumb = QLabel(self)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        thumb.setPixmap(pixmap)
        thumb.setCursor(Qt.PointingHandCursor)
        thumb.setToolTip(self.tr.t("open_file"))
        ref_id = ref["id"]
        thumb.mousePressEvent = lambda _event, rid=ref_id: self.open_text_attachment(rid)  # type: ignore[method-assign]
        return thumb

    def make_attachment_row(self, ref: Any) -> QWidget:
        row = AttachmentRow(str(ref["id"]), self.block_id, self.reorder_text_attachment, self.add_text_attachment_paths, self)
        row.setObjectName("inlineAttachment")
        row.setToolTip(self.tr.t("drag_attachment_hint"))
        layout = QVBoxLayout(row)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)
        thumb = self._attachment_thumbnail(ref)
        if thumb is not None:
            layout.addWidget(thumb)
        info = QHBoxLayout()
        info.setSpacing(6)
        drag_handle = QLabel("::", row)
        drag_handle.setObjectName("faint")
        drag_handle.setToolTip(self.tr.t("drag_attachment_hint"))
        drag_handle.setCursor(Qt.OpenHandCursor)
        drag_handle.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        info.addWidget(drag_handle)
        name = attachment_display_name(ref)
        base_name = attachment_base_name(ref)
        if ref["is_primary"]:
            primary_label = QLabel("★", row)
            primary_label.setObjectName("muted")
            primary_label.setToolTip(self.tr.t("primary"))
            info.addWidget(primary_label)
        name_edit = QLineEdit(str(name), row)
        name_edit.setObjectName("attachmentName")
        name_edit.setToolTip(self.tr.t("attachment_name_hint").format(original=base_name))
        ref_id = ref["id"]
        name_edit.editingFinished.connect(
            lambda rid=ref_id, editor=name_edit, original=base_name: self.update_text_attachment_name(
                rid, editor.text(), original
            )
        )
        self._lock_targets.append(name_edit)
        info.addWidget(name_edit, 1)
        muted = QApplication.palette().placeholderText().color().name()
        for icon_name, tip_key, callback in [
            ("chevron-right", "open_file", lambda _checked=False, ref_id=ref["id"]: self.open_text_attachment(ref_id)),
            ("bookmark", "primary", lambda _checked=False, ref_id=ref["id"]: self.set_text_attachment_primary(ref_id)),
            ("trash", "delete", lambda _checked=False, ref_id=ref["id"], n=name: self.delete_text_attachment(ref_id, n)),
        ]:
            button = QToolButton(row)
            button.setIcon(themed_icon(icon_name, muted))
            button.setToolTip(self.tr.t(tip_key))
            button.clicked.connect(callback)
            self._lock_targets.append(button)
            info.addWidget(button)
        layout.addLayout(info)
        return row

    def update_text_attachment_name(self, ref_id: str, text: str, original_name: str) -> None:
        display_name = text.strip() or original_name
        stored_caption = "" if display_name == original_name else display_name
        ref = self.storage.get_attachment_ref(ref_id)
        if not ref:
            self.refresh_text_attachments()
            return
        if (ref["caption"] or "") != stored_caption:
            self.storage.update_attachment_caption(ref_id, stored_caption)
            self.refresh_text_attachments()
            self.on_changed()
        elif not text.strip():
            self.refresh_text_attachments()

    def add_text_attachment(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(self, self.tr.t("add_file"))
        if not path:
            return
        self.add_text_attachment_paths([path])

    def add_text_attachment_paths(self, paths: list[str]) -> None:
        if self.effective_block_type != "text":
            return
        added = 0
        first_ref = ""
        for path in paths:
            result = self.storage.add_attachment(self.record_id, self.block_id, path)
            first_ref = first_ref or result.ref_id
            added += 1
        if added and len(self.storage.list_block_attachments(self.block_id)) == added and first_ref:
            self.storage.set_primary_attachment(first_ref)
        self.refresh_text_attachments()
        self.on_changed()

    def add_clipboard_image_attachment(self) -> bool:
        if self.effective_block_type != "text":
            return False
        image = QApplication.clipboard().image()
        if image.isNull():
            return False
        temp_dir = self.storage.data_dir / "temp" / "clipboard"
        temp_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        source = temp_dir / f"clipboard-{stamp}-{new_id()[:8]}.png"
        if not image.save(str(source), "PNG"):
            return False
        try:
            had_attachments = bool(self.storage.list_block_attachments(self.block_id))
            result = self.storage.add_attachment(self.record_id, self.block_id, source, self.tr.t("pasted_screenshot"))
            if not had_attachments:
                self.storage.set_primary_attachment(result.ref_id)
        finally:
            source.unlink(missing_ok=True)
        self.refresh_text_attachments()
        self.on_changed()
        return True

    def open_text_attachment(self, ref_id: str) -> None:
        path = self.storage.attachment_abs_path(ref_id)
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def set_text_attachment_primary(self, ref_id: str) -> None:
        self.storage.set_primary_attachment(ref_id)
        self.refresh_text_attachments()
        self.on_changed()

    def reorder_text_attachment(self, source_ref_id: str, target_ref_id: str, after: bool) -> None:
        if self._locked:
            return
        self.storage.move_attachment_ref(source_ref_id, target_ref_id, after)
        self.refresh_text_attachments()
        self.on_changed()

    def delete_text_attachment(self, ref_id: str, name: str = "") -> None:
        body = self.tr.t("confirm_delete_attachment").format(name=name)
        answer = QMessageBox.question(
            self, self.tr.t("confirm_delete"), body, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer != QMessageBox.Yes:
            return
        self.storage.delete_attachment_ref(ref_id)
        self.refresh_text_attachments()
        self.on_changed()

    def add_file(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(self, self.tr.t("add_file"))
        if not path:
            return
        result = self.storage.add_attachment(self.record_id, self.block_id, path, self.caption.text())
        self.content["ref_id"] = result.ref_id
        if not self.title_edit.text().strip():
            self.title_edit.setText(result.original_name)
        self.refresh_attachment_preview()
        self.on_changed()

    def open_file(self) -> None:
        ref_id = self.content.get("ref_id")
        if not ref_id:
            return
        path = self.storage.attachment_abs_path(ref_id)
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def set_primary(self) -> None:
        ref_id = self.content.get("ref_id")
        if ref_id:
            self.storage.set_primary_attachment(ref_id)
            self.on_changed()

    def refresh_attachment_preview(self) -> None:
        ref_id = self.content.get("ref_id")
        if not ref_id:
            self.preview.setText("")
            return
        ref = self.storage.get_attachment_ref(ref_id)
        if not ref:
            self.preview.setText("")
            return
        path = self.storage.data_dir / ref["stored_path"]
        if (ref["mime_type"] or "").startswith("image/"):
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self.preview.setPixmap(pixmap.scaled(520, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                return
        self.preview.setText(f"{ref['original_name']} ({ref['size_bytes']} bytes)")

    def dragEnterEvent(self, event: Any) -> None:
        if self.effective_block_type == "text" and dropped_file_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: Any) -> None:
        if self.effective_block_type == "text" and dropped_file_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: Any) -> None:
        paths = dropped_file_paths(event.mimeData())
        if self.effective_block_type == "text" and paths:
            self.add_text_attachment_paths(paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def serialize(self) -> tuple[str, dict[str, Any], bool]:
        if self.effective_block_type == "text":
            content = {
                "text": self.editor.toPlainText(),
                "final_result": self.final_result.isChecked(),
                "attachments": [row["id"] for row in self.storage.list_block_attachments(self.block_id)],
            }
        elif self.block_type == "todo":
            content = {
                "title": self.todo_title.text(),
                "done": self.done.isChecked(),
                "due_date": self.due_date.date().toString("yyyy-MM-dd") if self.has_due.isChecked() else "",
                "priority": self.priority.currentData(),
                "note": self.note.toPlainText(),
            }
        elif self.block_type == "attachment":
            content = {"ref_id": self.content.get("ref_id", ""), "caption": self.caption.text()}
        else:
            content = {}
        return self.title_edit.text(), content, self.collapsed

    def show_history(self) -> None:
        self.on_command("save", self.block_id)
        dialog = BlockHistoryDialog(self.storage, self.block_id, self.tr, self)
        if dialog.exec() == QDialog.Accepted:
            self.on_command("reload", self.block_id)


class BlockHistoryDialog(QDialog):
    def __init__(self, storage: LabStorage, block_id: str, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.storage = storage
        self.block_id = block_id
        self.tr = translator
        self.setWindowTitle(self.tr.t("version_history"))
        self.resize(820, 520)
        layout = QHBoxLayout(self)
        self.versions = QListWidget()
        self.versions.currentItemChanged.connect(self.refresh_diff)
        layout.addWidget(self.versions, 1)
        right = QVBoxLayout()
        self.diff = QTextEdit()
        self.diff.setReadOnly(True)
        right.addWidget(self.diff, 1)
        buttons = QHBoxLayout()
        restore = QPushButton(self.tr.t("restore"))
        restore.setObjectName("primary")
        restore.clicked.connect(self.restore_selected)
        close = QPushButton(self.tr.t("cancel"))
        close.clicked.connect(self.reject)
        buttons.addWidget(restore)
        buttons.addWidget(close)
        right.addLayout(buttons)
        layout.addLayout(right, 2)
        self.load_versions()

    def load_versions(self) -> None:
        self.versions.clear()
        for version in self.storage.list_block_versions(self.block_id):
            item = QListWidgetItem(f"{version['created_at']} · {version['reason']}")
            item.setData(Qt.UserRole, version["id"])
            self.versions.addItem(item)
        if self.versions.count():
            self.versions.setCurrentRow(0)
        else:
            self.diff.setPlainText(self.tr.t("no_versions"))

    def refresh_diff(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if not current:
            return
        version_id = current.data(Qt.UserRole)
        version = self.storage.db.execute("SELECT * FROM block_versions WHERE id = ?", (version_id,)).fetchone()
        block = self.storage.get_block(self.block_id)
        if not version or not block:
            return
        old = block_to_text(version["title"], version["content_json"])
        new = block_to_text(block["title"], block["content_json"])
        diff = difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile="version",
            tofile="current",
            lineterm="",
        )
        self.diff.setPlainText("\n".join(diff) or self.tr.t("no_content_difference"))

    def restore_selected(self) -> None:
        item = self.versions.currentItem()
        if not item:
            return
        if self.storage.restore_block_version(item.data(Qt.UserRole)):
            self.accept()


class RestoreDeletedBlocksDialog(QDialog):
    def __init__(self, blocks: list[Any], translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.blocks = blocks
        self.tr = translator
        self.setWindowTitle(self.tr.t("restore_block"))
        self.resize(760, 500)
        layout = QHBoxLayout(self)

        left = QVBoxLayout()
        hint = QLabel(self.tr.t("restore_select_hint"))
        hint.setObjectName("faint")
        left.addWidget(hint)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.currentItemChanged.connect(self.refresh_preview)
        left.addWidget(self.list, 1)
        layout.addLayout(left, 1)

        right = QVBoxLayout()
        preview_title = QLabel(self.tr.t("preview"))
        preview_title.setObjectName("sectionTitle")
        right.addWidget(preview_title)
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        right.addWidget(self.preview, 1)
        buttons = QHBoxLayout()
        restore = QPushButton(self.tr.t("restore"))
        restore.setObjectName("primary")
        restore.clicked.connect(self.accept)
        cancel = QPushButton(self.tr.t("cancel"))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(restore)
        buttons.addWidget(cancel)
        right.addLayout(buttons)
        layout.addLayout(right, 2)

        self.load_blocks()

    def load_blocks(self) -> None:
        self.list.clear()
        for block in self.blocks:
            title = block["title"] or self.tr.t(block["type"])
            item = QListWidgetItem(f"{block['deleted_at']}  ·  {self.tr.t(block['type'])}  ·  {title}")
            item.setData(Qt.UserRole, block["id"])
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
            self.list.item(0).setSelected(True)

    def refresh_preview(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if not current:
            self.preview.clear()
            return
        block_id = current.data(Qt.UserRole)
        block = next((row for row in self.blocks if row["id"] == block_id), None)
        if not block:
            self.preview.clear()
            return
        self.preview.setPlainText(block_to_text(block["title"] or self.tr.t(block["type"]), block["content_json"]))

    def selected_block_ids(self) -> list[str]:
        return [item.data(Qt.UserRole) for item in self.list.selectedItems()]


class RecordHistoryDialog(QDialog):
    """Read/restore path for record-level versions (title/status/sign-off)."""

    def __init__(self, storage: LabStorage, record_id: str, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.storage = storage
        self.record_id = record_id
        self.tr = translator
        self.setWindowTitle(self.tr.t("record_history"))
        self.resize(760, 460)
        layout = QHBoxLayout(self)
        self.versions = QListWidget()
        self.versions.currentItemChanged.connect(self.refresh_preview)
        layout.addWidget(self.versions, 1)
        right = QVBoxLayout()
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        right.addWidget(self.preview, 1)
        buttons = QHBoxLayout()
        restore = QPushButton(self.tr.t("restore"))
        restore.setObjectName("primary")
        restore.clicked.connect(self.restore_selected)
        close = QPushButton(self.tr.t("cancel"))
        close.clicked.connect(self.reject)
        buttons.addWidget(restore)
        buttons.addWidget(close)
        right.addLayout(buttons)
        layout.addLayout(right, 2)
        self.load_versions()

    def load_versions(self) -> None:
        self.versions.clear()
        for version in self.storage.list_record_versions(self.record_id):
            item = QListWidgetItem(f"{version['created_at']} · {self.tr.t(version['status'])} · {version['reason']}")
            item.setData(Qt.UserRole, version["id"])
            self.versions.addItem(item)
        if self.versions.count():
            self.versions.setCurrentRow(0)
        else:
            self.preview.setPlainText(self.tr.t("no_versions"))

    def refresh_preview(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if not current:
            return
        version = self.storage.db.execute(
            "SELECT * FROM record_versions WHERE id = ?", (current.data(Qt.UserRole),)
        ).fetchone()
        if not version:
            return
        keys = version.keys()
        lines = [
            f"{self.tr.t('title')}: {version['title']}",
            f"{self.tr.t('status')}: {self.tr.t(version['status'])}",
            f"{self.tr.t('date')}: {version['record_date']}",
            f"{self.tr.t('tags')}: {tags_to_text(version['tags_json'])}",
        ]
        if "recorder" in keys:
            lines.append(f"{self.tr.t('recorder')}: {version['recorder']}")
        if "reviewer" in keys:
            lines.append(f"{self.tr.t('reviewer')}: {version['reviewer']}")
        self.preview.setPlainText("\n".join(lines))

    def restore_selected(self) -> None:
        item = self.versions.currentItem()
        if not item:
            return
        if self.storage.restore_record_version(item.data(Qt.UserRole)):
            self.accept()


class RecentlyDeletedDialog(QDialog):
    """Trash for soft-deleted entries — deletion stops being irreversible."""

    def __init__(self, storage: LabStorage, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.storage = storage
        self.tr = translator
        self.restored_record_id = ""
        self.setWindowTitle(self.tr.t("recently_deleted"))
        self.resize(640, 420)
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.empty_hint = QLabel(self.tr.t("no_deleted_records"))
        self.empty_hint.setObjectName("faint")
        layout.addWidget(self.empty_hint)
        buttons = QHBoxLayout()
        restore = QPushButton(self.tr.t("restore"))
        restore.setObjectName("primary")
        restore.clicked.connect(self.restore_selected)
        close = QPushButton(self.tr.t("cancel"))
        close.clicked.connect(self.reject)
        buttons.addStretch(1)
        buttons.addWidget(restore)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.load_records()

    def load_records(self) -> None:
        self.list.clear()
        rows = self.storage.list_deleted_records()
        for row in rows:
            title = row["title"] or self.tr.t("untitled")
            entry_no = f"  ·  {row['entry_no']}" if row["entry_no"] else ""
            item = QListWidgetItem(f"{row['deleted_at']}  ·  {row['project_name']}  ·  {title}{entry_no}")
            item.setData(Qt.UserRole, row["id"])
            self.list.addItem(item)
        self.empty_hint.setVisible(not rows)
        if rows:
            self.list.setCurrentRow(0)

    def restore_selected(self) -> None:
        item = self.list.currentItem()
        if not item:
            return
        record_id = item.data(Qt.UserRole)
        if self.storage.restore_deleted_record(record_id):
            self.restored_record_id = record_id
            self.accept()


class GlobalSearchDialog(QDialog):
    """Cross-project content search ('which entry mentioned this reagent?')."""

    def __init__(self, storage: LabStorage, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.storage = storage
        self.tr = translator
        self.selected_record_id = ""
        self.setWindowTitle(self.tr.t("global_search"))
        self.resize(640, 480)
        layout = QVBoxLayout(self)
        self.search_input = QLineEdit()
        self.search_input.setObjectName("searchEdit")
        self.search_input.setPlaceholderText(self.tr.t("global_search_hint"))
        layout.addWidget(self.search_input)
        self.results = QListWidget()
        self.results.itemActivated.connect(self._open_item)
        self.results.itemDoubleClicked.connect(self._open_item)
        layout.addWidget(self.results, 1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("faint")
        layout.addWidget(self.count_label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.run_search)
        self.search_input.textChanged.connect(lambda _text: self._timer.start())
        self.search_input.returnPressed.connect(self._open_first)
        self.search_input.setFocus()

    def run_search(self) -> None:
        self.results.clear()
        text = self.search_input.text().strip()
        if not text:
            self.count_label.setText("")
            return
        rows = self.storage.search_records(text)
        for row in rows:
            title = row["title"] or self.tr.t("untitled")
            entry_no = f"  ·  {row['entry_no']}" if row["entry_no"] else ""
            item = QListWidgetItem(
                f"{row['project_name']}  ·  {title}{entry_no}\n{row['record_date']}  ·  {self.tr.t(row['status'])}"
            )
            item.setData(Qt.UserRole, row["id"])
            self.results.addItem(item)
        self.count_label.setText(
            self.tr.t("results_count").format(count=len(rows)) if rows else self.tr.t("no_results")
        )
        if rows:
            self.results.setCurrentRow(0)

    def _open_first(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
            self.run_search()
        if self.results.count():
            self._open_item(self.results.item(max(0, self.results.currentRow())))

    def _open_item(self, item: QListWidgetItem | None) -> None:
        if not item:
            return
        self.selected_record_id = item.data(Qt.UserRole)
        self.accept()


def block_to_text(title: str, content_json: str) -> str:
    try:
        content = json.loads(content_json or "{}")
    except json.JSONDecodeError:
        content = {}
    return f"{title}\n{json.dumps(content, ensure_ascii=False, indent=2)}"


class TextPrompt(QDialog):
    def __init__(self, title: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(360)
        layout = QFormLayout(self)
        self.edit = QLineEdit()
        layout.addRow(label, self.edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def get_text(parent: QWidget, title: str, label: str) -> tuple[str, bool]:
        dialog = TextPrompt(title, label, parent)
        ok = dialog.exec() == QDialog.Accepted
        return dialog.edit.text(), ok


class CalendarTodoDialog(QDialog):
    def __init__(
        self,
        translator: Translator,
        default_date: QDate,
        todo: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tr = translator
        self.setWindowTitle(self.tr.t("edit_todo") if todo else self.tr.t("add_todo"))
        self.setMinimumWidth(440)
        layout = QFormLayout(self)
        self.title_input = QLineEdit(todo["title"] if todo else "")
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        todo_date = QDate.fromString(todo["due_date"], "yyyy-MM-dd") if todo else default_date
        self.date_input.setDate(todo_date if todo_date.isValid() else QDate.currentDate())
        self.priority_input = QComboBox()
        for value in ["low", "normal", "high"]:
            self.priority_input.addItem(self.tr.t(value), value)
        self.priority_input.setCurrentIndex(max(0, self.priority_input.findData(todo["priority"] if todo else "normal")))
        self.done_input = QCheckBox(self.tr.t("done"))
        self.done_input.setChecked(bool(todo["done"]) if todo else False)
        self.note_input = QTextEdit()
        self.note_input.setMaximumHeight(110)
        self.note_input.setPlainText(todo["note"] if todo else "")
        layout.addRow(self.tr.t("title"), self.title_input)
        layout.addRow(self.tr.t("date"), self.date_input)
        layout.addRow(self.tr.t("priority"), self.priority_input)
        layout.addRow("", self.done_input)
        layout.addRow(self.tr.t("note"), self.note_input)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.title_input.setFocus()

    def accept(self) -> None:
        if not self.title_input.text().strip():
            QMessageBox.warning(self, self.tr.t("add_todo"), self.tr.t("todo_title_required"))
            return
        super().accept()

    def values(self) -> dict[str, Any]:
        return {
            "title": self.title_input.text(),
            "due_date": self.date_input.date().toString("yyyy-MM-dd"),
            "priority": self.priority_input.currentData(),
            "done": self.done_input.isChecked(),
            "note": self.note_input.toPlainText(),
        }


class QuickCaptureDialog(QDialog):
    def __init__(self, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tr = translator
        self.attachments: list[str] = []
        self.setWindowTitle(self.tr.t("quick_capture"))
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        self.text_edit = QTextEdit()
        self.text_edit.setPlaceholderText(self.tr.t("quick_text"))
        layout.addWidget(self.text_edit)
        self.files_label = QLabel("")
        self.files_label.setObjectName("muted")
        layout.addWidget(self.files_label)
        add_files = QPushButton(self.tr.t("attach_files"))
        add_files.setObjectName("ghost")
        add_files.clicked.connect(self.add_files)
        layout.addWidget(add_files)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add_files(self) -> None:
        paths, _filter = QFileDialog.getOpenFileNames(self, self.tr.t("attach_files"))
        self.attachments.extend(paths)
        self.files_label.setText("\n".join(Path(p).name for p in self.attachments))

    def text(self) -> str:
        return self.text_edit.toPlainText()


class AIWorker(QObject):
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, settings: AISettings, context: str) -> None:
        super().__init__()
        self.settings = settings
        self.context = context

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(generate_lab_draft(self.settings, self.context))
        except Exception as exc:
            self.error.emit(str(exc))


class DataPackageExportDialog(QDialog):
    """Choose what crosses to the other computer.

    Three explicit scopes replace the old always-on checkbox tree: the tree is
    only meaningful for a manual pick, and a whole-project or whole-notebook
    export must never be silently narrowed by whatever the tree happened to
    hold.
    """

    SCOPE_SELECTED = "selected"
    SCOPE_PROJECT = "project"
    SCOPE_ALL = "all_projects"

    def __init__(
        self,
        storage: LabStorage,
        translator: Translator,
        current_project_id: str = "",
        current_record_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage
        self.tr = translator
        self.current_record_id = current_record_id
        self._syncing = False
        self.scope_values = [self.SCOPE_SELECTED, self.SCOPE_PROJECT, self.SCOPE_ALL]
        self._scope = self.SCOPE_SELECTED if current_record_id else self.SCOPE_PROJECT
        self.setWindowTitle(self.tr.t("export_data_package"))
        self.resize(640, 720)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)
        title = QLabel(self.tr.t("export_data_package"))
        title.setObjectName("dialogTitle")
        subtitle = QLabel(self.tr.t("package_export_subtitle"))
        subtitle.setObjectName("dialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        scope_card = QFrame()
        scope_card.setObjectName("formCard")
        scope_layout = QVBoxLayout(scope_card)
        scope_layout.setContentsMargins(14, 12, 14, 14)
        scope_layout.setSpacing(9)
        scope_heading = QLabel(self.tr.t("package_export_scope"))
        scope_heading.setObjectName("formCardTitle")
        scope_layout.addWidget(scope_heading)
        self.scope_buttons: list[QPushButton] = []
        for value, label_key, hint_key in [
            (self.SCOPE_SELECTED, "package_export_selected_records", "package_export_selected_records_hint"),
            (self.SCOPE_PROJECT, "package_export_current_project", "package_export_current_project_hint"),
            (self.SCOPE_ALL, "package_export_all_projects", "package_export_all_projects_hint"),
        ]:
            button = QPushButton(self.tr.t(label_key))
            button.setObjectName("formatTile")
            button.setCheckable(True)
            button.setProperty("scopeValue", value)
            button.clicked.connect(lambda _checked, v=value: self.select_scope(v))
            hint = QLabel(self.tr.t(hint_key))
            hint.setObjectName("tileHint")
            hint.setWordWrap(True)
            scope_layout.addWidget(button)
            scope_layout.addWidget(hint)
            self.scope_buttons.append(button)

        project_row = QHBoxLayout()
        project_row.setSpacing(8)
        project_label = QLabel(self.tr.t("package_project"))
        project_label.setObjectName("muted")
        self.project_combo = QComboBox()
        for project in self.storage.list_projects():
            self.project_combo.addItem(project["name"], project["id"])
        if current_project_id:
            index = self.project_combo.findData(current_project_id)
            if index >= 0:
                self.project_combo.setCurrentIndex(index)
        self.project_combo.currentIndexChanged.connect(self.load_tree)
        project_row.addWidget(project_label)
        project_row.addWidget(self.project_combo, 1)
        scope_layout.addLayout(project_row)

        self.summary = QLabel("")
        self.summary.setObjectName("scopeSummary")
        self.summary.setWordWrap(True)
        scope_layout.addWidget(self.summary)
        root.addWidget(scope_card)

        self.selection_card = QFrame()
        self.selection_card.setObjectName("formCard")
        selection_layout = QVBoxLayout(self.selection_card)
        selection_layout.setContentsMargins(14, 12, 14, 14)
        selection_layout.setSpacing(9)
        selection_heading = QLabel(self.tr.t("package_selection"))
        selection_heading.setObjectName("formCardTitle")
        selection_layout.addWidget(selection_heading)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(180)
        self.tree.itemChanged.connect(self.item_changed)
        selection_layout.addWidget(self.tree, 1)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        select_all = QPushButton(self.tr.t("select_all"))
        select_all.setObjectName("ghost")
        select_all.clicked.connect(lambda: self.set_all_checked(Qt.Checked))
        clear = QPushButton(self.tr.t("clear"))
        clear.setObjectName("ghost")
        clear.clicked.connect(lambda: self.set_all_checked(Qt.Unchecked))
        controls.addWidget(select_all)
        controls.addWidget(clear)
        controls.addStretch(1)
        selection_layout.addLayout(controls)
        root.addWidget(self.selection_card, 1)

        extras_card = QFrame()
        extras_card.setObjectName("formCard")
        extras_layout = QVBoxLayout(extras_card)
        extras_layout.setContentsMargins(14, 12, 14, 14)
        extras_layout.setSpacing(6)
        extras_heading = QLabel(self.tr.t("export_content"))
        extras_heading.setObjectName("formCardTitle")
        extras_layout.addWidget(extras_heading)
        self.include_samples = QCheckBox(self.tr.t("include_project_samples"))
        self.include_samples.setChecked(True)
        self.include_resources = QCheckBox(self.tr.t("include_global_resources"))
        self.include_resources.setChecked(False)
        extras_layout.addWidget(self.include_samples)
        extras_layout.addWidget(self.include_resources)
        hint = QLabel(self.tr.t("package_file_hint"))
        hint.setObjectName("tileHint")
        hint.setWordWrap(True)
        extras_layout.addWidget(hint)
        root.addWidget(extras_card)

        footer = QFrame()
        footer.setObjectName("dialogFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 10, 0, 0)
        footer_layout.setSpacing(8)
        footer_layout.addStretch(1)
        cancel = QPushButton(self.tr.t("cancel"))
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        self.export_btn = QPushButton(self.tr.t("export_run"))
        self.export_btn.setObjectName("primary")
        self.export_btn.setDefault(True)
        self.export_btn.clicked.connect(self.accept)
        footer_layout.addWidget(cancel)
        footer_layout.addWidget(self.export_btn)
        root.addWidget(footer)

        self.load_tree()
        self.select_scope(self._scope)

    # -- scope -----------------------------------------------------------

    def selected_scope(self) -> str:
        return self._scope

    def select_scope(self, value: str) -> None:
        self._scope = value if value in self.scope_values else self.SCOPE_PROJECT
        for button in self.scope_buttons:
            button.setChecked(str(button.property("scopeValue")) == self._scope)
        manual = self._scope == self.SCOPE_SELECTED
        self.selection_card.setVisible(manual)
        self.project_combo.setEnabled(self._scope != self.SCOPE_ALL)
        if manual and not any(self.selection()):
            # The tile promises "only what you tick"; entering the scope with
            # nothing ticked would deliver a dead export button instead.
            self.set_all_checked(Qt.Checked)
        self.refresh_summary()

    def current_project_id(self) -> str:
        return self.project_combo.currentData() or ""

    def target_project_ids(self) -> list[str]:
        if self._scope == self.SCOPE_ALL:
            return [project["id"] for project in self.storage.list_projects()]
        return [self.current_project_id()]

    def refresh_summary(self) -> None:
        project_ids = [pid for pid in self.target_project_ids() if pid]
        if self._scope == self.SCOPE_SELECTED:
            full_records, blocks_by_record = self.selection()
            records = len(set(full_records) | set(blocks_by_record))
        else:
            records = sum(len(self.storage.list_records(pid)) for pid in project_ids)
        self.summary.setText(
            self.tr.t("package_selection_summary").format(projects=len(project_ids), records=records)
        )
        self.summary.setProperty("level", "warn" if records == 0 else "")
        _repolish(self.summary)
        self.export_btn.setEnabled(records > 0)

    # -- selection tree ---------------------------------------------------

    def _make_checkable(self, item: QTreeWidgetItem, checked: bool = False) -> None:
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(0, Qt.Checked if checked else Qt.Unchecked)

    def load_tree(self) -> None:
        self._syncing = True
        self.tree.clear()
        project_id = self.current_project_id()
        for record in self.storage.list_records(project_id):
            record_item = QTreeWidgetItem([f"{record['record_date']}  ·  {record['title']}"])
            record_item.setData(0, Qt.UserRole, "record")
            record_item.setData(0, Qt.UserRole + 1, record["id"])
            checked = bool(self.current_record_id and record["id"] == self.current_record_id)
            self._make_checkable(record_item, checked)
            for block in self.storage.list_blocks(record["id"]):
                title = block["title"] or self.tr.t(block["type"])
                block_item = QTreeWidgetItem([f"{self.tr.t(block['type'])}  ·  {title}"])
                block_item.setData(0, Qt.UserRole, "block")
                block_item.setData(0, Qt.UserRole + 1, block["id"])
                block_item.setData(0, Qt.UserRole + 2, record["id"])
                self._make_checkable(block_item, checked)
                record_item.addChild(block_item)
            self.tree.addTopLevelItem(record_item)
            record_item.setExpanded(checked)
            if checked:
                # The pre-ticked entry is the one the user came in with; it
                # must not be somewhere below the fold.
                self.tree.scrollToItem(record_item)
        if not self.current_record_id:
            self.set_all_checked(Qt.Checked)
        self._syncing = False
        self.refresh_summary()

    def set_all_checked(self, state: Qt.CheckState) -> None:
        self._syncing = True
        for index in range(self.tree.topLevelItemCount()):
            record_item = self.tree.topLevelItem(index)
            record_item.setCheckState(0, state)
            for child_index in range(record_item.childCount()):
                record_item.child(child_index).setCheckState(0, state)
        self._syncing = False
        self.refresh_summary()

    def item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._syncing or column != 0:
            return
        self._syncing = True
        item_type = item.data(0, Qt.UserRole)
        if item_type == "record":
            state = item.checkState(0)
            for index in range(item.childCount()):
                item.child(index).setCheckState(0, state)
        elif item_type == "block":
            parent = item.parent()
            if parent is not None:
                states = [parent.child(index).checkState(0) for index in range(parent.childCount())]
                if all(state == Qt.Checked for state in states):
                    parent.setCheckState(0, Qt.Checked)
                elif all(state == Qt.Unchecked for state in states):
                    parent.setCheckState(0, Qt.Unchecked)
                else:
                    parent.setCheckState(0, Qt.PartiallyChecked)
        self._syncing = False
        self.refresh_summary()

    def selection(self) -> tuple[list[str], dict[str, list[str]]]:
        full_records: list[str] = []
        blocks_by_record: dict[str, list[str]] = {}
        for index in range(self.tree.topLevelItemCount()):
            record_item = self.tree.topLevelItem(index)
            record_id = record_item.data(0, Qt.UserRole + 1)
            state = record_item.checkState(0)
            if state == Qt.Checked:
                full_records.append(record_id)
                continue
            block_ids = [
                record_item.child(child_index).data(0, Qt.UserRole + 1)
                for child_index in range(record_item.childCount())
                if record_item.child(child_index).checkState(0) == Qt.Checked
            ]
            if block_ids:
                blocks_by_record[record_id] = block_ids
        return full_records, blocks_by_record

    def export_arguments(self) -> dict[str, Any]:
        """Exactly what export_labpkg should receive for the chosen scope.

        Record/block filters travel only with the manual scope — passing them
        for a whole-project export would shrink it to whatever the hidden tree
        still held.
        """
        project_ids = [pid for pid in self.target_project_ids() if pid]
        arguments: dict[str, Any] = {
            "project_id": project_ids[0] if project_ids else "",
            "project_ids": project_ids,
            "include_samples": self.include_samples.isChecked(),
            "include_resources": self.include_resources.isChecked(),
        }
        if self._scope == self.SCOPE_SELECTED:
            full_records, blocks_by_record = self.selection()
            arguments["record_ids"] = full_records
            arguments["block_ids_by_record"] = blocks_by_record
        return arguments

    def accept(self) -> None:
        if self._scope == self.SCOPE_SELECTED:
            full_records, blocks_by_record = self.selection()
            if not full_records and not blocks_by_record:
                QMessageBox.warning(self, self.tr.t("export_data_package"), self.tr.t("package_select_required"))
                return
        elif not [pid for pid in self.target_project_ids() if pid]:
            QMessageBox.warning(self, self.tr.t("export_data_package"), self.tr.t("package_select_required"))
            return
        super().accept()


class DataPackageImportDialog(QDialog):
    """Show what a .labpkg holds, then let the user pick how it lands.

    The old flow was a raw manifest dump behind Yes/No/Cancel, where "Yes"
    silently meant "merge". Import mode is a destructive-ish choice about
    someone's research data; it deserves named options and a visible integrity
    guarantee.
    """

    MODE_COPY = "copy"
    MODE_MERGE = "merge"

    def __init__(
        self,
        translator: Translator,
        manifest: dict[str, Any],
        has_target_project: bool,
        target_project_name: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tr = translator
        self.manifest = manifest
        self.project_count = max(1, int(manifest.get("project_count", 1) or 1))
        self.multi_project = self.project_count > 1
        self.merge_allowed = has_target_project and not self.multi_project
        self._mode = self.MODE_COPY
        self.setWindowTitle(self.tr.t("import_package"))
        self.resize(600, 660)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)
        title = QLabel(self.tr.t("import_package"))
        title.setObjectName("dialogTitle")
        subtitle = QLabel(self.tr.t("package_import_subtitle"))
        subtitle.setObjectName("dialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        facts_card = QFrame()
        facts_card.setObjectName("formCard")
        facts = QGridLayout(facts_card)
        facts.setContentsMargins(14, 12, 14, 14)
        facts.setHorizontalSpacing(14)
        facts.setVerticalSpacing(6)
        heading = QLabel(self.tr.t("package_preview_title"))
        heading.setObjectName("formCardTitle")
        facts.addWidget(heading, 0, 0, 1, 2)
        scope_key = str(manifest.get("selection_scope", "project"))
        rows = [
            ("package_project", str(manifest.get("project_name", ""))),
            ("package_project_count", str(self.project_count)),
            ("package_scope", self.tr.t(f"package_scope_{scope_key}")),
            ("package_records", str(manifest.get("records", 0))),
            ("package_blocks", str(manifest.get("blocks", 0))),
            ("package_attachments", str(manifest.get("attachments", 0))),
            ("package_samples", str(manifest.get("samples", 0))),
            ("package_resources", str(manifest.get("resources", 0))),
            ("package_exported", str(manifest.get("exported_at", ""))),
        ]
        for index, (label_key, value) in enumerate(rows, start=1):
            name = QLabel(self.tr.t(label_key))
            name.setObjectName("muted")
            data = QLabel(value)
            data.setProperty("mono", "true")
            data.setWordWrap(True)
            facts.addWidget(name, index, 0)
            facts.addWidget(data, index, 1)
        facts.setColumnStretch(1, 1)
        root.addWidget(facts_card)

        mode_card = QFrame()
        mode_card.setObjectName("formCard")
        mode_layout = QVBoxLayout(mode_card)
        mode_layout.setContentsMargins(14, 12, 14, 14)
        mode_layout.setSpacing(9)
        mode_heading = QLabel(self.tr.t("package_import_mode"))
        mode_heading.setObjectName("formCardTitle")
        mode_layout.addWidget(mode_heading)
        self.mode_buttons: list[QPushButton] = []
        merge_hint = self.tr.t("package_import_merge_hint")
        if self.multi_project:
            merge_hint = self.tr.t("package_multi_project_note")
        elif not has_target_project:
            merge_hint = self.tr.t("package_no_target")
        elif target_project_name:
            merge_hint = f"{merge_hint} — {target_project_name}"
        for value, label_key, hint_text in [
            (self.MODE_COPY, "package_import_copy", self.tr.t("package_import_copy_hint")),
            (self.MODE_MERGE, "package_import_merge", merge_hint),
        ]:
            button = QPushButton(self.tr.t(label_key))
            button.setObjectName("formatTile")
            button.setCheckable(True)
            button.setProperty("modeValue", value)
            button.clicked.connect(lambda _checked, v=value: self.select_mode(v))
            hint = QLabel(hint_text)
            hint.setObjectName("tileHint")
            hint.setWordWrap(True)
            if value == self.MODE_MERGE and not self.merge_allowed:
                button.setEnabled(False)
                hint.setProperty("muted", "true")
            mode_layout.addWidget(button)
            mode_layout.addWidget(hint)
            self.mode_buttons.append(button)
        root.addWidget(mode_card)

        integrity = QFrame()
        integrity.setObjectName("noteCard")
        integrity.setProperty("level", "info")
        integrity_layout = QVBoxLayout(integrity)
        integrity_layout.setContentsMargins(14, 12, 14, 12)
        integrity_layout.setSpacing(4)
        integrity_title = QLabel(self.tr.t("package_integrity"))
        integrity_title.setObjectName("noteText")
        integrity_font = integrity_title.font()
        integrity_font.setBold(True)
        integrity_title.setFont(integrity_font)
        integrity_text = QLabel(self.tr.t("package_integrity_hint"))
        integrity_text.setObjectName("noteText")
        integrity_text.setWordWrap(True)
        integrity_layout.addWidget(integrity_title)
        integrity_layout.addWidget(integrity_text)
        root.addWidget(integrity)
        root.addStretch(1)

        footer = QFrame()
        footer.setObjectName("dialogFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 10, 0, 0)
        footer_layout.setSpacing(8)
        footer_layout.addStretch(1)
        cancel = QPushButton(self.tr.t("cancel"))
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        run = QPushButton(self.tr.t("package_import_run"))
        run.setObjectName("primary")
        run.setDefault(True)
        run.clicked.connect(self.accept)
        footer_layout.addWidget(cancel)
        footer_layout.addWidget(run)
        root.addWidget(footer)

        self.select_mode(self.MODE_COPY)

    def select_mode(self, value: str) -> None:
        if value == self.MODE_MERGE and not self.merge_allowed:
            return
        self._mode = value
        for button in self.mode_buttons:
            button.setChecked(str(button.property("modeValue")) == value)

    def selected_mode(self) -> str:
        return self._mode


ExportImageInfo = tuple[str, Path, str, str, str]
ExportAttachmentInfo = tuple[str, str, str, Path, str, str, int, str]
_EXPORT_IMAGE_PREVIEW_LIMIT = 36
_EXPORT_A4_PAGE_PREVIEW_WIDTH = 560
_EXPORT_A4_PAGE_PREVIEW_MIN_HEIGHT = 792
_EXPORT_A4_PAGE_PREVIEW_MARGIN_X = 28
_EXPORT_A4_PREVIEW_CONTENT_WIDTH = _EXPORT_A4_PAGE_PREVIEW_WIDTH - _EXPORT_A4_PAGE_PREVIEW_MARGIN_X * 2
_EXPORT_IMAGE_PREVIEW_TILE_CHROME_WIDTH = 22
_EXPORT_IMAGE_PREVIEW_GRID_SPACING = 10
_EXPORT_IMAGE_PREVIEW_MAX_HEIGHT = 320


def _export_records_for_scope(
    storage: LabStorage,
    scope: str,
    current_record_id: str,
    current_project_id: str,
    options: ExportOptions,
) -> list[Any]:
    if scope == "record":
        record = storage.get_record(current_record_id) if current_record_id else None
        return [record] if record else []
    if scope == "project":
        if not current_project_id:
            return []
        return [
            record
            for record in storage.list_records(current_project_id)
            if options.allows_record(record)
            and (not options.final_results_only or storage.record_has_final_result(record["id"]))
        ]
    records: list[Any] = []
    for project in storage.list_projects():
        records.extend(
            record
            for record in storage.list_records(project["id"])
            if options.allows_record(record)
            and (not options.final_results_only or storage.record_has_final_result(record["id"]))
        )
    return records


def _iter_export_attachment_refs(
    storage: LabStorage,
    scope: str,
    current_record_id: str,
    current_project_id: str,
    options: ExportOptions,
):
    """Yield every attachment the given export scope would walk.

    One traversal shared by the image collector, the file collector and the
    fidelity counter, so the counts the export dialog promises cannot drift
    from what the exporter actually visits.

    Yields ``(ref, path, caption, block_id, block_title, record_title)``.
    """
    for record in _export_records_for_scope(storage, scope, current_record_id, current_project_id, options):
        record_title = str(record["title"] or record["record_date"] or "")
        for block in storage.list_blocks(record["id"]):
            content = content_json(block)
            if options.final_results_only and not content.get("final_result"):
                continue
            block_title = str(block["title"] or block["type"])
            if block["type"] == "text" or content.get("final_result"):
                for ref in storage.list_block_attachments(block["id"]):
                    yield ref, storage.data_dir / ref["stored_path"], "", str(block["id"]), block_title, record_title
            elif block["type"] == "attachment":
                ref_id = content.get("ref_id")
                ref = storage.get_attachment_ref(ref_id) if ref_id else None
                if not ref:
                    continue
                caption = str(content.get("caption") or block_title)
                yield ref, storage.data_dir / ref["stored_path"], caption, str(block["id"]), block_title, record_title


def collect_export_images(
    storage: LabStorage,
    scope: str,
    current_record_id: str,
    current_project_id: str,
    options: ExportOptions,
) -> list[ExportImageInfo]:
    if not options.include_attachments:
        return []
    images: list[ExportImageInfo] = []
    for ref, path, caption, block_id, block_title, _record in _iter_export_attachment_refs(
        storage, scope, current_record_id, current_project_id, options
    ):
        if not is_image_like(ref, path) or not path.exists():
            continue
        label = str(caption or attachment_display_name(ref))
        images.append((str(ref["id"]), path, label, block_id, block_title))
    return images


def collect_export_attachments(
    storage: LabStorage,
    scope: str,
    current_record_id: str,
    current_project_id: str,
    options: ExportOptions,
) -> list[ExportAttachmentInfo]:
    if not options.include_attachments:
        return []
    attachments: list[ExportAttachmentInfo] = []
    for ref, path, _caption, _block_id, block_title, record_title in _iter_export_attachment_refs(
        storage, scope, current_record_id, current_project_id, options
    ):
        if is_image_like(ref, path) or not path.exists():
            continue
        page_count = attachment_page_count(path, ref, options) if is_presentable_document_ref(ref, path) else 0
        attachments.append(
            (
                str(ref["id"]),
                record_title,
                block_title,
                path,
                str(ref["mime_type"] or ""),
                attachment_display_name(ref),
                page_count,
                presentation_label(ref, path),
            )
        )
    return attachments


EXPORT_ATTACHMENT_KINDS = ("images", "pdfs", "office", "other")


def count_export_attachment_kinds(
    storage: LabStorage,
    scope: str,
    current_record_id: str,
    current_project_id: str,
    options: ExportOptions,
) -> dict[str, int]:
    """Classify the in-scope attachments without converting anything.

    This runs on every scope / format / date change, so it must stay cheap:
    ``attachment_page_count`` would boot Word or Excel just to learn a page
    count, which is not something a live UI hint may cost.
    """
    counts = {kind: 0 for kind in EXPORT_ATTACHMENT_KINDS}
    if not options.include_attachments:
        return counts
    for ref, path, _caption, _block_id, _block_title, _record in _iter_export_attachment_refs(
        storage, scope, current_record_id, current_project_id, options
    ):
        if not path.exists() or not options.allows_attachment(str(ref["id"])):
            continue
        if is_image_like(ref, path):
            counts["images"] += 1
        elif is_pdf_ref(ref) or path.suffix.lower() == ".pdf":
            counts["pdfs"] += 1
        elif is_word_ref(ref, path) or is_excel_ref(ref, path):
            counts["office"] += 1
        else:
            counts["other"] += 1
    return counts


def _clamp_export_image_width(value: int) -> int:
    return max(80, min(EXPORT_A4_IMAGE_WIDTH_PX, int(value or EXPORT_A4_IMAGE_WIDTH_PX)))


def _preview_width_from_export_width(width: int) -> int:
    return max(40, int(_clamp_export_image_width(width) * _EXPORT_A4_PREVIEW_CONTENT_WIDTH / EXPORT_A4_IMAGE_WIDTH_PX))


def _export_width_from_preview_width(width: int) -> int:
    return _clamp_export_image_width(int(max(1, width) * EXPORT_A4_IMAGE_WIDTH_PX / _EXPORT_A4_PREVIEW_CONTENT_WIDTH))


def _export_delta_from_preview_delta(delta: int) -> int:
    return int(delta * EXPORT_A4_IMAGE_WIDTH_PX / _EXPORT_A4_PREVIEW_CONTENT_WIDTH)


def _preview_row_display_widths(widths: list[int]) -> list[int]:
    if not widths:
        return []
    fitted_export_widths = fit_image_row_widths(widths, EXPORT_A4_IMAGE_WIDTH_PX, _EXPORT_IMAGE_PREVIEW_GRID_SPACING)
    available = max(
        40 * len(widths),
        _EXPORT_A4_PREVIEW_CONTENT_WIDTH
        - _EXPORT_IMAGE_PREVIEW_TILE_CHROME_WIDTH * len(widths)
        - _EXPORT_IMAGE_PREVIEW_GRID_SPACING * (len(widths) - 1),
    )
    display_widths = [
        max(40, int(width * _EXPORT_A4_PREVIEW_CONTENT_WIDTH / EXPORT_A4_IMAGE_WIDTH_PX))
        for width in fitted_export_widths
    ]
    total = max(1, sum(display_widths))
    if total <= available:
        return display_widths
    scale = available / total
    return [max(40, int(width * scale)) for width in display_widths]


class DraggableImagePreview(QLabel):
    widthChanged = Signal(int)

    def __init__(self, path: Path, width: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = QPixmap(str(path))
        self._export_width = _clamp_export_image_width(width)
        self._display_width = _preview_width_from_export_width(self._export_width)
        self._dragging = False
        self._drag_start_x = 0
        self._drag_start_width = self._export_width
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.SizeHorCursor)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set_export_width(self._export_width)

    def set_export_width(self, width: int, display_width: int | None = None) -> None:
        self._export_width = _clamp_export_image_width(width)
        self._display_width = max(40, int(display_width or _preview_width_from_export_width(self._export_width)))
        if self._source.isNull():
            self.setText("")
            self.setFixedSize(self._display_width, 90)
            return
        scaled = self._source.scaled(
            self._display_width,
            _EXPORT_IMAGE_PREVIEW_MAX_HEIGHT,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        self.setPixmap(scaled)
        self.setFixedSize(scaled.size())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._drag_start_x = int(event.position().x())
            self._drag_start_width = self._export_width
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            delta = int(event.position().x()) - self._drag_start_x
            self.widthChanged.emit(_clamp_export_image_width(self._drag_start_width + _export_delta_from_preview_delta(delta)))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ExportImageTile(QFrame):
    widthChanged = Signal(str, int)
    layoutChanged = Signal()

    def __init__(
        self,
        ref_id: str,
        path: Path,
        caption: str,
        width: int,
        display_width: int,
        can_join_previous: bool,
        join_previous: bool,
        translator: Translator,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.ref_id = ref_id
        self.tr = translator
        self._syncing_width = False
        self.group_id = ""
        self.setObjectName("inlineAttachment")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(5)
        self.image = DraggableImagePreview(path, width, self)
        self.image.widthChanged.connect(self.set_export_width)
        layout.addWidget(self.image, 0, Qt.AlignHCenter)
        caption_label = QLabel(caption, self)
        caption_label.setObjectName("faint")
        caption_label.setWordWrap(True)
        caption_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(caption_label)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(QLabel(self.tr.t("image_width"), self))
        self.width_spin = QSpinBox(self)
        self.width_spin.setRange(80, EXPORT_A4_IMAGE_WIDTH_PX)
        self.width_spin.setSingleStep(20)
        self.width_spin.setSuffix(" px")
        self.width_spin.valueChanged.connect(self.set_export_width)
        controls.addWidget(self.width_spin, 1)
        layout.addLayout(controls)
        self.join_previous = QCheckBox(self.tr.t("same_row_previous"), self)
        self.join_previous.setEnabled(can_join_previous)
        self.join_previous.setChecked(can_join_previous and join_previous)
        self.join_previous.stateChanged.connect(lambda _state: self.layoutChanged.emit())
        layout.addWidget(self.join_previous)
        self.set_export_width(width, display_width)

    def set_export_width(self, width: int, display_width: int | None = None) -> None:
        width = _clamp_export_image_width(width)
        if not self._syncing_width:
            self._syncing_width = True
            self.width_spin.setValue(width)
            self._syncing_width = False
        display_width = max(40, int(display_width or _preview_width_from_export_width(width)))
        self.image.set_export_width(width, display_width)
        self.setFixedWidth(display_width + _EXPORT_IMAGE_PREVIEW_TILE_CHROME_WIDTH)
        self.widthChanged.emit(self.ref_id, width)

    def selected_width(self) -> int:
        return _clamp_export_image_width(self.width_spin.value())

    def joins_previous(self) -> bool:
        return self.join_previous.isEnabled() and self.join_previous.isChecked()


class ExportImageResizeDialog(QDialog):
    def __init__(
        self,
        translator: Translator,
        images: list[ExportImageInfo],
        width: int,
        image_widths_by_ref: dict[str, int] | None = None,
        image_rows: list[list[str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tr = translator
        self.images = images
        self.preview_images = images[:_EXPORT_IMAGE_PREVIEW_LIMIT]
        self.tiles: list[ExportImageTile] = []
        self.group_widgets: dict[str, QWidget] = {}
        self.group_first_tiles: dict[str, QWidget] = {}
        self._default_width = _clamp_export_image_width(width)
        self._widths_by_ref = dict(image_widths_by_ref or {})
        self._join_previous_by_ref = self._joins_from_rows([ref_id for ref_id, _path, _caption, _group, _title in self.preview_images], image_rows or [])
        self._suppress_nav_jump = False
        self.setWindowTitle(self.tr.t("export_image_preview"))
        self.setMinimumSize(900, 640)

        layout = QVBoxLayout(self)
        self.count_label = QLabel(
            self.tr.t("export_image_count").format(count=len(self.preview_images), total=len(self.images)),
            self,
        )
        self.count_label.setObjectName("faint")
        layout.addWidget(self.count_label)

        body = QHBoxLayout()
        body.setSpacing(12)
        nav_panel = QWidget(self)
        nav_layout = QVBoxLayout(nav_panel)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(6)
        nav_title = QLabel(self.tr.t("quick_jump"), nav_panel)
        nav_title.setObjectName("sectionTitle")
        nav_layout.addWidget(nav_title)
        self.nav = QListWidget(self)
        self.nav.setObjectName("imageLayoutNav")
        self.nav.currentItemChanged.connect(self._jump_to_group)
        nav_layout.addWidget(self.nav, 1)
        nav_panel.setFixedWidth(220)
        body.addWidget(nav_panel)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.host = QWidget(self.scroll)
        self.host_layout = QVBoxLayout(self.host)
        self.host_layout.setContentsMargins(12, 12, 12, 12)
        self.host_layout.setSpacing(18)
        self.scroll.setWidget(self.host)
        body.addWidget(self.scroll, 1)
        layout.addLayout(body, 1)

        self.rebuild_grid()

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _joins_from_rows(self, image_ids: list[str], image_rows: list[list[str]]) -> dict[str, bool]:
        joins = {ref_id: False for ref_id in image_ids}
        for row in image_rows:
            previous = ""
            for ref_id in row:
                if ref_id in joins and previous:
                    joins[ref_id] = True
                if ref_id in joins:
                    previous = ref_id
        return joins

    def _set_tile_width(self, ref_id: str, width: int) -> None:
        self._widths_by_ref[ref_id] = _clamp_export_image_width(width)

    def _group_key(self, index: int, group_id: str) -> str:
        return group_id or f"image-group-{index}"

    def _jump_to_group(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None = None) -> None:
        if current is None or self._suppress_nav_jump:
            return
        group_id = str(current.data(Qt.UserRole) or "")
        widget = self.group_first_tiles.get(group_id) or self.group_widgets.get(group_id)
        if widget is None:
            return

        def scroll_to_top() -> None:
            self.scroll.ensureWidgetVisible(widget, 0, 0)
            point = widget.mapTo(self.host, widget.rect().topLeft())
            self.scroll.verticalScrollBar().setValue(max(0, point.y() - 12))

        QTimer.singleShot(0, scroll_to_top)
        QTimer.singleShot(40, scroll_to_top)

    def rebuild_grid(self) -> None:
        previous_nav_group = ""
        current_nav = self.nav.currentItem()
        if current_nav is not None:
            previous_nav_group = str(current_nav.data(Qt.UserRole) or "")
        while self.host_layout.count():
            item = self.host_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.tiles = []
        self.group_widgets = {}
        self.group_first_tiles = {}
        self.nav.clear()
        group_counts: dict[str, int] = {}
        rows: list[tuple[str, str, list[tuple[str, Path, str, int, bool, bool]]]] = []
        current_row: list[tuple[str, Path, str, int, bool, bool]] = []
        current_row_group = ""
        current_row_title = ""
        previous_group = ""
        for index, (ref_id, path, caption, group_id, group_title) in enumerate(self.preview_images):
            normalized_group = self._group_key(index, group_id)
            group_counts[normalized_group] = group_counts.get(normalized_group, 0) + 1
            width = _clamp_export_image_width(self._widths_by_ref.get(ref_id, self._default_width))
            join_previous = self._join_previous_by_ref.get(ref_id, False) and normalized_group == previous_group
            can_join_previous = index > 0 and normalized_group == previous_group
            if not current_row or current_row_group != normalized_group or not join_previous:
                if current_row:
                    rows.append((current_row_group, current_row_title, current_row))
                current_row = []
                current_row_group = normalized_group
                current_row_title = group_title
            current_row.append((ref_id, path, caption, width, can_join_previous, join_previous))
            previous_group = normalized_group
        if current_row:
            rows.append((current_row_group, current_row_title, current_row))

        current_group = object()
        current_page: QFrame | None = None
        current_rows_layout: QVBoxLayout | None = None
        for normalized_group, group_title, row_items in rows:
            if normalized_group != current_group:
                page = QFrame(self.host)
                page.setObjectName("a4PreviewPage")
                page.setFrameShape(QFrame.StyledPanel)
                page.setFixedWidth(_EXPORT_A4_PAGE_PREVIEW_WIDTH)
                page.setMinimumHeight(_EXPORT_A4_PAGE_PREVIEW_MIN_HEIGHT)
                page.setStyleSheet(
                    "QFrame#a4PreviewPage {"
                    "background: #ffffff;"
                    "border: 1px solid #d8dee8;"
                    "border-radius: 2px;"
                    "}"
                    "QFrame#a4PreviewPage QLabel, QFrame#a4PreviewPage QCheckBox { color: #1f2933; }"
                    "QFrame#a4PreviewPage QFrame#inlineAttachment {"
                    "background: #f8fafc;"
                    "border: 1px solid #d8dee8;"
                    "border-radius: 6px;"
                    "}"
                    "QFrame#a4PreviewPage QSpinBox {"
                    "background: #ffffff;"
                    "color: #1f2933;"
                    "border: 1px solid #cbd5e1;"
                    "border-radius: 6px;"
                    "padding: 4px 6px;"
                    "}"
                )
                page_layout = QVBoxLayout(page)
                page_layout.setContentsMargins(_EXPORT_A4_PAGE_PREVIEW_MARGIN_X, 42, _EXPORT_A4_PAGE_PREVIEW_MARGIN_X, 42)
                page_layout.setSpacing(12)
                title = QLabel(group_title or self.tr.t("attachments"), page)
                title.setObjectName("cardTitle")
                title.setWordWrap(True)
                page_layout.addWidget(title)
                rows_layout = QVBoxLayout()
                rows_layout.setContentsMargins(0, 0, 0, 0)
                rows_layout.setSpacing(_EXPORT_IMAGE_PREVIEW_GRID_SPACING)
                page_layout.addLayout(rows_layout)
                page_layout.addStretch(1)
                self.host_layout.addWidget(page, 0, Qt.AlignHCenter)
                nav_item = QListWidgetItem(group_title or self.tr.t("attachments"))
                nav_item.setData(Qt.UserRole, normalized_group)
                self.nav.addItem(nav_item)
                self.group_widgets[normalized_group] = page
                current_group = normalized_group
                current_page = page
                current_rows_layout = rows_layout
            display_widths = _preview_row_display_widths([width for _ref_id, _path, _caption, width, _can_join, _join in row_items])
            row_widget = QWidget(current_page or self.host)
            row_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
            row_width = (
                sum(display_widths)
                + _EXPORT_IMAGE_PREVIEW_TILE_CHROME_WIDTH * len(display_widths)
                + _EXPORT_IMAGE_PREVIEW_GRID_SPACING * max(0, len(display_widths) - 1)
            )
            row_widget.setFixedWidth(max(1, row_width))
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(_EXPORT_IMAGE_PREVIEW_GRID_SPACING)
            for column, ((ref_id, path, caption, width, can_join_previous, join_previous), display_width) in enumerate(zip(row_items, display_widths)):
                if column == 0:
                    join_previous = False
                tile = ExportImageTile(ref_id, path, caption, width, display_width, can_join_previous, join_previous, self.tr, self)
                tile.group_id = normalized_group
                tile.widthChanged.connect(self._set_tile_width)
                tile.layoutChanged.connect(self._rebuild_from_tiles)
                self.tiles.append(tile)
                self.group_first_tiles.setdefault(normalized_group, tile)
                row_layout.addWidget(tile, 0, Qt.AlignTop)
            if current_rows_layout is not None:
                current_rows_layout.addWidget(row_widget, 0, Qt.AlignHCenter)
        self.host_layout.addStretch(1)
        for nav_index in range(self.nav.count()):
            item = self.nav.item(nav_index)
            group_key = str(item.data(Qt.UserRole) or "")
            count = group_counts.get(group_key, 0)
            if count > 1:
                item.setText(f"{item.text()} ({count})")
            if group_key == previous_nav_group:
                self.nav.setCurrentRow(nav_index)
        if self.nav.count() and self.nav.currentRow() < 0:
            self.nav.setCurrentRow(0)

    def selected_widths_by_ref(self) -> dict[str, int]:
        widths: dict[str, int] = {}
        for tile in self.tiles:
            widths[tile.ref_id] = tile.selected_width()
        return widths

    def selected_image_rows(self) -> list[list[str]]:
        rows: list[list[str]] = []
        current: list[str] = []
        current_group = ""
        for index, tile in enumerate(self.tiles):
            if index == 0 or tile.group_id != current_group or not tile.joins_previous():
                if current:
                    rows.append(current)
                current = [tile.ref_id]
            else:
                current.append(tile.ref_id)
            current_group = tile.group_id
        if current:
            rows.append(current)
        return rows

    def normalized_selection(self) -> tuple[dict[str, int], list[list[str]]]:
        widths = self.selected_widths_by_ref()
        rows = self.selected_image_rows()
        for row in rows:
            row_widths = [widths.get(ref_id, self._default_width) for ref_id in row]
            fitted = fit_image_row_widths(row_widths, EXPORT_A4_IMAGE_WIDTH_PX, _EXPORT_IMAGE_PREVIEW_GRID_SPACING)
            for ref_id, width in zip(row, fitted):
                widths[ref_id] = _clamp_export_image_width(width)
        return widths, rows

    def _rebuild_from_tiles(self) -> None:
        anchor_ref_id = ""
        sender = self.sender()
        if isinstance(sender, ExportImageTile):
            anchor_ref_id = sender.ref_id
        scroll_bar = self.scroll.verticalScrollBar()
        previous_scroll = scroll_bar.value()
        anchor_offset: int | None = None
        if anchor_ref_id:
            for tile in self.tiles:
                if tile.ref_id == anchor_ref_id:
                    anchor_offset = tile.mapTo(self.host, tile.rect().topLeft()).y() - previous_scroll
                    break
        normalized_widths, _rows = self.normalized_selection()
        self._widths_by_ref.update(normalized_widths)
        self._join_previous_by_ref = {tile.ref_id: tile.joins_previous() for tile in self.tiles}
        self._suppress_nav_jump = True
        try:
            self.rebuild_grid()
        finally:
            self._suppress_nav_jump = False

        def restore_scroll() -> None:
            bar = self.scroll.verticalScrollBar()
            if anchor_ref_id and anchor_offset is not None:
                for tile in self.tiles:
                    if tile.ref_id == anchor_ref_id:
                        y = tile.mapTo(self.host, tile.rect().topLeft()).y()
                        bar.setValue(max(0, y - anchor_offset))
                        return
            bar.setValue(max(0, min(previous_scroll, bar.maximum())))

        QTimer.singleShot(0, restore_scroll)
        QTimer.singleShot(40, restore_scroll)


class ExportAttachmentRow(QFrame):
    def __init__(
        self,
        info: ExportAttachmentInfo,
        translator: Translator,
        selected: bool,
        export_name: str,
        page_spec: str,
        crop: tuple[int, int, int, int],
        excel_range: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.ref_id, _record_title, _block_title, self.path, self.mime_type, default_name, self.page_count, self.presentation = info
        self.tr = translator
        self.is_excel = is_excel_ref({"id": self.ref_id, "mime_type": self.mime_type, "original_name": self.path.name}, self.path)
        self.setObjectName("inlineAttachment")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self.top_layout = top
        self._export_name = export_name or default_name
        self.name_edit: QLineEdit | None = None
        self.name_label = QLabel(self._export_name, self)
        self.name_label.setObjectName("cardTitle")
        self.name_label.setWordWrap(True)
        self.rename_button = QPushButton(self.tr.t("rename_attachment"), self)
        self.rename_button.setObjectName("ghost")
        self.rename_button.clicked.connect(self.start_name_edit)
        self.include = QPushButton(self)
        self.include.setObjectName("ghost")
        self.include.setCheckable(True)
        self.include.setChecked(selected)
        self.include.toggled.connect(self.update_include_button)
        top.addWidget(self.name_label, 1)
        top.addWidget(self.rename_button)
        top.addWidget(self.include)
        self.update_include_button(selected)
        layout.addLayout(top)

        meta_parts = [self.path.name, self.mime_type or self.tr.t("file")]
        if self.presentation:
            meta_parts.append(self.presentation)
        meta = QLabel("  ·  ".join(meta_parts), self)
        meta.setObjectName("faint")
        meta.setWordWrap(True)
        layout.addWidget(meta)

        self.excel_range_edit: QLineEdit | None = None
        if self.is_excel:
            self.excel_range_edit = QLineEdit(excel_range, self)
            excel_box = QHBoxLayout()
            excel_box.setSpacing(8)
            excel_box.addWidget(QLabel(self.tr.t("excel_export_range"), self))
            self.excel_range_edit.setPlaceholderText(self.tr.t("excel_export_range_placeholder"))
            self.excel_range_edit.setToolTip(self.tr.t("excel_export_range_hint"))
            self.excel_range_edit.editingFinished.connect(self.refresh_preview)
            excel_box.addWidget(self.excel_range_edit, 1)
            layout.addLayout(excel_box)

        self._page_spec = page_spec.strip()
        self.page_edit: QLineEdit | None = None
        self.pdf_box: QHBoxLayout | None = None
        self.crop_spins: list[QSpinBox] = []
        self.preview_label = QLabel(self)
        if self.page_count:
            pdf_box = QHBoxLayout()
            self.pdf_box = pdf_box
            pdf_box.setSpacing(8)
            page_label = QLabel(self.tr.t("pdf_pages"), self)
            pdf_box.addWidget(page_label)
            self.page_button = QPushButton(self.tr.t("custom_pages"), self)
            self.page_button.setObjectName("ghost")
            self.page_button.setToolTip(self.tr.t("pdf_pages_placeholder").format(count=self.page_count))
            self.page_button.clicked.connect(self.show_page_edit)
            pdf_box.addWidget(self.page_button)
            if self._page_spec:
                self.create_page_edit()
            for label_key, value in zip(("crop_left", "crop_top", "crop_right", "crop_bottom"), crop):
                pdf_box.addWidget(QLabel(self.tr.t(label_key), self))
                spin = QSpinBox(self)
                spin.setRange(0, 45)
                spin.setSuffix("%")
                spin.setValue(value)
                spin.setToolTip(self.tr.t("pdf_crop_hint"))
                spin.valueChanged.connect(lambda _value: self.refresh_preview())
                self.crop_spins.append(spin)
                pdf_box.addWidget(spin)
            layout.addLayout(pdf_box)
            self.preview_label.setAlignment(Qt.AlignCenter)
            self.preview_label.setMinimumHeight(220)
            self.preview_label.setObjectName("inlineAttachment")
            layout.addWidget(self.preview_label)
            self.refresh_preview()

    def export_name(self) -> str:
        return self._export_name.strip()

    def update_include_button(self, checked: bool) -> None:
        self.include.setText(self.tr.t("include_file" if checked else "exclude_file"))

    def start_name_edit(self) -> None:
        if self.name_edit is None:
            self.name_edit = QLineEdit(self._export_name, self)
            self.name_edit.setMinimumWidth(260)
            self.name_edit.setToolTip(self.tr.t("export_attachment_name_hint"))
            self.name_edit.editingFinished.connect(self.finish_name_edit)
            self.top_layout.insertWidget(1, self.name_edit, 1)
        self.name_label.setVisible(False)
        self.rename_button.setVisible(False)
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def finish_name_edit(self) -> None:
        if self.name_edit is None:
            return
        name = self.name_edit.text().strip() or self.path.name
        self._export_name = name
        self.name_label.setText(name)
        self.top_layout.removeWidget(self.name_edit)
        self.name_edit.deleteLater()
        self.name_edit = None
        self.name_label.setVisible(True)
        self.rename_button.setVisible(True)

    def show_page_edit(self) -> None:
        if self.page_edit is None:
            self.create_page_edit()
        if self.page_edit is None:
            return
        self.page_edit.setFocus()
        self.page_edit.selectAll()

    def create_page_edit(self) -> None:
        if self.pdf_box is None or self.page_edit is not None:
            return
        self.page_edit = QLineEdit(self._page_spec, self)
        self.page_edit.setPlaceholderText(self.tr.t("pdf_pages_placeholder").format(count=self.page_count))
        self.page_edit.editingFinished.connect(self.sync_page_edit_visibility)
        self.page_edit.textChanged.connect(self.update_page_spec)
        self.pdf_box.insertWidget(2, self.page_edit, 1)

    def update_page_spec(self, text: str) -> None:
        self._page_spec = text.strip()
        self.refresh_preview()

    def sync_page_edit_visibility(self) -> None:
        if self.page_edit is not None and not self.page_edit.text().strip():
            self._page_spec = ""
            if self.pdf_box is not None:
                self.pdf_box.removeWidget(self.page_edit)
            self.page_edit.deleteLater()
            self.page_edit = None

    def page_spec(self) -> str:
        return self._page_spec if self.page_count else ""

    def excel_range(self) -> str:
        return self.excel_range_edit.text().strip() if self.is_excel and self.excel_range_edit is not None else ""

    def crop(self) -> tuple[int, int, int, int]:
        if len(self.crop_spins) != 4:
            return (0, 0, 0, 0)
        return tuple(spin.value() for spin in self.crop_spins)  # type: ignore[return-value]

    def preview_page_number(self) -> int:
        spec = self.page_spec()
        if not spec:
            return 1
        part = spec.replace("，", ",").split(",", 1)[0].strip()
        if "-" in part:
            part = part.split("-", 1)[0].strip() or "1"
        try:
            return max(1, min(self.page_count or 1, int(part)))
        except ValueError:
            return 1

    def refresh_preview(self) -> None:
        if not self.page_count:
            return
        options = ExportOptions(
            pdf_crop_by_ref={self.ref_id: self.crop()},
            excel_ranges_by_ref={self.ref_id: self.excel_range()},
        )
        ref = {"id": self.ref_id, "mime_type": self.mime_type, "original_name": self.path.name}
        if self.is_excel:
            page_count = attachment_page_count(self.path, ref, options)
            if page_count:
                self.page_count = page_count
                if self.page_edit is not None:
                    self.page_edit.setPlaceholderText(self.tr.t("pdf_pages_placeholder").format(count=self.page_count))
        image = render_attachment_preview(
            self.path,
            ref,
            options,
            self.preview_page_number(),
        )
        if image.isNull():
            self.preview_label.setText(self.tr.t("preview_failed"))
            self.preview_label.setPixmap(QPixmap())
            return
        pixmap = QPixmap.fromImage(image)
        if pixmap.width() > 620:
            pixmap = pixmap.scaledToWidth(620, Qt.SmoothTransformation)
        if pixmap.height() > 360:
            pixmap = pixmap.scaledToHeight(360, Qt.SmoothTransformation)
        self.preview_label.setPixmap(pixmap)
        self.preview_label.setText("")


class ExportAttachmentOptionsDialog(QDialog):
    def __init__(
        self,
        translator: Translator,
        attachments: list[ExportAttachmentInfo],
        selected_ref_ids: list[str],
        names_by_ref: dict[str, str],
        pdf_pages_by_ref: dict[str, str],
        pdf_crop_by_ref: dict[str, tuple[int, int, int, int]],
        excel_ranges_by_ref: dict[str, str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tr = translator
        self.attachments = attachments
        self.rows: list[ExportAttachmentRow] = []
        self.setWindowTitle(self.tr.t("export_attachment_options"))
        self.setMinimumSize(860, 560)

        layout = QVBoxLayout(self)
        info = QLabel(self.tr.t("export_attachment_options_hint"), self)
        info.setObjectName("faint")
        info.setWordWrap(True)
        layout.addWidget(info)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        host = QWidget(scroll)
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(4, 4, 4, 4)
        host_layout.setSpacing(10)
        selected_set = set(selected_ref_ids)
        current_group = ""
        current_box_layout: QVBoxLayout | None = None
        for attachment in attachments:
            ref_id, record_title, block_title, _path, _mime, default_name, _page_count, _presentation = attachment
            group = f"{record_title} / {block_title}"
            if group != current_group:
                box = QGroupBox(group, host)
                box_layout = QVBoxLayout(box)
                box_layout.setContentsMargins(8, 8, 8, 8)
                box_layout.setSpacing(8)
                host_layout.addWidget(box)
                current_group = group
                current_box_layout = box_layout
            row = ExportAttachmentRow(
                attachment,
                self.tr,
                not selected_set or ref_id in selected_set,
                names_by_ref.get(ref_id, default_name),
                pdf_pages_by_ref.get(ref_id, ""),
                pdf_crop_by_ref.get(ref_id, (0, 0, 0, 0)),
                excel_ranges_by_ref.get(ref_id, ""),
                self,
            )
            self.rows.append(row)
            if current_box_layout is not None:
                current_box_layout.addWidget(row)
        host_layout.addStretch(1)
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)

        actions = QHBoxLayout()
        select_all = QPushButton(self.tr.t("select_all"), self)
        select_all.clicked.connect(lambda: self._set_all(True))
        clear_all = QPushButton(self.tr.t("clear_selection"), self)
        clear_all.clicked.connect(lambda: self._set_all(False))
        actions.addWidget(select_all)
        actions.addWidget(clear_all)
        actions.addStretch(1)
        layout.addLayout(actions)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _set_all(self, checked: bool) -> None:
        for row in self.rows:
            row.include.setChecked(checked)

    def selected_ref_ids(self) -> list[str]:
        return [row.ref_id for row in self.rows if row.include.isChecked()]

    def names_by_ref(self) -> dict[str, str]:
        return {row.ref_id: row.export_name() for row in self.rows if row.include.isChecked()}

    def pdf_pages_by_ref(self) -> dict[str, str]:
        return {row.ref_id: row.page_spec() for row in self.rows if row.include.isChecked() and row.page_spec()}

    def pdf_crop_by_ref(self) -> dict[str, tuple[int, int, int, int]]:
        return {row.ref_id: row.crop() for row in self.rows if row.include.isChecked() and row.crop() != (0, 0, 0, 0)}

    def excel_ranges_by_ref(self) -> dict[str, str]:
        return {row.ref_id: row.excel_range() for row in self.rows if row.include.isChecked() and row.excel_range()}


class ExportDialog(QDialog):
    """Pick what to export, in what shape, and see the outcome before committing.

    The visible controls are a segmented scope picker and format tiles, but the
    state still lives in two hidden combos: every caller (``open_export_dialog``,
    ``export_options``) reads ``dialog.scope`` / ``dialog.format``, so the UI can
    change without touching the export plumbing.
    """

    _FIDELITY_DEBOUNCE_MS = 150

    def __init__(
        self,
        translator: Translator,
        has_record: bool,
        has_project: bool,
        preferred_format: str = "",
        preferred_scope: str = "",
        parent: QWidget | None = None,
        storage: LabStorage | None = None,
        current_record_id: str = "",
        current_project_id: str = "",
    ) -> None:
        super().__init__(parent)
        self.tr = translator
        self.has_project = has_project
        self.storage = storage
        self.current_record_id = current_record_id
        self.current_project_id = current_project_id
        self._custom_dates_initialized = False
        self.setWindowTitle(self.tr.t("export"))
        self.resize(640, 720)
        self.setMinimumWidth(560)

        self.default_image_width = EXPORT_A4_IMAGE_WIDTH_PX
        self.image_widths_by_ref: dict[str, int] = {}
        self.image_rows: list[list[str]] = []
        self.attachment_ref_ids: list[str] = []
        self.attachment_names_by_ref: dict[str, str] = {}
        self.pdf_pages_by_ref: dict[str, str] = {}
        self.pdf_crop_by_ref: dict[str, tuple[int, int, int, int]] = {}
        self.excel_ranges_by_ref: dict[str, str] = {}

        # Hidden state holders: the visible picker writes here, every existing
        # reader keeps working unchanged.
        self.scope = QComboBox(self)
        self.scope.setVisible(False)
        if has_record:
            self.scope.addItem(self.tr.t("current_record"), "record")
        if has_project:
            self.scope.addItem(self.tr.t("current_project"), "project")
        self.scope.addItem(self.tr.t("all_project_records"), "all_projects")
        self.format = QComboBox(self)
        self.format.setVisible(False)
        for label, value in [("PDF", "pdf"), ("Word/docx", "docx"), ("Markdown", "markdown")]:
            self.format.addItem(label, value)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)
        title = QLabel(self.tr.t("export"))
        title.setObjectName("dialogTitle")
        subtitle = QLabel(self.tr.t("export_dialog_subtitle"))
        subtitle.setObjectName("dialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 6, 0)
        body_layout.setSpacing(12)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        body_layout.addWidget(self._build_scope_card())
        body_layout.addWidget(self._build_format_card())
        body_layout.addWidget(self._build_content_card())
        body_layout.addWidget(self._build_refine_card())
        body_layout.addStretch(1)
        # The fidelity note is the payoff of every choice above it, so it sits
        # outside the scroll area: it must never be the thing you scroll to.
        root.addWidget(self._build_fidelity_card())

        footer = QFrame()
        footer.setObjectName("dialogFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 10, 0, 0)
        footer_layout.setSpacing(8)
        footer_layout.addStretch(1)
        cancel = QPushButton(self.tr.t("cancel"))
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        self.export_btn = QPushButton(self.tr.t("export_run"))
        self.export_btn.setObjectName("primary")
        self.export_btn.setDefault(True)
        self.export_btn.clicked.connect(self.accept)
        footer_layout.addWidget(cancel)
        footer_layout.addWidget(self.export_btn)
        root.addWidget(footer)

        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.setInterval(self._FIDELITY_DEBOUNCE_MS)
        self._update_timer.timeout.connect(self._update_derived)

        initial_scope = preferred_scope if self.scope.findData(preferred_scope) >= 0 else self.scope.itemData(0)
        self._select_scope(str(initial_scope or ""), reset_refinements=False)
        initial_format = preferred_format if self.format.findData(preferred_format) >= 0 else "pdf"
        self._select_format(str(initial_format))
        self._update_derived()

    # -- construction helpers ------------------------------------------

    def _card(self, title_key: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("formCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(9)
        heading = QLabel(self.tr.t(title_key))
        heading.setObjectName("formCardTitle")
        layout.addWidget(heading)
        return card, layout

    def _build_scope_card(self) -> QFrame:
        card, layout = self._card("scope")

        segmented = QFrame()
        segmented.setObjectName("segmented")
        seg_layout = QHBoxLayout(segmented)
        seg_layout.setContentsMargins(3, 3, 3, 3)
        seg_layout.setSpacing(3)
        self.scope_buttons: list[QPushButton] = []
        for index in range(self.scope.count()):
            value = str(self.scope.itemData(index))
            button = QPushButton(self.scope.itemText(index))
            button.setObjectName("segment")
            button.setCheckable(True)
            button.setProperty("scopeValue", value)
            button.clicked.connect(lambda _checked, v=value: self._select_scope(v))
            seg_layout.addWidget(button, 1)
            self.scope_buttons.append(button)
        layout.addWidget(segmented)

        self.date_row = QWidget()
        dates = QHBoxLayout(self.date_row)
        dates.setContentsMargins(0, 0, 0, 0)
        dates.setSpacing(8)
        self.date_preset = QComboBox()
        for label_key, value in [
            ("any_time", "all"),
            ("this_week", "week"),
            ("this_month", "month"),
            ("this_year", "year"),
            ("custom_range", "custom"),
        ]:
            self.date_preset.addItem(self.tr.t(label_key), value)
        self.date_preset.currentIndexChanged.connect(self.apply_date_preset)
        self.start_date = QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        self.end_date = QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        self.end_date.setDate(QDate.currentDate())
        for widget in (self.start_date, self.end_date):
            widget.dateChanged.connect(self._schedule_update)
        date_label = QLabel(self.tr.t("date_range"))
        date_label.setObjectName("muted")
        dates.addWidget(date_label)
        dates.addWidget(self.date_preset, 1)
        dates.addWidget(self.start_date, 1)
        dates.addWidget(self.end_date, 1)
        layout.addWidget(self.date_row)

        self.scope_summary = QLabel("")
        self.scope_summary.setObjectName("scopeSummary")
        self.scope_summary.setWordWrap(True)
        layout.addWidget(self.scope_summary)
        return card

    def _build_format_card(self) -> QFrame:
        card, layout = self._card("format")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.format_buttons: list[QPushButton] = []
        entries = [
            ("PDF", "pdf", "format_pdf_hint"),
            ("Word/docx", "docx", "format_docx_hint"),
            ("Markdown", "markdown", "format_markdown_hint"),
        ]
        for index, (label, value, hint_key) in enumerate(entries):
            row, column = divmod(index, 2)
            button = QPushButton(label)
            button.setObjectName("formatTile")
            button.setCheckable(True)
            button.setProperty("formatValue", value)
            button.clicked.connect(lambda _checked, v=value: self._select_format(v))
            hint = QLabel(self.tr.t(hint_key))
            hint.setObjectName("tileHint")
            hint.setWordWrap(True)
            grid.addWidget(button, row * 2, column)
            grid.addWidget(hint, row * 2 + 1, column)
            self.format_buttons.append(button)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        return card

    def _build_content_card(self) -> QFrame:
        card, layout = self._card("export_content")
        self.include_attachments = QCheckBox(self.tr.t("include_attachments"))
        self.include_attachments.setChecked(True)
        self.include_todos = QCheckBox(self.tr.t("include_todos"))
        self.include_todos.setChecked(True)
        self.include_empty = QCheckBox(self.tr.t("include_empty"))
        self.include_empty.setChecked(False)
        self.final_results_only = QCheckBox(self.tr.t("final_results_only"))
        self.final_results_only.setChecked(False)
        self.include_signature = QCheckBox(self.tr.t("include_signature"))
        self.include_signature.setChecked(True)
        self.bundle_assets = QCheckBox(self.tr.t("bundle_assets"))
        self.bundle_assets.setChecked(True)
        for box in (
            self.include_attachments,
            self.include_todos,
            self.include_empty,
            self.final_results_only,
            self.include_signature,
            self.bundle_assets,
        ):
            box.toggled.connect(self._schedule_update)
            layout.addWidget(box)
        return card

    def _build_refine_card(self) -> QFrame:
        card, layout = self._card("export_refine")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.adjust_images = QPushButton(self.tr.t("adjust_images"))
        self.adjust_images.clicked.connect(self.open_image_resize_dialog)
        self.adjust_attachments = QPushButton(self.tr.t("export_attachment_options"))
        self.adjust_attachments.clicked.connect(self.open_attachment_options_dialog)
        row.addWidget(self.adjust_images, 1)
        row.addWidget(self.adjust_attachments, 1)
        layout.addLayout(row)
        return card

    def _build_fidelity_card(self) -> QFrame:
        self.note_card = QFrame()
        self.note_card.setObjectName("noteCard")
        self.note_card.setProperty("level", "info")
        layout = QVBoxLayout(self.note_card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        heading = QLabel(self.tr.t("export_fidelity_title"))
        heading.setObjectName("noteText")
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        self.note_text = QLabel("")
        self.note_text.setObjectName("noteText")
        self.note_text.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(self.note_text)
        return self.note_card

    # -- state ----------------------------------------------------------

    def _schedule_update(self, *_args: Any) -> None:
        self._update_timer.start()

    def _select_scope(self, value: str, reset_refinements: bool = True) -> None:
        index = self.scope.findData(value)
        if index >= 0:
            self.scope.setCurrentIndex(index)
        current = str(self.scope.currentData() or "")
        for button in self.scope_buttons:
            button.setChecked(str(button.property("scopeValue")) == current)
        if reset_refinements:
            # A per-ref whitelist captured under one scope acts as a filter in
            # the next one and would silently drop everything it never saw.
            self.image_widths_by_ref.clear()
            self.image_rows.clear()
            self.attachment_ref_ids.clear()
            self.attachment_names_by_ref.clear()
            self.pdf_pages_by_ref.clear()
            self.pdf_crop_by_ref.clear()
            self.excel_ranges_by_ref.clear()
        self._custom_dates_initialized = False
        self._sync_date_controls()
        self._schedule_update()

    def _select_format(self, value: str) -> None:
        index = self.format.findData(value)
        if index >= 0:
            self.format.setCurrentIndex(index)
        current = str(self.format.currentData() or "")
        for button in self.format_buttons:
            button.setChecked(str(button.property("formatValue")) == current)
        self.bundle_assets.setEnabled(current == "markdown")
        self._schedule_update()

    def _sync_date_controls(self) -> None:
        """Date controls exist exactly when dates change the outcome.

        A greyed-out date field next to "any time" reads as a broken control;
        the honest answer is that it has nothing to do, so it is not shown.
        """
        single_record = self.scope.currentData() == "record"
        preset = self.date_preset.currentData()
        self.date_row.setVisible(not single_record)
        self.date_preset.setEnabled(not single_record)
        custom = (not single_record) and preset == "custom"
        for widget in (self.start_date, self.end_date):
            widget.setVisible(custom)
            widget.setEnabled(custom)

    def apply_date_preset(self) -> None:
        today = QDate.currentDate()
        preset = self.date_preset.currentData()
        if preset == "week":
            self.start_date.setDate(today.addDays(1 - today.dayOfWeek()))
            self.end_date.setDate(today.addDays(7 - today.dayOfWeek()))
        elif preset == "month":
            self.start_date.setDate(QDate(today.year(), today.month(), 1))
            self.end_date.setDate(QDate(today.year(), today.month(), today.daysInMonth()))
        elif preset == "year":
            self.start_date.setDate(QDate(today.year(), 1, 1))
            self.end_date.setDate(QDate(today.year(), 12, 31))
        elif preset == "custom" and not self._custom_dates_initialized:
            self._seed_custom_dates()
        self._sync_date_controls()
        self._schedule_update()

    def _seed_custom_dates(self) -> None:
        """Open the custom range on the data that actually exists.

        Defaulting to "one month ago → today" makes the user guess; the first
        and last record dates in the scope are the range they mean.
        """
        self._custom_dates_initialized = True
        dates = sorted(
            str(record["record_date"] or "")
            for record in self._matching_export_records(ignore_dates=True)
            if record["record_date"]
        )
        if not dates:
            return
        first = QDate.fromString(dates[0], "yyyy-MM-dd")
        last = QDate.fromString(dates[-1], "yyyy-MM-dd")
        if first.isValid():
            self.start_date.setDate(first)
        if last.isValid():
            self.end_date.setDate(last)

    def _date_range_valid(self) -> bool:
        if self.scope.currentData() == "record" or self.date_preset.currentData() == "all":
            return True
        return self.start_date.date() <= self.end_date.date()

    def _matching_export_records(self, ignore_dates: bool = False) -> list[Any]:
        if self.storage is None:
            return []
        options = self.export_options()
        if ignore_dates:
            options = dataclass_replace(options, start_date="", end_date="")
        return _export_records_for_scope(
            self.storage,
            str(self.scope.currentData() or ""),
            self.current_record_id,
            self.current_project_id,
            options,
        )

    def _available_counts(self) -> dict[str, int]:
        """What the scope holds, ignoring the current selection.

        Refine buttons must describe available content; the fidelity note
        describes the selected subset. Conflating the two makes one of them lie.
        """
        if self.storage is None:
            return {kind: 0 for kind in EXPORT_ATTACHMENT_KINDS}
        options = dataclass_replace(self.export_options(), include_attachments=True, attachment_ref_ids=[])
        return count_export_attachment_kinds(
            self.storage,
            str(self.scope.currentData() or ""),
            self.current_record_id,
            self.current_project_id,
            options,
        )

    def _update_derived(self) -> None:
        valid = self._date_range_valid()
        records = self._matching_export_records() if valid else []
        self._update_scope_summary(records, valid)
        available = self._available_counts()
        self._update_refine_buttons(available)
        self._update_fidelity_note()
        self.export_btn.setEnabled(valid)

    def _update_scope_summary(self, records: list[Any], valid: bool) -> None:
        if not valid:
            text, level = self.tr.t("export_date_invalid_hint"), "warn"
        elif self.scope.currentData() == "record":
            text, level = self.tr.t("export_scope_summary_one"), ""
        elif not records:
            text, level = self.tr.t("export_scope_summary_empty"), "warn"
        elif self.date_preset.currentData() == "all":
            text, level = self.tr.t("export_scope_summary_any").format(count=len(records)), ""
        else:
            text = self.tr.t("export_scope_summary").format(
                count=len(records),
                start=self.start_date.date().toString("yyyy-MM-dd"),
                end=self.end_date.date().toString("yyyy-MM-dd"),
            )
            level = ""
        self.scope_summary.setText(text)
        self.scope_summary.setProperty("level", level)
        _repolish(self.scope_summary)

    def _update_refine_buttons(self, available: dict[str, int]) -> None:
        image_count = available["images"]
        file_count = available["pdfs"] + available["office"] + available["other"]
        enabled = self.include_attachments.isChecked() and self.storage is not None
        self.adjust_images.setText(
            self.tr.t("adjust_images_count").format(count=image_count)
            if image_count
            else self.tr.t("adjust_images_none")
        )
        self.adjust_attachments.setText(
            self.tr.t("export_attachment_options_count").format(count=file_count)
            if file_count
            else self.tr.t("export_attachment_options_none")
        )
        self.adjust_images.setEnabled(enabled and image_count > 0)
        self.adjust_attachments.setEnabled(enabled and file_count > 0)

    def _update_fidelity_note(self) -> None:
        if self.storage is None:
            return
        fmt = str(self.format.currentData() or "")
        if not self.include_attachments.isChecked():
            self._set_note("info", self.tr.t("export_fidelity_no_attachments"))
            return
        counts = count_export_attachment_kinds(
            self.storage,
            str(self.scope.currentData() or ""),
            self.current_record_id,
            self.current_project_id,
            self.export_options(),
        )
        if sum(counts.values()) == 0:
            self._set_note("info", self.tr.t("export_fidelity_empty"))
            return
        lines = [
            self.tr.t("export_fidelity_counts").format(
                images=counts["images"], pdfs=counts["pdfs"], office=counts["office"]
            )
        ]
        if fmt != "pdf":
            lines.append(self.tr.t("export_fidelity_pdf_only"))
            self._set_note("info", "\n".join(lines))
            return
        level = "ok"
        if counts["office"]:
            status = office_converter_status()
            if status["engine"] == "libreoffice":
                lines.append(self.tr.t("export_fidelity_engine_libreoffice"))
            elif status["engine"] == "office":
                lines.append(self.tr.t("export_fidelity_engine_office"))
            else:
                lines.append(self.tr.t("export_fidelity_engine_none"))
                level = "warn"
        if level == "ok":
            lines.append(self.tr.t("export_fidelity_ok"))
        self._set_note(level, "\n".join(lines))

    def _set_note(self, level: str, text: str) -> None:
        self.note_text.setText(text)
        self.note_card.setProperty("level", level)
        _repolish(self.note_card)
        for child in self.note_card.findChildren(QLabel):
            _repolish(child)

    # -- refinement dialogs ---------------------------------------------

    def open_image_resize_dialog(self) -> None:
        if self.storage is None or not self._date_range_valid():
            return
        images = collect_export_images(
            self.storage,
            str(self.scope.currentData() or ""),
            self.current_record_id,
            self.current_project_id,
            dataclass_replace(self.export_options(), attachment_ref_ids=[]),
        )
        if not images:
            QMessageBox.information(self, self.tr.t("export_image_preview"), self.tr.t("no_export_images"))
            return
        dialog = ExportImageResizeDialog(
            self.tr,
            images,
            self.default_image_width,
            self.image_widths_by_ref,
            self.image_rows,
            self,
        )
        if dialog.exec() == QDialog.Accepted:
            self.image_widths_by_ref, self.image_rows = dialog.normalized_selection()
            self._schedule_update()

    def open_attachment_options_dialog(self) -> None:
        if self.storage is None or not self._date_range_valid():
            return
        scope = str(self.scope.currentData() or "")
        unfiltered = dataclass_replace(self.export_options(), attachment_ref_ids=[])
        attachments = collect_export_attachments(
            self.storage, scope, self.current_record_id, self.current_project_id, unfiltered
        )
        if not attachments:
            QMessageBox.information(self, self.tr.t("export_attachment_options"), self.tr.t("no_export_attachments"))
            return
        dialog = ExportAttachmentOptionsDialog(
            self.tr,
            attachments,
            self.attachment_ref_ids,
            self.attachment_names_by_ref,
            self.pdf_pages_by_ref,
            self.pdf_crop_by_ref,
            self.excel_ranges_by_ref,
            self,
        )
        if dialog.exec() == QDialog.Accepted:
            selected = list(dialog.selected_ref_ids())
            # This picker only lists non-image files, but allows_attachment()
            # treats a non-empty list as a whitelist for *every* attachment.
            # Without re-adding the figures, confirming this dialog would strip
            # every image out of the export.
            image_ids = [
                image[0]
                for image in collect_export_images(
                    self.storage, scope, self.current_record_id, self.current_project_id, unfiltered
                )
            ]
            self.attachment_ref_ids = selected + [rid for rid in image_ids if rid not in selected]
            self.attachment_names_by_ref = dialog.names_by_ref()
            self.pdf_pages_by_ref = dialog.pdf_pages_by_ref()
            self.pdf_crop_by_ref = dialog.pdf_crop_by_ref()
            self.excel_ranges_by_ref = dialog.excel_ranges_by_ref()
            self._schedule_update()

    def accept(self) -> None:
        if not self._date_range_valid():
            QMessageBox.warning(self, self.tr.t("export"), self.tr.t("date_range_invalid"))
            return
        super().accept()

    def export_options(self) -> ExportOptions:
        ranged = self.scope.currentData() != "record" and self.date_preset.currentData() != "all"
        return ExportOptions(
            include_attachments=self.include_attachments.isChecked(),
            include_todos=self.include_todos.isChecked(),
            include_empty=self.include_empty.isChecked(),
            include_signature=self.include_signature.isChecked(),
            final_results_only=self.final_results_only.isChecked(),
            start_date=self.start_date.date().toString("yyyy-MM-dd") if ranged else "",
            end_date=self.end_date.date().toString("yyyy-MM-dd") if ranged else "",
            bundle_assets=self.bundle_assets.isChecked() and self.format.currentData() == "markdown",
            image_width_px=self.default_image_width,
            image_widths_by_ref=dict(self.image_widths_by_ref),
            image_rows=[list(row) for row in self.image_rows],
            attachment_ref_ids=list(self.attachment_ref_ids),
            attachment_names_by_ref=dict(self.attachment_names_by_ref),
            pdf_pages_by_ref=dict(self.pdf_pages_by_ref),
            pdf_crop_by_ref=dict(self.pdf_crop_by_ref),
            excel_ranges_by_ref=dict(self.excel_ranges_by_ref),
        )


class SettingsDialog(QDialog):
    def __init__(self, config: ConfigManager, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.tr = translator
        self.setWindowTitle(self.tr.t("settings"))
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        tabs = QTabWidget(self)
        layout.addWidget(tabs, 1)

        # --- general ---
        general = QWidget()
        general_form = QFormLayout(general)
        self.language = QComboBox()
        self.language.addItem("简体中文", "zh")
        self.language.addItem("English", "en")
        self.language.setCurrentIndex(max(0, self.language.findData(config.config.get("language", "zh"))))
        self.theme = QComboBox()
        for value in ["dark", "light", "system"]:
            self.theme.addItem(self.tr.t(value), value)
        self.theme.setCurrentIndex(max(0, self.theme.findData(config.config.get("theme", "dark"))))
        self.font_family = QFontComboBox()
        if config.config.get("font_family"):
            self.font_family.setCurrentFont(QFont(str(config.config.get("font_family"))))
        self.font_size = QComboBox()
        for size in [9, 10, 11, 12, 14, 16, 18]:
            self.font_size.addItem(str(size), size)
        try:
            current_size = int(config.config.get("font_size") or 10)
        except (TypeError, ValueError):
            current_size = 10
        self.font_size.setCurrentIndex(max(0, self.font_size.findData(current_size)))
        general_form.addRow(self.tr.t("language"), self.language)
        general_form.addRow(self.tr.t("theme"), self.theme)
        general_form.addRow(self.tr.t("font"), self.font_family)
        general_form.addRow(self.tr.t("font_size"), self.font_size)
        tabs.addTab(general, self.tr.t("general_tab"))

        # --- entry defaults ---
        record_tab = QWidget()
        record_form = QFormLayout(record_tab)
        self.default_recorder = QLineEdit(config.config.get("default_recorder", ""))
        self.default_template = QComboBox()
        for template_id, name, is_custom in iter_templates(self.tr):
            label = f"{name}  ·  {self.tr.t('custom')}" if is_custom else name
            self.default_template.addItem(label, template_id)
        self.default_template.setCurrentIndex(
            max(0, self.default_template.findData(config.config.get("default_template", DEFAULT_TEMPLATE_ID)))
        )
        record_form.addRow(self.tr.t("default_recorder"), self.default_recorder)
        record_form.addRow(self.tr.t("default_template"), self.default_template)
        tabs.addTab(record_tab, self.tr.t("record_tab"))

        # --- behavior ---
        behavior = QWidget()
        behavior_form = QFormLayout(behavior)
        self.enable_reminders = QCheckBox(self.tr.t("enable_reminders"))
        self.enable_reminders.setChecked(bool(config.config.get("enable_reminders")))
        self.enable_startup = QCheckBox(self.tr.t("enable_startup"))
        self.enable_startup.setChecked(bool(config.config.get("enable_startup")) or is_startup_enabled())
        self.close_to_tray = QCheckBox(self.tr.t("close_to_tray"))
        self.close_to_tray.setChecked(bool(config.config.get("close_to_tray", True)))
        behavior_form.addRow("", self.enable_reminders)
        behavior_form.addRow("", self.enable_startup)
        behavior_form.addRow("", self.close_to_tray)
        tabs.addTab(behavior, self.tr.t("behavior_tab"))

        # --- AI ---
        ai_tab = QWidget()
        ai_form = QFormLayout(ai_tab)
        self.ai_base_url = QLineEdit(config.config.get("ai_base_url", ""))
        self.ai_api_key = QLineEdit(config.config.get("ai_api_key", ""))
        self.ai_api_key.setEchoMode(QLineEdit.Password)
        self.ai_model = QLineEdit(config.config.get("ai_model", ""))
        ai_form.addRow(self.tr.t("ai_base_url"), self.ai_base_url)
        ai_form.addRow(self.tr.t("ai_api_key"), self.ai_api_key)
        ai_form.addRow(self.tr.t("ai_model"), self.ai_model)
        tabs.addTab(ai_tab, self.tr.t("ai_tab"))

        # --- shortcuts ---
        shortcuts_tab = QWidget()
        shortcuts_form = QFormLayout(shortcuts_tab)
        self.shortcut_edits: dict[str, QKeySequenceEdit] = {}
        shortcuts = config.config.get("shortcuts") or {}
        for key, default in DEFAULT_SHORTCUTS.items():
            edit = QKeySequenceEdit(QKeySequence(str(shortcuts.get(key) or default)))
            self.shortcut_edits[key] = edit
            label_key = SHORTCUT_LABELS.get(key, key)
            shortcuts_form.addRow(self.tr.t(label_key), edit)
        reset = QPushButton(self.tr.t("reset_shortcuts"))
        reset.setObjectName("ghost")
        reset.clicked.connect(self._reset_shortcuts)
        shortcuts_form.addRow("", reset)
        tabs.addTab(shortcuts_tab, self.tr.t("shortcuts_tab"))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _reset_shortcuts(self) -> None:
        for key, edit in self.shortcut_edits.items():
            edit.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[key]))

    def _collect_shortcuts(self) -> dict[str, str]:
        shortcuts: dict[str, str] = {}
        for key, edit in self.shortcut_edits.items():
            sequence = edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText).strip()
            if sequence:
                shortcuts[key] = sequence
        return shortcuts

    def accept(self) -> None:
        # Validate while the dialog is open so a mistake never discards
        # everything else the user just configured.
        shortcuts = self._collect_shortcuts()
        if len(set(shortcuts.values())) != len(shortcuts):
            QMessageBox.warning(self, self.tr.t("settings"), self.tr.t("duplicate_shortcuts"))
            return
        super().accept()

    def apply(self) -> None:
        self.config.config["language"] = self.language.currentData()
        self.config.config["theme"] = self.theme.currentData()
        self.config.config["font_family"] = self.font_family.currentFont().family()
        self.config.config["font_size"] = self.font_size.currentData()
        self.config.config["default_recorder"] = self.default_recorder.text().strip()
        self.config.config["default_template"] = self.default_template.currentData()
        self.config.config["enable_reminders"] = self.enable_reminders.isChecked()
        self.config.config["enable_startup"] = self.enable_startup.isChecked()
        self.config.config["close_to_tray"] = self.close_to_tray.isChecked()
        set_startup_enabled(self.enable_startup.isChecked())
        self.config.config["ai_base_url"] = self.ai_base_url.text().strip()
        self.config.config["ai_api_key"] = self.ai_api_key.text().strip()
        self.config.config["ai_model"] = self.ai_model.text().strip()
        self.config.config["shortcuts"] = self._collect_shortcuts()


class LibraryDialog(QDialog):
    def __init__(self, storage: LabStorage, translator: Translator, kind: str, project_id: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.storage = storage
        self.tr = translator
        self.kind = kind
        self.project_id = project_id
        self.setWindowTitle(self.tr.t(kind))
        self.resize(760, 420)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.tr.t("search"))
        self.search.textChanged.connect(self.refresh)
        add = QPushButton(self.tr.t("add_sample" if kind == "samples" else "add_resource"))
        add.setObjectName("primary")
        add.clicked.connect(self.add_item)
        top.addWidget(self.search, 1)
        top.addWidget(add)
        layout.addLayout(top)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table, 1)
        self.refresh()

    def refresh(self) -> None:
        if self.kind == "samples":
            rows = self.storage.list_samples(self.project_id, self.search.text())
            headers = [self.tr.t("sample_no"), self.tr.t("title"), self.tr.t("sample_type"), self.tr.t("status"), self.tr.t("note")]
            values = [[r["sample_no"], r["name"], r["sample_type"], r["status"], r["note"]] for r in rows]
        else:
            rows = self.storage.list_resources(self.search.text())
            headers = [self.tr.t("resource_type"), self.tr.t("title"), self.tr.t("code"), self.tr.t("expires_at"), self.tr.t("location")]
            values = [[r["resource_type"], r["name"], r["code"], r["expires_at"], r["location"]] for r in rows]
        self.table.setRowCount(len(values))
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        for r, row in enumerate(values):
            for c, value in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(str(value)))

    def add_item(self) -> None:
        if self.kind == "samples":
            dialog = SampleDialog(self.tr, self)
            if dialog.exec() == QDialog.Accepted:
                self.storage.create_sample(self.project_id, dialog.sample_no.text(), dialog.name.text(), dialog.sample_type.text(), dialog.note.toPlainText())
                self.refresh()
        else:
            dialog = ResourceDialog(self.tr, self)
            if dialog.exec() == QDialog.Accepted:
                self.storage.create_resource(
                    dialog.resource_type.text(),
                    dialog.name.text(),
                    dialog.code.text(),
                    dialog.expires.date().toString("yyyy-MM-dd") if dialog.has_expiry.isChecked() else "",
                    dialog.location.text(),
                    dialog.note.toPlainText(),
                )
                self.refresh()


class SampleDialog(QDialog):
    def __init__(self, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tr = translator
        self.setWindowTitle(self.tr.t("add_sample"))
        self.setMinimumWidth(400)
        layout = QFormLayout(self)
        self.sample_no = QLineEdit()
        self.name = QLineEdit()
        self.sample_type = QLineEdit()
        self.note = QTextEdit()
        self.note.setMaximumHeight(90)
        layout.addRow(self.tr.t("sample_no"), self.sample_no)
        layout.addRow(self.tr.t("title"), self.name)
        layout.addRow(self.tr.t("sample_type"), self.sample_type)
        layout.addRow(self.tr.t("note"), self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ResourceDialog(QDialog):
    def __init__(self, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tr = translator
        self.setWindowTitle(self.tr.t("add_resource"))
        self.setMinimumWidth(400)
        layout = QFormLayout(self)
        self.resource_type = QLineEdit()
        self.name = QLineEdit()
        self.code = QLineEdit()
        self.expires = QDateEdit()
        self.expires.setCalendarPopup(True)
        self.expires.setDate(QDate.currentDate())
        self.has_expiry = QCheckBox(self.tr.t("expires_at"))
        self.has_expiry.stateChanged.connect(lambda _state: self.expires.setEnabled(self.has_expiry.isChecked()))
        self.expires.setEnabled(False)
        self.location = QLineEdit()
        self.note = QTextEdit()
        self.note.setMaximumHeight(90)
        layout.addRow(self.tr.t("resource_type"), self.resource_type)
        layout.addRow(self.tr.t("title"), self.name)
        layout.addRow(self.tr.t("code"), self.code)
        layout.addRow("", self.has_expiry)
        layout.addRow(self.tr.t("expires_at"), self.expires)
        layout.addRow(self.tr.t("location"), self.location)
        layout.addRow(self.tr.t("note"), self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


if __name__ == "__main__":
    raise SystemExit(main())
