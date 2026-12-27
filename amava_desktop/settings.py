"""Persistent desktop preferences and remembered session handling."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from PyQt6.QtCore import QSettings

from amava_db import SecretBox


@dataclass(slots=True)
class DesktopPreferences:
    api_url: str = "http://127.0.0.1:8000"
    timeout_seconds: float = 30.0
    retries: int = 2
    auto_start_backend: bool = True
    remember_session: bool = True
    email: str = ""


class SettingsStore:
    """Small typed wrapper around platform-native ``QSettings``.

    Non-secret form values are stored normally. The API key is encrypted using
    the same local SecretBox mechanism as the backend credential vault.
    """

    def __init__(self, settings: QSettings | None = None) -> None:
        self.qsettings = settings or QSettings("AMAVA", "AMAVA Desktop")

    def load(self) -> DesktopPreferences:
        return DesktopPreferences(
            api_url=self.api_url,
            timeout_seconds=self._float("network/timeout", 30.0, minimum=3.0),
            retries=self._int("network/retries", 2, minimum=0, maximum=5),
            auto_start_backend=self._bool("backend/auto_start", True),
            remember_session=self._bool("session/remember", True),
            email=str(self.qsettings.value("session/email", "") or ""),
        )

    @property
    def api_url(self) -> str:
        raw = str(self.qsettings.value("network/api_url", "http://127.0.0.1:8000"))
        return raw.strip().rstrip("/") or "http://127.0.0.1:8000"

    def save_preferences(self, preferences: DesktopPreferences) -> None:
        self.qsettings.setValue("network/api_url", preferences.api_url.strip().rstrip("/"))
        self.qsettings.setValue("network/timeout", preferences.timeout_seconds)
        self.qsettings.setValue("network/retries", preferences.retries)
        self.qsettings.setValue("backend/auto_start", preferences.auto_start_backend)
        self.qsettings.setValue("session/remember", preferences.remember_session)
        self.qsettings.setValue("session/email", preferences.email.strip())
        self.qsettings.sync()

    def save_session(self, api_key: str, email: str, *, remember: bool) -> None:
        self.qsettings.setValue("session/email", email.strip())
        self.qsettings.setValue("session/remember", remember)
        if remember and api_key:
            self.qsettings.setValue("session/api_key", SecretBox.from_env().encrypt(api_key))
        else:
            self.qsettings.remove("session/api_key")
        self.qsettings.sync()

    def load_session_key(self) -> str:
        if not self._bool("session/remember", True):
            return ""
        token = str(self.qsettings.value("session/api_key", "") or "")
        if not token:
            return ""
        try:
            return SecretBox.from_env().decrypt(token)
        except Exception:
            self.qsettings.remove("session/api_key")
            return ""

    def clear_session(self) -> None:
        self.qsettings.remove("session/api_key")
        self.qsettings.sync()

    def save_json(self, key: str, value: Any) -> None:
        self.qsettings.setValue(key, json.dumps(value))

    def load_json(self, key: str, default: Any) -> Any:
        raw = self.qsettings.value(key, "")
        if not raw:
            return default
        try:
            return json.loads(str(raw))
        except (TypeError, ValueError, json.JSONDecodeError):
            return default

    def _bool(self, key: str, default: bool) -> bool:
        value = self.qsettings.value(key, default)
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    def _int(self, key: str, default: int, *, minimum: int, maximum: int) -> int:
        try:
            value = int(self.qsettings.value(key, default))
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(maximum, value))

    def _float(self, key: str, default: float, *, minimum: float) -> float:
        try:
            value = float(self.qsettings.value(key, default))
        except (TypeError, ValueError):
            value = default
        return max(minimum, value)
