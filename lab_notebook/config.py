from __future__ import annotations

import json
import os
import sys
import base64
import binascii
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any


APP_ID = "LabNotebook"
CONFIG_NAME = "LabNotebook.config.json"
DATA_DIR_NAME = "LabData"


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


@dataclass
class AppPaths:
    app_dir: Path
    config_path: Path
    data_dir: Path
    portable: bool


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd().resolve()


def get_appdata_dir() -> Path:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_ID
    return Path.home() / f".{APP_ID}"


def _can_write_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


class ConfigManager:
    def __init__(self, data_dir_override: str | None = None) -> None:
        self.app_dir = get_app_dir()
        self.app_config_path = self.app_dir / CONFIG_NAME
        self.fallback_config_path = get_appdata_dir() / CONFIG_NAME
        self._data_dir_override = Path(data_dir_override).resolve() if data_dir_override else None
        self._persistent_data_dir = ""
        self.paths = self._resolve_paths()
        self.config: dict[str, Any] = self.load()
        if self.config.pop("_needs_secret_migration", False):
            self.save()

    def _resolve_paths(self) -> AppPaths:
        if self._data_dir_override:
            config_path = self.app_config_path if _can_write_dir(self.app_dir) else self.fallback_config_path
            return AppPaths(self.app_dir, config_path, self._data_dir_override, config_path == self.app_config_path)

        app_config = self._read_json(self.app_config_path)

        if app_config.get("data_dir"):
            return AppPaths(self.app_dir, self.app_config_path, Path(app_config["data_dir"]).resolve(), True)
        if _can_write_dir(self.app_dir):
            return AppPaths(self.app_dir, self.app_config_path, self.app_dir / DATA_DIR_NAME, True)

        fallback_config = self._read_json(self.fallback_config_path)
        if fallback_config.get("data_dir"):
            return AppPaths(self.app_dir, self.fallback_config_path, Path(fallback_config["data_dir"]).resolve(), False)
        return AppPaths(self.app_dir, self.fallback_config_path, Path(), False)

    def needs_data_dir_choice(self) -> bool:
        return not self.paths.data_dir

    def set_data_dir(self, data_dir: str | Path) -> None:
        self.paths.data_dir = Path(data_dir).resolve()
        self.config["data_dir"] = str(self.paths.data_dir)
        self.save()

    def load(self) -> dict[str, Any]:
        config = self._read_json(self.paths.config_path)
        self._persistent_data_dir = str(config.get("data_dir") or "")
        config.setdefault("data_dir", str(self.paths.data_dir) if self.paths.data_dir else "")
        config.setdefault("language", "zh")
        config.setdefault("theme", "dark")
        config.setdefault("font_family", "")
        config.setdefault("font_size", 10)
        config.setdefault("default_recorder", "")
        config.setdefault("default_template", "full")
        config.setdefault("custom_templates", [])
        config.setdefault("window_size", [1280, 820])
        config.setdefault("last_project_id", "")
        config.setdefault("last_record_id", "")
        config.setdefault("enable_startup", False)
        needs_secret_migration = bool(config.get("ai_api_key"))
        if "ai_api_key" not in config and config.get("ai_api_key_protected"):
            config["ai_api_key"] = unprotect_secret(str(config["ai_api_key_protected"]))
        config.setdefault("ai_api_key", "")
        if needs_secret_migration:
            config["_needs_secret_migration"] = True
        return config

    def save(self) -> None:
        self.paths.config_path.parent.mkdir(parents=True, exist_ok=True)
        runtime_data_dir = str(self.paths.data_dir)
        self.config["data_dir"] = runtime_data_dir
        to_write = dict(self.config)
        if self._data_dir_override is not None:
            if self._persistent_data_dir:
                to_write["data_dir"] = self._persistent_data_dir
            else:
                to_write.pop("data_dir", None)
        else:
            to_write["data_dir"] = runtime_data_dir
            self._persistent_data_dir = runtime_data_dir
        to_write.pop("_needs_secret_migration", None)
        api_key = str(to_write.pop("ai_api_key", "") or "")
        if api_key:
            to_write["ai_api_key_protected"] = protect_secret(api_key)
        else:
            to_write["ai_api_key_protected"] = ""
        self.paths.config_path.write_text(
            json.dumps(to_write, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        try:
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return {}


def protect_secret(value: str) -> str:
    if not value:
        return ""
    if os.name != "nt":
        return "plain:" + base64.b64encode(value.encode("utf-8")).decode("ascii")
    data = value.encode("utf-8")
    buffer = ctypes.create_string_buffer(data)
    in_blob = DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        raise OSError("CryptProtectData failed")
    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def unprotect_secret(value: str) -> str:
    if not value:
        return ""
    try:
        if value.startswith("plain:"):
            return base64.b64decode(value[6:].encode("ascii")).decode("utf-8")
        if not value.startswith("dpapi:") or os.name != "nt":
            return ""
        encrypted = base64.b64decode(value[6:].encode("ascii"))
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return ""
    buffer = ctypes.create_string_buffer(encrypted)
    in_blob = DATA_BLOB(len(encrypted), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        return ""
    try:
        data = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return data.decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)
