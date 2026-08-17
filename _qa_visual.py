"""Visual QA driver: open the real app on the windows QPA, walk the main
surfaces, and dump one PNG per surface for design review."""
import os
import sys

OUT = r"D:\tool\lab\_qa_shots"


def run() -> int:
    os.makedirs(OUT, exist_ok=True)
    import lab_notebook.main as m
    from PySide6.QtCore import QTimer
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
    activation_server = m.start_activation_server(config.paths.data_dir)
    window = m.MainWindow(config, storage, activation_server)
    window.resize(1440, 900)
    window.show()

    shots = []

    def snap(name: str) -> None:
        path = os.path.join(OUT, name)
        window.grab().save(path)
        shots.append(path)

    def step1() -> None:
        window.show_home()
        snap("01_home.png")
        QTimer.singleShot(700, step2)

    def step2() -> None:
        projects = storage.list_projects()
        pid = projects[0]["id"] if projects else storage.create_project("QA 项目")
        recs = storage.list_records(pid)
        rid = recs[0]["id"] if recs else storage.create_record(pid, "QA 视觉走查记录")
        window.open_entry(rid)
        snap("02_workspace.png")
        QTimer.singleShot(700, step3)

    def step3() -> None:
        window.toggle_assist_panel(True)
        QTimer.singleShot(600, lambda: (snap("03_assist.png"), QTimer.singleShot(300, step4)))

    def step4() -> None:
        window.toggle_assist_panel(False)
        window.todo_btn.click()
        snap("04_todos.png")
        QTimer.singleShot(600, step4b)

    def step4b() -> None:
        # Rapid toggle gauntlet: interrupt a hide with a show, then a hide —
        # the panel must end fully open with the config flag in agreement.
        window.toggle_assist_panel(True)
        QTimer.singleShot(80, lambda: window.toggle_assist_panel(False))
        QTimer.singleShot(160, lambda: window.toggle_assist_panel(True))
        QTimer.singleShot(900, step4c)

    def step4c() -> None:
        panel = window.assist_panel
        refs = getattr(panel, "_labnb_anim_refs", {})
        visible = panel.isVisible()
        width = panel.maximumWidth()
        flag = bool(window.config.config.get("assist_visible"))
        print(f"RAPID_TOGGLE visible={visible} maxWidth={width} config={flag} refs={list(refs.keys())}", flush=True)
        ok = visible and width == 340 and flag
        print("RAPID_TOGGLE_" + ("OK" if ok else "FAIL"), flush=True)
        window.toggle_assist_panel(False)
        QTimer.singleShot(600, step5)

    def step5() -> None:
        window.show_review()
        snap("05_review.png")
        window.toggle_theme()
        QTimer.singleShot(900, step6)

    def step6() -> None:
        window.show_home()
        snap("06_home_light.png")
        print("SHOTS_DONE", *shots, sep="\n", flush=True)
        window.force_quit = True
        window.close()
        app.exit(0)

    QTimer.singleShot(1200, step1)
    code = app.exec()
    storage.close()
    return code


if __name__ == "__main__":
    raise SystemExit(run())
