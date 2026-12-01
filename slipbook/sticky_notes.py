from __future__ import annotations

import hashlib
import json
import os
import sys
from argparse import ArgumentParser
from dataclasses import asdict, dataclass, field
from pathlib import Path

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

from .storage import atomic_write_json
from .note_body import InlineFiles, InlineItems, NoteBody, OBJECT_CHAR
from .note_book import NoteBook
from .note_disposal import NoteDisposal
from .note_mark import MarkCorner
from .note_media import MEDIA_FILTER, NoteMedia


# 名称、纸面、标题栏、边框。正文使用统一的高对比度墨色。
PAPERS = {
    "yellow": ("奶油黄", "#fff7d9", "#fbecc1", "#dfcd96"),
    "green": ("薄荷绿", "#eaf6e9", "#deefdb", "#b9d4b5"),
    "blue": ("雾蓝", "#eaf3fc", "#deebf9", "#b8cde3"),
    "pink": ("浅粉", "#fbeef1", "#f6e2e8", "#e1bdc8"),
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
        self._drag_origin = QPoint()
        self._drag_geometry = QRect()
        self._moving_note = False
        self.setObjectName("StickyNote")
        self.setMinimumSize(230, 145)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, state.pinned)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        header = self.header = QFrame()
        header.setObjectName("NoteHeader")
        header.setFixedHeight(36)
        header.setCursor(Qt.SizeAllCursor)
        header.setToolTip("拖动便签。拖到便签簿任意一页可收起。")
        bar = QHBoxLayout(header)
        bar.setContentsMargins(7, 0, 5, 0)
        bar.setSpacing(2)
        handle = QLabel("⠿")
        handle.setObjectName("NoteHandle")
        handle.setAlignment(Qt.AlignCenter)
        handle.setFixedSize(20, 28)
        handle.setAttribute(Qt.WA_TransparentForMouseEvents)
        bar.addWidget(handle)
        title = self.title_field = QLineEdit(self.custom_title)
        title.setObjectName("NoteTitle")
        title.setAccessibleName("便签标题")
        title.setToolTip("点击就能编辑标题")
        title.setPlaceholderText("便签标题")
        title.setMaxLength(60)
        title.setCursor(Qt.IBeamCursor)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        title.textEdited.connect(self._title_edited)
        title.editingFinished.connect(lambda: title.setText(self.custom_title))
        bar.addWidget(title, 1)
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
        self.editor.setPlaceholderText("写点什么…")
        self.editor.set_content(state.text, state.inline_media)
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.setMinimumHeight(28)
        self.editor.setViewportMargins(10, 7, 8, 0)
        self.editor.textChanged.connect(self.changed)
        title.returnPressed.connect(self.editor.setFocus)
        layout.addWidget(self.editor, 1)
        self.media = NoteMedia()
        layout.addWidget(self.media, 2)
        self.media.set_source(self.media_path)
        self.media_changed.connect(self.media.set_source)

        footer = QHBoxLayout()
        self.mark_corner = MarkCorner(self, self)
        footer.setContentsMargins(self.mark_corner.width() + 2, 0, 4, 1)
        footer.setSpacing(3)
        footer.addStrut(self.mark_corner.height() - 1)
        self.done_button = self._add_button(footer, "✓", "标为完成", self.set_completed)
        self.done_button.setFixedSize(23, 19)
        self.done_button.setCheckable(True)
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
        self.set_color(state.color if state.color in PAPERS else "yellow")
        self._update_completion()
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
        button.setFont(QFont("Segoe UI", 11))
        button.setCursor(Qt.ArrowCursor)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setFixedSize(28, 27)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def fit_to_screen(self) -> None:
        rect = self.geometry()
        screen = QApplication.screenAt(rect.center()) or QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        width = min(rect.width(), bounds.width())
        height = min(rect.height(), bounds.height())
        x = max(bounds.x(), min(rect.x(), bounds.right() - width + 1))
        y = max(bounds.y(), min(rect.y(), bounds.bottom() - height + 1))
        self.setGeometry(x, y, width, height)

    def set_color(self, color: str) -> None:
        self.color = color
        _, paper, header, border = PAPERS[color]
        self.setWindowIcon(note_icon(header, self.completed))
        self.fold.update()
        self.setStyleSheet(f"""
            QWidget#StickyNote {{ background: {paper}; border: 1px solid {border}; }}
            QFrame#NoteHeader {{ background: {header}; border-bottom: 1px solid {border}; }}
            QLabel#NoteHandle {{ color: #766643; font: 16px 'Segoe UI Symbol'; }}
            QLineEdit#NoteTitle {{ color: #514936; font: 600 12px 'Microsoft YaHei UI';
                background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 3px 4px; }}
            QLineEdit#NoteTitle:hover, QLineEdit#NoteTitle:focus {{ border-color: {border}; background: {paper}; }}
            QToolButton {{ background: transparent; border: 0; border-radius: 4px; color: #514936; }}
            QToolButton:hover, QToolButton:focus {{ background: rgba(61, 51, 32, 22); }}
            QToolButton:checked {{ background: rgba(61, 51, 32, 35); color: #262018; }}
            QTextEdit {{ background: {paper}; color: #25241f; border: 0;
                placeholder-text-color: #746d5b; selection-background-color: #65583c; selection-color: white; }}
            QLabel#SaveStatus {{ color: #8c3329; font-size: 11px; }}
        """)
        self.color_changed.emit()
        self.changed.emit()

    @property
    def paper_colors(self) -> tuple[str, str, str]:
        _, paper, header, border = PAPERS[self.color]
        return paper, header, border

    def display_title(self) -> str:
        if self.custom_title:
            return self.custom_title
        for line in self.editor.toPlainText().replace(OBJECT_CHAR, "").splitlines():
            if text := line.strip():
                return text[:48] + "…" if len(text) > 48 else text
        return "媒体便签" if self.editor.content()[1] else "空白便签"

    def _title_edited(self, title: str) -> None:
        title = title.strip()
        if title != self.custom_title:
            self.custom_title = title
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
        self.setWindowTitle(f"{name} · Attyn" if self.custom_title else "Attyn 便签")

    def set_completed(self, completed: bool) -> None:
        self.completed = completed
        self._update_completion()
        self.changed.emit()

    def set_marked(self, marked: bool) -> None:
        if self.marked != marked:
            self.marked = marked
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
        menu.addAction("编辑标题", self.edit_title)
        menu.addSeparator()
        self.populate_color_menu(menu.addMenu("纸张颜色"))
        self.populate_media_menu(menu.addMenu("附件"), self)
        self.notes.populate_note_list(menu.addMenu("便签列表"))
        menu.addSeparator()
        menu.addAction("归档", lambda: self.notes.set_archived(self, True))
        menu.addAction("移到纸篓", lambda: self.notes.move_to_trash(self, self))
        menu.addAction("永久删除（烧毁）…", lambda: self.notes.delete_note(self, self))
        menu.exec(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))

    def populate_color_menu(self, colors: QMenu) -> None:
        for color, (name, fill, _, _) in PAPERS.items():
            action = colors.addAction(note_icon(fill), name)
            action.setCheckable(True)
            action.setChecked(self.color == color)
            action.triggered.connect(lambda checked=False, value=color: self.set_color(value))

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
        )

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
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.activated.emit()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        # 有托盘时关闭只收起。无托盘时保留打开状态供下次启动恢复。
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
    def __init__(self, app: QApplication, path: Path) -> None:
        super().__init__(app)
        self.app = app
        self.path = path
        self.inline_files = InlineFiles(path.parent / "inline-media")
        self.windows: list[StickyNoteWindow] = []
        self.recent: StickyNoteWindow | None = None
        self.tray: QSystemTrayIcon | None = None
        self.book: NoteBook | None = None
        self.disposals: set[NoteDisposal] = set()
        self.spreads = [{"left": "", "right": ""}]
        self.active_spread = 0
        self.quitting = False
        self.save_timer = QTimer(self, singleShot=True, interval=350)
        self.save_timer.timeout.connect(self.save)
        self.app.aboutToQuit.connect(self._save_pending)

    def start(self, in_book: bool = False) -> None:
        try:
            with self.path.open(encoding="utf-8") as file:
                saved = json.load(file)
                states = [NoteState(**record) for record in saved["notes"]]
                self.spreads = [self._read_spread(saved.get("page_text"))]
                extra = saved.get("extra_spreads", [])
                if isinstance(extra, list):
                    self.spreads.extend(self._read_spread(spread) for spread in extra)
                active = saved.get("active_spread", 0)
                if isinstance(active, int) and 0 <= active < len(self.spreads):
                    self.active_spread = active
        except FileNotFoundError:
            states = []

        if QSystemTrayIcon.isSystemTrayAvailable():
            self.app.setQuitOnLastWindowClosed(False)
            self.tray = QSystemTrayIcon(self.app.windowIcon(), self)
            self.tray.setToolTip("Attyn 便签")
            self.tray_menu = QMenu()
            self.tray_menu.aboutToShow.connect(self._populate_tray_menu)
            self.tray.setContextMenu(self.tray_menu)
            self.tray.activated.connect(self._tray_activated)
            self.tray.show()

        for state in states:
            window = self._create_window(state)
            if window.kept_visible and not state.archived:
                window.show()
        visible = next((window for window in reversed(self.windows) if window.isVisible()), None)
        if in_book:
            self.open_book()
        elif visible:
            self.reveal(visible)
        else:
            self.open_recent()

    def _create_window(self, state: NoteState) -> StickyNoteWindow:
        anchor = self.recent or (self.windows[-1] if self.windows else None)
        if anchor and anchor.isVisible():
            position = anchor.pos() + QPoint(24, 24)
        else:
            corner = QApplication.primaryScreen().availableGeometry().topRight()
            position = corner + QPoint(-344, 42)
        window = StickyNoteWindow(self, state, position)
        window.changed.connect(self.save_timer.start)
        window.activated.connect(lambda: setattr(self, "recent", window))
        self.windows.append(window)
        return window

    def new_note(self, *, in_book: bool = False) -> StickyNoteWindow:
        window = self._create_window(NoteState(visible=not in_book, book_spread=self.active_spread))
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
        self.book.search.setFocus()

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
        return True

    def set_archived(self, window: StickyNoteWindow, archived: bool) -> bool:
        previous = window.archived
        window.archived = archived
        saved = self.stow(window) if archived else self.save()
        if not saved:
            window.archived = previous
        elif archived and not self.tray and not any(other.isVisible() for other in self.windows):
            self.open_book()
        return saved

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self.open_recent()

    def _populate_tray_menu(self) -> None:
        self.tray_menu.clear()
        self.tray_menu.addAction("打开便签簿", self.open_book)
        self.tray_menu.addAction("新建便签", self.new_note)
        self.populate_note_list(self.tray_menu.addMenu("便签列表"))
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("打开纸篓", self.open_trash)
        self.tray_menu.addAction("退出便签", self.quit)

    def open_trash(self) -> None:
        self.open_book()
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
            action.triggered.connect(lambda checked=False, target=window: self.reveal(target))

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

    def restore_from_trash(self, window: StickyNoteWindow) -> bool:
        if not window.trashed:
            return True
        window.trashed = False
        if self.save():
            return True
        window.trashed = True
        return False

    def delete_note(self, window: StickyNoteWindow, source: QWidget) -> None:
        dialog = QMessageBox(QMessageBox.Warning, "永久删除便签", f"烧毁「{window.display_title()}」后无法恢复。", parent=source)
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

    def _show_book_if_no_windows(self) -> None:
        if not self.tray and not (self.book and self.book.isVisible()) and not any(window.isVisible() for window in self.windows):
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

    def save(self) -> bool:
        self.save_timer.stop()
        try:
            atomic_write_json(self.path, {
                "page_text": self.spreads[0],
                "extra_spreads": self.spreads[1:],
                "active_spread": self.active_spread,
                "notes": [asdict(window.snapshot()) for window in self.windows],
            })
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

    def _save_pending(self) -> None:
        if self.save_timer.isActive():
            self.save()

    def quit(self) -> None:
        if self.save():
            self.quitting = True
            self.app.quit()
        else:
            QMessageBox.warning(None, "便签未保存", f"写入失败，请检查目录权限或磁盘空间。\n{self.path.parent}")


def run(app: QApplication, data_dir: Path, *, in_book: bool = False) -> int:
    data_dir.mkdir(parents=True, exist_ok=True)
    endpoint = "AttynStickyNotes-" + hashlib.sha256(str(data_dir.resolve()).lower().encode()).hexdigest()[:24]
    lock = QLockFile(str(data_dir / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        client = QLocalSocket()
        client.connectToServer(endpoint)
        if client.waitForConnected(1200):
            client.write(b"B" if in_book else b"N")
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
        notes.start(in_book)

        def receive_requests() -> None:
            while server.hasPendingConnections():
                connection = server.nextPendingConnection()
                connection.disconnected.connect(connection.deleteLater)

                def activate(peer=connection) -> None:
                    if peer.read(1) == b"B":
                        notes.open_book()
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
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Attyn 便签")
    app.setWindowIcon(note_icon())
    app.setStyle("Fusion")
    data_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Attyn" / "StickyNotes"
    try:
        return run(app, data_dir, in_book=args.book)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        QMessageBox.critical(None, "无法打开 Attyn 便签", f"{error}\n\n便签数据目录\n{data_dir}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
