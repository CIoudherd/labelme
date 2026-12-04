from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6 import QtGui
from PySide6 import QtNetwork
from PySide6 import QtWidgets
from pytestqt.qtbot import QtBot

from labelme import _config
from labelme._custom import controller
from labelme._custom import identity

from .appcast_test import feed


class Window(QtWidgets.QMainWindow):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self._config_file = path
        self._config_file.write_text("", "utf-8")
        self._config = {identity.UPDATE_SETTING: True, "language": "zh_CN"}
        self._is_settings_editable = True
        self.refuse_close = False
        about = QtGui.QAction("About", self)
        about.triggered.connect(lambda: None)
        self._actions = SimpleNamespace(about=about)
        self.menuBar().addMenu("Help").addAction(about)

    def _try_set_overrides(self, *, overrides: list) -> bool:
        _config.set_overrides(config_file=self._config_file, overrides=overrides)
        return True

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self.refuse_close:
            event.ignore()
        else:
            event.accept()


@pytest.fixture()
def updater(qtbot: QtBot, tmp_path: Path) -> controller.UpdateController:
    window = Window(tmp_path / "labelmerc")
    qtbot.addWidget(window)
    return controller.UpdateController(window=window)


def test_each_launch_checks_once_without_recurring_timer(
    updater: controller.UpdateController, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks = []
    monkeypatch.setattr(updater, "check", lambda *, manual: checks.append(manual))
    updater.start()
    qtbot.waitUntil(lambda: checks == [False])
    qtbot.wait(250)
    assert checks == [False]


def test_disabling_startup_check_persists_but_menu_can_check(
    updater: controller.UpdateController, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    updater.automatic_action.setChecked(False)
    loaded = _config.load_config(
        config_file=updater.window._config_file, config_overrides={}
    )
    assert loaded[identity.UPDATE_SETTING] is False
    checks = []
    monkeypatch.setattr(updater, "check", lambda *, manual: checks.append(manual))
    updater.start()
    qtbot.wait(250)
    assert checks == []
    updater.check_action.trigger()
    assert checks == [True]


class Reply:
    def __init__(self, data: bytes, *, failed: bool = False) -> None:
        self.data = data
        self.failed = failed

    def error(self) -> QtNetwork.QNetworkReply.NetworkError:
        return (
            QtNetwork.QNetworkReply.NetworkError.HostNotFoundError
            if self.failed
            else QtNetwork.QNetworkReply.NetworkError.NoError
        )

    def errorString(self) -> str:
        return "Network unavailable"

    def readAll(self) -> bytes:
        return self.data

    def deleteLater(self) -> None:
        pass


def test_automatic_network_failure_is_quiet_manual_failure_is_visible(
    updater: controller.UpdateController, monkeypatch: pytest.MonkeyPatch
) -> None:
    warnings = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "warning", lambda *args: warnings.append(args)
    )
    updater.reply = Reply(b"", failed=True)
    updater._checked()
    assert warnings == []
    updater.manual = True
    updater.reply = Reply(b"", failed=True)
    updater._checked()
    assert len(warnings) == 1
    assert updater.check_action.isEnabled()


def test_ignore_is_once_per_launch_and_manual_check_can_show_again(
    updater: controller.UpdateController, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "exec", lambda dialog: shown.append(dialog.text()) or 0
    )
    updater.reply = Reply(feed())
    updater._checked()
    assert len(shown) == 1
    updater.manual = True
    updater.reply = Reply(feed())
    updater._checked()
    assert len(shown) == 2


def test_do_not_prompt_checkbox_disables_future_automatic_checks(
    updater: controller.UpdateController, monkeypatch: pytest.MonkeyPatch
) -> None:
    def dismiss(dialog: QtWidgets.QMessageBox) -> int:
        dialog.checkBox().setChecked(True)
        return 0

    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", dismiss)
    updater.reply = Reply(feed())
    updater._checked()
    assert not updater.automatic_action.isChecked()
    assert updater.window._config[identity.UPDATE_SETTING] is False


def test_cancelled_window_close_does_not_start_installer(
    updater: controller.UpdateController, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched = []
    monkeypatch.setattr(controller, "launch_installer", launched.append)
    updater.window.show()
    updater.window.refuse_close = True
    updater._installer_ready("installer.exe")
    assert launched == []
    assert updater.window.isVisible()
    updater.window.refuse_close = False
    updater.window.close()


def test_accepted_window_close_starts_installer(
    updater: controller.UpdateController, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched = []
    monkeypatch.setattr(controller, "launch_installer", launched.append)
    updater._installer_ready("installer.exe")
    assert launched == ["installer.exe"]
