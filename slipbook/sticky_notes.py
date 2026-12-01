from __future__ import annotations

import hashlib
import os
import sys
import uuid
from argparse import ArgumentParser
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QLockFile, QObject, QPoint, QRect, Qt, QTimer, Signal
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

from .models import SpreadMeta, coerce_tuple, filter_dataclass_kwargs, now_iso
from .note_body import InlineFiles, InlineItems, NoteBody, OBJECT_CHAR
from .note_book import NoteBook
from .note_disposal import NoteDisposal
from .note_drawers import TodoFloatingWindow
from .note_mark import MarkCorner
from .note_media import MEDIA_FILTER, NoteMedia
from .storage import atomic_write_json, read_json
from .todos import TODO_OPEN, TodoEntry, parse_todos, todo_stats, toggle_todo_at

# 名称、纸面、标题栏、边框。正文使用统一的高对比度墨色。
PAPERS = {
    "yellow": ("奶油黄", "#fff7d9", "#fbecc1", "#dfcd96"),
    "green": ("薄荷绿", "#eaf6e9", "#deefdb", "#b9d4b5"),
    "blue": ("雾蓝", "#eaf3fc", "#deebf9", "#b8cde3"),
    "pink": ("樱花粉", "#fbeef1", "#f6e2e8", "#e1bdc8"),
    "apricot": ("杏仁橘", "#fdf1e3", "#f8e3ca", "#dfc19f"),
    "lavender": ("鼠尾草紫", "#f2effa", "#e6e0f5", "#c8bee0"),
}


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
        return cls(**cleaned)


def note_icon(fill: str = "#fbecc1", completed: bool = False) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("#796841"))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(QRect(4, 4, 24, 24), 5, 5)
        painter.drawLine(10, 13, 22, 13)
        painter.drawLine(10, 18, 19, 18)
        if completed:
            painter.setBrush(QColor("#c7b37a"))
            painter.drawPolygon(QPolygon([QPoint(20, 4), QPoint(28, 12), QPoint(20, 12)]))
    return QIcon(pixmap)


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

    def __init__(self, notes: StickyNotes, state: NoteState, position: QPoint) -> None:
        window_type = Qt.Tool if notes.tray else Qt.Window
        super().__init__(None, window_type | Qt.FramelessWindowHint)
        self.notes = notes
        self.note_id = state.note_id
        self.created_at = state.created_at
        self.updated_at = state.updated_at
        self.z_order = state.z_order
        self.wrap_text = state.wrap_text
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
        self._drag_origin = QPoint()
        self._drag_geometry = QRect()
        self._moving_note = False
        self.setObjectName("StickyNote")
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumSize(232, 148)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, state.pinned)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        header = self.header = QFrame()
        header.setObjectName("NoteHeader")
        header.setFixedHeight(35)
        header.setCursor(Qt.SizeAllCursor)
        header.setToolTip("拖动便签 · 拖到便签簿任意一页可收起")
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
        self.editor.setPlaceholderText("写点什么…（输入 [] 空格可建待办）")
        self.editor.set_content(state.text, state.inline_media)
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.setMinimumHeight(28)
        self.editor.setViewportMargins(10, 7, 8, 0)
        self.editor.textChanged.connect(self._on_editor_changed)
        title.returnPressed.connect(self.editor.setFocus)
        layout.addWidget(self.editor, 1)

        self.media = NoteMedia()
        layout.addWidget(self.media, 2)
        self.media.set_source(self.media_path)
        self.media_changed.connect(self.media.set_source)

        footer = QHBoxLayout()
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

        self.save_status = QLabel()
        self.save_status.setObjectName("SaveStatus")
        self.editor.paste_error.connect(self.save_status.setText)
        footer.addWidget(self.save_status, 1)

        grip = self.grip = QSizeGrip(self)
        grip.setFixedSize(15, 15)
        footer.addWidget(grip)
        layout.addLayout(footer)

        self.fold = FoldedCorner(self)
        self.fold.setFixedSize(23, 22)
        self.fold.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.color = state.color if state.color in PAPERS else "yellow"
        self._apply_theme()
        self._update_completion()
        self._update_todo_progress()
        self._update_title()
        header.installEventFilter(self)
        grip.installEventFilter(self)
        QShortcut(QKeySequence.New, self, activated=self.notes.new_note)
        QShortcut(QKeySequence.Close, self, activated=self.close)
        geometry = QRect(*state.geometry) if state.geometry else QRect(position.x(), position.y(), 320, 240)
        self.setGeometry(geometry)
        self.fit_to_screen()

    def _add_button(self, layout: QHBoxLayout, glyph: str, label: str, action) -> QToolButton:
        button = QToolButton()
        button.setText(glyph)
        button.setFont(QFont("Segoe UI", 10.5))
        button.setCursor(Qt.ArrowCursor)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setFixedSize(26, 26)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def _toggle_todo_line(self) -> None:
        self.editor.toggle_current_line_todo()

    def _on_editor_changed(self) -> None:
        self.updated_at = now_iso()
        self._update_todo_progress()
        self.changed.emit()

    def _update_todo_progress(self) -> None:
        done_cnt, total_cnt = todo_stats(self.editor.toPlainText())
        if total_cnt > 0:
            self.todo_progress.setText(f"{done_cnt}/{total_cnt} 待办")
            self.todo_progress.show()
        else:
            self.todo_progress.hide()

    def fit_to_screen(self) -> None:
        rect = self.geometry()
        screen = QApplication.screenAt(rect.center()) or QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        width = min(rect.width(), bounds.width())
        height = min(rect.height(), bounds.height())
        x = max(bounds.x(), min(rect.x(), bounds.right() - width + 1))
        y = max(bounds.y(), min(rect.y(), bounds.bottom() - height + 1))
        self.setGeometry(x, y, width, height)

    def _apply_theme(self) -> None:
        _, paper, header, border = PAPERS[self.color]
        chrome = self._hovered or self.isActiveWindow()
        btn_fg = "#514936" if chrome else "rgba(81, 73, 54, 65)"
        handle_fg = "#766643" if chrome else "rgba(118, 102, 67, 45)"
        header_bg = header if chrome else paper
        header_sep = border if chrome else "rgba(0, 0, 0, 15)"

        self.setWindowIcon(note_icon(header, self.completed))
        self.fold.update()
        self.setStyleSheet(f"""
            QWidget#StickyNote {{ background: {paper}; border: 1px solid {border}; }}
            QFrame#NoteHeader {{ background: {header_bg}; border-bottom: 1px solid {header_sep}; }}
            QLabel#NoteHandle {{ color: {handle_fg}; font: 15px 'Segoe UI Symbol'; }}
            QLineEdit#NoteTitle {{
                color: #4a4230; font: 600 12px 'Microsoft YaHei UI';
                background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 3px 4px;
                placeholder-text-color: {'#7f7662' if chrome else 'rgba(127,118,98,0)'};
            }}
            QLineEdit#NoteTitle:hover, QLineEdit#NoteTitle:focus {{ border-color: {border}; background: {paper}; }}
            QToolButton {{ background: transparent; border: 0; border-radius: 4px; color: {btn_fg}; }}
            QToolButton:hover, QToolButton:focus {{ background: rgba(61, 51, 32, 24); color: #2b2419; }}
            QToolButton:checked {{ background: rgba(61, 51, 32, 38); color: #262018; }}
            QTextEdit {{
                background: {paper}; color: #25241f; border: 0;
                placeholder-text-color: #7c7461; selection-background-color: #65583c; selection-color: white;
            }}
            QLabel#NoteTodoProgress {{
                color: #6f5a34; font: 600 10.5px 'Microsoft YaHei UI';
                background: rgba(120, 96, 52, 20); border-radius: 5px; padding: 1px 6px;
            }}
            QLabel#SaveStatus {{ color: #8c3329; font-size: 11px; }}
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
        return "媒体便签" if (self.editor.content()[1] or self.media_path) else "空白便签"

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
        self.fold.setVisible(self.completed)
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

    def _toggle_pin(self, pinned: bool) -> None:
        geometry = self.geometry()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, pinned)
        self.setGeometry(geometry)
        self._update_pin_button()
        self.notes.reveal(self)

    def _show_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("打开便签簿", self.notes.open_book)
        menu.addAction("打开待办清单", self.notes.open_todo_window)
        menu.addAction("编辑标题", self.edit_title)
        menu.addAction("插入 / 切换待办行", self._toggle_todo_line)
        menu.addSeparator()
        self.populate_color_menu(menu.addMenu("纸张颜色"))
        self.populate_media_menu(menu.addMenu("附件"), self)
        self.notes.populate_note_list(menu.addMenu("便签列表"))
        menu.addSeparator()
        menu.addAction("收纳归档", lambda: self.notes.set_archived(self, True))
        menu.addAction("移到纸篓", lambda: self.notes.move_to_trash(self, self))
        menu.addAction("永久删除（烧毁）…", lambda: self.notes.delete_note(self, self))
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
        return NoteState(
            text=text,
            color=self.color,
            pinned=self.pin_button.isChecked(),
            visible=self.kept_visible,
            geometry=self.geometry().getRect(),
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
        )

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self._apply_theme()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self._apply_theme()
        super().leaveEvent(event)

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        kind = event.type()
        if watched is self.header or watched is self.grip:
            if watched is self.header and kind == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                self._drag_geometry = QRect()
                self.edit_title()
                return True
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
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
                else:
                    self.resize(self._drag_geometry.width() + offset.x(), self._drag_geometry.height() + offset.y())
                return True
            if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                if self._moving_note and self.notes.book:
                    self.notes.book.finish_drop(self, event.globalPosition().toPoint(), self._drag_geometry)
                self._drag_geometry = QRect()
                self._moving_note = False
                return True
        return super().eventFilter(watched, event)

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        self.changed.emit()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.fold.move(self.width() - self.fold.width() - 1, self.header.height() + 1)
        self.fold.raise_()
        self.changed.emit()

    def changeEvent(self, event) -> None:  # type: ignore[override]
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange:
            self._apply_theme()
            if self.isActiveWindow():
                self.activated.emit()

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
        self.app.aboutToQuit.connect(self._save_pending)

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
        return "#9c8861"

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

    # ── Todo Aggregation & Two-Way Sync ──
    def collect_all_todos(self) -> list[TodoEntry]:
        items: list[TodoEntry] = []
        for window in reversed(self.windows):
            if window.trashed:
                continue
            items.extend(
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
                items.extend(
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
        return items

    def toggle_todo_entry(self, entry: TodoEntry) -> bool:
        if entry.source_kind == "note":
            target = next((w for w in self.windows if w.note_id == entry.source_id), None)
            if target is None:
                return False
            changed = target.editor.toggle_todo_at_line(entry.line_index)
            if changed:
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
            self.save_timer.start()
            self.todo_timer.start()
            return True
        return False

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
            NoteState(visible=not in_book, book_spread=self.active_spread, z_order=self._z_counter)
        )
        if in_book:
            self.save_timer.start()
        else:
            self.reveal(window)
        return window

    def open_book(self) -> None:
        if self.book is None:
            self.book = NoteBook(self)
        self.book.refresh()
        self.book.showNormal()
        self.book.raise_()
        self.book.activateWindow()

    def open_todo_window(self) -> None:
        if self.todo_window is None:
            self.todo_window = TodoFloatingWindow(self)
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
        window.fit_to_screen()
        window.kept_visible = True
        self.recent = window
        window.showNormal()
        window.raise_()
        window.activateWindow()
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
        effect = self._disposal_effect(window, source, trash=True)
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

    def empty_trash(self) -> None:
        trashed = [w for w in self.windows if w.trashed]
        if not trashed:
            return
        parent = self.book if (self.book and self.book.isVisible()) else None
        dialog = QMessageBox(
            QMessageBox.Warning,
            "清空纸篓",
            f"永久烧毁纸篓中的 {len(trashed)} 张便签？此操作无法恢复。",
            parent=parent,
        )
        burn = dialog.addButton("清空烧毁", QMessageBox.DestructiveRole)
        cancel = dialog.addButton("取消", QMessageBox.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        confirmed = dialog.clickedButton() is burn
        dialog.deleteLater()
        if not confirmed:
            return
        kept = [w for w in self.windows if not w.trashed]
        previous = list(self.windows)
        self.windows = kept
        if not self.save():
            self.windows = previous
            return
        for w in trashed:
            if self.recent is w:
                self.recent = None
            w.hide()
            w.deleteLater()
        self._refresh_book()
        self.todo_timer.start()

    def delete_note(self, window: StickyNoteWindow, source: QWidget) -> None:
        dialog = QMessageBox(
            QMessageBox.Warning,
            "永久删除便签",
            f"烧毁「{window.display_title()}」后无法恢复。",
            parent=source,
        )
        dialog.setTextFormat(Qt.PlainText)
        burn = dialog.addButton("烧毁", QMessageBox.DestructiveRole)
        cancel = dialog.addButton("取消", QMessageBox.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        confirmed = dialog.clickedButton() is burn
        dialog.deleteLater()
        if not confirmed:
            return
        effect = self._disposal_effect(window, source, trash=False)
        index = self.windows.index(window)
        self.windows.pop(index)
        if not self.save():
            self.windows.insert(index, window)
            window.save_status.setText("保存失败，便签尚未删除")
            self._discard_effect(effect)
            return
        if self.recent is window:
            self.recent = None
        window.hide()
        window.deleteLater()
        self._show_book_if_no_windows()
        self._play_disposal(effect)
        self.todo_timer.start()

    def _show_book_if_no_windows(self) -> None:
        if (
            not self.tray
            and not (self.book and self.book.isVisible())
            and not (self.todo_window and self.todo_window.isVisible())
            and not any(window.isVisible() for window in self.windows)
        ):
            self.open_book()

    @staticmethod
    def _disposal_effect(window: StickyNoteWindow, source: QWidget, *, trash: bool) -> NoteDisposal | None:
        if source.isVisible():
            return NoteDisposal(source, window.paper_colors[0], trash=trash)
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
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Slipbook · 便签簿")
    app.setWindowIcon(note_icon())
    app.setStyle("Fusion")
    data_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Attyn" / "StickyNotes"
    try:
        return run(app, data_dir, in_book=args.book, in_todos=args.todos)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        QMessageBox.critical(None, "无法打开 Slipbook 便签簿", f"{error}\n\n便签数据目录\n{data_dir}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
