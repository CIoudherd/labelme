from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtNetwork
from PySide6 import QtWidgets

from labelme import __version__

from . import identity
from .appcast import MAX_FEED_BYTES
from .appcast import latest_release
from .winsparkle import WinSparkle

if TYPE_CHECKING:
    from labelme._app import MainWindow


def launch_installer(path: str) -> None:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        raise RuntimeError("Install updates from an installed Windows build")
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("_PYI_")
    }
    subprocess.Popen(
        [
            path,
            "/SILENT",
            "/SP-",
            "/NORESTART",
            "/UPDATE=1",
            f"/WAITPID={os.getpid()}",
            f"/DIR={Path(sys.executable).parent}",
        ],
        env=environment,
        cwd=str(Path(path).parent),
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class UpdateController(QtCore.QObject):
    installer_ready = QtCore.Signal(str)

    def __init__(self, *, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        language = window._config.get("language") or QtCore.QLocale.system().name()
        self.chinese = str(language).startswith("zh")
        QtNetwork.QNetworkProxyFactory.setUseSystemConfiguration(True)
        self.manager = QtNetwork.QNetworkAccessManager(self)
        self.reply: QtNetwork.QNetworkReply | None = None
        self.manual = False
        self.native: WinSparkle | None = None
        self._closing = False
        self.installer_ready.connect(
            self._installer_ready, QtCore.Qt.ConnectionType.QueuedConnection
        )
        help_menu = window.menuBar().actions()[-1].menu()
        self.check_action = QtGui.QAction(
            self.text("Check for updates…", "检查更新…"), self
        )
        self.check_action.triggered.connect(lambda: self.check(manual=True))
        help_menu.insertAction(window._actions.about, self.check_action)
        notes_action = QtGui.QAction(
            self.text("View release notes", "查看发布说明"), self
        )
        notes_action.triggered.connect(
            lambda: QtGui.QDesktopServices.openUrl(
                QtCore.QUrl(f"https://github.com/{identity.REPOSITORY}/releases")
            )
        )
        help_menu.insertAction(window._actions.about, notes_action)
        self.automatic_action = QtGui.QAction(
            self.text("Check for updates at startup", "启动时检查更新"), self
        )
        self.automatic_action.setCheckable(True)
        self.automatic_action.setChecked(
            bool(window._config.get(identity.UPDATE_SETTING, True))
        )
        self.automatic_action.setEnabled(window._is_settings_editable)
        self.automatic_action.toggled.connect(self._set_automatic)
        help_menu.insertAction(window._actions.about, self.automatic_action)
        window._actions.about.triggered.disconnect()
        window._actions.about.triggered.connect(self.about)

    def text(self, english: str, chinese: str) -> str:
        return chinese if self.chinese else english

    def start(self) -> None:
        if self.automatic_action.isChecked():
            # One shot per process launch, with no recurring timer or interval.
            QtCore.QTimer.singleShot(200, lambda: self.check(manual=False))

    def _set_automatic(self, enabled: bool) -> None:  # noqa: FBT001 -- QAction signal
        if not self.window._try_set_overrides(
            overrides=[((identity.UPDATE_SETTING,), enabled)]
        ):
            with QtCore.QSignalBlocker(self.automatic_action):
                self.automatic_action.setChecked(not enabled)
            return
        self.window._config[identity.UPDATE_SETTING] = enabled

    def check(self, *, manual: bool) -> None:
        if self._closing:
            return
        if self.reply is not None:
            self.manual = self.manual or manual
            return
        self.manual = manual
        self.check_action.setEnabled(False)
        self.check_action.setText(self.text("Checking for updates…", "正在检查更新…"))
        request = QtNetwork.QNetworkRequest(QtCore.QUrl(identity.FEED_URL))
        request.setHeader(
            QtNetwork.QNetworkRequest.KnownHeaders.UserAgentHeader,
            f"LabelmeCustom/{identity.VERSION}",
        )
        request.setAttribute(
            QtNetwork.QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QtNetwork.QNetworkRequest.CacheLoadControl.AlwaysNetwork,
        )
        request.setTransferTimeout(10000)
        self.reply = self.manager.get(request)
        self.reply.downloadProgress.connect(self._progress)
        self.reply.finished.connect(self._checked)

    def _progress(self, received: int, total: int) -> None:
        if max(received, total) > MAX_FEED_BYTES and self.reply is not None:
            self.reply.abort()

    def _checked(self) -> None:
        reply, self.reply = self.reply, None
        if reply is None:
            return
        self.check_action.setEnabled(True)
        self.check_action.setText(self.text("Check for updates…", "检查更新…"))
        try:
            if self._closing:
                return
            if reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError:
                raise RuntimeError(reply.errorString())
            release = latest_release(
                data=bytes(reply.readAll()),
                repository=identity.REPOSITORY,
                current=identity.VERSION,
            )
            if release is None:
                if self.manual:
                    QtWidgets.QMessageBox.information(
                        self.window,
                        identity.APP_NAME,
                        self.text("You are up to date.", "当前已是最新版本。"),
                    )
                return
            dialog = QtWidgets.QMessageBox(self.window)
            dialog.setWindowTitle(self.text("Update available", "发现新版本"))
            dialog.setIcon(QtWidgets.QMessageBox.Icon.Information)
            dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            dialog.setText(
                self.text(
                    f"Current: {identity.VERSION}\nNew: {release.version}",
                    f"当前版本：{identity.VERSION}\n最新版本：{release.version}",
                )
            )
            dialog.setInformativeText(
                f"{release.notes}\n\n"
                + self.text("Download: ", "下载大小：")
                + f"{release.size / (1024 * 1024):.1f} MB"
            )
            update = dialog.addButton(
                self.text("Update", "更新"),
                QtWidgets.QMessageBox.ButtonRole.AcceptRole,
            )
            later = dialog.addButton(
                self.text("Remind me next launch", "暂时忽略"),
                QtWidgets.QMessageBox.ButtonRole.RejectRole,
            )
            dialog.setDefaultButton(later)
            disable = QtWidgets.QCheckBox(
                self.text(
                    "Do not prompt automatically (manual checks remain available)",
                    "不再自动提示（仍可手动检查更新）",
                ),
                dialog,
            )
            disable.setEnabled(self.window._is_settings_editable)
            dialog.setCheckBox(disable)
            dialog.exec()
            if disable.isChecked():
                self.automatic_action.setChecked(False)
            if dialog.clickedButton() is update:
                self.install()
        except Exception as error:
            logger.warning("Update check failed: {}", error)
            if self.manual and not self._closing:
                QtWidgets.QMessageBox.warning(
                    self.window,
                    self.text("Could not check for updates", "检查更新失败"),
                    str(error),
                )
        finally:
            reply.deleteLater()

    def install(self) -> None:
        try:
            if not getattr(sys, "frozen", False):
                raise RuntimeError(
                    self.text(
                        "Install the Windows build before testing installation.",
                        "请在已安装的 Windows 版本中执行更新安装。",
                    )
                )
            if self.native is None:
                self.native = WinSparkle(ready=self.installer_ready.emit)
            self.native.install()
        except Exception as error:
            QtWidgets.QMessageBox.warning(self.window, identity.APP_NAME, str(error))

    @QtCore.Slot(str)
    def _installer_ready(self, path: str) -> None:
        # closeEvent waits for the save writer and permits the user to cancel.
        if self.window.close():
            try:
                launch_installer(path)
            except Exception as error:
                logger.exception("Could not launch installer")
                self.window.show()
                QtWidgets.QMessageBox.warning(
                    self.window, identity.APP_NAME, str(error)
                )

    def about(self) -> None:
        QtWidgets.QMessageBox.information(
            self.window,
            identity.APP_NAME,
            f"{identity.APP_NAME} {identity.VERSION}\n"
            f"Labelme: {__version__}\n"
            f"Commit: {identity.SOURCE_COMMIT or 'development checkout'}\n\n"
            "Upstream author: Kentaro Wada\nGPL-3.0-only\n"
            f"https://github.com/{identity.REPOSITORY}",
        )

    def shutdown(self) -> None:
        self._closing = True
        if self.reply is not None:
            self.reply.abort()
        if self.native is not None:
            self.native.shutdown()
            self.native = None
