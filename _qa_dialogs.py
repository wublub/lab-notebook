"""Dialog-composition visual QA: open the migrated dialogs on the windows QPA
and dump one PNG per dialog for design review."""
import os
import sys

OUT = r"D:\tool\lab\_qa_shots\dialogs"


def run() -> int:
    os.makedirs(OUT, exist_ok=True)
    import lab_notebook.main as m
    from PySide6.QtCore import QDate, QTimer
    from PySide6.QtWidgets import QApplication

    from lab_notebook.appicon import app_icon
    from lab_notebook.config import ConfigManager
    from lab_notebook.i18n import Translator
    from lab_notebook.theme import build_palette, stylesheet

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    config = ConfigManager(os.path.join(OUT, "data"))
    translator = Translator(config.config.get("language", "zh"))
    m.apply_font(app, config)
    theme = m.resolve_theme(config)
    app.setPalette(build_palette(theme))
    app.setStyleSheet(stylesheet(theme, m.base_pt()))
    storage = m.open_storage_with_recovery(config, translator)
    window = m.MainWindow(config, storage, None)
    window.resize(1440, 900)
    window.show()

    projects = storage.list_projects()
    pid = projects[0]["id"] if projects else storage.create_project("QA 项目")
    recs = storage.list_records(pid)
    rid = recs[0]["id"] if recs else storage.create_record(pid, "QA 视觉走查记录")
    blocks = storage.list_blocks(rid)
    bid = blocks[0]["id"] if blocks else storage.create_block(rid, "text", "QA 块", {})

    shots = []
    active = {"dialog": None}

    def snap(name: str) -> None:
        dlg = active["dialog"]
        if dlg is None:
            print("MISSING_DIALOG", name, flush=True)
            return
        path = os.path.join(OUT, name)
        dlg.grab().save(path)
        shots.append(path)
        dlg.close()
        active["dialog"] = None

    def open_dialog(factory, name, delay=500):
        def _go():
            active["dialog"] = factory()
            active["dialog"].show()
            QTimer.singleShot(delay, lambda: snap(name))
        return _go

    def step1() -> None:
        open_dialog(
            lambda: m.NewEntryDialog(config, translator, "默认记录人", "text", QDate.currentDate(), window, ["记录人A"]),
            "10_new_entry.png",
        )()
        QTimer.singleShot(1100, step2)

    def step2() -> None:
        open_dialog(lambda: m.CalendarTodoDialog(translator, QDate.currentDate(), None, window), "11_todo.png")()
        QTimer.singleShot(1100, step3)

    def step3() -> None:
        open_dialog(lambda: m.QuickCaptureDialog(translator, window), "12_quick_capture.png")()
        QTimer.singleShot(1100, step4)

    def step4() -> None:
        open_dialog(
            lambda: m.DataPackageExportDialog(storage, translator, pid, rid, window),
            "13_package_export.png",
        )()
        QTimer.singleShot(1100, step5)

    def step5() -> None:
        open_dialog(lambda: m.TemplateManagerDialog(config, translator, window), "14_templates.png")()
        QTimer.singleShot(1100, step6)

    def step6() -> None:
        open_dialog(lambda: m.TemplateEditDialog(translator, None, window), "15_template_edit.png")()
        QTimer.singleShot(1100, step7)

    def step7() -> None:
        open_dialog(lambda: m.BlockHistoryDialog(storage, bid, translator, window), "16_history_block.png")()
        QTimer.singleShot(1100, step8)

    def step8() -> None:
        open_dialog(lambda: m.RecordHistoryDialog(storage, rid, translator, window), "17_history_record.png")()
        QTimer.singleShot(1100, step9)

    def step9() -> None:
        open_dialog(lambda: m.RecentlyDeletedDialog(storage, translator, window), "18_recently_deleted.png")()
        QTimer.singleShot(1100, step10)

    def step10() -> None:
        open_dialog(lambda: m.GlobalSearchDialog(storage, translator, window), "19_global_search.png")()
        QTimer.singleShot(1100, done)

    def done() -> None:
        print("DIALOG_SHOTS_DONE", *shots, sep="\n", flush=True)
        window.force_quit = True
        window.close()
        app.exit(0)

    QTimer.singleShot(1200, step1)
    code = app.exec()
    storage.close()
    return code


if __name__ == "__main__":
    raise SystemExit(run())
