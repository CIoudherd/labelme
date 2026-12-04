import json
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_dynamic_libs
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.win32.versioninfo import FixedFileInfo
from PyInstaller.utils.win32.versioninfo import StringFileInfo
from PyInstaller.utils.win32.versioninfo import StringStruct
from PyInstaller.utils.win32.versioninfo import StringTable
from PyInstaller.utils.win32.versioninfo import VarFileInfo
from PyInstaller.utils.win32.versioninfo import VarStruct
from PyInstaller.utils.win32.versioninfo import VSVersionInfo

root = Path(SPECPATH).parents[1]
stamp = Path(os.environ["LABELME_CUSTOM_BUILD_INFO"])
info = json.loads(stamp.read_text("utf-8"))
version_tuple = tuple(map(int, info["version"].split("."))) + (0,)
runtime = Path(os.environ["WINSPARKLE_DIR"])
ssl_binaries = []
for dll_directory in (Path(sys.prefix) / "Library/bin", Path(sys.base_prefix) / "DLLs"):
    for pattern in ("libcrypto*.dll", "libssl*.dll"):
        ssl_binaries += [(str(path), ".") for path in dll_directory.glob(pattern)]
datas = collect_data_files("labelme", excludes=["_custom/build_info.json"])
datas += collect_data_files("osam")
datas += copy_metadata("labelme", recursive=True)
datas += copy_metadata("onnxruntime-ep-webgpu")
datas += collect_data_files("onnxruntime_ep_webgpu")
webgpu_binaries = collect_dynamic_libs("onnxruntime_ep_webgpu")
datas += [(str(stamp), "labelme/_custom")]
datas += [(str(runtime / "COPYING"), "licenses/WinSparkle")]
datas += [(str(runtime / "COPYING.expat"), "licenses/WinSparkle")]
datas += [(str(root / "LICENSE"), "licenses/Labelme")]
analysis = Analysis(
    [str(root / "tools/windows/launcher.py")],
    pathex=[str(root)],
    binaries=[(str(runtime / "x64/Release/WinSparkle.dll"), "labelme/_custom"), *ssl_binaries, *webgpu_binaries],
    datas=datas,
    hiddenimports=collect_submodules("osam") + collect_submodules("onnxruntime_ep_webgpu"),
    excludes=["IPython", "pytest", "tkinter", "PyQt5", "PyQt6", "PySide2"],
)
pyz = PYZ(analysis.pure)
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_tuple, prodvers=version_tuple,
                      mask=0x3f, flags=0, OS=0x40004, fileType=1,
                      subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("CompanyName", "CIoudherd"),
        StringStruct("FileDescription", "Labelme Custom"),
        StringStruct("FileVersion", info["version"]),
        StringStruct("ProductName", "Labelme Custom"),
        StringStruct("ProductVersion", info["version"]),
        StringStruct("OriginalFilename", "Labelme.exe"),
    ])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])],
)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="Labelme",
          console=False, icon=str(root / "labelme/icons/icon.ico"), version=version)
collection = COLLECT(exe, analysis.binaries, analysis.datas,
                     strip=False, upx=False, name="Labelme")
