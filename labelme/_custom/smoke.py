from __future__ import annotations

import json
import os
import tempfile
import traceback
from pathlib import Path


def run(output: Path) -> int:
    """Exercise the frozen artifact, not just imports from the checkout."""
    report: dict = {}
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    try:
        import osam  # noqa: PLC0415
        from PySide6 import QtCore  # noqa: PLC0415
        from PySide6 import QtWidgets  # noqa: PLC0415

        from labelme._app import MainWindow  # noqa: PLC0415

        from .controller import UpdateController  # noqa: PLC0415
        from .identity import VERSION  # noqa: PLC0415
        from .winsparkle import WinSparkle  # noqa: PLC0415

        report["osam_file"] = str(getattr(osam, "__file__", None))
        report["osam_exports"] = sorted(
            name for name in vars(osam) if not name.startswith("__")
        )
        assert hasattr(osam, "Client"), "OSAM Client is missing from frozen bundle"
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with tempfile.TemporaryDirectory(prefix="labelme-custom-smoke-") as temporary:
            settings_root = Path(temporary)
            QtCore.QSettings.setDefaultFormat(QtCore.QSettings.Format.IniFormat)
            QtCore.QSettings.setPath(
                QtCore.QSettings.Format.IniFormat,
                QtCore.QSettings.Scope.UserScope,
                str(settings_root),
            )
            config = settings_root / "labelmerc"
            config.write_text("ai:\n  device: cpu\n", "utf-8")
            window = MainWindow(
                config_file=config,
                config_overrides={},
                file_or_dir=None,
                output_dir=None,
            )
            updater = UpdateController(window=window)
            report["update_menu"] = updater.check_action.text()
            native = WinSparkle(ready=lambda _path: None)
            native.shutdown()
            updater.shutdown()
            assert window.close()
            app.processEvents()
            window.deleteLater()
            app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        report.update(ok=True, version=VERSION)
        status = 0
    except Exception:
        report.update(ok=False, error=traceback.format_exc())
        status = 1
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return status
