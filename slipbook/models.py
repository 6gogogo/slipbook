from __future__ import annotations

import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime
from typing import Any

PAPER_STYLES: dict[str, str] = {
    "lined": "横线页",
    "grid": "点阵页",
    "plain": "空白页",
}

WEEKDAYS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today_stamp() -> str:
    now = datetime.now()
    return f"{now.strftime('%Y.%m.%d')} {WEEKDAYS_ZH[now.weekday()]}"


@dataclass
class SpreadMeta:
    left_header: str = ""
    right_header: str = ""
    paper_style: str = "lined"

    @classmethod
    def from_dict(cls, raw: object) -> SpreadMeta:
        if not isinstance(raw, dict):
            return cls()
        left = raw.get("left_header", "")
        right = raw.get("right_header", "")
        style = raw.get("paper_style", "lined")
        return cls(
            left_header=left if isinstance(left, str) else "",
            right_header=right if isinstance(right, str) else "",
            paper_style=style if style in PAPER_STYLES else "lined",
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "left_header": self.left_header,
            "right_header": self.right_header,
            "paper_style": self.paper_style,
        }


def coerce_tuple(value: Any, length: int) -> tuple[int, ...] | None:
    if isinstance(value, (list, tuple)) and len(value) == length:
        try:
            return tuple(int(v) for v in value)
        except (TypeError, ValueError):
            return None
    return None


def filter_dataclass_kwargs(cls: type, raw: dict[str, Any]) -> dict[str, Any]:
    allowed = {f.name for f in fields(cls)}
    return {k: v for k, v in raw.items() if k in allowed}
