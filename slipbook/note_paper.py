from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygon, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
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

from .note_body import NoteBody
from .note_mark import MarkCorner
from .note_media import NoteMedia
from .note_writing import PageWriting
from .todos import todo_stats

if TYPE_CHECKING:
    from .note_book import NoteBook
    from .sticky_notes import StickyNoteWindow


CARD_SIZE = QSize(188, 152)
MIN_CARD_SIZE = QSize(160, 124)
MAX_CARD_SIZE = QSize(560, 520)
MARGIN = 12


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

        self.resize_grip = QToolButton(self)
        self.mark_corner = MarkCorner(note, self)
        self.setObjectName("PaperNote")
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumSize(MIN_CARD_SIZE)
        self.setMaximumSize(MAX_CARD_SIZE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 5, 9, 7)
        layout.setSpacing(3)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(2)

        self.handle = QToolButton()
        self.handle.setObjectName("PaperHandle")
        self.handle.setText("⠿")
        self.handle.setAccessibleName("拖动便签把手")
        self.handle.setToolTip("按住拖动位置（拖出书外可贴到桌面，双击把手也可打开到桌面）")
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

        self.desktop_badge = QPushButton("桌面")
        self.desktop_badge.setObjectName("DesktopBadge")
        self.desktop_badge.setCursor(Qt.PointingHandCursor)
        self.desktop_badge.setToolTip("这张便签正贴在桌面上 · 点击唤起桌面窗口")
        self.desktop_badge.setFixedHeight(18)
        self.desktop_badge.clicked.connect(lambda: self.note.notes.reveal(self.note))
        header.addWidget(self.desktop_badge)

        self.todo_badge = QLabel()
        self.todo_badge.setObjectName("TodoBadge")
        self.todo_badge.hide()
        header.addWidget(self.todo_badge)

        self.todo_button = QToolButton()
        self.todo_button.setObjectName("PaperChromeBtn")
        self.todo_button.setText("☑")
        self.todo_button.setFixedSize(20, 22)
        self.todo_button.setToolTip("将当前行设为待办 / 取消待办")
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
        self.editor.setMinimumHeight(26)
        self.editor.set_content(*note.editor.content())
        self.editor.paste_error.connect(sheet.book.save_error.setText)
        self.editor.textChanged.connect(self._write_body)
        note.editor.textChanged.connect(self._sync_body)
        self.title.returnPressed.connect(self.editor.setFocus)
        self.title.installEventFilter(self)
        self.editor.installEventFilter(self)
        layout.addWidget(self.editor, 1)

        self.media = NoteMedia()
        layout.addWidget(self.media, 2)
        self.media.set_source(note.media_path)
        note.media_changed.connect(self.media.set_source)

        self.resize_grip.setObjectName("PaperResize")
        self.resize_grip.setText("◢")
        self.resize_grip.setAccessibleName("调整便签大小")
        self.resize_grip.setToolTip("拖动调整便签大小")
        self.resize_grip.setFixedSize(15, 15)
        self.resize_grip.setCursor(Qt.SizeFDiagCursor)
        self.resize_grip.installEventFilter(self)

        self.resize(card_size(note))
        self.note.color_changed.connect(self.refresh)
        self.note.marked_changed.connect(lambda _: self._update_margins())
        self._update_margins()

    def _update_margins(self) -> None:
        bottom = 18 if self.note.marked else 8
        self.layout().setContentsMargins(9, 5, 9, bottom)

    def _toggle_todo_line(self) -> None:
        if not self.editor.isReadOnly():
            self.editor.toggle_current_line_todo()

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
        on_desktop = self.note.isVisible() and not self.note.trashed and not self.note.archived
        self.desktop_badge.setVisible(on_desktop)
        done_count, total_count = todo_stats(self.editor.toPlainText())
        if total_count > 0:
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
        key = (
            self.note.paper_colors,
            chrome,
            self.note.completed,
            self.note.wrap_text,
            self._flashing,
            bool(self.note.custom_title),
        )
        if key == self._style_key:
            return
        self._style_key = key
        paper, header, border = self.note.paper_colors
        border_style = "solid" if self.note.wrap_text else "dashed"
        frame_border = "#c58f2b" if self._flashing else border
        frame_width = "2px" if self._flashing else "1px"
        chrome_fg = "#594d38" if chrome else "rgba(89, 77, 56, 0)"
        grip_fg = "#836d46" if chrome else "rgba(131, 109, 70, 0)"
        divider = border if chrome else "rgba(0, 0, 0, 18)"
        placeholder_fg = "#7c6e55" if (chrome or self.note.custom_title) else "rgba(124, 110, 85, 0)"
        title_fg = "#6e6553" if self.note.completed else "#382f1f"
        body_fg = "#5b5344" if self.note.completed else "#27231b"

        self.setStyleSheet(f"""
            QFrame#PaperNote {{
                background: {paper};
                border: {frame_width} {border_style} {frame_border};
                border-bottom: 2px solid {frame_border};
                border-radius: 6px;
            }}
            QToolButton#PaperHandle, QToolButton#PaperChromeBtn {{
                border: 0; background: transparent; color: {chrome_fg}; border-radius: 3px;
            }}
            QToolButton#PaperHandle:hover, QToolButton#PaperChromeBtn:hover,
            QToolButton#PaperHandle:focus, QToolButton#PaperChromeBtn:focus {{
                background: {header}; color: #3a3020;
            }}
            QToolButton#PaperHandle {{ font: 14px 'Segoe UI Symbol'; }}
            QToolButton#PaperChromeBtn {{ font: 12px 'Segoe UI Symbol'; }}
            QToolButton#PaperResize {{
                border: 0; background: transparent; font: 10px 'Segoe UI Symbol'; color: {grip_fg};
            }}
            QPushButton#DesktopBadge {{
                background: rgba(66, 92, 74, 28); color: #2f4b38;
                border: 1px solid rgba(66, 92, 74, 68); border-radius: 7px;
                padding: 0px 5px; font: 600 10px 'Microsoft YaHei UI';
            }}
            QPushButton#DesktopBadge:hover {{ background: rgba(66, 92, 74, 52); }}
            QLabel#TodoBadge {{
                background: rgba(138, 105, 46, 24); color: #6e501f;
                border-radius: 6px; padding: 1px 5px; font: 600 10px 'Microsoft YaHei UI';
            }}
            QLabel#TodoBadge[allDone="true"] {{
                background: rgba(68, 115, 66, 30); color: #355e34;
            }}
            QLineEdit#PaperTitle {{
                background: transparent; border: 0; padding: 1px 2px;
                font: 600 12.5px 'Microsoft YaHei UI'; color: {title_fg};
                placeholder-text-color: {placeholder_fg};
            }}
            QLineEdit#PaperTitle:focus {{ background: {header}; border-radius: 3px; }}
            QTextEdit#PaperBody {{
                background: transparent; border: 0;
                border-top: 1px solid {divider};
                color: {body_fg}; font: 13px 'Microsoft YaHei UI';
                placeholder-text-color: #7c6f57;
                selection-background-color: #74603b; selection-color: white;
            }}
        """)

    def refresh(self) -> None:
        self.setAccessibleName(self.note.display_title())
        self.title.setReadOnly(self.note.trashed)
        self.editor.setReadOnly(self.note.trashed)
        self.handle.setVisible(not self.note.trashed)
        self.todo_button.setVisible(not self.note.trashed)
        self.resize_grip.setVisible(not self.note.trashed)
        self.mark_corner.setEnabled(not self.note.trashed)
        self._update_margins()
        self._update_badges()
        self._apply_style()
        self.update()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.resize_grip.move(self.width() - self.resize_grip.width() - 2, self.height() - self.resize_grip.height() - 2)
        self.resize_grip.raise_()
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
                painter.setPen(QPen(QColor(border).darker(112), 1))
                painter.setBrush(QColor(header).darker(104))
                painter.drawPolygon(QPolygon([corner, corner + QPoint(-16, 0), corner + QPoint(0, 16)]))
                stamp_rect = QRect(self.width() - 52, self.height() - 22, 44, 16)
                painter.setPen(QPen(QColor(72, 108, 69, 155), 1))
                painter.setBrush(QColor(235, 245, 232, 185))
                painter.drawRoundedRect(stamp_rect, 3, 3)
                font = QFont("Microsoft YaHei UI", 8)
                font.setBold(True)
                painter.setFont(font)
                painter.setPen(QColor(55, 92, 52, 200))
                painter.drawText(stamp_rect, Qt.AlignCenter, "✓ 完成")

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.sheet.book.notes.bump_z_order(self.note)
            self.raise_()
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

    def _sync_body(self) -> None:
        self.editor.set_content(*self.note.editor.content())
        self._update_badges()

    def is_interacting(self) -> bool:
        return (
            self.editor.hasFocus()
            or self.title.hasFocus()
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
                menu.addAction("从桌面收起（仅留在书页）", lambda: book.stow_from_desktop(note))
            else:
                menu.addAction("恢复到桌面" if note.archived else "撕出贴到桌面", lambda: book.take_out(note))
            menu.addAction("移到" + other.label, lambda: book.place_card(note, other))
            if len(book.notes.spreads) > 1:
                book.populate_spread_menu(menu.addMenu("移到其他页"), note)
            menu.addSeparator()
            menu.addAction("插入 / 切换待办行", self._toggle_todo_line)
            wrap_action = menu.addAction("正文绕开此便签")
            wrap_action.setCheckable(True)
            wrap_action.setChecked(note.wrap_text)
            wrap_action.triggered.connect(lambda checked: self._set_wrap_text(checked))
            note.populate_color_menu(menu.addMenu("纸张颜色"))
            note.populate_media_menu(menu.addMenu("附件"), self)
            menu.addSeparator()
            menu.addAction("取消完成" if note.completed else "标为完成", lambda: book.toggle_completed(note))
            menu.addAction("取消归档" if note.archived else "收纳归档", lambda: book.toggle_archived(note))
            menu.addAction("移到纸篓", lambda: book.notes.move_to_trash(note, self))
        menu.addAction("永久删除（烧毁）…", lambda: book.notes.delete_note(note, self))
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

    def _move_drag(self, point: QPoint) -> None:
        if not self.dragging:
            if (point - self.grab_point).manhattanLength() < QApplication.startDragDistance():
                return
            self.dragging = True
            self.handle.setCursor(Qt.ClosedHandCursor)
        book = self.sheet.book
        target = book.sheet_at(point)
        book.highlight_sheet(target)
        if target is self.sheet:
            if self.ghost:
                self.ghost.hide()
            pos = target.position_at(point, self.anchor, self.note, allow_expand=True)
            self.move(pos)
            target.expand_for_rect(QRect(pos, self.size()))
        else:
            if self.ghost is None:
                self.ghost = QLabel(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
                self.ghost.setAttribute(Qt.WA_ShowWithoutActivating)
                self.ghost.setPixmap(self.grab())
                self.ghost.resize(self.size())
            self.ghost.move(point - self.anchor)
            self.ghost.show()

    def _finish_drag(self, point: QPoint) -> None:
        dragging = self.dragging
        self.cancel_drag()
        if not dragging:
            return
        book = self.sheet.book
        target = book.sheet_at(point)
        if target:
            book.place_card(self.note, target, target.position_at(point, self.anchor, self.note, allow_expand=True))
        elif not book.frameGeometry().contains(point):
            book.take_out(self.note, point)

    def cancel_drag(self) -> None:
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
        self.viewport().setObjectName("PaperViewport")
        self.canvas = QWidget()
        self.canvas.setObjectName("NoteSheet")
        self.note_extent = QSize(0, 0)
        self.cards: dict[StickyNoteWindow, PaperNote] = {}
        self.writing = PageWriting(book.notes.page_text[side], label, self.canvas)
        self.writing.set_paper_style(book.notes.active_spread_meta.paper_style)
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

    def _save_writing(self) -> None:
        self.book.notes.set_page_text(self.side, self.writing.toPlainText())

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
        self.writing.show_document(document)

    def sync_external_text(self, index: int, text: str) -> None:
        doc = self.documents.get(index)
        if doc is not None and doc.toPlainText() != text:
            cursor = QPlainTextEdit_replace_helper(doc, text)
            _ = cursor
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
