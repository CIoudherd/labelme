from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WINSPARKLE_VERSION = "0.9.4"
WINSPARKLE_SHA256 = "6037df37fc263bd1650a1c4949681a9d40ffe991d01f35892a406cb5d103c976"


def get_runtime() -> Path:
    supplied = os.environ.get("WINSPARKLE_DIR")
    if supplied:
        return Path(supplied)
    destination = ROOT / "build" / "tools"
    runtime = destination / f"WinSparkle-{WINSPARKLE_VERSION}"
    if not (runtime / "x64/Release/WinSparkle.dll").exists():
        destination.mkdir(parents=True, exist_ok=True)
        archive = destination / "winsparkle.zip"
        urllib.request.urlretrieve(
            "https://github.com/vslavik/winsparkle/releases/download/"
            f"v{WINSPARKLE_VERSION}/WinSparkle-{WINSPARKLE_VERSION}.zip",
            archive,
        )
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != WINSPARKLE_SHA256:
                raise RuntimeError("WinSparkle archive checksum does not match")
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(destination)
    return runtime


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version")
    parser.add_argument("--iscc", default=os.environ.get("ISCC"))
    parser.add_argument("--package-only", action="store_true")
    args = parser.parse_args()
    info = json.loads((ROOT / "labelme/_custom/build_info.json").read_text("utf-8"))
    if args.version:
        info["version"] = args.version
    version_parts = 3
    if len(info["version"].split(".")) != version_parts or not all(
        part.isdecimal() for part in info["version"].split(".")
    ):
        parser.error("Use a three-part numeric distribution version")
    if not info["public_key"]:
        parser.error("Run tools/windows/release.py init-key before building")
    info["source_commit"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    output = ROOT / "dist/custom" / info["version"]
    workspace = ROOT / "build/custom" / info["version"]
    workspace.mkdir(parents=True, exist_ok=True)
    stamp = workspace / "build_info.json"
    stamp.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    runtime = get_runtime()
    if args.package_only:
        bundled_info = output / "Labelme/_internal/labelme/_custom/build_info.json"
        if json.loads(bundled_info.read_text("utf-8")) != info:
            parser.error(
                "The frozen application is from another commit; rebuild it first"
            )
    if not args.package_only:
        environment = dict(os.environ)
        environment["LABELME_CUSTOM_BUILD_INFO"] = str(stamp)
        environment["WINSPARKLE_DIR"] = str(runtime)
        # Never resolve Python's OpenSSL DLLs from unrelated tools on PATH.
        environment["PATH"] = (
            str(Path(sys.prefix) / "Library/bin")
            + os.pathsep
            + environment.get("PATH", "")
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--distpath",
                str(output),
                "--workpath",
                str(workspace / "pyinstaller"),
                str(ROOT / "tools/windows/Labelme.spec"),
            ],
            cwd=ROOT,
            env=environment,
            check=True,
        )
    candidates = [
        args.iscc,
        shutil.which("ISCC"),
        r"E:\Apps\Inno Setup 7\ISCC.exe",
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    ]
    iscc = next(
        (str(path) for path in candidates if path and Path(path).exists()), None
    )
    if iscc is None:
        parser.error("Inno Setup compiler not found; supply --iscc")
    subprocess.run(
        [
            iscc,
            "/Q",
            f"/DAppVersion={info['version']}",
            f"/DSourceDir={output / 'Labelme'}",
            f"/DOutputDir={output}",
            f"/DRepoDir={ROOT}",
            str(ROOT / "tools/windows/installer.iss"),
        ],
        cwd=ROOT,
        check=True,
    )
    installer = output / f"LabelmeCustom-{info['version']}-Setup.exe"
    with installer.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    (output / "SHA256SUMS.txt").write_text(f"{digest}  {installer.name}\n", "utf-8")
    shutil.copyfile(stamp, output / "build_info.json")
    print(f"Built {installer} ({installer.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
