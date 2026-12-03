from __future__ import annotations

from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QPolygon, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextDocumentLayout,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .note_body import IMAGE_MIMES, NoteBody
from .note_disposal import InlineBurnBanner
from .note_mark import MarkCorner
from .note_media import IMAGE_FILES, VIDEO_FILES, NoteMedia
from .note_writing import PageWriting
from .todos import OBJECT_CHAR, todo_stats

if TYPE_CHECKING:
    from .note_book import NoteBook
    from .sticky_notes import StickyNoteWindow


CARD_SIZE = QSize(192, 154)
MIN_CARD_SIZE = QSize(160, 124)
MAX_CARD_SIZE = QSize(560, 520)
MARGIN = 12
SNAP_THRESHOLD = 7


def card_size(note: StickyNoteWindow) -> QSize:
    size = QSize(*note.book_size) if note.book_size else CARD_SIZE
    return size.expandedTo(MIN_CARD_SIZE).boundedTo(MAX_CARD_SIZE)


class PaperNote(QFrame):
    def __init__(self, sheet: NoteSheet, note: StickyNoteWindow) -> None:
        super().__init__(sheet.canvas)
        self.sheet = sheet
        self.note = note
        self.anchor = QPoint()
        self.origin = QPoint()
        self.grab_point: QPoint | None = None
        self.dragging = False
        self.resize_origin: tuple[QPoint, QSize] | None = None
        self.ghost: QLabel | None = None
        self._hovered = False
        self._flashing = False
        self._style_key: tuple[object, ...] | None = None
        self._pending_flip_step = 0

        self._edge_flip_timer = QTimer(self, singleShot=True, interval=420)
        self._edge_flip_timer.timeout.connect(self._perform_edge_flip)

        self.resize_grip = QToolButton(self)
        self.mark_corner = MarkCorner(note, self)
        self.burn_banner = InlineBurnBanner(self)
        self.burn_banner.confirmed.connect(lambda: self.sheet.book.notes.burn_note_now(self.note, self))

        self.setObjectName("PaperNote")
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumSize(MIN_CARD_SIZE)
        self.setMaximumSize(MAX_CARD_SIZE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(3)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(2)

        self.handle = QToolButton()
        self.handle.setObjectName("PaperHandle")
        self.handle.setText("⠿")
        self.handle.setAccessibleName("拖动便签把手")
        self.handle.setToolTip("按住拖动（靠近书边停顿自动翻页，拖出书外贴桌面）")
        self.handle.setFixedSize(18, 22)
        self.handle.setCursor(Qt.OpenHandCursor)
        self.handle.installEventFilter(self)
        header.addWidget(self.handle)

        self.title = QLineEdit(note.custom_title)
        self.title.setObjectName("PaperTitle")
        self.title.setMaxLength(60)
        self.title.setPlaceholderText("无标题便签")
        self.title.setAccessibleName("便签标题")
        self.title.textEdited.connect(note.set_title)
        self.title.editingFinished.connect(lambda: self._sync_title(note.custom_title, trim=True))
        note.title_changed.connect(self._sync_title)
        header.addWidget(self.title, 1)

        self.recall_badge = QPushButton("收回书页")
        self.recall_badge.setObjectName("RecallBadge")
        self.recall_badge.setCursor(Qt.PointingHandCursor)
        self.recall_badge.setToolTip("这张便签当前已撕出贴在桌面 · 点击收回书页")
        self.recall_badge.setFixedHeight(19)
        self.recall_badge.clicked.connect(lambda: self.sheet.book.stow_from_desktop(self.note))
        header.addWidget(self.recall_badge)

        self.desktop_badge = QPushButton("定位桌面")
        self.desktop_badge.setObjectName("DesktopBadge")
        self.desktop_badge.setCursor(Qt.PointingHandCursor)
        self.desktop_badge.setToolTip("点击将桌面上的浮签唤到最前")
        self.desktop_badge.setFixedHeight(19)
        self.desktop_badge.clicked.connect(lambda: self.note.notes.reveal(self.note))
        header.addWidget(self.desktop_badge)

        self.todo_badge = QLabel()
        self.todo_badge.setObjectName("TodoBadge")
        self.todo_badge.hide()
        header.addWidget(self.todo_badge)

        self.comment_button = QToolButton()
        self.comment_button.setObjectName("PaperCommentBtn")
        self.comment_button.setText("💬")
        self.comment_button.setCursor(Qt.PointingHandCursor)
        self.comment_button.setFixedHeight(21)
        self.comment_button.setToolTip("查看或追加便签更新 / 评论")
        self.comment_button.clicked.connect(self._open_note_comments)
        header.addWidget(self.comment_button)

        self.todo_button = QToolButton()
        self.todo_button.setObjectName("PaperChromeBtn")
        self.todo_button.setText("☑")
        self.todo_button.setFixedSize(20, 22)
        self.todo_button.setToolTip("设为待办 / 取消待办")
        self.todo_button.setAccessibleName("待办项切换")
        self.todo_button.clicked.connect(self._toggle_todo_line)
        header.addWidget(self.todo_button)

        self.menu_button = QToolButton()
        self.menu_button.setObjectName("PaperChromeBtn")
        self.menu_button.setText("⋯")
        self.menu_button.setFixedSize(20, 22)
        self.menu_button.setToolTip("便签菜单")
        self.menu_button.setAccessibleName("便签操作")
        self.menu_button.clicked.connect(self._show_menu)
        header.addWidget(self.menu_button)
        layout.addLayout(header)

        self.editor = NoteBody(note.notes.inline_files)
        self.editor.setObjectName("PaperBody")
        self.editor.setAccessibleName("便签正文")
        self.editor.setPlaceholderText("写点什么…")
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.setMinimumHeight(24)
        self.editor.set_content(*note.editor.content())
        self.editor.bind_comments(note.notes.comments, note.note_id)
        self.editor.comment_requested.connect(self._on_quote_comment_requested)
        self.editor.paste_error.connect(sheet.book.save_error.setText)
        self.editor.textChanged.connect(self._write_body)
        note.editor.textChanged.connect(self._sync_body)
        self.title.returnPressed.connect(self.editor.setFocus)
        self.title.installEventFilter(self)
        self.editor.installEventFilter(self)
        layout.addWidget(self.editor, 1)

        self.media = NoteMedia()
        layout.addWidget(self.media, 3)
        self.note.media_changed.connect(lambda _: self._sync_polaroid_and_media())

        self.polaroid_caption = QLineEdit(note.custom_title)
        self.polaroid_caption.setObjectName("PolaroidCaption")
        self.polaroid_caption.setAlignment(Qt.AlignCenter)
        self.polaroid_caption.setMaxLength(60)
        self.polaroid_caption.setPlaceholderText("添加照片注脚…")
        self.polaroid_caption.textEdited.connect(note.set_title)
        note.title_changed.connect(self._sync_polaroid_caption)
        self.polaroid_caption.hide()
        layout.addWidget(self.polaroid_caption)

        self.resize_grip.setObjectName("PaperResize")
        self.resize_grip.setText("◢")
        self.resize_grip.setAccessibleName("调整便签大小")
        self.resize_grip.setToolTip("拖动调整便签大小")
        self.resize_grip.setFixedSize(15, 15)
        self.resize_grip.setCursor(Qt.SizeFDiagCursor)
        self.resize_grip.installEventFilter(self)

        self.resize(card_size(note))
        self.note.color_changed.connect(self.refresh)
        self.note.marked_changed.connect(lambda _: self._on_marked_changed())
        self.note.polaroid_changed.connect(lambda _: self.refresh())
        self.note.notes.comments_changed.connect(self._on_comments_updated)
        self._sync_polaroid_and_media()
        self._on_marked_changed()

    def _on_marked_changed(self) -> None:
        bottom = 18 if self.note.marked else (10 if self.note.polaroid_mode else 8)
        self.layout().setContentsMargins(10, 6, 10, bottom)
        self._sync_shadow()

    def _sync_shadow(self) -> None:
        on_desktop = self._is_torn_to_desktop()
        if self.note.marked or on_desktop:
            self.setGraphicsEffect(None)
        elif self.graphicsEffect() is None:
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(16)
            shadow.setOffset(0, 3)
            shadow.setColor(QColor(15, 23, 42, 28))
            self.setGraphicsEffect(shadow)

    def _is_torn_to_desktop(self) -> bool:
        return self.note.isVisible() and not self.note.trashed and not self.note.archived

    def _effective_media_path(self) -> str:
        if self.note.media_path:
            return self.note.media_path
        _, inline_items = self.note.editor.content()
        for item in inline_items:
            src = item.get("source")
            if isinstance(src, str):
                resolved = self.note.notes.inline_files.path(src)
                if resolved and resolved.is_file():
                    return str(resolved)
        return ""

    def _sync_polaroid_and_media(self) -> None:
        polaroid = self.note.polaroid_mode
        eff_media = self._effective_media_path()
        if polaroid:
            self.title.hide()
            self.todo_button.hide()
            self.editor.hide()
            self.media.set_source(eff_media)
            self.media.show()
            if not eff_media:
                self.media.picture.setText("📷 拖入或粘贴图片")
            self.polaroid_caption.show()
        else:
            self.title.show()
            self.todo_button.setVisible(not self.note.trashed)
            self.polaroid_caption.hide()
            self.editor.show()
            self.media.set_source(self.note.media_path)

    def _sync_polaroid_caption(self, title: str) -> None:
        if self.polaroid_caption.text().strip() != title:
            self.polaroid_caption.setText(title)

    def _toggle_todo_line(self) -> None:
        if not self.editor.isReadOnly():
            self.editor.toggle_current_line_todo()

    def _open_note_comments(self) -> None:
        pt = self.comment_button.mapToGlobal(self.comment_button.rect().bottomLeft())
        self.note.notes.open_note_comment_popup(self.note, pt, parent=self)

    def _on_quote_comment_requested(self, quote: str, global_pt: QPoint, thread_id: str) -> None:
        self.note.notes.open_note_comment_popup(
            self.note,
            global_pt,
            quote=quote,
            thread_id=thread_id,
            parent=self,
        )

    def _on_comments_updated(self) -> None:
        self.editor.refresh_comment_highlights()
        self._update_badges()
        self._apply_style()

    def flash(self) -> None:
        self._flashing = True
        self.raise_()
        self.refresh()

        def clear() -> None:
            self._flashing = False
            self.refresh()

        QTimer.singleShot(950, self, clear)

    def _chrome_active(self) -> bool:
        return self._hovered or self.is_interacting()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self._apply_style()
        super().leaveEvent(event)

    def _update_badges(self) -> None:
        on_desktop = self._is_torn_to_desktop()
        self.recall_badge.setVisible(on_desktop)
        self.desktop_badge.setVisible(on_desktop and self._hovered)
        c_cnt = self.note.notes.comments.note_comment_count(self.note.note_id)
        self.comment_button.setText(f"💬 {c_cnt}" if c_cnt > 0 else "💬")
        self.comment_button.setProperty("hasComments", c_cnt > 0)
        if c_cnt > 0:
            threads = self.note.notes.comments.for_note_all(self.note.note_id)
            latest = threads[-1].latest_item.text if threads and threads[-1].latest_item else ""
            self.comment_button.setToolTip(f"共 {c_cnt} 条更新/批注 · 最新：{latest}")
        else:
            self.comment_button.setToolTip("添加便签更新 / 评论")
        done_count, total_count = todo_stats(self.editor.toPlainText())
        if total_count > 0 and not self.note.polaroid_mode:
            all_done = done_count == total_count
            self.todo_badge.setText(f"✓ {done_count}/{total_count}" if all_done else f"{done_count}/{total_count}")
            self.todo_badge.setProperty("allDone", all_done)
            self.todo_badge.style().unpolish(self.todo_badge)
            self.todo_badge.style().polish(self.todo_badge)
            self.todo_badge.show()
        else:
            self.todo_badge.hide()

    def _apply_style(self) -> None:
        chrome = self._chrome_active()
        on_desktop = self._is_torn_to_desktop()
        polaroid = self.note.polaroid_mode
        c_cnt = self.note.notes.comments.note_comment_count(self.note.note_id)
        key = (
            self.note.paper_colors,
            chrome,
            on_desktop,
            polaroid,
            c_cnt > 0,
            self.note.completed,
            self.note.wrap_text,
            self._flashing,
            bool(self.note.custom_title),
        )
        if key == self._style_key:
            return
        self._style_key = key

        paper, header, border = ("#FFFFFF", "#F1F5F9", "#CBD5E1") if polaroid else self.note.paper_colors
        if on_desktop:
            c = QColor(paper)
            card_bg = f"rgba({c.red()}, {c.green()}, {c.blue()}, 125)"
            border_style = "dashed"
            frame_border = "#94A3B8"
        else:
            card_bg = paper
            border_style = "solid" if self.note.wrap_text else "dashed"
            frame_border = "#2563EB" if self._flashing else border

        frame_width = "2px" if (self._flashing or on_desktop) else "1px"
        chrome_fg = "#475569" if chrome else "rgba(71, 85, 105, 0)"
        grip_fg = "#64748B" if chrome else "rgba(100, 116, 139, 0)"
        divider = border if (chrome and not polaroid) else "rgba(15, 23, 42, 14)"
        placeholder_fg = "#64748B" if (chrome or self.note.custom_title) else "rgba(100, 116, 139, 0)"
        title_fg = "#64748B" if (self.note.completed or on_desktop) else "#1E293B"
        body_fg = "#64748B" if (self.note.completed or on_desktop) else "#1E232B"

        self.setStyleSheet(f"""
            QFrame#PaperNote {{
                background: {card_bg};
                border: {frame_width} {border_style} {frame_border};
                border-radius: 8px;
            }}
            QToolButton#PaperHandle, QToolButton#PaperChromeBtn {{
                border: 0; background: transparent; color: {chrome_fg}; border-radius: 4px;
            }}
            QToolButton#PaperHandle:hover, QToolButton#PaperChromeBtn:hover,
            QToolButton#PaperHandle:focus, QToolButton#PaperChromeBtn:focus {{
                background: {header}; color: #0F172A;
            }}
            QToolButton#PaperHandle {{ font: 14px 'Segoe UI Symbol'; }}
            QToolButton#PaperChromeBtn {{ font: 12px 'Segoe UI Symbol'; }}
            QToolButton#PaperCommentBtn {{
                border: 0; border-radius: 6px; padding: 0px 5px;
                font: 600 10.5px 'Microsoft YaHei UI';
                background: {'rgba(245, 158, 11, 34)' if c_cnt > 0 else 'transparent'};
                color: {'#B45309' if c_cnt > 0 else chrome_fg};
            }}
            QToolButton#PaperCommentBtn:hover {{ background: {header}; color: #0F172A; }}
            QToolButton#PaperResize {{
                border: 0; background: transparent; font: 10px 'Segoe UI Symbol'; color: {grip_fg};
            }}
            QPushButton#RecallBadge {{
                background: #1E293B; color: #FFFFFF;
                border: 0; border-radius: 8px;
                padding: 1px 7px; font: 600 10px 'Microsoft YaHei UI';
            }}
            QPushButton#RecallBadge:hover {{ background: #334155; }}
            QPushButton#DesktopBadge {{
                background: rgba(37, 99, 235, 20); color: #1D4ED8;
                border: 1px solid rgba(37, 99, 235, 65); border-radius: 8px;
                padding: 0px 6px; font: 600 10px 'Microsoft YaHei UI';
            }}
            QPushButton#DesktopBadge:hover {{ background: rgba(37, 99, 235, 42); }}
            QLabel#TodoBadge {{
                background: rgba(15, 23, 42, 16); color: #334155;
                border-radius: 6px; padding: 1px 6px; font: 600 10px 'Microsoft YaHei UI';
            }}
            QLabel#TodoBadge[allDone="true"] {{
                background: rgba(16, 185, 129, 26); color: #047857;
            }}
            QLineEdit#PaperTitle {{
                background: transparent; border: 0; padding: 1px 2px;
                font: 600 12.5px 'Microsoft YaHei UI'; color: {title_fg};
                placeholder-text-color: {placeholder_fg};
            }}
            QLineEdit#PaperTitle:focus {{ background: {header}; border-radius: 4px; }}
            QLineEdit#PolaroidCaption {{
                background: transparent; border: 0; padding: 3px 4px 1px 4px;
                font: 600 12px 'Microsoft YaHei UI'; color: #334155;
                placeholder-text-color: {'#94A3B8' if chrome else 'rgba(148, 163, 184, 0)'};
            }}
            QTextEdit#PaperBody {{
                background: transparent; border: 0;
                border-top: 1px solid {divider};
                color: {body_fg}; font: 13px 'Microsoft YaHei UI';
                placeholder-text-color: #94A3B8;
                selection-background-color: #2563EB; selection-color: white;
            }}
        """)

    def refresh(self) -> None:
        self.setAccessibleName(self.note.display_title())
        self.title.setReadOnly(self.note.trashed)
        self.editor.setReadOnly(self.note.trashed)
        self.handle.setVisible(not self.note.trashed)
        self.resize_grip.setVisible(not self.note.trashed)
        self.mark_corner.setEnabled(not self.note.trashed)
        self._sync_polaroid_and_media()
        self._on_marked_changed()
        self._update_badges()
        self._apply_style()
        self.update()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.resize_grip.move(self.width() - self.resize_grip.width() - 2, self.height() - self.resize_grip.height() - 2)
        self.resize_grip.raise_()
        if self.burn_banner.isVisible():
            self.burn_banner.setGeometry(1, self.height() - self.burn_banner.height() - 1, self.width() - 2, self.burn_banner.height())
            self.burn_banner.raise_()
        self.sheet.queue_flow()

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        self.sheet.queue_flow()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        if self.note.completed:
            _, header, border = self.note.paper_colors
            corner = self.rect().topRight() + QPoint(-1, 1)
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(QPen(QColor(border).darker(110), 1))
                painter.setBrush(QColor(header))
                painter.drawPolygon(QPolygon([corner, corner + QPoint(-16, 0), corner + QPoint(0, 16)]))
                stamp_rect = QRect(self.width() - 54, self.height() - 23, 46, 17)
                painter.setPen(QPen(QColor(16, 185, 129, 165), 1))
                painter.setBrush(QColor(236, 253, 245, 215))
                painter.drawRoundedRect(stamp_rect, 4, 4)
                font = QFont("Microsoft YaHei UI", 8)
                font.setBold(True)
                painter.setFont(font)
                painter.setPen(QColor("#047857"))
                painter.drawText(stamp_rect, Qt.AlignCenter, "✓ 完成")

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.sheet.book.notes.bump_z_order(self.note)
            self.raise_()
            if not self.note.polaroid_mode:
                self.editor.setFocus()
        super().mousePressEvent(event)

    def _sync_title(self, title: str, *, trim: bool = False) -> None:
        current = self.title.text()
        if title != (current if trim else current.strip()):
            self.title.setText(title)
        self._apply_style()

    def _write_body(self) -> None:
        self.note.editor.set_content(*self.editor.content())
        self._update_badges()
        if self.note.polaroid_mode:
            self._sync_polaroid_and_media()

    def _sync_body(self) -> None:
        self.editor.set_content(*self.note.editor.content())
        self._update_badges()
        if self.note.polaroid_mode:
            self._sync_polaroid_and_media()

    def is_interacting(self) -> bool:
        return (
            self.editor.hasFocus()
            or self.title.hasFocus()
            or self.polaroid_caption.hasFocus()
            or self.grab_point is not None
            or self.resize_origin is not None
        )

    def _show_menu(self) -> None:
        book = self.sheet.book
        note = self.note
        menu = QMenu(self)
        if note.trashed:
            menu.addAction("恢复便签", lambda: book.restore_note(note))
        else:
            other = book.other_sheet(self.sheet)
            if note.isVisible():
                menu.addAction("定位到桌面窗口", lambda: book.notes.reveal(note))
                menu.addAction("收回书页（关闭桌面浮签）", lambda: book.stow_from_desktop(note))
            else:
                menu.addAction("恢复到桌面" if note.archived else "撕出贴到桌面", lambda: book.take_out(note))
            menu.addAction("移到" + other.label, lambda: book.place_card(note, other))
            if len(book.notes.spreads) > 1:
                book.populate_spread_menu(menu.addMenu("移到其他页"), note)
            menu.addSeparator()
            polaroid_act = menu.addAction("📷 拍立得照片贴纸模式")
            polaroid_act.setCheckable(True)
            polaroid_act.setChecked(note.polaroid_mode)
            polaroid_act.triggered.connect(note.set_polaroid_mode)

            if not note.polaroid_mode:
                menu.addAction("插入 / 切换待办行", self._toggle_todo_line)
            menu.addAction("💬 更新与评论记录…", self._open_note_comments)

            wrap_action = menu.addAction("正文绕开此便签")
            wrap_action.setCheckable(True)
            wrap_action.setChecked(note.wrap_text)
            wrap_action.triggered.connect(self._set_wrap_text)

            note.populate_color_menu(menu.addMenu("纸张颜色"))
            note.populate_media_menu(menu.addMenu("附件 / 照片"), self)
            note.populate_reminder_menu(menu.addMenu("⏰ 便签提醒"))
            menu.addSeparator()
            menu.addAction("取消完成" if note.completed else "标为完成", lambda: book.toggle_completed(note))
            menu.addAction("取消归档" if note.archived else "收纳归档", lambda: book.toggle_archived(note))
            menu.addAction("移到纸篓", lambda: book.notes.move_to_trash(note, self))
        menu.addAction("🔥 按住点火烧毁…", self.burn_banner.arm)
        menu.exec(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))

    def _set_wrap_text(self, enabled: bool) -> None:
        self.note.set_wrap_text(enabled)
        self.refresh()
        self.sheet.queue_flow()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        kind = event.type()
        if kind == QEvent.FocusIn:
            self.sheet.book.active_sheet = self.sheet
            self.sheet.book.notes.bump_z_order(self.note)
            self.raise_()
            self._apply_style()
        elif kind == QEvent.FocusOut:
            QTimer.singleShot(0, self, self._apply_style)
        if watched is self.resize_grip:
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self.resize_origin = event.globalPosition().toPoint(), self.size()
                self.resize_grip.setFocus()
                self.sheet.book.notes.bump_z_order(self.note)
                self.raise_()
                return True
            if self.resize_origin is not None and kind == QEvent.MouseMove and event.buttons() & Qt.LeftButton:
                self._resize_from_grip(event.globalPosition().toPoint())
                return True
            if self.resize_origin is not None and kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._resize_from_grip(event.globalPosition().toPoint())
                self.resize_origin = None
                self.note.book_size = (self.width(), self.height())
                self.note.changed.emit()
                self.sheet.book.refresh()
                return True
            if self.resize_origin is not None and kind == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.cancel_drag()
                return True
        if watched is self.handle:
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self.grab_point = event.globalPosition().toPoint()
                self.anchor = self.mapFromGlobal(self.grab_point)
                self.origin = self.pos()
                self.handle.setFocus()
                self.sheet.book.notes.bump_z_order(self.note)
                self.raise_()
                return True
            if kind == QEvent.MouseMove and self.grab_point is not None and event.buttons() & Qt.LeftButton:
                self._move_drag(event.globalPosition().toPoint())
                return True
            if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._finish_drag(event.globalPosition().toPoint())
                return True
            if kind == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                self.cancel_drag()
                self.sheet.book.take_out(self.note)
                return True
            if kind == QEvent.KeyPress and event.key() == Qt.Key_Escape and self.grab_point is not None:
                self.cancel_drag()
                return True
        return super().eventFilter(watched, event)

    def _check_edge_auto_flip(self, global_pt: QPoint) -> None:
        book = self.sheet.book
        frame_rect = QRect(
            book.spread_frame.mapToGlobal(QPoint()),
            book.spread_frame.size(),
        )
        step = 0
        if frame_rect.top() <= global_pt.y() <= frame_rect.bottom():
            if frame_rect.left() - 10 <= global_pt.x() <= frame_rect.left() + 26 and book.notes.active_spread > 0:
                step = -1
            elif (
                frame_rect.right() - 26 <= global_pt.x() <= frame_rect.right() + 10
                and book.notes.active_spread + 1 < len(book.notes.spreads)
            ):
                step = 1
        if step == 0:
            self._pending_flip_step = 0
            self._edge_flip_timer.stop()
        elif step != self._pending_flip_step or not self._edge_flip_timer.isActive():
            self._pending_flip_step = step
            self._edge_flip_timer.start()

    def _perform_edge_flip(self) -> None:
        if not self.dragging or self._pending_flip_step == 0:
            return
        book = self.sheet.book
        step = self._pending_flip_step
        self._pending_flip_step = 0
        if self.ghost is None:
            self.ghost = QLabel(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
            self.ghost.setAttribute(Qt.WA_ShowWithoutActivating)
            self.ghost.setPixmap(self.grab())
            self.ghost.resize(self.size())
            self.ghost.show()
        book.flip_spread_during_drag(step, self.note)

    def _move_drag(self, point: QPoint) -> None:
        if not self.dragging:
            if (point - self.grab_point).manhattanLength() < QApplication.startDragDistance():
                return
            self.dragging = True
            self.handle.setCursor(Qt.ClosedHandCursor)
        self._check_edge_auto_flip(point)
        book = self.sheet.book
        target = book.sheet_at(point)
        book.highlight_sheet(target)
        if target is self.sheet and self.isVisible():
            if self.ghost:
                self.ghost.hide()
            raw_pos = target.position_at(point, self.anchor, self.note, allow_expand=True)
            snapped = target.snap_card_position(self, raw_pos)
            self.move(snapped)
            target.expand_for_rect(QRect(snapped, self.size()))
        else:
            self.sheet.clear_snap_guides()
            if self.ghost is None:
                self.ghost = QLabel(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
                self.ghost.setAttribute(Qt.WA_ShowWithoutActivating)
                self.ghost.setPixmap(self.grab())
                self.ghost.resize(self.size())
            self.ghost.move(point - self.anchor)
            self.ghost.show()

    def _finish_drag(self, point: QPoint) -> None:
        dragging = self.dragging
        anchor = QPoint(self.anchor)
        self._edge_flip_timer.stop()
        self._pending_flip_step = 0
        self.sheet.clear_snap_guides()
        self.cancel_drag()
        if not dragging:
            return
        book = self.sheet.book
        target = book.sheet_at(point)
        if target:
            raw_pos = target.position_at(point, anchor, self.note, allow_expand=True)
            snapped = target.snap_card_position(self, raw_pos, record_guides=False)
            book.place_card(self.note, target, snapped)
        elif not book.frameGeometry().contains(point):
            book.take_out(self.note, point)

    def cancel_drag(self) -> None:
        self._edge_flip_timer.stop()
        self._pending_flip_step = 0
        self.sheet.clear_snap_guides()
        self.grab_point = None
        if self.resize_origin is not None:
            self.resize(self.resize_origin[1])
            self.resize_origin = None
        if self.dragging:
            self.move(self.origin)
            self.dragging = False
            self.handle.setCursor(Qt.OpenHandCursor)
            self.sheet.book.highlight_sheet(None)
        if self.ghost:
            self.ghost.hide()
            self.ghost.deleteLater()
            self.ghost = None
        self._apply_style()

    def _resize_from_grip(self, point: QPoint) -> None:
        origin, size = self.resize_origin
        offset = point - origin
        desired = size + QSize(offset.x(), offset.y())
        self.resize(desired.expandedTo(MIN_CARD_SIZE).boundedTo(MAX_CARD_SIZE))


class NoteSheet(QScrollArea):
    def __init__(self, book: NoteBook, side: str, label: str) -> None:
        super().__init__()
        self.book = book
        self.side = side
        self.label = label
        self.setObjectName("PaperScroll")
        self.setAccessibleName(label + "便签")
        self.setAcceptDrops(True)
        self.viewport().setObjectName("PaperViewport")
        self.viewport().setAcceptDrops(True)
        self.canvas = QWidget()
        self.canvas.setObjectName("NoteSheet")
        self.note_extent = QSize(0, 0)
        self.cards: dict[StickyNoteWindow, PaperNote] = {}
        self.writing = PageWriting(book.notes.page_text[side], label, self.canvas)
        self.writing.set_paper_style(book.notes.active_spread_meta.paper_style)
        self.writing.apply_theme(book.notes.theme)
        self.writing.bind_comments(book.notes.comments, f"diary:{book.notes.active_spread}:{side}")
        self.writing.comment_requested.connect(self._on_diary_comment_requested)
        book.notes.comments_changed.connect(self.writing.viewport().update)
        first_document = self.writing.document()
        first_document.setParent(self)
        self.documents = {book.notes.active_spread: first_document}
        self.writing.setGeometry(self.canvas.rect())
        self.writing.lower()
        self.writing.textChanged.connect(self._save_writing)
        self.writing.focused.connect(self._activate_writing)
        self.writing.height_changed.connect(self._fit_canvas)
        self.writing.caret_moved.connect(self._show_caret)
        self.writing.selection_dragged.connect(self._auto_scroll_selection)
        self.flow_timer = QTimer(self, singleShot=True, interval=0)
        self.flow_timer.timeout.connect(self._update_flow)
        self.canvas.installEventFilter(self)
        self.setWidgetResizable(True)
        self.setWidget(self.canvas)

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if event.type() == QEvent.Resize and watched is self.canvas:
            self.writing.setGeometry(self.canvas.rect())
        return super().eventFilter(watched, event)

    # ── External Drag & Drop directly onto Book Sheet ──
    @staticmethod
    def _can_accept_mime(mime) -> bool:
        if mime is None:
            return False
        if mime.hasImage() or mime.hasFormat("image/gif") or any(mime.hasFormat(m) for m in IMAGE_MIMES):
            return True
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (*IMAGE_FILES, *VIDEO_FILES):
                    return True
        return bool(mime.hasText() and mime.text().strip())

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if self._can_accept_mime(event.mimeData()):
            self.book.highlight_sheet(self)
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._can_accept_mime(event.mimeData()):
            self.book.highlight_sheet(self)
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self.book.highlight_sheet(None)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        self.book.highlight_sheet(None)
        mime = event.mimeData()
        if not self._can_accept_mime(mime):
            super().dropEvent(event)
            return

        global_pt = self.viewport().mapToGlobal(event.position().toPoint())
        local_files = [
            url.toLocalFile()
            for url in mime.urls()
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (*IMAGE_FILES, *VIDEO_FILES)
        ]
        notes_mgr = self.book.notes
        created_note = notes_mgr.new_note(in_book=True)
        created_note.book_page = self.side
        pos = self.position_at(global_pt, QPoint(40, 24), created_note, allow_expand=True)
        created_note.book_position = (pos.x(), pos.y())

        if local_files:
            first_path = local_files[0]
            suffix = Path(first_path).suffix.lower()
            created_note.set_media(first_path)
            created_note.set_title(Path(first_path).stem)
            if suffix in IMAGE_FILES:
                created_note.set_polaroid_mode(True)
                created_note.book_size = (210, 225)
        elif mime.hasImage() or any(mime.hasFormat(m) for m in IMAGE_MIMES):
            img = mime.imageData() if mime.hasImage() else None
            if isinstance(img, QPixmap):
                img = img.toImage()
            if not isinstance(img, QImage) or img.isNull():
                for m in IMAGE_MIMES:
                    if mime.hasFormat(m):
                        img = QImage.fromData(mime.data(m))
                        if not img.isNull():
                            break
            if isinstance(img, QImage) and not img.isNull():
                buf = QBuffer()
                buf.open(QIODevice.WriteOnly)
                if img.save(buf, "PNG"):
                    asset = notes_mgr.inline_files.store(buf.data(), ".png")
                    created_note.editor.set_content(OBJECT_CHAR, [{"offset": 0, "source": asset}])
                    created_note.set_polaroid_mode(True)
                    created_note.book_size = (210, 225)
        elif mime.hasText():
            created_note.editor.setPlainText(mime.text().strip())

        self.book.refresh()
        if created_note in self.cards:
            self.cards[created_note].flash()
        notes_mgr.save_timer.start()
        event.acceptProposedAction()

    # ── Magnetic Snap & Guide Lines ──
    def snap_card_position(
        self,
        moving_card: PaperNote,
        desired: QPoint,
        *,
        record_guides: bool = True,
    ) -> QPoint:
        if QApplication.keyboardModifiers() & Qt.AltModifier:
            self.clear_snap_guides()
            return desired

        w, h = moving_card.width(), moving_card.height()
        x, y = desired.x(), desired.y()
        snap_xs: list[int] = []
        snap_ys: list[int] = []

        for note, other in self.cards.items():
            if other is moving_card or other.isHidden():
                continue
            orect = other.geometry()
            for cand_x, guide_x in (
                (orect.left(), orect.left()),
                (orect.right() - w + 1, orect.right()),
                (orect.right() + 10, orect.right() + 5),
                (orect.left() - w - 10, orect.left() - 5),
            ):
                if abs(x - cand_x) <= SNAP_THRESHOLD:
                    x = max(MARGIN, cand_x)
                    snap_xs = [guide_x]
                    break
            for cand_y, guide_y in (
                (orect.top(), orect.top()),
                (orect.bottom() - h + 1, orect.bottom()),
                (orect.bottom() + 10, orect.bottom() + 5),
                (orect.top() - h - 10, orect.top() - 5),
            ):
                if abs(y - cand_y) <= SNAP_THRESHOLD:
                    y = max(MARGIN, cand_y)
                    snap_ys = [guide_y]
                    break

        if record_guides:
            self.writing.set_snap_guides(snap_xs, snap_ys)
        return QPoint(x, y)

    def clear_snap_guides(self) -> None:
        self.writing.set_snap_guides([], [])

    def _save_writing(self) -> None:
        self.book.notes.set_page_text(self.side, self.writing.toPlainText())

    def _on_diary_comment_requested(self, quote: str, global_pt: QPoint, thread_id: str) -> None:
        self.book.notes.open_diary_comment_popup(
            self.book.notes.active_spread,
            self.side,
            quote,
            global_pt,
            thread_id=thread_id,
            parent=self,
        )

    def show_spread(self, index: int) -> None:
        document = self.documents.get(index)
        if document is None:
            document = QTextDocument(self)
            document.setDocumentLayout(QPlainTextDocumentLayout(document))
            document.setPlainText(self.book.notes.spreads[index][self.side])
            self.documents[index] = document
        else:
            expected = self.book.notes.spreads[index][self.side]
            if document.toPlainText() != expected:
                document.setPlainText(expected)
        self.writing.set_paper_style(self.book.notes.spread_meta(index).paper_style)
        self.writing.bind_comments(self.book.notes.comments, f"diary:{index}:{self.side}")
        self.writing.show_document(document)

    def sync_external_text(self, index: int, text: str) -> None:
        doc = self.documents.get(index)
        if doc is not None and doc.toPlainText() != text:
            QPlainTextEdit_replace_helper(doc, text)
            if index == self.book.notes.active_spread:
                self.writing.request_layout()
                self.writing.viewport().update()

    def _activate_writing(self) -> None:
        self.book.active_sheet = self

    def _show_caret(self, rect: QRect) -> None:
        self.ensureVisible(rect.x(), rect.center().y(), 12, 28)

    def _auto_scroll_selection(self, canvas_pt: QPoint) -> None:
        vp_y = canvas_pt.y() - self.verticalScrollBar().value()
        vp_h = self.viewport().height()
        bar = self.verticalScrollBar()
        if vp_y < 24:
            bar.setValue(max(bar.minimum(), bar.value() - 18))
        elif vp_y > vp_h - 24:
            bar.setValue(min(bar.maximum(), bar.value() + 18))

    def expand_for_rect(self, rect: QRect) -> None:
        needed_h = rect.bottom() + MARGIN + 24
        if needed_h > self.note_extent.height():
            self.note_extent.setHeight(needed_h)
            self._fit_canvas()
            self.ensureVisible(rect.center().x(), rect.bottom(), 20, 24)

    def queue_flow(self) -> None:
        self.flow_timer.start()

    def _update_flow(self) -> None:
        self.writing.set_obstacles(
            tuple(
                card.geometry()
                for card in self.cards.values()
                if not card.isHidden() and card.note.wrap_text
            )
        )

    def _fit_canvas(self) -> None:
        self.canvas.setMinimumSize(
            self.note_extent.width(),
            max(self.note_extent.height(), self.writing.height_needed),
        )

    def refresh(self, page: list[StickyNoteWindow], matches: list[StickyNoteWindow]) -> None:
        occupied = [
            QRect(QPoint(*note.book_position), card_size(note))
            for note in page
            if note.book_position is not None
        ]
        for note in page:
            if note.book_position is None:
                for index in count():
                    x = MARGIN + index % 2 * (CARD_SIZE.width() + 14)
                    y = MARGIN + index // 2 * (CARD_SIZE.height() + 14)
                    rect = QRect(QPoint(x, y), card_size(note))
                    if not any(rect.adjusted(-6, -6, 6, 6).intersects(other) for other in occupied):
                        note.book_position = (x, y)
                        occupied.append(rect)
                        break
        for note in self.cards.keys() - set(matches):
            card = self.cards.pop(note)
            if not card.dragging:
                card.cancel_drag()
            card.hide()
            card.deleteLater()
        ordered_matches = sorted(matches, key=lambda item: item.z_order)
        for note in ordered_matches:
            card = self.cards.get(note)
            if card is None:
                card = self.cards[note] = PaperNote(self, note)
            if not card.dragging:
                card.move(*note.book_position)
            if card.resize_origin is None:
                card.resize(card_size(note))
            card.refresh()
            card.show()
            card.raise_()
        self.note_extent = QSize(
            max((rect.right() + MARGIN + 1 for rect in occupied), default=0),
            max((rect.bottom() + MARGIN + 1 for rect in occupied), default=0),
        )
        self.writing.set_paper_style(self.book.notes.active_spread_meta.paper_style)
        self.writing.apply_theme(self.book.notes.theme)
        self._fit_canvas()
        self.queue_flow()

    def contains(self, point: QPoint) -> bool:
        viewport = self.viewport()
        return viewport.rect().contains(viewport.mapFromGlobal(point))

    def position_at(
        self,
        point: QPoint,
        offset: QPoint,
        note: StickyNoteWindow,
        *,
        allow_expand: bool = False,
    ) -> QPoint:
        position = self.canvas.mapFromGlobal(point) - offset
        size = card_size(note)
        max_x = max(MARGIN, self.canvas.width() - size.width() - MARGIN)
        max_y = (
            max(self.canvas.height() + 140, position.y() + 1)
            if allow_expand
            else max(MARGIN, self.canvas.height() - size.height() - MARGIN)
        )
        return QPoint(
            max(MARGIN, min(position.x(), max_x)),
            max(MARGIN, min(position.y(), max_y)),
        )


def QPlainTextEdit_replace_helper(doc: QTextDocument, text: str) -> None:
    from PySide6.QtGui import QTextCursor

    cursor = QTextCursor(doc)
    cursor.beginEditBlock()
    cursor.select(QTextCursor.Document)
    cursor.insertText(text)
    cursor.endEditBlock()
