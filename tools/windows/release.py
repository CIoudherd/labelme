"""Sign and publish a reviewed local Windows build without exposing key material."""

from __future__ import annotations

import argparse
import base64
import ctypes
import datetime
import email.utils
import hashlib
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import ClassVar

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
INFO_PATH = ROOT / "labelme/_custom/build_info.json"
NAMESPACE = "http://www.andymatuschak.org/xml-namespaces/sparkle"


class Blob(ctypes.Structure):
    _fields_: ClassVar[list[tuple[str, object]]] = [
        ("size", ctypes.c_ulong),
        ("data", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def key_file() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "LabelmeCustom/release-key.dpapi"


def protect(data: bytes, *, decrypt: bool = False) -> bytes:
    """Use Windows CurrentUser DPAPI; no plaintext key is written to disk."""
    if sys.platform != "win32":
        raise RuntimeError("Local keys use Windows DPAPI; CI must use the secret")
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer)
    result = Blob()
    if decrypt:
        success = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
        )
    else:
        success = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(source),
            "Labelme Custom release signing key",
            None,
            None,
            None,
            1,
            ctypes.byref(result),
        )
    if not success:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def private_key() -> Ed25519PrivateKey:
    secret = os.environ.get("LABELME_CUSTOM_ED25519_KEY")
    raw = (
        base64.b64decode(secret, validate=True)
        if secret
        else protect(key_file().read_bytes(), decrypt=True)
    )
    key = Ed25519PrivateKey.from_private_bytes(raw)
    info = json.loads(INFO_PATH.read_text("utf-8"))
    public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    if public != info["public_key"]:
        raise RuntimeError("Signing key does not match the public key in this build")
    return key


def gh_environment() -> dict[str, str]:
    environment = dict(os.environ)
    if not (environment.get("GH_TOKEN") or environment.get("GITHUB_TOKEN")):
        environment.update(GCM_INTERACTIVE="Never", GIT_TERMINAL_PROMPT="0")
        result = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            text=True,
            capture_output=True,
            env=environment,
        )
        values = dict(
            line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
        )
        if not values.get("password"):
            raise RuntimeError("Authenticate gh or Git Credential Manager first")
        environment["GH_TOKEN"] = values["password"]
    return environment


def gh(*arguments: str, payload: bytes | None = None, required: bool = True) -> str:
    executable = shutil.which("gh")
    if not executable:
        raise RuntimeError("GitHub CLI (gh) is required")
    result = subprocess.run(
        [executable, *arguments],
        input=payload,
        capture_output=True,
        env=gh_environment(),
        cwd=ROOT,
    )
    if required and result.returncode:
        # gh does not print the token; never log the authentication environment.
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))
    return result.stdout.decode("utf-8") if result.returncode == 0 else ""


def api(path: str, *, data: dict | None = None, method: str = "POST") -> dict:
    arguments = ["api", path]
    payload = None
    if data is not None:
        arguments += ["--method", method, "--input", "-"]
        payload = json.dumps(data).encode()
    return json.loads(gh(*arguments, payload=payload))


def appcast(*, info: dict, installer: Path, signature: str, notes: str) -> bytes:
    ET.register_namespace("sparkle", NAMESPACE)
    sparkle = "{" + NAMESPACE + "}"
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = "Labelme Custom"
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = f"Labelme Custom {info['version']}"
    ET.SubElement(item, sparkle + "version").text = info["version"]
    ET.SubElement(item, "description").text = notes
    ET.SubElement(item, "pubDate").text = email.utils.format_datetime(
        datetime.datetime.now(datetime.UTC)
    )
    ET.SubElement(
        item,
        "enclosure",
        {
            "url": f"https://github.com/{info['repository']}/releases/download/"
            f"custom-v{info['version']}/{installer.name}",
            "length": str(installer.stat().st_size),
            "type": "application/octet-stream",
            sparkle + "edSignature": signature,
            sparkle + "os": "windows-x64",
        },
    )
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def publish_feed(*, repository: str, data: bytes, version: str) -> None:
    ref_text = gh("api", f"repos/{repository}/git/ref/heads/updates", required=False)
    parent = json.loads(ref_text)["object"]["sha"] if ref_text else None
    blob = api(
        f"repos/{repository}/git/blobs",
        data={
            "content": base64.b64encode(data).decode(),
            "encoding": "base64",
        },
    )
    tree = api(
        f"repos/{repository}/git/trees",
        data={
            "tree": [
                {
                    "path": "appcast.xml",
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob["sha"],
                }
            ],
        },
    )
    commit = api(
        f"repos/{repository}/git/commits",
        data={
            "message": f"Publish Labelme Custom {version} update feed",
            "tree": tree["sha"],
            "parents": [parent] if parent else [],
        },
    )
    if parent:
        api(
            f"repos/{repository}/git/refs/heads/updates",
            method="PATCH",
            data={
                "sha": commit["sha"],
                "force": False,
            },
        )
    else:
        api(
            f"repos/{repository}/git/refs",
            data={
                "ref": "refs/heads/updates",
                "sha": commit["sha"],
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["init-key", "sync-secret", "sign", "publish"]
    )
    parser.add_argument("--version")
    parser.add_argument("--feed-only", action="store_true")
    args = parser.parse_args()
    info = json.loads(INFO_PATH.read_text("utf-8"))
    if args.command == "init-key":
        if info["public_key"] or key_file().exists():
            raise RuntimeError("A signing key already exists; refusing to rotate it")
        key = Ed25519PrivateKey.generate()
        raw = key.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
        key_file().parent.mkdir(parents=True, exist_ok=True)
        key_file().write_bytes(protect(raw))
        info["public_key"] = base64.b64encode(
            key.public_key().public_bytes_raw()
        ).decode()
        INFO_PATH.write_text(json.dumps(info, indent=2) + "\n", "utf-8")
        print(
            f"Created DPAPI-protected key at {key_file()}; "
            "public key saved in build_info.json"
        )
        return
    key = private_key()
    if args.command == "sync-secret":
        gh(
            "secret",
            "set",
            "LABELME_CUSTOM_ED25519_KEY",
            "--repo",
            info["repository"],
            payload=base64.b64encode(key.private_bytes_raw()),
        )
        print("Updated GitHub Actions signing secret")
        return
    if args.version:
        info["version"] = args.version
    output = ROOT / "dist/custom" / info["version"]
    installer = output / f"LabelmeCustom-{info['version']}-Setup.exe"
    stamp = json.loads((output / "build_info.json").read_text("utf-8"))
    if stamp["public_key"] != info["public_key"] or stamp["version"] != info["version"]:
        raise RuntimeError("Installer metadata does not match this release")
    payload = installer.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    expected_digest = (output / "SHA256SUMS.txt").read_text("utf-8").split()[0]
    if digest != expected_digest:
        raise RuntimeError("Installer changed after building; rebuild before signing")
    signature = base64.b64encode(key.sign(payload)).decode()
    key.public_key().verify(base64.b64decode(signature), payload)
    (output / (installer.name + ".sig")).write_text(signature + "\n", "utf-8")
    notes_file = ROOT / "tools/windows/release-notes.md"
    feed = appcast(
        info=info,
        installer=installer,
        signature=signature,
        notes=notes_file.read_text("utf-8"),
    )
    (output / "appcast.xml").write_bytes(feed)
    if args.command == "sign":
        print(f"Signed {installer.name}; generated appcast.xml")
        return
    repository = info["repository"]
    tag = "custom-v" + info["version"]
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    if head != stamp["source_commit"]:
        raise RuntimeError(
            "Rebuild after committing/merging: source commit has changed"
        )
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=ROOT, text=True
    )
    if dirty:
        raise RuntimeError("Commit all source changes before publishing")
    if not args.feed_only:
        existing = gh(
            "release",
            "view",
            tag,
            "--repo",
            repository,
            "--json",
            "isDraft",
            required=False,
        )
        if existing and not json.loads(existing)["isDraft"]:
            raise RuntimeError(
                "This version is already published; increment the version"
            )
        remote_tag = gh("api", f"repos/{repository}/git/ref/tags/{tag}", required=False)
        if remote_tag:
            tagged = api(f"repos/{repository}/commits/{tag}")
            if tagged["sha"] != head:
                raise RuntimeError("Existing release tag points to another commit")
        if not remote_tag:
            api(
                f"repos/{repository}/git/refs",
                data={"ref": f"refs/tags/{tag}", "sha": head},
            )
        if not existing:
            gh(
                "release",
                "create",
                tag,
                "--repo",
                repository,
                "--verify-tag",
                "--draft",
                "--title",
                f"Labelme Custom {info['version']}",
                "--notes-file",
                str(notes_file),
            )
        files = [
            installer,
            output / "SHA256SUMS.txt",
            output / (installer.name + ".sig"),
            output / "build_info.json",
            output / "appcast.xml",
        ]
        gh(
            "release",
            "upload",
            tag,
            "--repo",
            repository,
            "--clobber",
            *map(str, files),
        )
        gh("release", "edit", tag, "--repo", repository, "--draft=false", "--latest")
    published = api(f"repos/{repository}/releases/tags/{tag}")
    if published["draft"]:
        raise RuntimeError("Refusing to advertise an unpublished release")
    remote_installer = next(
        (asset for asset in published["assets"] if asset["name"] == installer.name),
        None,
    )
    if remote_installer is None or remote_installer["size"] != len(payload):
        raise RuntimeError("Published installer is missing or incomplete")
    remote_digest = remote_installer.get("digest")
    if remote_digest and remote_digest != f"sha256:{digest}":
        raise RuntimeError("Published installer differs from the signed local build")
    publish_feed(repository=repository, data=feed, version=info["version"])
    print(f"Published https://github.com/{repository}/releases/tag/{tag}")


if __name__ == "__main__":
    main()
