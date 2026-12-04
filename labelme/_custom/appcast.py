from __future__ import annotations

import base64
import dataclasses
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Final

from packaging.version import Version

SPARKLE: Final = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"
MAX_FEED_BYTES: Final = 256 * 1024
ED25519_SIGNATURE_BYTES: Final = 64


@dataclasses.dataclass(frozen=True)
class Release:
    version: str
    notes: str
    url: str
    size: int
    signature: str


def latest_release(*, data: bytes, repository: str, current: str) -> Release | None:
    """Accept only signed Windows installers belonging to this distribution."""
    if len(data) > MAX_FEED_BYTES or b"<!DOCTYPE" in data.upper():
        raise ValueError("Invalid or oversized update feed")
    root = ET.fromstring(data)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Not a Labelme Custom update feed")
    releases: list[Release] = []
    for item in root.findall("./channel/item"):
        enclosure = item.find("enclosure")
        if enclosure is None:
            continue
        version = item.findtext(f"{SPARKLE}version") or enclosure.get(
            f"{SPARKLE}version", ""
        )
        parsed_version = Version(version)
        if parsed_version.is_prerelease or parsed_version <= Version(current):
            continue
        if enclosure.get(f"{SPARKLE}os", "windows-x64") != "windows-x64":
            continue
        url = enclosure.get("url", "")
        parsed_url = urllib.parse.urlsplit(url)
        expected = f"/{repository}/releases/download/custom-v{version}/"
        if (
            parsed_url.scheme != "https"
            or parsed_url.netloc != "github.com"
            or not parsed_url.path.startswith(expected)
            or not parsed_url.path.endswith(".exe")
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError("Installer is not a release of this distribution")
        signature = enclosure.get(f"{SPARKLE}edSignature", "")
        if len(base64.b64decode(signature, validate=True)) != ED25519_SIGNATURE_BYTES:
            raise ValueError("Missing or invalid installer signature")
        size = int(enclosure.get("length", "0"))
        if size <= 0:
            raise ValueError("Missing installer size")
        releases.append(
            Release(
                version=version,
                notes=(item.findtext("description") or "")[:12000],
                url=url,
                size=size,
                signature=signature,
            )
        )
    return max(releases, key=lambda item: Version(item.version), default=None)
