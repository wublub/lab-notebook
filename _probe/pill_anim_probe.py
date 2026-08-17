"""Probe: does a running QPropertyAnimation(pos) override a later move() on a
hidden-then-reshown widget, dragging it to the stale target?"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QPoint, QPropertyAnimation, QTimer
from PySide6.QtWidgets import QApplication, QWidget

app = QApplication([])
parent = QWidget()
parent.resize(300, 400)
pill = QWidget(parent)
pill.resize(6, 20)
pill.move(5, 10)
parent.show()

STALE_TARGET = QPoint(5, 100)   # e.g. Todos
NEW_TARGET = QPoint(5, 300)     # e.g. Review

# Mimic theme.animate(): keyed, 250ms, DeleteWhenStopped
anim = QPropertyAnimation(pill, b"pos", pill)
anim.setDuration(250)
anim.setEndValue(STALE_TARGET)
pill.setProperty("_labnb_anim_pos", anim)
anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

log = []

def step_hide():  # user clicks a project row mid-animation
    pill.hide()
    log.append(("after hide, anim state", anim.state(), pill.pos().toTuple()))

def step_snap():  # user clicks Review while pill hidden -> snap branch
    log.append(("before snap, anim state", anim.state()))
    pill.move(NEW_TARGET)
    pill.show()
    log.append(("right after move+show", pill.pos().toTuple()))

def finish():
    log.append(("final pos", pill.pos().toTuple()))
    for entry in log:
        print(*entry)
    verdict = "BUG-CONFIRMED" if pill.pos() == STALE_TARGET else (
        "OK-lands-on-new-target" if pill.pos() == NEW_TARGET else f"OTHER {pill.pos().toTuple()}")
    print("VERDICT:", verdict)
    app.quit()

QTimer.singleShot(80, step_hide)
QTimer.singleShot(150, step_snap)
QTimer.singleShot(500, finish)
app.exec()
