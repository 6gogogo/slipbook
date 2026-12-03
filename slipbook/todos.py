from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

TODO_OPEN = "☐"
TODO_DONE = "☑"
OBJECT_CHAR = "\ufffc"

_TODO_LINE_RE = re.compile(r"^(\s*)([☐☑])\s?(.*)$")
_SHORTHAND_OPEN_RE = re.compile(r"^(\s*)(?:-\s*\[\s*\]|\[\s*\]|【\s*】)\s(.*)$")
_SHORTHAND_DONE_RE = re.compile(r"^(\s*)(?:-\s*\[[xX✓✔]\]|\[[xX✓✔]\]|【[xX✓✔]】)\s(.*)$")


@dataclass
class TodoMeta:
    created_at: str = ""
    completed_at: str = ""
    starred: bool = False
    due_at: str = ""
    reminded: bool = False

    @classmethod
    def from_dict(cls, raw: object) -> TodoMeta:
        if not isinstance(raw, dict):
            return cls()
        return cls(
            created_at=raw["created_at"] if isinstance(raw.get("created_at"), str) else "",
            completed_at=raw["completed_at"] if isinstance(raw.get("completed_at"), str) else "",
            starred=bool(raw.get("starred", False)),
            due_at=raw["due_at"] if isinstance(raw.get("due_at"), str) else "",
            reminded=bool(raw.get("reminded", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"created_at": self.created_at}
        if self.completed_at:
            data["completed_at"] = self.completed_at
        if self.starred:
            data["starred"] = True
        if self.due_at:
            data["due_at"] = self.due_at
            if self.reminded:
                data["reminded"] = True
        return data


@dataclass(frozen=True)
class TodoEntry:
    source_kind: Literal["note", "diary"]
    source_id: str
    line_index: int
    char_offset: int
    done: bool
    content: str
    source_title: str
    ledger_key: str = ""
    color: str = "yellow"
    spread: int = 0
    side: str = "left"
    on_desktop: bool = False
    completed_note: bool = False
    archived_note: bool = False
    created_at: str = ""
    completed_at: str = ""
    starred: bool = False
    due_at: str = ""


class TodoLedger:
    """无侵入式待办元数据账本：保持便签与书页纯文本干净，同时精准追踪加入时间、完成时间、星标与提醒."""

    def __init__(self, raw: object = None) -> None:
        self.records: dict[str, TodoMeta] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str):
                    self.records[k] = TodoMeta.from_dict(v)

    def to_dict(self) -> dict[str, dict[str, Any]]:
        return {k: v.to_dict() for k, v in self.records.items()}

    def sync_and_enrich(self, entries: list[TodoEntry], *, now: datetime | None = None) -> tuple[list[TodoEntry], bool]:
        current_dt = now or datetime.now()
        stamp = current_dt.isoformat(timespec="seconds")
        dirty = False
        enriched: list[TodoEntry] = []

        for entry in entries:
            key = entry.ledger_key
            meta = self.records.get(key)
            if meta is None:
                meta = TodoMeta(
                    created_at=stamp,
                    completed_at=stamp if entry.done else "",
                )
                self.records[key] = meta
                dirty = True
            else:
                if not meta.created_at:
                    meta.created_at = stamp
                    dirty = True
                if entry.done and not meta.completed_at:
                    meta.completed_at = stamp
                    dirty = True
                elif not entry.done and meta.completed_at:
                    meta.completed_at = ""
                    dirty = True

            enriched.append(
                TodoEntry(
                    source_kind=entry.source_kind,
                    source_id=entry.source_id,
                    line_index=entry.line_index,
                    char_offset=entry.char_offset,
                    done=entry.done,
                    content=entry.content,
                    source_title=entry.source_title,
                    ledger_key=key,
                    color=entry.color,
                    spread=entry.spread,
                    side=entry.side,
                    on_desktop=entry.on_desktop,
                    completed_note=entry.completed_note,
                    archived_note=entry.archived_note,
                    created_at=meta.created_at,
                    completed_at=meta.completed_at,
                    starred=meta.starred,
                    due_at=meta.due_at,
                )
            )
        return enriched, dirty

    def toggle_star(self, ledger_key: str) -> bool:
        meta = self.records.setdefault(ledger_key, TodoMeta(created_at=datetime.now().isoformat(timespec="seconds")))
        meta.starred = not meta.starred
        return meta.starred

    def set_due(self, ledger_key: str, due_iso: str) -> None:
        meta = self.records.setdefault(ledger_key, TodoMeta(created_at=datetime.now().isoformat(timespec="seconds")))
        meta.due_at = due_iso
        meta.reminded = False

    def due_candidates(self, active_entries: list[TodoEntry], *, now: datetime | None = None) -> list[TodoEntry]:
        current = now or datetime.now()
        triggered: list[TodoEntry] = []
        for entry in active_entries:
            if entry.done or not entry.due_at:
                continue
            meta = self.records.get(entry.ledger_key)
            if meta is None or meta.reminded:
                continue
            due_dt = _parse_iso(entry.due_at)
            if due_dt and due_dt <= current:
                meta.reminded = True
                triggered.append(entry)
        return triggered


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _format_short_dt(dt: datetime, ref: datetime) -> str:
    days_diff = (ref.date() - dt.date()).days
    if days_diff == 0:
        return f"今天 {dt.strftime('%H:%M')}"
    if days_diff == 1:
        return f"昨天 {dt.strftime('%H:%M')}"
    if days_diff == -1:
        return f"明天 {dt.strftime('%H:%M')}"
    if dt.year == ref.year:
        return dt.strftime("%m-%d %H:%M")
    return dt.strftime("%Y-%m-%d %H:%M")


def _format_duration(delta: timedelta) -> str:
    total_sec = max(0, int(delta.total_seconds()))
    if total_sec < 60:
        return "<1分钟"
    minutes = total_sec // 60
    if minutes < 60:
        return f"{minutes}分钟"
    hours, rem_min = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h{rem_min:02d}m" if rem_min else f"{hours}小时"
    days, rem_hours = divmod(hours, 24)
    return f"{days}天{rem_hours}h" if rem_hours else f"{days}天"


def format_todo_timeline(
    created_at: str,
    completed_at: str,
    *,
    now: datetime | None = None,
) -> tuple[str, bool]:
    """Return `(human_timeline_label, is_stale_open)`."""
    ref = now or datetime.now()
    c_dt = _parse_iso(created_at)
    d_dt = _parse_iso(completed_at)

    if d_dt is not None:
        if c_dt is not None:
            dur = _format_duration(d_dt - c_dt)
            if c_dt.date() == d_dt.date():
                return f"{_format_short_dt(c_dt, ref)} 加入 → {d_dt.strftime('%H:%M')} 完成（耗时 {dur}）", False
            return f"{_format_short_dt(c_dt, ref)} 加入 → {_format_short_dt(d_dt, ref)} 完成（耗时 {dur}）", False
        return f"{_format_short_dt(d_dt, ref)} 完成", False

    if c_dt is not None:
        age_days = (ref.date() - c_dt.date()).days
        base = f"{_format_short_dt(c_dt, ref)} 加入"
        if age_days >= 1:
            return f"{base} · 已挂起 {age_days} 天", True
        return base, False

    return "刚刚加入", False


def format_due_badge(due_at: str, *, done: bool = False, now: datetime | None = None) -> tuple[str, bool]:
    dt = _parse_iso(due_at)
    if dt is None:
        return "", False
    ref = now or datetime.now()
    overdue = (not done) and (dt < ref)
    prefix = "已超时 " if overdue else "⏰ "
    return f"{prefix}{_format_short_dt(dt, ref)}", overdue


def completion_day_bucket(completed_at: str, *, now: datetime | None = None) -> str:
    ref = now or datetime.now()
    dt = _parse_iso(completed_at)
    if dt is None:
        return "已完成"
    diff = (ref.date() - dt.date()).days
    if diff == 0:
        return "今天完成"
    if diff == 1:
        return "昨天完成"
    return f"{dt.strftime('%Y-%m-%d')} 完成"


def format_daily_done_report(
    entries: list[TodoEntry],
    *,
    now: datetime | None = None,
    latest_comment_for=None,
) -> str:
    ref = now or datetime.now()
    today_done: list[TodoEntry] = []
    for item in entries:
        if not item.done:
            continue
        dt = _parse_iso(item.completed_at)
        if dt is None or dt.date() == ref.date():
            today_done.append(item)

    if not today_done:
        return ""

    today_done.sort(key=lambda e: e.completed_at or "")
    lines = [f"【{ref.strftime('%Y.%m.%d')} 今日完成复盘（共 {len(today_done)} 项）】"]
    for item in today_done:
        c_dt = _parse_iso(item.created_at)
        d_dt = _parse_iso(item.completed_at)
        if c_dt and d_dt:
            dur = _format_duration(d_dt - c_dt)
            lines.append(f"{TODO_DONE} {item.content}（{c_dt.strftime('%H:%M')} 加入 → {d_dt.strftime('%H:%M')} 完成，耗时 {dur}）")
        else:
            lines.append(f"{TODO_DONE} {item.content}")
        if callable(latest_comment_for):
            note_txt = latest_comment_for(item.ledger_key)
            if note_txt:
                lines.append(f"  ↳ 进展备注：{note_txt}")
    return "\n".join(lines)


def normalize_shorthand_line(line: str) -> tuple[str, int] | None:
    if match := _SHORTHAND_OPEN_RE.match(line):
        indent, rest = match.groups()
        new_line = f"{indent}{TODO_OPEN} {rest}"
        return new_line, len(new_line) - len(line)
    if match := _SHORTHAND_DONE_RE.match(line):
        indent, rest = match.groups()
        new_line = f"{indent}{TODO_DONE} {rest}"
        return new_line, len(new_line) - len(line)
    return None


def line_todo_box_column(line: str) -> tuple[int, bool] | None:
    match = _TODO_LINE_RE.match(line)
    if not match:
        return None
    indent, glyph, _ = match.groups()
    return len(indent), glyph == TODO_DONE


def toggle_line_prefix(line: str) -> str:
    match = _TODO_LINE_RE.match(line)
    if match:
        indent, _, rest = match.groups()
        return f"{indent}{rest}"
    stripped = line.lstrip(" \t")
    indent = line[: len(line) - len(stripped)]
    return f"{indent}{TODO_OPEN} {stripped}"


def parse_todos(
    text: str,
    *,
    source_kind: Literal["note", "diary"],
    source_id: str,
    source_title: str,
    color: str = "yellow",
    spread: int = 0,
    side: str = "left",
    on_desktop: bool = False,
    completed_note: bool = False,
    archived_note: bool = False,
) -> list[TodoEntry]:
    entries: list[TodoEntry] = []
    if TODO_OPEN not in text and TODO_DONE not in text:
        return entries
    seen_counts: dict[str, int] = {}
    offset = 0
    for line_index, line in enumerate(text.split("\n")):
        match = _TODO_LINE_RE.match(line)
        if match:
            indent, glyph, raw_body = match.groups()
            cleaned = raw_body.replace(OBJECT_CHAR, "[媒体]").strip()
            if cleaned:
                norm = " ".join(cleaned.split()).casefold()
                occ = seen_counts.get(norm, 0)
                seen_counts[norm] = occ + 1
                ledger_key = f"{source_id}::{occ}::{norm}"
                entries.append(
                    TodoEntry(
                        source_kind=source_kind,
                        source_id=source_id,
                        line_index=line_index,
                        char_offset=offset + len(indent),
                        done=(glyph == TODO_DONE),
                        content=cleaned,
                        source_title=source_title,
                        ledger_key=ledger_key,
                        color=color,
                        spread=spread,
                        side=side,
                        on_desktop=on_desktop,
                        completed_note=completed_note,
                        archived_note=archived_note,
                    )
                )
        offset += len(line) + 1
    return entries


def todo_stats(text: str) -> tuple[int, int]:
    if TODO_OPEN not in text and TODO_DONE not in text:
        return 0, 0
    done = 0
    total = 0
    for line in text.split("\n"):
        match = _TODO_LINE_RE.match(line)
        if match and match.group(3).replace(OBJECT_CHAR, "").strip():
            total += 1
            if match.group(2) == TODO_DONE:
                done += 1
    return done, total


def toggle_todo_at(
    text: str,
    char_offset: int,
    *,
    line_index: int | None = None,
) -> tuple[str, bool] | None:
    if 0 <= char_offset < len(text) and text[char_offset] in (TODO_OPEN, TODO_DONE):
        target = TODO_DONE if text[char_offset] == TODO_OPEN else TODO_OPEN
        return text[:char_offset] + target + text[char_offset + 1 :], (target == TODO_DONE)

    if line_index is not None:
        lines = text.split("\n")
        if 0 <= line_index < len(lines):
            info = line_todo_box_column(lines[line_index])
            if info is not None:
                col, is_done = info
                prefix_len = sum(len(lines[i]) + 1 for i in range(line_index)) + col
                target = TODO_OPEN if is_done else TODO_DONE
                return text[:prefix_len] + target + text[prefix_len + 1 :], (target == TODO_DONE)
    return None
