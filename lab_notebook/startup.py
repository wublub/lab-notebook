from __future__ import annotations

import os
import sys
from pathlib import Path


STARTUP_FILE = "LabNotebookStartup.cmd"


def startup_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return Path.home()
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def startup_script_path() -> Path:
    return startup_dir() / STARTUP_FILE


def set_startup_enabled(enabled: bool, exe_path: Path | None = None) -> None:
    script = startup_script_path()
    if enabled:
        if exe_path:
            command = f'start "" "{exe_path}"'
        elif getattr(sys, "frozen", False):
            command = f'start "" "{Path(sys.executable)}"'
        else:
            # From source, sys.executable is the bare interpreter — launching
            # it alone would just open a Python REPL. Run the package instead,
            # preferring pythonw.exe so no console window flashes.
            interpreter = Path(sys.executable)
            windowed = interpreter.with_name("pythonw.exe")
            if windowed.exists():
                interpreter = windowed
            command = f'start "" "{interpreter}" -m lab_notebook'
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(f"@echo off\r\n{command}\r\n", encoding="utf-8")
    else:
        script.unlink(missing_ok=True)


def is_startup_enabled() -> bool:
    return startup_script_path().exists()
