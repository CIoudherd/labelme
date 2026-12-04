from __future__ import annotations

import json
from pathlib import Path
from typing import Final

APP_NAME: Final = "Labelme Custom"
INFO: Final = json.loads(Path(__file__).with_name("build_info.json").read_text("utf-8"))
VERSION: Final[str] = INFO["version"]
REPOSITORY: Final[str] = INFO["repository"]
FEED_URL: Final[str] = INFO["feed_url"]
PUBLIC_KEY: Final[str] = INFO["public_key"]
SOURCE_COMMIT: Final[str] = INFO.get("source_commit", "")
UPDATE_SETTING: Final = "custom_update_check"
