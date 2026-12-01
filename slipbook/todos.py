from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

TODO_OPEN = "☐"
TODO_DONE = "☑"
OBJECT_CHAR = "\ufffc"

_TODO_LINE_RE = re.compile(r"^(\s*)([☐☑])\s?(.*)$")
_SHORTHAND_OPEN_RE = re.compile(r"^(\s*)(?:-\s*\[\s*\]|\[\s*\]|【\s*】)\s(.*)$")
_SHORTHAND_DONE_RE = re.compile(r"^(\s*)(?:-\s*\[[xX✓✔]\]|\[[xX✓✔]\]|【[xX✓✔]】)\s(.*)$")


@dataclass(frozen=True)
class TodoEntry:
    source_kind: Literal["note", "diary"]
    source_id: str
    line_index: int
    char_offset: int
    done: bool
    content: str
    source_title: str
    color: str = "yellow"
    spread: int = 0
    side: str = "left"
    on_desktop: bool = False
    completed_note: bool = False
    archived_note: bool = False


def normalize_shorthand_line(line: str) -> tuple[str, int] | None:
    """Convert markdown-style `- [ ] ` / `[] ` at line start into `☐ ` / `☑ `.

    Returns `(new_line, cursor_delta)` if converted, otherwise `None`.
    """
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
    """Return `(column_index_of_box, is_done)` if `line` is a todo line."""
    match = _TODO_LINE_RE.match(line)
    if not match:
        return None
    indent, glyph, _ = match.groups()
    return len(indent), glyph == TODO_DONE


def toggle_line_prefix(line: str) -> str:
    """Add `☐ ` to a plain line, or remove `☐ `/`☑ ` from an existing todo line."""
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
    offset = 0
    for line_index, line in enumerate(text.split("\n")):
        match = _TODO_LINE_RE.match(line)
        if match:
            indent, glyph, raw_body = match.groups()
            cleaned = raw_body.replace(OBJECT_CHAR, "[媒体]").strip()
            if cleaned:
                entries.append(
                    TodoEntry(
                        source_kind=source_kind,
                        source_id=source_id,
                        line_index=line_index,
                        char_offset=offset + len(indent),
                        done=(glyph == TODO_DONE),
                        content=cleaned,
                        source_title=source_title,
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
    """Return `(done_count, total_count)` for non-empty todo lines in `text`."""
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
    """Flip `☐` <-> `☑` in-place (preserving exact string length for inline media offsets)."""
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
