from __future__ import annotations

import base64
import xml.etree.ElementTree as ET

import pytest

from labelme._custom.appcast import MAX_FEED_BYTES
from labelme._custom.appcast import SPARKLE
from labelme._custom.appcast import latest_release


def feed(
    *,
    versions: tuple[str, ...] = ("1.1.0",),
    url: str | None = None,
    signature: str | None = None,
    size: str = "1234",
) -> bytes:
    root = ET.Element("rss")
    channel = ET.SubElement(root, "channel")
    for version in versions:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, SPARKLE + "version").text = version
        ET.SubElement(item, "description").text = "更新说明 <plain text>"
        ET.SubElement(
            item,
            "enclosure",
            {
                "url": url
                or f"https://github.com/CIoudherd/labelme/releases/download/custom-v{version}/Setup.exe",
                "length": size,
                SPARKLE + "edSignature": signature
                if signature is not None
                else base64.b64encode(b"s" * 64).decode(),
                SPARKLE + "os": "windows-x64",
            },
        )
    return ET.tostring(root)


def test_selects_newest_release_independent_of_feed_order() -> None:
    release = latest_release(
        data=feed(versions=("1.9.0", "1.10.0", "1.2.0")),
        repository="CIoudherd/labelme",
        current="1.0.0",
    )
    assert release is not None
    assert release.version == "1.10.0"
    assert release.notes == "更新说明 <plain text>"


@pytest.mark.parametrize("version", ["1.0.0", "0.9.0", "2.0.0rc1"])
def test_does_not_offer_current_old_or_preview_version(version: str) -> None:
    assert (
        latest_release(
            data=feed(versions=(version,)),
            repository="CIoudherd/labelme",
            current="1.0.0",
        )
        is None
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/CIoudherd/labelme/releases/download/custom-v1.1.0/Setup.exe",
        "https://github.com/other/labelme/releases/download/custom-v1.1.0/Setup.exe",
        "https://github.com/CIoudherd/labelme/releases/download/custom-v1.2.0/Setup.exe",
        "https://github.com.evil.example/CIoudherd/labelme/releases/download/custom-v1.1.0/Setup.exe",
    ],
)
def test_rejects_foreign_or_mismatched_download(url: str) -> None:
    with pytest.raises(ValueError):
        latest_release(
            data=feed(url=url), repository="CIoudherd/labelme", current="1.0.0"
        )


@pytest.mark.parametrize(
    "signature", ["", "invalid", base64.b64encode(b"s" * 32).decode()]
)
def test_rejects_unsigned_payload(signature: str) -> None:
    with pytest.raises(ValueError):
        latest_release(
            data=feed(signature=signature),
            repository="CIoudherd/labelme",
            current="1.0.0",
        )


@pytest.mark.parametrize(
    "data",
    [b"<html/>", b"<!DOCTYPE rss><rss><channel/></rss>", b"x" * (MAX_FEED_BYTES + 1)],
)
def test_rejects_invalid_feed(data: bytes) -> None:
    with pytest.raises(ValueError):
        latest_release(data=data, repository="CIoudherd/labelme", current="1.0.0")
