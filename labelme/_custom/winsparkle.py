from __future__ import annotations

import ctypes
import os
import shutil
import sys
import uuid
from collections.abc import Callable
from pathlib import Path

from . import identity


class WinSparkle:
    """Small binding to the official DLL; WinSparkle verifies Ed25519 payloads."""

    def __init__(self, *, ready: Callable[[str], None]) -> None:
        if sys.platform != "win32":
            raise RuntimeError("The Windows updater is available only on Windows")
        if not identity.PUBLIC_KEY:
            raise RuntimeError("This build has no update signing key")
        dll_path = Path(__file__).with_name("WinSparkle.dll")
        self._dll = ctypes.CDLL(str(dll_path))
        self._callbacks: list[object] = []
        self._function("win_sparkle_set_appcast_url", [ctypes.c_char_p])(
            identity.FEED_URL.encode()
        )
        self._function("win_sparkle_set_eddsa_public_key", [ctypes.c_char_p])(
            identity.PUBLIC_KEY.encode()
        )
        self._function(
            "win_sparkle_set_app_details",
            [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p],
        )("CIoudherd", identity.APP_NAME, identity.VERSION)
        # All checks are explicitly initiated by Qt, never by a native timer.
        self._function("win_sparkle_set_automatic_check_for_updates", [ctypes.c_int])(0)
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_wchar_p)

        def installer_ready(path: str) -> int:
            try:
                cache = Path(os.environ["LOCALAPPDATA"]) / "LabelmeCustom" / "updates"
                cache.mkdir(parents=True, exist_ok=True)
                target = cache / f"installer-{uuid.uuid4().hex}.exe"
                # The native temporary download may disappear during cleanup.
                shutil.copyfile(path, target)
                ready(str(target))
                return 1
            except Exception:
                return -1

        callback = callback_type(installer_ready)
        self._callbacks.append(callback)
        self._function("win_sparkle_set_user_run_installer_callback", [callback_type])(
            callback
        )
        self._function("win_sparkle_init", [])()

    def _function(self, name: str, arguments: list[object]) -> ctypes._CFuncPtr:
        function = getattr(self._dll, name)
        function.argtypes = arguments
        function.restype = None
        return function

    def install(self) -> None:
        # The user has already accepted the Qt prompt: download with progress,
        # verify the payload, and delegate its execution back to Qt.
        self._function("win_sparkle_check_update_with_ui_and_install", [])()

    def shutdown(self) -> None:
        self._function("win_sparkle_cleanup", [])()
