# Probe: does a queued clear_ai_thread from run 1 null/delete a freshly
# started run-2 worker when start happens after isRunning() flips False
# but before the queued MetaCall is delivered? Mirrors the exact wiring
# of MainWindow.start_ai_worker / clear_ai_thread in lab_notebook/main.py.
import sys
import time

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal, Slot
from shiboken6 import Shiboken

app = QCoreApplication(sys.argv)


class Worker(QObject):
    finished = Signal(str)

    def __init__(self, tag: str) -> None:
        super().__init__()
        self.tag = tag

    @Slot()
    def run(self) -> None:
        RUNS.append(self.tag)
        self.finished.emit(self.tag)


RUNS: list[str] = []
DISPATCHED: list[str] = []


class Main(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.ai_thread: QThread | None = None
        self._ai_worker = None

    def start_ai_worker(self, tag: str) -> bool:
        if self.ai_thread and self.ai_thread.isRunning():
            print(f"start {tag}: REFUSED (isRunning)")
            return False
        self.ai_thread = QThread(self)
        worker = Worker(tag)
        self._ai_worker = worker
        worker.moveToThread(self.ai_thread)
        self.ai_thread.started.connect(worker.run)
        worker.finished.connect(self._dispatch)
        worker.finished.connect(self.ai_thread.quit)
        worker.finished.connect(worker.deleteLater)
        self.ai_thread.finished.connect(self.ai_thread.deleteLater)
        self.ai_thread.finished.connect(self.clear_ai_thread)
        self.ai_thread.start()
        return True

    @Slot(str)
    def _dispatch(self, tag: str) -> None:
        print(f"dispatch finished: {tag}")
        DISPATCHED.append(tag)

    @Slot()
    def clear_ai_thread(self) -> None:
        stale = self.sender() is not self.ai_thread
        print(f"clear_ai_thread runs (sender is current thread: {not stale})")
        self.ai_thread = None
        self._ai_worker = None


m = Main()

# --- run 1 ---
m.start_ai_worker("run1")
t1 = m.ai_thread

# Deliver worker1.finished -> _dispatch + quit (both queued to main thread;
# they are posted together, so once _dispatch has run, quit has run too).
deadline = time.monotonic() + 5
while "run1" not in DISPATCHED and time.monotonic() < deadline:
    app.processEvents()
print(f"after dispatch delivery: thread1 isRunning={t1.isRunning()}")
time.sleep(0.3)
print(f"300ms later (no event processing): thread1 isRunning={t1.isRunning()}")
if t1.isRunning():
    print("quit apparently not delivered; calling t1.quit() directly")
    t1.quit()

# Busy-wait WITHOUT processing main-thread events until thread 1 has
# actually finished: isRunning() is now False, and thread 1 has posted the
# queued clear_ai_thread MetaCall to the main queue (still undelivered).
deadline = time.monotonic() + 5
while t1.isRunning() and time.monotonic() < deadline:
    time.sleep(0.001)
print(f"thread1 isRunning: {t1.isRunning()} (clear MetaCall pending, undelivered)")

# --- run 2: the user's Generate click handler executes right now ---
started = m.start_ai_worker("run2")
print(f"start run2 accepted: {started}")
w2 = m._ai_worker
t2 = m.ai_thread

# Return to the event loop: the stale clear_ai_thread is delivered now.
for _ in range(50):
    app.processEvents()
    time.sleep(0.01)

print(f"after loop: ai_thread is None: {m.ai_thread is None}")
print(f"worker2 C++ object alive: {Shiboken.isValid(w2)}")
print(f"run2 executed: {'run2' in RUNS}")
print(f"thread2 still running (unquittable, ai_thread ref lost): {t2.isRunning()}")

t2.quit()
t2.wait(2000)
