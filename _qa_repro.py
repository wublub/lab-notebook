"""Isolate the QPropertyAnimation re-entry crash from _qa_visual step 4."""
import sys

from PySide6.QtCore import QPropertyAnimation, QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget


def main() -> int:
    app = QApplication(sys.argv)
    host = QWidget()
    layout = QHBoxLayout(host)
    panel = QPushButton("panel")
    panel.setMinimumWidth(0)
    panel.setMaximumWidth(340)
    layout.addWidget(panel)
    host.resize(600, 200)
    host.show()

    def animate(end: int) -> QPropertyAnimation:
        anim = QPropertyAnimation(panel, b"maximumWidth", panel)
        anim.setDuration(250)
        anim.setEndValue(end)
        refs = getattr(panel, "_labnb_anim_refs", None)
        if refs is None:
            refs = panel._labnb_anim_refs = {}
        key = "maximumWidth"
        old = refs.pop(key, None)
        refs[key] = anim
        anim.finished.connect(lambda k=key, w=panel: w._labnb_anim_refs.pop(k, None))
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        if old is not None:
            try:
                old.stop()
            except RuntimeError:
                pass
        return anim

    def show() -> None:
        panel.setMaximumWidth(0)
        panel.setVisible(True)
        anim = animate(340)

        def finish_show(a: QPropertyAnimation = anim) -> None:
            # Mirror of main.py _finish_show: only the owning run finalizes.
            if getattr(panel, "_labnb_anim_refs", {}).get("maximumWidth") is a:
                panel.setMaximumWidth(340)

        anim.finished.connect(finish_show)

    def hide() -> None:
        anim = animate(0)

        def finish_hide(a: QPropertyAnimation = anim) -> None:
            # Mirror of main.py _finish: a superseded hide must not act.
            if getattr(panel, "_labnb_anim_refs", {}).get("maximumWidth") is not a:
                return
            panel.setVisible(False)
            panel.setMaximumWidth(340)

        anim.finished.connect(finish_hide)

    def step1() -> None:
        print("step1 show", flush=True)
        show()
        QTimer.singleShot(600, step2)

    def step2() -> None:
        print("step2 hide", flush=True)
        hide()
        QTimer.singleShot(600, step3)

    def step3() -> None:
        print("step3 show again", flush=True)
        show()
        QTimer.singleShot(600, step4)

    def step4() -> None:
        print("step4 hide again -> done", flush=True)
        hide()
        QTimer.singleShot(600, step5)

    def step5() -> None:
        # Rapid re-entry: hide again while step4's hide is still animating,
        # then show while THAT hide is mid-flight. The stale hide-finish
        # lambda must not hide the panel after the newer show owns it.
        print("step5 rapid hide/show re-entry", flush=True)
        hide()
        show()
        QTimer.singleShot(600, step6)

    def step6() -> None:
        visible = panel.isVisible()
        width = panel.maximumWidth()
        print(f"step6 panel visible={visible} maxWidth={width}", flush=True)
        ok = visible and width == 340
        print("REPRO_OK" if ok else "REPRO_STATE_FAIL", flush=True)
        app.exit(0 if ok else 1)

    QTimer.singleShot(300, step1)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
