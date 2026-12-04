from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest

from labelme._custom.appcast import latest_release

release = pytest.importorskip("tools.windows.release", exc_type=ImportError)


@pytest.mark.parametrize("feed_only", [False, True])
def test_publish_keeps_metadata_local_and_serves_signature_in_feed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, feed_only: bool
) -> None:
    key = release.Ed25519PrivateKey.generate()
    head = "a" * 40
    info = {
        "version": "1.2.3",
        "repository": "CIoudherd/labelme",
        "public_key": base64.b64encode(key.public_key().public_bytes_raw()).decode(),
        "source_commit": head,
    }
    info_path = tmp_path / "build_info.json"
    info_path.write_text(json.dumps(info), "utf-8")
    output = tmp_path / "dist/custom/1.2.3"
    output.mkdir(parents=True)
    installer = output / "LabelmeCustom-1.2.3-Setup.exe"
    payload = b"test installer payload"
    installer.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    (output / "SHA256SUMS.txt").write_text(f"{digest}  {installer.name}\n", "utf-8")
    (output / "build_info.json").write_text(json.dumps(info), "utf-8")
    notes = tmp_path / "tools/windows/release-notes.md"
    notes.parent.mkdir(parents=True)
    notes.write_text("Update notes", "utf-8")
    commands: list[tuple[str, ...]] = []
    feeds: list[bytes] = []

    def gh(*arguments: str, **_kwargs: object) -> str:
        commands.append(arguments)
        return ""

    def api(path: str, **_kwargs: object) -> dict:
        if path.endswith("/releases/tags/custom-v1.2.3"):
            return {
                "draft": False,
                "assets": [
                    {
                        "name": installer.name,
                        "size": len(payload),
                        "digest": f"sha256:{digest}",
                    }
                ],
            }
        assert path.endswith("/git/refs")
        return {}

    def check_output(arguments: list[str], **_kwargs: object) -> str:
        if arguments == ["git", "rev-parse", "HEAD"]:
            return head
        assert arguments == ["git", "status", "--porcelain"]
        return ""

    def publish_feed(*, repository: str, data: bytes, version: str) -> None:
        assert repository == info["repository"]
        assert version == info["version"]
        feeds.append(data)

    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(release, "INFO_PATH", info_path)
    monkeypatch.setattr(release, "private_key", lambda: key)
    monkeypatch.setattr(release, "gh", gh)
    monkeypatch.setattr(release, "api", api)
    monkeypatch.setattr(release.subprocess, "check_output", check_output)
    monkeypatch.setattr(release, "publish_feed", publish_feed)
    monkeypatch.setattr(
        release.sys,
        "argv",
        ["release.py", "publish", *(["--feed-only"] if feed_only else [])],
    )

    release.main()

    uploads = [command for command in commands if command[:2] == ("release", "upload")]
    if feed_only:
        assert uploads == []
    else:
        assert len(uploads) == 1
        assert uploads[0][uploads[0].index("--clobber") + 1 :] == (str(installer),)
    assert len(feeds) == 1
    candidate = latest_release(
        data=feeds[0], repository=info["repository"], current="1.0.0"
    )
    assert candidate is not None
    assert candidate.url.endswith("/custom-v1.2.3/" + installer.name)
    key.public_key().verify(base64.b64decode(candidate.signature), payload)
    assert (output / "appcast.xml").read_bytes() == feeds[0]
    assert (output / (installer.name + ".sig")).exists()
