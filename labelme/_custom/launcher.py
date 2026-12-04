from __future__ import annotations

import ctypes
import multiprocessing
import sys
from pathlib import Path

import labelme

from .identity import APP_NAME


def main() -> None:
    multiprocessing.freeze_support()
    self_test_arg_count = 3
    if len(sys.argv) == self_test_arg_count and sys.argv[1] == "--self-test":
        from .smoke import run  # noqa: PLC0415

        raise SystemExit(run(Path(sys.argv[2])))
    # Initialise OSAM before widgets so missing runtime dependencies are caught
    # before model discovery starts during window construction.
    import osam  # noqa: F401, PLC0415

    mutex = None
    if sys.platform == "win32":
        ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
        mutex = ctypes.windll.kernel32.CreateMutexW(
            None,
            False,  # noqa: FBT003 -- Win32 API
            "LabelmeCustom.Running",
        )
    # Import labelme first: its Windows ONNX Runtime DLL ordering is intentional.
    labelme.__appname__ = APP_NAME
    from labelme.__main__ import main as upstream_main  # noqa: PLC0415

    try:
        upstream_main(custom=True)
    finally:
        if mutex is not None:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(mutex))
