from __future__ import annotations

import hashlib
import os
import sys
import uuid
from argparse import ArgumentParser
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QLockFile,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap, QPolygon, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSizeGrip,
    QSizePolicy,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .comment_ui import CommentPopup
from .comments import CommentItem, CommentStore, CommentThread, TargetKind
from .models import SpreadMeta, coerce_tuple, filter_dataclass_kwargs, now_iso, today_stamp
from .note_body import InlineFiles, InlineItems, NoteBody, OBJECT_CHAR
from .note_book import NoteBook
from .note_disposal import InlineBurnBanner, NoteDisposal
from .note_drawers import TodoFloatingWindow, populate_due_presets_menu
from .note_mark import MarkCorner
from .note_media import MEDIA_FILTER, NoteMedia
from .storage import atomic_write_json, read_json
from .themes import DEFAULT_THEME_KEY, THEMES, BookTheme, get_theme
from .todos import (
    TODO_OPEN,
    TodoEntry,
    TodoLedger,
    format_daily_done_report,
    format_due_badge,
    parse_todos,
    todo_stats,
    toggle_todo_at,
)

# 清透现代粉彩便利贴配色（名称、纸面、顶栏、边框）
PAPERS = {
    "yellow": ("清透柠檬", "#FFFDF0", "#FFF3BF", "#E5D07E"),
    "green": ("薄荷冰绿", "#F1FDF6", "#DCF7E7", "#A3DCBC"),
    "blue": ("晴空冰蓝", "#F0F7FF", "#DBEAFE", "#9EC5F2"),
    "pink": ("蜜桃樱粉", "#FFF2F6", "#FFE2EC", "#F0B6CA"),
    "apricot": ("暖杏柑橘", "#FFF7EF", "#FFE8D1", "#ECC39C"),
    "lavender": ("丁香雾紫", "#F6F3FF", "#EAE2FF", "#C8B9F2"),
    "white": ("纯白雪松", "#FFFFFF", "#F1F5F9", "#CBD5E1"),
}

EDGE_DOCK_SNAP = 14
EDGE_PEEK_STRIP = 10


@dataclass
class NoteState:
    text: str = ""
    color: str = "yellow"
    pinned: bool = False
    visible: bool = True
    geometry: tuple[int, int, int, int] | None = None
    title: str = ""
    completed: bool = False
    marked: bool = False
    archived: bool = False
    trashed: bool = False
    book_position: tuple[int, int] | None = None
    book_page: str = "left"
    book_spread: int = 0
    book_size: tuple[int, int] | None = None
    media_path: str = ""
    inline_media: InlineItems = field(default_factory=list)
    note_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    z_order: int = 0
    wrap_text: bool = True
    polaroid_mode: bool = False
    docked_edge: str = ""
    rolled_up: bool = False
    expanded_height: int = 240
    opacity_level: float = 1.0
    reminder_at: str = ""
    reminded: bool = False

    @classmethod
    def from_dict(cls, raw: object) -> NoteState:
        if not isinstance(raw, dict):
            return cls()
        cleaned: dict[str, Any] = filter_dataclass_kwargs(cls, raw)
        if "geometry" in cleaned:
            cleaned["geometry"] = coerce_tuple(cleaned["geometry"], 4)
        if "book_position" in cleaned:
            cleaned["book_position"] = coerce_tuple(cleaned["book_position"], 2)
        if "book_size" in cleaned:
            cleaned["book_size"] = coerce_tuple(cleaned["book_size"], 2)
        if not isinstance(cleaned.get("inline_media"), list):
            cleaned.pop("inline_media", None)
        if not isinstance(cleaned.get("note_id"), str) or not cleaned.get("note_id"):
            cleaned.pop("note_id", None)
        if not isinstance(cleaned.get("z_order"), int):
            cleaned["z_order"] = 0
        if not isinstance(cleaned.get("wrap_text"), bool):
            cleaned["wrap_text"] = True
        if not isinstance(cleaned.get("polaroid_mode"), bool):
            cleaned["polaroid_mode"] = False
        if cleaned.get("docked_edge") not in ("", "left", "right"):
            cleaned["docked_edge"] = ""
        if not isinstance(cleaned.get("rolled_up"), bool):
            cleaned["rolled_up"] = False
        if not isinstance(cleaned.get("expanded_height"), int) or cleaned["expanded_height"] < 140:
            cleaned["expanded_height"] = 240
        try:
            op = float(cleaned.get("opacity_level", 1.0))
            cleaned["opacity_level"] = max(0.45, min(1.0, op))
        except (TypeError, ValueError):
            cleaned["opacity_level"] = 1.0
        if not isinstance(cleaned.get("reminder_at"), str):
            cleaned["reminder_at"] = ""
        if not isinstance(cleaned.get("reminded"), bool):
            cleaned["reminded"] = False
        return cls(**cleaned)


ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BOOK_ICON_PATH = ASSETS_DIR / "slipbook.ico"
TODO_ICON_PATH = ASSETS_DIR / "slipbook_todos.ico"


def note_icon(fill: str = "#FFF3BF", completed: bool = False) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("#64748B"))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(QRect(4, 4, 24, 24), 6, 6)
        painter.drawLine(10, 13, 22, 13)
        painter.drawLine(10, 18, 19, 18)
        if completed:
            painter.setBrush(QColor("#10B981"))
            painter.drawPolygon(QPolygon([QPoint(20, 4), QPoint(28, 12), QPoint(20, 12)]))
    return QIcon(pixmap)


def app_icon() -> QIcon:
    if BOOK_ICON_PATH.is_file():
        icon = QIcon(str(BOOK_ICON_PATH))
        if not icon.isNull():
            return icon
    return note_icon()


def todo_app_icon() -> QIcon:
    if TODO_ICON_PATH.is_file():
        icon = QIcon(str(TODO_ICON_PATH))
        if not icon.isNull():
            return icon
    return app_icon()


class FoldedCorner(QWidget):
    def paintEvent(self, event) -> None:  # type: ignore[override]
        _, _, header, border = PAPERS[self.parentWidget().color]
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QColor(border))
            painter.setBrush(QColor(header))
            painter.drawPolygon(QPolygon([QPoint(1, 0), QPoint(22, 0), QPoint(22, 21)]))


class StickyNoteWindow(QWidget):
    changed = Signal()
    activated = Signal()
    title_changed = Signal(str)
    marked_changed = Signal(bool)
    color_changed = Signal()
    media_changed = Signal(str)
    polaroid_changed = Signal(bool)

    def __init__(self, notes: StickyNotes, state: NoteState, position: QPoint) -> None:
        window_type = Qt.Tool if notes.tray else Qt.Window
        super().__init__(None, window_type | Qt.FramelessWindowHint)
        self.notes = notes
        self.note_id = state.note_id
        self.created_at = state.created_at
        self.updated_at = state.updated_at
        self.z_order = state.z_order
        self.wrap_text = state.wrap_text
        self.polaroid_mode = state.polaroid_mode
        self.docked_edge = state.docked_edge
        self.rolled_up = state.rolled_up
        self.expanded_height = state.expanded_height
        self.opacity_level = state.opacity_level
        self.reminder_at = state.reminder_at
        self.reminded = state.reminded
        self.custom_title = state.title
        self.completed = state.completed
        self.marked = state.marked
        self.archived = state.archived
        self.trashed = state.trashed
        self.book_position = state.book_position
        self.book_page = "right" if state.book_page == "right" else "left"
        self.book_spread = 0
        if isinstance(state.book_spread, int) and 0 <= state.book_spread < len(notes.spreads):
            self.book_spread = state.book_spread
        self.book_size = state.book_size
        self.media_path = state.media_path
        self.kept_visible = state.visible and not self.trashed
        self._hovered = False
        self._peeking = False
        self._drag_origin = QPoint()
        self._drag_geometry = QRect()
        self._moving_note = False

        self._slide_anim = QPropertyAnimation(self, b"pos", self)
        self._slide_anim.setDuration(165)
        self._slide_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._tuck_timer = QTimer(self, singleShot=True, interval=260)
        self._tuck_timer.timeout.connect(self._maybe_tuck_to_edge)

        self.setObjectName("StickyNote")
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumSize(232, 148)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, state.pinned)
        self.setWindowOpacity(self.opacity_level)

        self.burn_banner = InlineBurnBanner(self)
        self.burn_banner.confirmed.connect(lambda: self.notes.burn_note_now(self, self))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        header = self.header = QFrame()
        header.setObjectName("NoteHeader")
        header.setFixedHeight(35)
        header.setCursor(Qt.SizeAllCursor)
        header.setToolTip("拖动便签 · 贴到屏幕左右边缘可自动收起 · 双击顶栏卷起")
        bar = QHBoxLayout(header)
        bar.setContentsMargins(7, 0, 5, 0)
        bar.setSpacing(2)

        self.handle_label = QLabel("⠿")
        self.handle_label.setObjectName("NoteHandle")
        self.handle_label.setAlignment(Qt.AlignCenter)
        self.handle_label.setFixedSize(18, 28)
        self.handle_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        bar.addWidget(self.handle_label)

        title = self.title_field = QLineEdit(self.custom_title)
        title.setObjectName("NoteTitle")
        title.setAccessibleName("便签标题")
        title.setToolTip("点击编辑标题")
        title.setPlaceholderText("便签标题")
        title.setMaxLength(60)
        title.setCursor(Qt.IBeamCursor)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        title.textEdited.connect(self._title_edited)
        title.editingFinished.connect(lambda: title.setText(self.custom_title))
        bar.addWidget(title, 1)

        self._add_button(bar, "☑", "设为待办 / 取消待办", self._toggle_todo_line)
        self.comment_button = self._add_button(bar, "💬", "便签更新与批注记录", self._open_note_comments)
        self.roll_button = self._add_button(bar, "▴", "卷起成标题条 / 展开", self.toggle_rolled_up)
        self._add_button(bar, "＋", "新建便签（Ctrl+N）", self.notes.new_note)
        self.pin_button = self._add_button(bar, "\ue718", "置顶", self._toggle_pin)
        self.pin_button.setFont(QFont("Segoe MDL2 Assets", 10))
        self.pin_button.setCheckable(True)
        self._update_pin_button()
        self.menu_button = self._add_button(bar, "⋯", "便签菜单", self._show_menu)
        self._add_button(bar, "×", "收起便签（Ctrl+W）" if notes.tray else "关闭便签（Ctrl+W）", self.close)
        layout.addWidget(header)

        self.editor = NoteBody(notes.inline_files)
        self.editor.setFont(QFont("Microsoft YaHei UI", 11))
        self.editor.setPlaceholderText("写点什么…（输入 [] 空格建待办，右键文字可加批注）")
        self.editor.set_content(state.text, state.inline_media)
        self.editor.bind_comments(notes.comments, self.note_id)
        self.editor.comment_requested.connect(self._on_quote_comment_requested)
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.setMinimumHeight(28)
        self.editor.setViewportMargins(10, 7, 8, 0)
        self.editor.textChanged.connect(self._on_editor_changed)
        title.returnPressed.connect(self.editor.setFocus)
        layout.addWidget(self.editor, 1)

        self.media = NoteMedia()
        layout.addWidget(self.media, 2)
        self.media.set_source(self.media_path)
        self.media_changed.connect(lambda _: self._apply_mode_visibility())

        self.footer_frame = QWidget()
        footer = QHBoxLayout(self.footer_frame)
        self.mark_corner = MarkCorner(self, self)
        footer.setContentsMargins(self.mark_corner.width() + 2, 0, 4, 2)
        footer.setSpacing(4)
        footer.addStrut(self.mark_corner.height() - 2)
        self.done_button = self._add_button(footer, "✓", "标为完成", self.set_completed)
        self.done_button.setFixedSize(23, 19)
        self.done_button.setCheckable(True)

        self.todo_progress = QLabel()
        self.todo_progress.setObjectName("NoteTodoProgress")
        self.todo_progress.hide()
        footer.addWidget(self.todo_progress)

        self.comment_badge = QLabel()
        self.comment_badge.setObjectName("NoteCommentBadge")
        self.comment_badge.hide()
        footer.addWidget(self.comment_badge)

        self.reminder_badge = QLabel()
        self.reminder_badge.setObjectName("NoteReminderBadge")
        self.reminder_badge.hide()
        footer.addWidget(self.reminder_badge)

        self.save_status = QLabel()
        self.save_status.setObjectName("SaveStatus")
        self.editor.paste_error.connect(self.save_status.setText)
        footer.addWidget(self.save_status, 1)

        grip = self.grip = QSizeGrip(self)
        grip.setFixedSize(15, 15)
        footer.addWidget(grip)
        layout.addWidget(self.footer_frame)

        self.fold = FoldedCorner(self)
        self.fold.setFixedSize(23, 22)
        self.fold.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.color = state.color if state.color in PAPERS else "yellow"
        self._apply_theme()
        self._update_completion()
        self._update_todo_progress()
        self._update_comment_badge()
        self._update_reminder_badge()
        self._update_title()
        self.notes.comments_changed.connect(self._on_comments_updated)
        header.installEventFilter(self)
        grip.installEventFilter(self)
        QShortcut(QKeySequence.New, self, activated=self.notes.new_note)
        QShortcut(QKeySequence.Close, self, activated=self.close)

        geometry = QRect(*state.geometry) if state.geometry else QRect(position.x(), position.y(), 320, 240)
        self.setGeometry(geometry)
        if not self.docked_edge:
            self.fit_to_screen()
        self._apply_mode_visibility()
        if self.rolled_up:
            self.setMinimumHeight(37)
            self.resize(self.width(), 37)
        if self.docked_edge:
            QTimer.singleShot(50, self, self._tuck_immediately)

    def _add_button(self, layout: QHBoxLayout, glyph: str, label: str, action) -> QToolButton:
        button = QToolButton()
        button.setText(glyph)
        button.setFont(QFont("Segoe UI", 10.5))
        button.setCursor(Qt.ArrowCursor)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setFixedSize(25, 25)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def _toggle_todo_line(self) -> None:
        if not self.rolled_up and not self.polaroid_mode:
            self.editor.toggle_current_line_todo()

    def _open_note_comments(self) -> None:
        pt = self.comment_button.mapToGlobal(self.comment_button.rect().bottomLeft())
        self.notes.open_note_comment_popup(self, pt, parent=self)

    def _on_quote_comment_requested(self, quote: str, global_pt: QPoint, thread_id: str) -> None:
        self.notes.open_note_comment_popup(self, global_pt, quote=quote, thread_id=thread_id, parent=self)

    def _on_comments_updated(self) -> None:
        self.editor.refresh_comment_highlights()
        self._update_comment_badge()

    def _update_comment_badge(self) -> None:
        cnt = self.notes.comments.note_comment_count(self.note_id)
        if cnt > 0:
            self.comment_badge.setText(f"💬 {cnt} 条更新")
            self.comment_badge.show()
        else:
            self.comment_badge.hide()

    def _on_editor_changed(self) -> None:
        self.updated_at = now_iso()
        self._update_todo_progress()
        if self.polaroid_mode:
            self._apply_mode_visibility()
        self.changed.emit()

    def _update_todo_progress(self) -> None:
        done_cnt, total_cnt = todo_stats(self.editor.toPlainText())
        if total_cnt > 0 and not self.polaroid_mode:
            self.todo_progress.setText(f"{done_cnt}/{total_cnt} 待办")
            self.todo_progress.show()
        else:
            self.todo_progress.hide()

    def _update_reminder_badge(self) -> None:
        if self.reminder_at:
            txt, _ = format_due_badge(self.reminder_at)
            self.reminder_badge.setText(txt)
            self.reminder_badge.show()
        else:
            self.reminder_badge.hide()

    def set_reminder(self, iso_val: str) -> None:
        self.reminder_at = iso_val
        self.reminded = False
        self._update_reminder_badge()
        self.changed.emit()

    def populate_reminder_menu(self, menu: QMenu) -> None:
        populate_due_presets_menu(menu, self.reminder_at, self.set_reminder)

    # ── Roll-up (Shade) & Polaroid & Opacity ──
    def toggle_rolled_up(self) -> None:
        self.rolled_up = not self.rolled_up
        if self.rolled_up:
            if self.height() >= 120:
                self.expanded_height = self.height()
            self._apply_mode_visibility()
            self.setMinimumHeight(37)
            self.resize(self.width(), 37)
        else:
            self.setMinimumHeight(148)
            self._apply_mode_visibility()
            self.resize(self.width(), max(148, self.expanded_height))
        self.roll_button.setText("▾" if self.rolled_up else "▴")
        self.changed.emit()

    def set_polaroid_mode(self, enabled: bool) -> None:
        if self.polaroid_mode != enabled:
            self.polaroid_mode = enabled
            if enabled and self.rolled_up:
                self.toggle_rolled_up()
            self._apply_mode_visibility()
            self._apply_theme()
            self.polaroid_changed.emit(enabled)
            self.changed.emit()

    def _effective_media_path(self) -> str:
        if self.media_path:
            return self.media_path
        _, inline_items = self.editor.content()
        for item in inline_items:
            src = item.get("source")
            if isinstance(src, str):
                p = self.notes.inline_files.path(src)
                if p and p.is_file():
                    return str(p)
        return ""

    def _apply_mode_visibility(self) -> None:
        self.roll_button.setText("▾" if self.rolled_up else "▴")
        if self.rolled_up:
            self.editor.hide()
            self.media.hide()
            self.footer_frame.hide()
            self.mark_corner.hide()
            self.fold.hide()
            return

        self.footer_frame.show()
        self.mark_corner.show()
        self.fold.setVisible(self.completed)
        if self.polaroid_mode:
            self.editor.hide()
            eff = self._effective_media_path()
            self.media.set_source(eff)
            self.media.show()
            if not eff:
                self.media.picture.setText("📷 从菜单添加或粘贴图片")
        else:
            self.editor.show()
            self.media.set_source(self.media_path)

    def set_opacity_level(self, val: float) -> None:
        self.opacity_level = max(0.45, min(1.0, round(val, 2)))
        self.setWindowOpacity(self.opacity_level)
        self.changed.emit()

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        if event.modifiers() & Qt.AltModifier:
            delta = 0.06 if event.angleDelta().y() > 0 else -0.06
            self.set_opacity_level(self.opacity_level + delta)
            event.accept()
            return
        super().wheelEvent(event)

    # ── Edge Peek (Screen-Edge Auto-Hide & Slide Out) ──
    def _screen_bounds(self) -> QRect:
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        return screen.availableGeometry()

    def _update_edge_dock_after_move(self) -> None:
        bounds = self._screen_bounds()
        rect = self.geometry()
        if rect.left() <= bounds.left() + EDGE_DOCK_SNAP:
            self.docked_edge = "left"
            self._peeking = True
            self.move(bounds.left(), max(bounds.top(), min(rect.y(), bounds.bottom() - rect.height())))
            self._tuck_timer.start()
        elif rect.right() >= bounds.right() - EDGE_DOCK_SNAP:
            self.docked_edge = "right"
            self._peeking = True
            self.move(bounds.right() - rect.width() + 1, max(bounds.top(), min(rect.y(), bounds.bottom() - rect.height())))
            self._tuck_timer.start()
        else:
            self.docked_edge = ""
            self._peeking = False
        self.changed.emit()

    def _tuck_x(self) -> int:
        bounds = self._screen_bounds()
        if self.docked_edge == "left":
            return bounds.left() - self.width() + EDGE_PEEK_STRIP
        return bounds.right() - EDGE_PEEK_STRIP + 1

    def _peek_x(self) -> int:
        bounds = self._screen_bounds()
        if self.docked_edge == "left":
            return bounds.left()
        return bounds.right() - self.width() + 1

    def _tuck_immediately(self) -> None:
        if self.docked_edge:
            self._peeking = False
            self.move(self._tuck_x(), self.y())

    def _slide_to_x(self, target_x: int) -> None:
        if self.x() == target_x:
            return
        self._slide_anim.stop()
        self._slide_anim.setStartValue(self.pos())
        self._slide_anim.setEndValue(QPoint(target_x, self.y()))
        self._slide_anim.start()

    def _maybe_tuck_to_edge(self) -> None:
        if not self.docked_edge or self._hovered or self._moving_note:
            return
        if self.editor.hasFocus() or self.title_field.hasFocus():
            return
        self._peeking = False
        self._slide_to_x(self._tuck_x())

    def peek_from_edge(self) -> None:
        if self.docked_edge:
            self._tuck_timer.stop()
            self._peeking = True
            self._slide_to_x(self._peek_x())

    def pulse_alert(self) -> None:
        self.peek_from_edge()
        orig = self.pos()
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(320)
        anim.setKeyValueAt(0.0, orig)
        anim.setKeyValueAt(0.25, orig + QPoint(-8, 0))
        anim.setKeyValueAt(0.5, orig + QPoint(8, 0))
        anim.setKeyValueAt(0.75, orig + QPoint(-5, 0))
        anim.setKeyValueAt(1.0, orig)
        anim.start(QPropertyAnimation.DeleteWhenStopped)

    def fit_to_screen(self) -> None:
        rect = self.geometry()
        bounds = self._screen_bounds()
        width = min(rect.width(), bounds.width())
        height = min(rect.height(), bounds.height())
        x = max(bounds.x(), min(rect.x(), bounds.right() - width + 1))
        y = max(bounds.y(), min(rect.y(), bounds.bottom() - height + 1))
        self.setGeometry(x, y, width, height)

    def _apply_theme(self) -> None:
        _, paper, header, border = (
            ("拍立得", "#FFFFFF", "#F1F5F9", "#CBD5E1")
            if self.polaroid_mode
            else PAPERS[self.color]
        )
        chrome = self._hovered or self.isActiveWindow()
        btn_fg = "#334155" if chrome else "rgba(51, 65, 85, 55)"
        handle_fg = "#64748B" if chrome else "rgba(100, 116, 139, 45)"
        header_bg = header if chrome else paper
        header_sep = border if chrome else "rgba(15, 23, 42, 14)"

        self.setWindowIcon(note_icon(header, self.completed))
        self.fold.update()
        self.setStyleSheet(f"""
            QWidget#StickyNote {{ background: {paper}; border: 1px solid {border}; }}
            QFrame#NoteHeader {{ background: {header_bg}; border-bottom: 1px solid {header_sep}; }}
            QLabel#NoteHandle {{ color: {handle_fg}; font: 15px 'Segoe UI Symbol'; }}
            QLineEdit#NoteTitle {{
                color: #1E293B; font: 600 12px 'Microsoft YaHei UI';
                background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 3px 4px;
                placeholder-text-color: {'#64748B' if chrome else 'rgba(100,116,139,0)'};
            }}
            QLineEdit#NoteTitle:hover, QLineEdit#NoteTitle:focus {{ border-color: {border}; background: {paper}; }}
            QToolButton {{ background: transparent; border: 0; border-radius: 4px; color: {btn_fg}; }}
            QToolButton:hover, QToolButton:focus {{ background: rgba(15, 23, 42, 18); color: #0F172A; }}
            QToolButton:checked {{ background: rgba(37, 99, 235, 32); color: #1D4ED8; }}
            QTextEdit {{
                background: {paper}; color: #1E232B; border: 0;
                placeholder-text-color: #94A3B8; selection-background-color: #2563EB; selection-color: white;
            }}
            QLabel#NoteTodoProgress {{
                color: #334155; font: 600 10.5px 'Microsoft YaHei UI';
                background: rgba(15, 23, 42, 14); border-radius: 5px; padding: 1px 6px;
            }}
            QLabel#NoteReminderBadge {{
                color: #1D4ED8; font: 600 10.5px 'Microsoft YaHei UI';
                background: rgba(37, 99, 235, 18); border-radius: 5px; padding: 1px 6px;
            }}
            QLabel#NoteCommentBadge {{
                color: #B45309; font: 600 10.5px 'Microsoft YaHei UI';
                background: rgba(245, 158, 11, 24); border-radius: 5px; padding: 1px 6px;
            }}
            QLabel#SaveStatus {{ color: #E11D48; font-size: 11px; }}
        """)

    def set_color(self, color: str) -> None:
        self.color = color if color in PAPERS else "yellow"
        self.updated_at = now_iso()
        self._apply_theme()
        self.color_changed.emit()
        self.changed.emit()

    def set_wrap_text(self, wrap: bool) -> None:
        if self.wrap_text != wrap:
            self.wrap_text = wrap
            self.changed.emit()

    @property
    def paper_colors(self) -> tuple[str, str, str]:
        _, paper, header, border = PAPERS[self.color]
        return paper, header, border

    def display_title(self) -> str:
        if self.custom_title:
            return self.custom_title
        for line in self.editor.toPlainText().replace(OBJECT_CHAR, "").splitlines():
            cleaned = line.lstrip("☐☑ ").strip()
            if cleaned:
                return cleaned[:48] + "…" if len(cleaned) > 48 else cleaned
        return "照片贴纸" if (self.editor.content()[1] or self.media_path) else "空白便签"

    def _title_edited(self, title: str) -> None:
        title = title.strip()
        if title != self.custom_title:
            self.custom_title = title
            self.updated_at = now_iso()
            self._update_title()
            self.title_changed.emit(title)
            self.changed.emit()

    def set_title(self, title: str) -> None:
        self._title_edited(title)
        if self.title_field.text() != self.custom_title:
            self.title_field.setText(self.custom_title)

    def edit_title(self) -> None:
        self.title_field.setFocus()
        self.title_field.selectAll()

    def _update_title(self) -> None:
        name = self.custom_title or "便签"
        self.setWindowTitle(f"{name} · Slipbook" if self.custom_title else "Slipbook 便签")

    def set_completed(self, completed: bool) -> None:
        self.completed = completed
        self.updated_at = now_iso()
        self._update_completion()
        self.changed.emit()

    def set_marked(self, marked: bool) -> None:
        if self.marked != marked:
            self.marked = marked
            self.updated_at = now_iso()
            self.marked_changed.emit(marked)
            self.changed.emit()

    def _update_completion(self) -> None:
        self.fold.setVisible(self.completed and not self.rolled_up)
        self.editor.setViewportMargins(10, 7, 24 if self.completed else 8, 0)
        self.setWindowIcon(note_icon(PAPERS[self.color][2], self.completed))
        self.done_button.setChecked(self.completed)
        label = "取消完成" if self.completed else "标为完成"
        self.done_button.setToolTip(label)
        self.done_button.setAccessibleName(label)

    def _update_pin_button(self) -> None:
        pinned = bool(self.windowFlags() & Qt.WindowStaysOnTopHint)
        label = "取消置顶" if pinned else "置顶"
        self.pin_button.setChecked(pinned)
        self.pin_button.setToolTip(label)
        self.pin_button.setAccessibleName(label)

    def set_pinned(self, pinned: bool) -> None:
        current = bool(self.windowFlags() & Qt.WindowStaysOnTopHint)
        if current != pinned:
            geometry = self.geometry()
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowStaysOnTopHint, pinned)
            self.setGeometry(geometry)
            if was_visible:
                self.show()
        self._update_pin_button()

    def _toggle_pin(self, pinned: bool) -> None:
        self.set_pinned(pinned)
        self.notes.reveal(self)

    def _show_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("打开便签簿", self.notes.open_book)
        menu.addAction("打开待办清单", self.notes.open_todo_window)
        menu.addAction("💬 更新与评论记录…", self._open_note_comments)
        menu.addAction("编辑标题", self.edit_title)
        if not self.polaroid_mode:
            menu.addAction("插入 / 切换待办行", self._toggle_todo_line)
        menu.addAction("展开便签" if self.rolled_up else "卷起成标题条", self.toggle_rolled_up)
        polaroid_act = menu.addAction("📷 拍立得照片贴纸模式")
        polaroid_act.setCheckable(True)
        polaroid_act.setChecked(self.polaroid_mode)
        polaroid_act.triggered.connect(self.set_polaroid_mode)

        menu.addSeparator()
        self.populate_color_menu(menu.addMenu("纸张颜色"))
        opacity_menu = menu.addMenu("窗口透明度（Alt+滚轮）")
        for label, val in (("100% 不透明", 1.0), ("90%", 0.9), ("80%", 0.8), ("70%", 0.7), ("55%", 0.55)):
            op_act = opacity_menu.addAction(label)
            op_act.setCheckable(True)
            op_act.setChecked(abs(self.opacity_level - val) < 0.04)
            op_act.triggered.connect(lambda _=False, v=val: self.set_opacity_level(v))

        self.populate_media_menu(menu.addMenu("附件 / 照片"), self)
        self.populate_reminder_menu(menu.addMenu("⏰ 便签提醒"))
        self.notes.populate_note_list(menu.addMenu("便签列表"))
        menu.addSeparator()
        menu.addAction("收纳归档", lambda: self.notes.set_archived(self, True))
        menu.addAction("移到纸篓", lambda: self.notes.move_to_trash(self, self))
        menu.addAction("🔥 按住点火烧毁…", self.burn_banner.arm)
        menu.exec(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))

    def populate_color_menu(self, colors: QMenu) -> None:
        for color, (name, fill, _, _) in PAPERS.items():
            action = colors.addAction(note_icon(fill), name)
            action.setCheckable(True)
            action.setChecked(self.color == color)
            action.triggered.connect(lambda _=False, value=color: self.set_color(value))

    def populate_media_menu(self, menu: QMenu, parent: QWidget) -> None:
        label = "更换图片、GIF 或视频…" if self.media_path else "添加图片、GIF 或视频…"
        menu.addAction(label, lambda: self._choose_media(parent))
        if self.media_path:
            menu.addAction("移除附件", lambda: self.set_media(""))

    def _choose_media(self, parent: QWidget) -> None:
        selected, _ = QFileDialog.getOpenFileName(parent, "选择本地媒体", self.media_path, MEDIA_FILTER)
        if selected:
            self.set_media(selected)

    def set_media(self, path: str) -> None:
        self.media_path = path
        self.updated_at = now_iso()
        self.media_changed.emit(path)
        self.changed.emit()

    def snapshot(self) -> NoteState:
        text, inline_media = self.editor.content()
        geom_rect = self.geometry()
        if self.docked_edge:
            geom_rect.moveLeft(self._peek_x())
        if not self.rolled_up and geom_rect.height() >= 120:
            self.expanded_height = geom_rect.height()
        return NoteState(
            text=text,
            color=self.color,
            pinned=self.pin_button.isChecked(),
            visible=self.kept_visible,
            geometry=geom_rect.getRect(),
            title=self.custom_title,
            completed=self.completed,
            marked=self.marked,
            archived=self.archived,
            trashed=self.trashed,
            book_position=self.book_position,
            book_page=self.book_page,
            book_spread=self.book_spread,
            book_size=self.book_size,
            media_path=self.media_path,
            inline_media=inline_media,
            note_id=self.note_id,
            created_at=self.created_at,
            updated_at=self.updated_at,
            z_order=self.z_order,
            wrap_text=self.wrap_text,
            polaroid_mode=self.polaroid_mode,
            docked_edge=self.docked_edge,
            rolled_up=self.rolled_up,
            expanded_height=self.expanded_height,
            opacity_level=self.opacity_level,
            reminder_at=self.reminder_at,
            reminded=self.reminded,
        )

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        if self.docked_edge:
            self.peek_from_edge()
        self._apply_theme()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        if self.docked_edge:
            self._tuck_timer.start()
        self._apply_theme()
        super().leaveEvent(event)

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        kind = event.type()
        if watched is self.header or watched is self.grip:
            if watched is self.header and kind == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                self._drag_geometry = QRect()
                self.toggle_rolled_up()
                return True
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._slide_anim.stop()
                self._drag_origin = event.globalPosition().toPoint()
                self._drag_geometry = self.geometry()
                self._moving_note = False
                return True
            if kind == QEvent.MouseMove and event.buttons() & Qt.LeftButton and self._drag_geometry.isValid():
                offset = event.globalPosition().toPoint() - self._drag_origin
                if watched is self.header:
                    self.move(self._drag_geometry.topLeft() + offset)
                    self._moving_note = self._moving_note or offset.manhattanLength() >= QApplication.startDragDistance()
                    if self._moving_note and self.notes.book:
                        self.notes.book.offer_drop(event.globalPosition().toPoint())
                elif not self.rolled_up:
                    self.resize(self._drag_geometry.width() + offset.x(), self._drag_geometry.height() + offset.y())
                return True
            if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                was_moving = self._moving_note
                drag_geom = QRect(self._drag_geometry)
                self._drag_geometry = QRect()
                self._moving_note = False
                if was_moving:
                    if self.notes.book and self.notes.book.sheet_at(event.globalPosition().toPoint()):
                        self.notes.book.finish_drop(self, event.globalPosition().toPoint(), drag_geom)
                        return True
                    self._update_edge_dock_after_move()
                return True
        return super().eventFilter(watched, event)

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        self.changed.emit()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.fold.move(self.width() - self.fold.width() - 1, self.header.height() + 1)
        self.fold.raise_()
        if self.burn_banner.isVisible():
            self.burn_banner.setGeometry(1, self.height() - self.burn_banner.height() - 1, self.width() - 2, self.burn_banner.height())
            self.burn_banner.raise_()
        self.changed.emit()

    def changeEvent(self, event) -> None:  # type: ignore[override]
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange:
            self._apply_theme()
            if self.isActiveWindow():
                self.activated.emit()
            elif self.docked_edge:
                self._tuck_timer.start()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self.notes.quitting:
            super().closeEvent(event)
            return
        self.kept_visible = self.notes.tray is None
        if not self.notes.save():
            event.ignore()
            self.kept_visible = True
            return
        super().closeEvent(event)


class StickyNotes(QObject):
    todos_changed = Signal()
    comments_changed = Signal()
    theme_changed = Signal(object)

    def __init__(self, app: QApplication, path: Path) -> None:
        super().__init__(app)
        self.app = app
        self.path = path
        self.inline_files = InlineFiles(path.parent / "inline-media")
        self.windows: list[StickyNoteWindow] = []
        self.recent: StickyNoteWindow | None = None
        self.tray: QSystemTrayIcon | None = None
        self.book: NoteBook | None = None
        self.todo_window: TodoFloatingWindow | None = None
        self.disposals: set[NoteDisposal] = set()
        self.spreads = [{"left": "", "right": ""}]
        self.spread_metas: list[SpreadMeta] = [SpreadMeta()]
        self.todo_ledger = TodoLedger()
        self.comments = CommentStore()
        self.theme_key = DEFAULT_THEME_KEY
        self.active_spread = 0
        self.show_completed_on_page = True
        self._todo_win_geom: tuple[int, int, int, int] | None = None
        self._todo_win_pinned = True
        self._todo_win_visible = False
        self._z_counter = 0
        self.quitting = False

        self.save_timer = QTimer(self, singleShot=True, interval=350)
        self.save_timer.timeout.connect(self.save)
        self.todo_timer = QTimer(self, singleShot=True, interval=80)
        self.todo_timer.timeout.connect(self.todos_changed)
        self.reminder_timer = QTimer(self, interval=10000)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.app.aboutToQuit.connect(self._save_pending)

    @property
    def theme(self) -> BookTheme:
        return get_theme(self.theme_key)

    def set_theme(self, key: str) -> None:
        if key in THEMES and key != self.theme_key:
            self.theme_key = key
            self.theme_changed.emit(self.theme)
            self.save_timer.start()

    def start(self, in_book: bool = False, *, in_todos: bool = False) -> None:
        saved = read_json(self.path)
        states: list[NoteState] = []
        if isinstance(saved, dict):
            raw_notes = saved.get("notes", [])
            if isinstance(raw_notes, list):
                states = [NoteState.from_dict(record) for record in raw_notes]
            self.spreads = [self._read_spread(saved.get("page_text"))]
            extra = saved.get("extra_spreads", [])
            if isinstance(extra, list):
                self.spreads.extend(self._read_spread(spread) for spread in extra)

            raw_metas = saved.get("spread_metas", [])
            self.spread_metas = [
                SpreadMeta.from_dict(raw_metas[i]) if isinstance(raw_metas, list) and i < len(raw_metas) else SpreadMeta()
                for i in range(len(self.spreads))
            ]
            self.todo_ledger = TodoLedger(saved.get("todo_ledger"))
            self.comments = CommentStore(saved.get("comment_threads"))
            if isinstance(saved.get("theme_key"), str) and saved["theme_key"] in THEMES:
                self.theme_key = saved["theme_key"]
            active = saved.get("active_spread", 0)
            if isinstance(active, int) and 0 <= active < len(self.spreads):
                self.active_spread = active
            if isinstance(saved.get("show_completed_on_page"), bool):
                self.show_completed_on_page = saved["show_completed_on_page"]
            self._todo_win_geom = coerce_tuple(saved.get("todo_window_geometry"), 4)
            if isinstance(saved.get("todo_window_pinned"), bool):
                self._todo_win_pinned = saved["todo_window_pinned"]
            if isinstance(saved.get("todo_window_visible"), bool):
                self._todo_win_visible = saved["todo_window_visible"]

        if QSystemTrayIcon.isSystemTrayAvailable():
            self.app.setQuitOnLastWindowClosed(False)
            self.tray = QSystemTrayIcon(self.app.windowIcon(), self)
            self.tray.setToolTip("Slipbook · 便签簿")
            self.tray_menu = QMenu()
            self.tray_menu.aboutToShow.connect(self._populate_tray_menu)
            self.tray.setContextMenu(self.tray_menu)
            self.tray.activated.connect(self._tray_activated)
            self.tray.show()

        for idx, state in enumerate(states):
            if state.z_order <= 0:
                state.z_order = idx + 1
            self._z_counter = max(self._z_counter, state.z_order)
            window = self._create_window(state)
            if window.kept_visible and not state.archived:
                window.show()

        self.collect_all_todos()
        self.reminder_timer.start()

        if self._todo_win_visible:
            self.open_todo_window()

        visible = next((window for window in reversed(self.windows) if window.isVisible()), None)
        if in_todos:
            self.open_todo_window()
        elif in_book:
            self.open_book()
        elif visible:
            self.reveal(visible)
        elif not self._todo_win_visible:
            self.open_recent()

    def _create_window(self, state: NoteState) -> StickyNoteWindow:
        anchor = self.recent or (self.windows[-1] if self.windows else None)
        if anchor and anchor.isVisible():
            position = anchor.pos() + QPoint(24, 24)
        else:
            corner = QApplication.primaryScreen().availableGeometry().topRight()
            position = corner + QPoint(-344, 42)
        window = StickyNoteWindow(self, state, position)
        window.changed.connect(self._on_note_changed)
        window.activated.connect(lambda: setattr(self, "recent", window))
        self.windows.append(window)
        return window

    def _on_note_changed(self) -> None:
        self.save_timer.start()
        self.todo_timer.start()

    def bump_z_order(self, window: StickyNoteWindow) -> None:
        self._z_counter += 1
        if window.z_order != self._z_counter:
            window.z_order = self._z_counter
            self.save_timer.start()

    @staticmethod
    def color_swatch(color: str) -> str:
        if color in PAPERS:
            return PAPERS[color][3]
        return "#64748B"

    # ── Spread Metadata Management ──
    def _ensure_spread_metas(self) -> None:
        while len(self.spread_metas) < len(self.spreads):
            self.spread_metas.append(SpreadMeta())
        if len(self.spread_metas) > len(self.spreads):
            del self.spread_metas[len(self.spreads) :]

    def spread_meta(self, index: int) -> SpreadMeta:
        self._ensure_spread_metas()
        return self.spread_metas[index]

    @property
    def active_spread_meta(self) -> SpreadMeta:
        return self.spread_meta(self.active_spread)

    def add_spread(self, *, left_header: str = "", right_header: str = "") -> int:
        self._ensure_spread_metas()
        default_style = self.active_spread_meta.paper_style
        self.spreads.append({"left": "", "right": ""})
        self.spread_metas.append(
            SpreadMeta(left_header=left_header, right_header=right_header, paper_style=default_style)
        )
        self.save_timer.start()
        return len(self.spreads) - 1

    def delete_blank_spread(self, index: int) -> bool:
        if len(self.spreads) <= 1 or not (0 <= index < len(self.spreads)):
            return False
        spread = self.spreads[index]
        meta = self.spread_meta(index)
        if (
            spread["left"].strip()
            or spread["right"].strip()
            or meta.left_header.strip()
            or meta.right_header.strip()
            or any(w.book_spread == index and not w.trashed for w in self.windows)
        ):
            return False
        self.spreads.pop(index)
        self.spread_metas.pop(index)
        self.comments.remap_spread_deleted(index)
        for w in self.windows:
            if w.book_spread > index:
                w.book_spread -= 1
            elif w.book_spread == index:
                w.book_spread = max(0, index - 1)
        if self.active_spread >= len(self.spreads):
            self.active_spread = len(self.spreads) - 1
        elif self.active_spread > index:
            self.active_spread -= 1
        self.save_timer.start()
        self.todo_timer.start()
        return True

    def set_page_header(self, side: str, text: str) -> None:
        meta = self.active_spread_meta
        cleaned = text.strip()
        if side == "right":
            meta.right_header = cleaned
        else:
            meta.left_header = cleaned
        self.save_timer.start()
        self.todo_timer.start()

    def set_paper_style(self, style: str) -> None:
        self.active_spread_meta.paper_style = style
        self.save_timer.start()

    # ── Todo Aggregation, Timestamps, Reminders & Daily Report ──
    def collect_all_todos(self) -> list[TodoEntry]:
        raw_items: list[TodoEntry] = []
        for window in reversed(self.windows):
            if window.trashed:
                continue
            raw_items.extend(
                parse_todos(
                    window.editor.toPlainText(),
                    source_kind="note",
                    source_id=window.note_id,
                    source_title=window.display_title(),
                    color=window.color,
                    spread=window.book_spread,
                    side=window.book_page,
                    on_desktop=window.isVisible(),
                    completed_note=window.completed,
                    archived_note=window.archived,
                )
            )
        for spread_idx, spread in enumerate(self.spreads):
            meta = self.spread_meta(spread_idx)
            for side in ("left", "right"):
                header = meta.left_header if side == "left" else meta.right_header
                title = f"{header}（日记）" if header else ("左页日记" if side == "left" else "右页日记")
                raw_items.extend(
                    parse_todos(
                        spread[side],
                        source_kind="diary",
                        source_id=f"diary:{spread_idx}:{side}",
                        source_title=title,
                        color="diary",
                        spread=spread_idx,
                        side=side,
                    )
                )
        enriched, dirty = self.todo_ledger.sync_and_enrich(raw_items)
        if dirty:
            self.save_timer.start()
        return enriched

    def toggle_todo_entry(self, entry: TodoEntry) -> bool:
        if entry.source_kind == "note":
            target = next((w for w in self.windows if w.note_id == entry.source_id), None)
            if target is None:
                return False
            changed = target.editor.toggle_todo_at_line(entry.line_index)
            if changed:
                self.collect_all_todos()
                self.todo_timer.start()
            return changed

        if entry.source_kind == "diary":
            parts = entry.source_id.split(":")
            if len(parts) != 3:
                return False
            spread_idx = int(parts[1])
            side = parts[2]
            if not (0 <= spread_idx < len(self.spreads)) or side not in ("left", "right"):
                return False
            result = toggle_todo_at(self.spreads[spread_idx][side], entry.char_offset, line_index=entry.line_index)
            if result is None:
                return False
            updated_text, _ = result
            self.spreads[spread_idx][side] = updated_text
            if self.book is not None:
                self.book.sheets[side].sync_external_text(spread_idx, updated_text)
            self.collect_all_todos()
            self.save_timer.start()
            self.todo_timer.start()
            return True
        return False

    def toggle_todo_star(self, entry: TodoEntry) -> None:
        self.todo_ledger.toggle_star(entry.ledger_key)
        self.save_timer.start()
        self.todo_timer.start()

    def set_todo_due(self, entry: TodoEntry, due_iso: str) -> None:
        self.todo_ledger.set_due(entry.ledger_key, due_iso)
        self.save_timer.start()
        self.todo_timer.start()

    # ── Comments, Progress Updates & Inline Annotations ──
    def add_comment_message(
        self,
        target_kind: TargetKind,
        target_id: str,
        text: str,
        *,
        quote: str = "",
        thread_id: str = "",
    ) -> tuple[CommentThread, CommentItem] | None:
        res = self.comments.add_message(target_kind, target_id, text, quote=quote, thread_id=thread_id)
        if res is not None:
            self.save_timer.start()
            self.comments_changed.emit()
        return res

    def edit_comment_item(self, thread_id: str, item_id: str, new_text: str) -> bool:
        ok = self.comments.edit_message(thread_id, item_id, new_text)
        if ok:
            self.save_timer.start()
            self.comments_changed.emit()
        return ok

    def delete_comment_item(self, thread_id: str, item_id: str) -> bool:
        ok = self.comments.delete_message(thread_id, item_id)
        if ok:
            self.save_timer.start()
            self.comments_changed.emit()
        return ok

    def open_note_comment_popup(
        self,
        window: StickyNoteWindow,
        global_pt: QPoint,
        *,
        quote: str = "",
        thread_id: str = "",
        parent: QWidget | None = None,
    ) -> CommentPopup:
        clean_q = quote.strip()
        if clean_q or thread_id:
            popup = CommentPopup(
                self,
                target_kind="note_quote",
                target_id=window.note_id,
                header_title=f"💬 便签批注 · {window.display_title()}",
                quote=clean_q,
                thread_id=thread_id,
                parent=parent,
            )
        else:
            popup = CommentPopup(
                self,
                target_kind="note",
                target_id=window.note_id,
                header_title=f"💬 更新与评论 · {window.display_title()}",
                aggregate_note_id=window.note_id,
                parent=parent,
            )
        popup.popup_at(global_pt)
        return popup

    def open_todo_comment_popup(
        self,
        entry: TodoEntry,
        global_pt: QPoint,
        *,
        parent: QWidget | None = None,
    ) -> CommentPopup:
        short = entry.content if len(entry.content) <= 24 else (entry.content[:24] + "…")
        popup = CommentPopup(
            self,
            target_kind="todo",
            target_id=entry.ledger_key,
            header_title=f"☑ 待办进展 · {short}",
            parent=parent,
        )
        popup.popup_at(global_pt)
        return popup

    def open_diary_comment_popup(
        self,
        spread_idx: int,
        side: str,
        quote: str,
        global_pt: QPoint,
        *,
        thread_id: str = "",
        parent: QWidget | None = None,
    ) -> CommentPopup:
        page_no = spread_idx * 2 + (1 if side == "left" else 2)
        clean_q = quote.strip()
        kind: TargetKind = "diary_quote" if (clean_q or thread_id) else "diary_page"
        popup = CommentPopup(
            self,
            target_kind=kind,
            target_id=f"diary:{spread_idx}:{side}",
            header_title=f"📖 第 {page_no} 页批注",
            quote=clean_q,
            thread_id=thread_id,
            parent=parent,
        )
        popup.popup_at(global_pt)
        return popup

    def describe_comment_target(self, thread: CommentThread) -> str:
        if thread.target_kind == "todo":
            todos = self.collect_all_todos()
            matched = next((t for t in todos if t.ledger_key == thread.target_id), None)
            if matched is not None:
                return f"☑ 待办 · {matched.content}"
            parts = thread.target_id.split("::", 2)
            return f"☑ 待办 · {parts[-1]}" if len(parts) == 3 else "☑ 待办进展"
        if thread.target_kind in ("note", "note_quote"):
            win = next((w for w in self.windows if w.note_id == thread.target_id), None)
            title = win.display_title() if win else "便签"
            return f"📝 便签批注 · {title}" if thread.quote else f"📝 便签更新 · {title}"
        if thread.target_kind in ("diary_quote", "diary_page") and thread.target_id.startswith("diary:"):
            parts = thread.target_id.split(":")
            if len(parts) == 3:
                try:
                    sp = int(parts[1])
                    page_no = sp * 2 + (1 if parts[2] == "left" else 2)
                    return f"📖 第 {page_no} 页日记批注"
                except ValueError:
                    pass
        return "💬 批注记录"

    def jump_to_comment_thread(self, thread: CommentThread) -> None:
        if thread.target_kind == "todo":
            todos = self.collect_all_todos()
            matched = next((t for t in todos if t.ledger_key == thread.target_id), None)
            if matched is not None:
                self.jump_to_todo(matched)
                return
        if thread.target_kind in ("note", "note_quote"):
            win = next((w for w in self.windows if w.note_id == thread.target_id), None)
            if win is not None:
                self.open_book()
                if self.book:
                    line_idx = None
                    if thread.quote:
                        for idx, ln in enumerate(win.editor.toPlainText().splitlines()):
                            if thread.quote in ln:
                                line_idx = idx
                                break
                    self.book.jump_to_note(win, line_index=line_idx)
            return
        if thread.target_kind in ("diary_quote", "diary_page") and thread.target_id.startswith("diary:"):
            parts = thread.target_id.split(":")
            if len(parts) == 3:
                try:
                    sp = int(parts[1])
                    side = parts[2]
                except ValueError:
                    return
                if 0 <= sp < len(self.spreads):
                    line_idx = 0
                    if thread.quote:
                        for idx, ln in enumerate(self.spreads[sp][side].splitlines()):
                            if thread.quote in ln:
                                line_idx = idx
                                break
                    self.open_book()
                    if self.book:
                        self.book.jump_to_diary(sp, side, line_idx)

    def latest_todo_comment_text(self, ledger_key: str) -> str:
        th = self.comments.for_todo(ledger_key)
        if th is not None and th.latest_item is not None:
            return th.latest_item.text.replace("\n", " ")
        return ""

    def write_today_done_to_diary(self) -> bool:
        report = format_daily_done_report(
            self.collect_all_todos(),
            latest_comment_for=self.latest_todo_comment_text,
        )
        if not report:
            return False
        spread_idx = self.active_spread
        side = "right" if self.spreads[spread_idx]["left"].strip() and not self.spreads[spread_idx]["right"].strip() else "left"
        current = self.spreads[spread_idx][side]
        header_line = report.splitlines()[0]
        if header_line in current:
            # Replace existing today's review block cleanly
            idx = current.index(header_line)
            updated = current[:idx].rstrip() + ("\n\n" if idx > 0 else "") + report
        else:
            sep = "\n\n" if current.strip() else ""
            updated = f"{current.rstrip()}{sep}{report}"
        self.spreads[spread_idx][side] = updated
        meta = self.spread_meta(spread_idx)
        if side == "left" and not meta.left_header:
            meta.left_header = today_stamp()
        elif side == "right" and not meta.right_header:
            meta.right_header = today_stamp()
        if self.book is not None:
            self.book.sheets[side].sync_external_text(spread_idx, updated)
            self.book.refresh()
        self.save_timer.start()
        return True

    def check_reminders(self, *, now: datetime | None = None) -> list[str]:
        current = now or datetime.now()
        alerts: list[str] = []

        # 1. Check note-level reminders
        for w in self.windows:
            if w.trashed or w.archived or w.completed or not w.reminder_at or w.reminded:
                continue
            try:
                dt = datetime.fromisoformat(w.reminder_at)
            except ValueError:
                continue
            if dt <= current:
                w.reminded = True
                self.reveal(w)
                w.pulse_alert()
                alerts.append(w.display_title())

        # 2. Check todo-item reminders
        due_todos = self.todo_ledger.due_candidates(self.collect_all_todos(), now=current)
        if due_todos:
            self.open_todo_window()
            for t in due_todos:
                alerts.append(t.content)

        if alerts:
            if self.tray is not None:
                self.tray.showMessage("Slipbook 提醒", "\n".join(alerts[:3]), QSystemTrayIcon.Information, 5000)
            self.save_timer.start()
            self.todo_timer.start()
        return alerts

    def quick_add_todo(self, content: str) -> StickyNoteWindow:
        target = next(
            (
                w
                for w in reversed(self.windows)
                if not w.trashed
                and not w.archived
                and w.book_spread == self.active_spread
                and w.custom_title == "待办清单"
            ),
            None,
        )
        if target is None:
            in_book = bool(self.book and self.book.isVisible())
            target = self.new_note(in_book=in_book)
            target.set_title("待办清单")
        existing, inline_items = target.editor.content()
        prefix = "\n" if existing and not existing.endswith("\n") else ""
        target.editor.set_content(f"{existing}{prefix}{TODO_OPEN} {content}", inline_items)
        self.collect_all_todos()
        if self.book and self.book.isVisible():
            self.book.refresh()
        self.save_timer.start()
        self.todo_timer.start()
        return target

    def jump_to_todo(self, entry: TodoEntry, *, prefer_desktop: bool = False) -> None:
        if entry.source_kind == "note":
            target = next((w for w in self.windows if w.note_id == entry.source_id), None)
            if target is None:
                return
            if prefer_desktop and target.isVisible() and not target.archived:
                self.reveal(target)
                target.peek_from_edge()
                target.editor.flash_line(entry.line_index)
                return
            self.open_book()
            if self.book:
                self.book.jump_to_note(target, line_index=entry.line_index)
            return

        if entry.source_kind == "diary":
            self.open_book()
            if self.book:
                self.book.jump_to_diary(entry.spread, entry.side, entry.line_index)

    # ── Windows & Lifecycle ──
    def new_note(self, *, in_book: bool = False) -> StickyNoteWindow:
        self._z_counter += 1
        window = self._create_window(
            NoteState(
                visible=not in_book,
                pinned=not in_book,
                book_spread=self.active_spread,
                z_order=self._z_counter,
            )
        )
        if in_book:
            self.save_timer.start()
        else:
            self.reveal(window)
        return window

    def open_book(self) -> None:
        if self.book is None:
            self.book = NoteBook(self)
            self.book.setWindowIcon(app_icon())
        self.book.refresh()
        self.book.showNormal()
        self.book.raise_()
        self.book.activateWindow()

    def open_todo_window(self) -> None:
        if self.todo_window is None:
            self.todo_window = TodoFloatingWindow(self)
            self.todo_window.setWindowIcon(todo_app_icon())
            if self._todo_win_geom:
                self.todo_window.setGeometry(QRect(*self._todo_win_geom))
            else:
                bounds = QApplication.primaryScreen().availableGeometry()
                self.todo_window.move(bounds.right() - self.todo_window.width() - 36, bounds.top() + 56)
            if not self._todo_win_pinned:
                self.todo_window.pin_btn.setChecked(False)
        self.todo_window.board.refresh()
        self.todo_window.showNormal()
        self.todo_window.raise_()
        self.todo_window.activateWindow()
        self.save_timer.start()

    def _refresh_book(self) -> None:
        if self.book and self.book.isVisible():
            self.book.refresh()

    def reveal(self, window: StickyNoteWindow) -> None:
        if window.trashed:
            return
        if not window.docked_edge:
            window.fit_to_screen()
        window.kept_visible = True
        self.recent = window
        window.showNormal()
        window.peek_from_edge()
        window.raise_()
        window.activateWindow()
        if not window.rolled_up and not window.polaroid_mode:
            window.editor.setFocus()
        self.save_timer.start()
        self.todo_timer.start()

    def open_recent(self) -> None:
        available = [window for window in self.windows if not (window.archived or window.trashed)]
        if available:
            self.reveal(self.recent if self.recent in available else available[-1])
        else:
            self.new_note()

    def stow(self, window: StickyNoteWindow) -> bool:
        was_visible = window.kept_visible
        window.kept_visible = False
        if not self.save():
            window.kept_visible = was_visible
            return False
        window.hide()
        self.todo_timer.start()
        return True

    def set_archived(self, window: StickyNoteWindow, archived: bool) -> bool:
        previous = window.archived
        window.archived = archived
        saved = self.stow(window) if archived else self.save()
        if not saved:
            window.archived = previous
        elif archived and not self.tray and not any(other.isVisible() for other in self.windows):
            self.open_book()
        self.todo_timer.start()
        return saved

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self.open_recent()

    def _populate_tray_menu(self) -> None:
        self.tray_menu.clear()
        self.tray_menu.addAction("打开便签簿", self.open_book)
        self.tray_menu.addAction("打开待办清单（桌面小窗）", self.open_todo_window)
        self.tray_menu.addAction("新建便签", self.new_note)
        theme_menu = self.tray_menu.addMenu("切换主题配色")
        for key, th in THEMES.items():
            act = theme_menu.addAction(th.name)
            act.setCheckable(True)
            act.setChecked(self.theme_key == key)
            act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
        self.populate_note_list(self.tray_menu.addMenu("便签列表"))
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("打开纸篓", self.open_trash)
        self.tray_menu.addAction("退出便签", self.quit)

    def open_trash(self) -> None:
        self.open_book()
        if self.book:
            self.book.show_trash()

    def populate_note_list(self, menu: QMenu) -> None:
        available = [window for window in self.windows if not (window.archived or window.trashed)]
        menu.setEnabled(bool(available))
        menu.addAction("显示全部便签", self._show_all)
        menu.addSeparator()
        for window in reversed(available):
            title = window.display_title()
            label = (title[:26] + "…" if len(title) > 26 else title).replace("&", "&&")
            if not window.isVisible():
                label += "（已收起）"
            action = menu.addAction(note_icon(PAPERS[window.color][1]), label)
            action.triggered.connect(lambda _=False, target=window: self.reveal(target))

    def _show_all(self) -> None:
        for window in self.windows:
            if not (window.archived or window.trashed):
                self.reveal(window)

    def move_to_trash(self, window: StickyNoteWindow, source: QWidget) -> None:
        if window.trashed:
            return
        in_book = self.book is not None and (source is self.book or self.book.isAncestorOf(source))
        target_pt = self.book.trash_button_global_center() if in_book else None
        landed_cb = self.book.pulse_trash_button if (in_book and self.book is not None) else None
        effect = self._disposal_effect(
            window,
            source,
            trash=True,
            target_global=target_pt,
            on_landed=landed_cb,
        )
        window.trashed = True
        if not self.stow(window):
            window.trashed = False
            self._discard_effect(effect)
            return
        self._show_book_if_no_windows()
        self._play_disposal(effect)
        self.todo_timer.start()

    def restore_from_trash(self, window: StickyNoteWindow) -> bool:
        if not window.trashed:
            return True
        window.trashed = False
        if self.save():
            self.todo_timer.start()
            return True
        window.trashed = True
        return False

    def empty_trash_now(self) -> None:
        trashed = [w for w in self.windows if w.trashed]
        if not trashed:
            return
        kept = [w for w in self.windows if not w.trashed]
        previous = list(self.windows)
        self.windows = kept
        if not self.save():
            self.windows = previous
            return
        for w in trashed:
            self.comments.delete_threads_for_note(w.note_id)
            if self.recent is w:
                self.recent = None
            w.hide()
            w.deleteLater()
        self.save()
        self._refresh_book()
        self.todo_timer.start()
        self.comments_changed.emit()

    def burn_note_now(self, window: StickyNoteWindow, source: QWidget) -> bool:
        if window not in self.windows:
            return False
        effect = self._disposal_effect(window, source, trash=False)
        index = self.windows.index(window)
        prev_threads = list(self.comments.threads)
        self.windows.pop(index)
        self.comments.delete_threads_for_note(window.note_id)
        if not self.save():
            self.windows.insert(index, window)
            self.comments.threads = prev_threads
            window.save_status.setText("保存失败，便签尚未删除")
            self._discard_effect(effect)
            return False
        if self.recent is window:
            self.recent = None
        window.hide()
        window.deleteLater()
        self._show_book_if_no_windows()
        self._play_disposal(effect)
        self.todo_timer.start()
        self.comments_changed.emit()
        return True

    def delete_note(self, window: StickyNoteWindow, source: QWidget) -> None:
        self.burn_note_now(window, source)

    def _show_book_if_no_windows(self) -> None:
        if (
            not self.tray
            and not (self.book and self.book.isVisible())
            and not (self.todo_window and self.todo_window.isVisible())
            and not any(window.isVisible() for window in self.windows)
        ):
            self.open_book()

    @staticmethod
    def _disposal_effect(
        window: StickyNoteWindow,
        source: QWidget,
        *,
        trash: bool,
        target_global: QPoint | None = None,
        on_landed=None,
    ) -> NoteDisposal | None:
        if source.isVisible():
            return NoteDisposal(
                source,
                window.paper_colors[0],
                trash=trash,
                target_global=target_global,
                on_landed=on_landed,
            )
        return None

    @staticmethod
    def _discard_effect(effect: NoteDisposal | None) -> None:
        if effect is not None:
            effect.deleteLater()

    def _play_disposal(self, effect: NoteDisposal | None) -> None:
        if effect is not None:
            self.disposals.add(effect)
            effect.destroyed.connect(lambda: self.disposals.discard(effect))
            effect.play()

    def _prune_orphan_media(self) -> None:
        referenced: set[str] = set()
        for w in self.windows:
            _, inline_items = w.editor.content()
            for item in inline_items:
                src = item.get("source")
                if isinstance(src, str):
                    referenced.add(src)
        self.inline_files.prune_unused(referenced)

    def save(self) -> bool:
        self.save_timer.stop()
        self._ensure_spread_metas()
        todo_geom = (
            self.todo_window.geometry().getRect()
            if self.todo_window is not None
            else self._todo_win_geom
        )
        todo_pinned = (
            self.todo_window.pin_btn.isChecked()
            if self.todo_window is not None
            else self._todo_win_pinned
        )
        todo_vis = (
            self.todo_window.isVisible()
            if self.todo_window is not None
            else self._todo_win_visible
        )
        payload = {
            "page_text": self.spreads[0],
            "extra_spreads": self.spreads[1:],
            "spread_metas": [meta.to_dict() for meta in self.spread_metas],
            "todo_ledger": self.todo_ledger.to_dict(),
            "comment_threads": self.comments.to_list(),
            "theme_key": self.theme_key,
            "active_spread": self.active_spread,
            "show_completed_on_page": self.show_completed_on_page,
            "todo_window_geometry": todo_geom,
            "todo_window_pinned": todo_pinned,
            "todo_window_visible": todo_vis,
            "notes": [asdict(window.snapshot()) for window in self.windows],
        }
        try:
            atomic_write_json(self.path, payload)
        except OSError:
            if self.book:
                self.book.save_error.setText("保存失败，请检查便签数据目录")
            for window in self.windows:
                window.save_status.setText("保存失败，请检查便签数据目录")
            return False
        for window in self.windows:
            window.save_status.clear()
        if self.book:
            self.book.save_error.clear()
        if self.book and self.book.isVisible():
            QTimer.singleShot(0, self, self._refresh_book)
        return True

    @staticmethod
    def _read_spread(saved: object) -> dict[str, str]:
        spread = {"left": "", "right": ""}
        if isinstance(saved, dict):
            for side in spread:
                text = saved.get(side)
                if isinstance(text, str):
                    spread[side] = text
        return spread

    @property
    def page_text(self) -> dict[str, str]:
        return self.spreads[self.active_spread]

    def set_page_text(self, side: str, text: str) -> None:
        self.page_text[side] = text
        self.save_timer.start()
        self.todo_timer.start()

    def _save_pending(self) -> None:
        if self.save_timer.isActive():
            self.save()
        self._prune_orphan_media()

    def quit(self) -> None:
        if self.save():
            self._prune_orphan_media()
            self.quitting = True
            self.app.quit()
        else:
            QMessageBox.warning(None, "便签未保存", f"写入失败，请检查目录权限或磁盘空间。\n{self.path.parent}")


def run(app: QApplication, data_dir: Path, *, in_book: bool = False, in_todos: bool = False) -> int:
    data_dir.mkdir(parents=True, exist_ok=True)
    endpoint = "AttynStickyNotes-" + hashlib.sha256(str(data_dir.resolve()).lower().encode()).hexdigest()[:24]
    lock = QLockFile(str(data_dir / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        client = QLocalSocket()
        client.connectToServer(endpoint)
        if client.waitForConnected(1200):
            code = b"T" if in_todos else (b"B" if in_book else b"N")
            client.write(code)
            if client.bytesToWrite():
                client.waitForBytesWritten(1200)
            if client.state() == QLocalSocket.ConnectedState:
                client.waitForDisconnected(1200)
            return 0
        if not lock.tryLock(0):
            raise RuntimeError("便签已在运行，请从系统托盘打开。")

    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    try:
        QLocalServer.removeServer(endpoint)
        if not server.listen(endpoint):
            raise RuntimeError(server.errorString())
        notes = StickyNotes(app, data_dir / "notes.json")
        notes.start(in_book, in_todos=in_todos)

        def receive_requests() -> None:
            while server.hasPendingConnections():
                connection = server.nextPendingConnection()
                connection.disconnected.connect(connection.deleteLater)

                def activate(peer=connection) -> None:
                    cmd = peer.read(1)
                    if cmd == b"B":
                        notes.open_book()
                    elif cmd == b"T":
                        notes.open_todo_window()
                    else:
                        notes.open_recent()
                    peer.disconnectFromServer()

                connection.readyRead.connect(activate)
                if connection.bytesAvailable():
                    activate()

        server.newConnection.connect(receive_requests)
        return app.exec()
    finally:
        server.close()
        lock.unlock()


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--book", action="store_true")
    parser.add_argument("--todos", action="store_true")
    args = parser.parse_args()
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("6gogogo.Slipbook.Desktop")
        except OSError:
            pass
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Slipbook · 便签簿")
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")
    data_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Attyn" / "StickyNotes"
    try:
        return run(app, data_dir, in_book=args.book, in_todos=args.todos)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        QMessageBox.critical(None, "无法打开 Slipbook 便签簿", f"{error}\n\n便签数据目录\n{data_dir}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
