from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

TargetKind = Literal["todo", "note", "note_quote", "diary_quote", "diary_page"]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def format_comment_time(iso_str: str, *, edited_at: str = "", now: datetime | None = None) -> str:
    ref = now or datetime.now()
    try:
        dt = datetime.fromisoformat(iso_str)
    except ValueError:
        return iso_str or "刚刚"
    diff_days = (ref.date() - dt.date()).days
    if diff_days == 0:
        base = f"今天 {dt.strftime('%H:%M')}"
    elif diff_days == 1:
        base = f"昨天 {dt.strftime('%H:%M')}"
    elif dt.year == ref.year:
        base = dt.strftime("%m-%d %H:%M")
    else:
        base = dt.strftime("%Y-%m-%d %H:%M")
    if edited_at and edited_at != iso_str:
        base += " · 已编辑"
    return base


@dataclass
class CommentItem:
    item_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    text: str = ""
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = ""

    @classmethod
    def from_dict(cls, raw: object) -> CommentItem | None:
        if not isinstance(raw, dict):
            return None
        text = raw.get("text", "")
        if not isinstance(text, str) or not text.strip():
            return None
        item_id = raw.get("item_id")
        created = raw.get("created_at")
        updated = raw.get("updated_at", "")
        return cls(
            item_id=item_id if isinstance(item_id, str) and item_id else uuid.uuid4().hex[:10],
            text=text.strip(),
            created_at=created if isinstance(created, str) and created else _now_iso(),
            updated_at=updated if isinstance(updated, str) else "",
        )

    def to_dict(self) -> dict[str, str]:
        data = {
            "item_id": self.item_id,
            "text": self.text,
            "created_at": self.created_at,
        }
        if self.updated_at:
            data["updated_at"] = self.updated_at
        return data


@dataclass
class CommentThread:
    thread_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    target_kind: TargetKind = "note"
    target_id: str = ""
    quote: str = ""
    items: list[CommentItem] = field(default_factory=list)
    resolved: bool = False

    @classmethod
    def from_dict(cls, raw: object) -> CommentThread | None:
        if not isinstance(raw, dict):
            return None
        kind = raw.get("target_kind")
        if kind not in ("todo", "note", "note_quote", "diary_quote", "diary_page"):
            return None
        target_id = raw.get("target_id", "")
        if not isinstance(target_id, str) or not target_id:
            return None
        raw_items = raw.get("items", [])
        items = [it for r in (raw_items if isinstance(raw_items, list) else []) if (it := CommentItem.from_dict(r)) is not None]
        if not items:
            return None
        tid = raw.get("thread_id")
        quote = raw.get("quote", "")
        return cls(
            thread_id=tid if isinstance(tid, str) and tid else uuid.uuid4().hex[:12],
            target_kind=kind,
            target_id=target_id,
            quote=quote.strip() if isinstance(quote, str) else "",
            items=items,
            resolved=bool(raw.get("resolved", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "thread_id": self.thread_id,
            "target_kind": self.target_kind,
            "target_id": self.target_id,
            "items": [it.to_dict() for it in self.items],
        }
        if self.quote:
            data["quote"] = self.quote
        if self.resolved:
            data["resolved"] = True
        return data

    @property
    def latest_item(self) -> CommentItem | None:
        return self.items[-1] if self.items else None


class CommentStore:
    """统一管理待办进展、便签评论、书页日记及便签正文的划词批注."""

    def __init__(self, raw: object = None) -> None:
        self.threads: list[CommentThread] = []
        if isinstance(raw, list):
            for entry in raw:
                if (th := CommentThread.from_dict(entry)) is not None:
                    self.threads.append(th)

    def to_list(self) -> list[dict[str, Any]]:
        return [th.to_dict() for th in self.threads if th.items]

    def get_thread(self, thread_id: str) -> CommentThread | None:
        return next((th for th in self.threads if th.thread_id == thread_id), None)

    def find_or_get_singleton(
        self,
        target_kind: TargetKind,
        target_id: str,
        quote: str = "",
    ) -> CommentThread | None:
        norm_q = quote.strip()
        return next(
            (
                th
                for th in self.threads
                if th.target_kind == target_kind and th.target_id == target_id and th.quote == norm_q
            ),
            None,
        )

    def add_message(
        self,
        target_kind: TargetKind,
        target_id: str,
        text: str,
        *,
        quote: str = "",
        thread_id: str = "",
        now: datetime | None = None,
    ) -> tuple[CommentThread, CommentItem] | None:
        cleaned = text.strip()
        if not cleaned:
            return None
        stamp = (now or datetime.now()).isoformat(timespec="seconds")
        item = CommentItem(text=cleaned, created_at=stamp)

        thread = self.get_thread(thread_id) if thread_id else None
        if thread is None:
            thread = self.find_or_get_singleton(target_kind, target_id, quote)
        if thread is None:
            thread = CommentThread(
                target_kind=target_kind,
                target_id=target_id,
                quote=quote.strip(),
                items=[item],
            )
            self.threads.append(thread)
        else:
            thread.items.append(item)
            thread.resolved = False
        return thread, item

    def edit_message(self, thread_id: str, item_id: str, new_text: str) -> bool:
        cleaned = new_text.strip()
        if not cleaned:
            return False
        thread = self.get_thread(thread_id)
        if thread is None:
            return False
        for it in thread.items:
            if it.item_id == item_id:
                if it.text != cleaned:
                    it.text = cleaned
                    it.updated_at = _now_iso()
                return True
        return False

    def delete_message(self, thread_id: str, item_id: str) -> bool:
        thread = self.get_thread(thread_id)
        if thread is None:
            return False
        before = len(thread.items)
        thread.items = [it for it in thread.items if it.item_id != item_id]
        if len(thread.items) == before:
            return False
        if not thread.items:
            self.threads = [t for t in self.threads if t.thread_id != thread_id]
        return True

    def delete_threads_for_note(self, note_id: str) -> None:
        self.threads = [
            th
            for th in self.threads
            if not (th.target_kind in ("note", "note_quote") and th.target_id == note_id)
        ]

    def remap_spread_deleted(self, deleted_index: int) -> None:
        kept: list[CommentThread] = []
        for th in self.threads:
            if th.target_kind in ("diary_quote", "diary_page") and th.target_id.startswith("diary:"):
                parts = th.target_id.split(":")
                if len(parts) == 3:
                    try:
                        sp = int(parts[1])
                    except ValueError:
                        kept.append(th)
                        continue
                    if sp == deleted_index:
                        continue
                    if sp > deleted_index:
                        th.target_id = f"diary:{sp - 1}:{parts[2]}"
            kept.append(th)
        self.threads = kept

    # ── Query Helpers ──
    def for_todo(self, ledger_key: str) -> CommentThread | None:
        return next(
            (th for th in self.threads if th.target_kind == "todo" and th.target_id == ledger_key and th.items),
            None,
        )

    def for_note_all(self, note_id: str) -> list[CommentThread]:
        return [
            th
            for th in self.threads
            if th.target_kind in ("note", "note_quote") and th.target_id == note_id and th.items
        ]

    def note_comment_count(self, note_id: str) -> int:
        return sum(len(th.items) for th in self.for_note_all(note_id))

    def for_diary_sheet(self, spread_idx: int, side: str) -> list[CommentThread]:
        tid = f"diary:{spread_idx}:{side}"
        return [
            th
            for th in self.threads
            if th.target_kind in ("diary_quote", "diary_page") and th.target_id == tid and th.items
        ]

    def quote_spans_in_text(
        self,
        text: str,
        *,
        target_kind: Literal["note_quote", "diary_quote"],
        target_id: str,
    ) -> list[tuple[int, int, CommentThread]]:
        """Locate `(start_offset, end_offset, thread)` for all active quote annotations in `text`."""
        if not text:
            return []
        spans: list[tuple[int, int, CommentThread]] = []
        for th in self.threads:
            if th.target_kind != target_kind or th.target_id != target_id or not th.quote or not th.items:
                continue
            idx = text.find(th.quote)
            if idx >= 0:
                spans.append((idx, idx + len(th.quote), th))
        spans.sort(key=lambda item: item[0])
        return spans

    def all_recent_items(self) -> list[tuple[CommentThread, CommentItem]]:
        pairs: list[tuple[CommentThread, CommentItem]] = []
        for th in self.threads:
            for it in th.items:
                pairs.append((th, it))
        pairs.sort(key=lambda pair: pair[1].updated_at or pair[1].created_at, reverse=True)
        return pairs
