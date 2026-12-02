from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class CookieMode(StrEnum):
    NONE = "none"
    FILE = "file"
    BROWSER = "browser"


@dataclass(frozen=True, slots=True)
class CookieSettings:
    mode: CookieMode = CookieMode.NONE
    value: str = ""

    def yt_dlp_args(self) -> list[str]:
        if self.mode == CookieMode.FILE and self.value:
            return ["--cookies", self.value]
        if self.mode == CookieMode.BROWSER and self.value:
            return ["--cookies-from-browser", self.value]
        return []
