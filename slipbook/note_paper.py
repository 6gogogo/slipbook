from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPolygon, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextDocumentLayout,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .note_body import NoteBody
from .note_mark import MarkCorner
from .note_media import NoteMedia
from .note_writing import PageWriting

if TYPE_CHECKING:
    from .note_book import NoteBook
    from .sticky_notes import StickyNoteWindow


CARD_SIZE = QSize(172, 142)
MIN_CARD_SIZE = QSize(156, 124)
MAX_CARD_SIZE = QSize(540, 500)
MARGIN = 9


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
        self.paper_colors: tuple[str, str, str] | None = None
        self.resize_grip = QToolButton(self)
        self.mark_corner = MarkCorner(note, self)
        self.setObjectName("PaperNote")
        self.setMinimumSize(MIN_CARD_SIZE)
        self.setMaximumSize(MAX_CARD_SIZE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 6, 8, self.mark_corner.height())
        layout.setSpacing(4)
        header = QHBoxLayout()
        header.setSpacing(2)
        self.handle = QToolButton()
        self.handle.setObjectName("PaperHandle")
        self.handle.setText("⠿")
        self.handle.setAccessibleName("拖动便签把手")
        self.handle.setToolTip("按住把手拖动，可移到另一页或桌面")
        self.handle.setFixedSize(20, 23)
        self.handle.setCursor(Qt.OpenHandCursor)
        self.handle.installEventFilter(self)
        header.addWidget(self.handle)
        self.title = QLineEdit(note.custom_title)
        self.title.setObjectName("PaperTitle")
        self.title.setMaxLength(60)
        self.title.setPlaceholderText("便签标题")
        self.title.setAccessibleName("便签标题")
        self.title.textEdited.connect(note.set_title)
        self.title.editingFinished.connect(lambda: self._sync_title(note.custom_title, trim=True))
        note.title_changed.connect(self._sync_title)
        header.addWidget(self.title, 1)
        self.menu_button = QToolButton()
        self.menu_button.setText("⋯")
        self.menu_button.setFixedSize(20, 23)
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

    def refresh(self) -> None:
        self.setAccessibleName(self.note.display_title())
        self.title.setReadOnly(self.note.trashed)
        self.editor.setReadOnly(self.note.trashed)
        self.handle.setVisible(not self.note.trashed)
        self.resize_grip.setVisible(not self.note.trashed)
        self.mark_corner.setEnabled(not self.note.trashed)
        if self.paper_colors != self.note.paper_colors:
            self.paper_colors = self.note.paper_colors
            paper, header, border = self.paper_colors
            self.setStyleSheet(f"""
                QFrame#PaperNote {{ background: {paper}; border: 1px solid {border};
                    border-bottom-width: 2px; border-radius: 5px; }}
                QToolButton {{ border: 0; background: transparent; color: #594d38; border-radius: 3px; }}
                QToolButton:hover, QToolButton:focus {{ background: {header}; }}
                QToolButton#PaperHandle {{ font: 15px 'Segoe UI Symbol'; }}
                QToolButton#PaperResize {{ font: 10px 'Segoe UI Symbol'; color: #836d46; }}
                QLineEdit#PaperTitle {{ background: transparent; border: 0; padding: 2px 2px;
                    font: bold 13px 'Microsoft YaHei UI'; color: #393121; }}
                QLineEdit#PaperTitle:focus {{ background: {header}; }}
                QTextEdit#PaperBody {{ background: transparent; border: 0;
                    border-top: 1px solid {border}; color: #29251d; font: 13px 'Microsoft YaHei UI';
                    placeholder-text-color: #6f634d; selection-background-color: #74603b; selection-color: white; }}
            """)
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
                painter.setPen(QColor(border))
                painter.setBrush(QColor(header))
                painter.drawPolygon(QPolygon([corner, corner + QPoint(-11, 0), corner + QPoint(0, 11)]))

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.editor.setFocus()
        super().mousePressEvent(event)

    def _sync_title(self, title: str, *, trim: bool = False) -> None:
        current = self.title.text()
        if title != (current if trim else current.strip()):
            self.title.setText(title)

    def _write_body(self) -> None:
        self.note.editor.set_content(*self.editor.content())

    def _sync_body(self) -> None:
        self.editor.set_content(*self.note.editor.content())

    def is_interacting(self) -> bool:
        return self.editor.hasFocus() or self.title.hasFocus() or self.grab_point is not None or self.resize_origin is not None

    def _show_menu(self) -> None:
        book = self.sheet.book
        note = self.note
        menu = QMenu(self)
        if note.trashed:
            menu.addAction("恢复便签", lambda: book.restore_note(note))
        else:
            other = book.other_sheet(self.sheet)
            menu.addAction("恢复到桌面" if note.archived else "打开到桌面", lambda: book.take_out(note))
            menu.addAction("移到" + other.label, lambda: book.place_card(note, other))
            if len(book.notes.spreads) > 1:
                book.populate_spread_menu(menu.addMenu("移到其他页"), note)
            note.populate_color_menu(menu.addMenu("纸张颜色"))
            note.populate_media_menu(menu.addMenu("附件"), self)
            menu.addSeparator()
            menu.addAction("取消完成" if note.completed else "标为完成", lambda: book.toggle_completed(note))
            menu.addAction("取消归档" if note.archived else "归档", lambda: book.toggle_archived(note))
            menu.addAction("移到纸篓", lambda: book.notes.move_to_trash(note, self))
        menu.addAction("永久删除（烧毁）…", lambda: book.notes.delete_note(note, self))
        menu.exec(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        kind = event.type()
        if kind == QEvent.FocusIn:
            self.sheet.book.active_sheet = self.sheet
            self.raise_()
        if watched is self.resize_grip:
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self.resize_origin = event.globalPosition().toPoint(), self.size()
                self.resize_grip.setFocus()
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
            self.move(target.position_at(point, self.anchor, self.note))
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
            book.place_card(self.note, target, target.position_at(point, self.anchor, self.note))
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
        first_document = self.writing.document()
        first_document.setParent(self)
        self.documents = {book.notes.active_spread: first_document}
        self.writing.setGeometry(self.canvas.rect())
        self.writing.lower()
        self.writing.textChanged.connect(self._save_writing)
        self.writing.focused.connect(self._activate_writing)
        self.writing.height_changed.connect(self._fit_canvas)
        self.writing.caret_moved.connect(self._show_caret)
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
            document.setPlainText(self.book.notes.page_text[self.side])
            self.documents[index] = document
        self.writing.show_document(document)

    def _activate_writing(self) -> None:
        self.book.active_sheet = self

    def _show_caret(self, rect: QRect) -> None:
        self.ensureVisible(rect.x(), rect.center().y(), 12, 24)

    def queue_flow(self) -> None:
        self.flow_timer.start()

    def _update_flow(self) -> None:
        self.writing.set_obstacles(tuple(card.geometry() for card in self.cards.values() if not card.isHidden()))

    def _fit_canvas(self) -> None:
        self.canvas.setMinimumSize(self.note_extent.width(), max(self.note_extent.height(), self.writing.height_needed))

    def refresh(self, page: list[StickyNoteWindow], matches: list[StickyNoteWindow]) -> None:
        occupied = [QRect(QPoint(*note.book_position), card_size(note)) for note in page if note.book_position is not None]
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
        for note in matches:
            card = self.cards.get(note)
            if card is None:
                card = self.cards[note] = PaperNote(self, note)
            if not card.dragging:
                card.move(*note.book_position)
            if card.resize_origin is None:
                card.resize(card_size(note))
            card.refresh()
            card.show()
        self.note_extent = QSize(
            max((rect.right() + MARGIN + 1 for rect in occupied), default=0),
            max((rect.bottom() + MARGIN + 1 for rect in occupied), default=0),
        )
        self._fit_canvas()
        self.queue_flow()

    def contains(self, point: QPoint) -> bool:
        viewport = self.viewport()
        return viewport.rect().contains(viewport.mapFromGlobal(point))

    def position_at(self, point: QPoint, offset: QPoint, note: StickyNoteWindow) -> QPoint:
        position = self.canvas.mapFromGlobal(point) - offset
        size = card_size(note)
        return QPoint(
            max(MARGIN, min(position.x(), self.canvas.width() - size.width() - MARGIN)),
            max(MARGIN, min(position.y(), self.canvas.height() - size.height() - MARGIN)),
        )
