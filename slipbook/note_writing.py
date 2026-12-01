from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from PySide6.QtCore import QPoint, QPointF, QRect, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QInputMethodEvent, QPainter, QTextCharFormat, QTextCursor, QTextDocument, QTextLayout, QTextLine, QTextOption
from PySide6.QtWidgets import QApplication, QFrame, QPlainTextEdit


TEXT_MARGIN = 9
NOTE_GAP = 7
MIN_LINE_WIDTH = 38


def open_spaces(width: int, y: int, height: int, obstacles: tuple[QRect, ...]) -> list[tuple[int, int]]:
    right = max(TEXT_MARGIN + 1, width - TEXT_MARGIN)
    blocked = sorted((max(TEXT_MARGIN, rect.left()), min(right, rect.right() + 1)) for rect in obstacles
                     if rect.top() < y + height and rect.bottom() >= y
                     and rect.right() >= TEXT_MARGIN and rect.left() < right)
    left = TEXT_MARGIN
    spaces = []
    for start, end in blocked:
        if start - left >= MIN_LINE_WIDTH:
            spaces.append((left, start - left))
        left = max(left, end)
    if right - left >= min(MIN_LINE_WIDTH, right - TEXT_MARGIN):
        spaces.append((left, right - left))
    return spaces


@dataclass
class Paragraph:
    start: int
    end: int
    layout: QTextLayout
    preedit_at: int = -1
    preedit_length: int = 0

    def visual_position(self, position: int) -> int:
        offset = position - self.start
        return offset + self.preedit_length if self.preedit_at >= 0 and offset > self.preedit_at else offset

    def document_position(self, offset: int) -> int:
        if self.preedit_at >= 0 and offset > self.preedit_at:
            offset = max(self.preedit_at, offset - self.preedit_length)
        return min(self.end, self.start + offset)


@dataclass
class RowPart:
    paragraph: Paragraph
    line: QTextLine

    def position_at(self, x: float) -> int:
        return self.paragraph.document_position(self.line.xToCursor(x))


class PageWriting(QPlainTextEdit):
    # 用原生文档处理输入和撤销，用书页的空闲位置绘制同一份正文。
    height_changed = Signal(int)
    caret_moved = Signal(QRect)
    focused = Signal()

    def __init__(self, text: str, label: str, parent=None) -> None:
        super().__init__(text, parent)
        self.setObjectName("PageWriting")
        self.setAccessibleName(label + "日记正文")
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setAcceptDrops(False)
        self.viewport().setAutoFillBackground(False)
        self.viewport().setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.obstacles: tuple[QRect, ...] = ()
        self.paragraphs: list[Paragraph] = []
        self.parts: list[RowPart] = []
        self.height_needed = 0
        self.preedit = ""
        self.preedit_cursor = 0
        self.mouse_selecting = False
        self.vertical_x: float | None = None
        self.line_affinity: tuple[int, int] | None = None
        self.reflow_timer = QTimer(self, singleShot=True, interval=0)
        self.reflow_timer.timeout.connect(self._reflow)
        self.textChanged.connect(self.request_layout)
        self.selectionChanged.connect(self.viewport().update)
        self.cursorPositionChanged.connect(self._cursor_changed)
        self.request_layout()

    def set_obstacles(self, obstacles: tuple[QRect, ...]) -> None:
        if obstacles != self.obstacles:
            self.obstacles = obstacles
            self.request_layout()

    def show_document(self, document: QTextDocument) -> None:
        self.preedit = ""
        self.vertical_x = None
        with QSignalBlocker(self):
            self.setDocument(document)
        self.request_layout()

    def request_layout(self) -> None:
        self.reflow_timer.start()

    def _reflow(self) -> None:
        self.reflow_timer.stop()
        self.line_affinity = None
        self.paragraphs.clear()
        self.parts.clear()
        font = self.font()
        spacing = ceil(QFontMetricsF(font).lineSpacing()) + 3
        obstacles = tuple(rect.adjusted(-NOTE_GAP, -NOTE_GAP, NOTE_GAP, NOTE_GAP) for rect in self.obstacles)
        width = self.viewport().width()
        y = TEXT_MARGIN
        cursor = self.textCursor()
        block = self.document().firstBlock()
        while block.isValid():
            start = block.position()
            layout = QTextLayout(block.text(), font)
            layout.setCacheEnabled(True)
            options = self.document().defaultTextOption()
            options.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            options.setTextDirection(block.textDirection())
            layout.setTextOption(options)
            para = Paragraph(start, start + block.length() - 1, layout)
            if self.preedit and cursor.block() == block:
                para.preedit_at = cursor.positionInBlock()
                para.preedit_length = len(self.preedit.encode("utf-16-le")) // 2
                layout.setPreeditArea(para.preedit_at, self.preedit)
            self.paragraphs.append(para)
            layout.beginLayout()
            line = layout.createLine()
            while line.isValid():
                spaces = open_spaces(width, y, spacing, obstacles)
                if block.textDirection() == Qt.RightToLeft:
                    spaces.reverse()
                for x, available in spaces:
                    line.setLineWidth(available)
                    line.setPosition(QPointF(x, y))
                    self.parts.append(RowPart(para, line))
                    line = layout.createLine()
                    if not line.isValid():
                        break
                y += spacing
            layout.endLayout()
            block = block.next()
        needed = y + TEXT_MARGIN
        if needed != self.height_needed:
            self.height_needed = needed
            self.height_changed.emit(needed)
        self._cursor_changed()

    def _caret(self) -> tuple[QTextLine, int] | None:
        cursor = self.textCursor()
        number = cursor.blockNumber()
        if not 0 <= number < len(self.paragraphs):
            return None
        para = self.paragraphs[number]
        position = para.visual_position(cursor.position())
        if para.preedit_at == cursor.positionInBlock():
            position = para.preedit_at + self.preedit_cursor
        if not self.preedit and self.line_affinity and self.line_affinity[0] == cursor.position():
            line = para.layout.lineAt(self.line_affinity[1])
        else:
            line = para.layout.lineForTextPosition(position)
        return (line, position) if line.isValid() else None

    def cursorRect(self, cursor=None) -> QRect:  # type: ignore[override]
        caret = self._caret()
        if caret:
            line, position = caret
            return QRect(round(line.cursorToX(position)[0]), round(line.y()), 1, ceil(line.height()))
        return QRect(TEXT_MARGIN, TEXT_MARGIN, 1, self.fontMetrics().height())

    def _cursor_changed(self) -> None:
        self.viewport().update()
        if self.hasFocus():
            self.caret_moved.emit(self.cursorRect())
            QApplication.inputMethod().update(Qt.ImCursorRectangle)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        cursor = self.textCursor()
        selection = (cursor.selectionStart(), cursor.selectionEnd())
        visible = event.rect()
        with QPainter(self.viewport()) as painter:
            painter.setPen(QColor("#342b20"))
            for para in self.paragraphs:
                if not para.layout.boundingRect().intersects(visible):
                    continue
                formats = []
                start = para.visual_position(max(para.start, selection[0]))
                end = para.visual_position(min(para.end, selection[1]))
                if end > start:
                    color = QTextCharFormat()
                    color.setBackground(QColor("#795f3e"))
                    color.setForeground(QColor("#ffffff"))
                    formats.append(self._format_range(start, end - start, color))
                if para.preedit_length:
                    style = QTextCharFormat()
                    style.setFontUnderline(True)
                    formats.append(self._format_range(para.preedit_at, para.preedit_length, style))
                para.layout.draw(painter, QPointF(), formats)
            if self.hasFocus():
                caret = self.cursorRect()
                painter.fillRect(caret, QColor("#342b20"))
            elif self.document().isEmpty() and self.parts:
                line = self.parts[0].line
                painter.save()
                painter.setClipRect(line.rect())
                painter.setFont(self.font())
                painter.setPen(QColor("#75664f"))
                hint = painter.fontMetrics().elidedText("在书页上写日记…", Qt.ElideRight, round(line.width()))
                painter.drawText(line.position() + QPointF(0, line.ascent()), hint)
                painter.restore()

    @staticmethod
    def _format_range(start: int, length: int, style: QTextCharFormat) -> QTextLayout.FormatRange:
        result = QTextLayout.FormatRange()
        result.start = start
        result.length = length
        result.format = style
        return result

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.request_layout()

    def focusInEvent(self, event) -> None:  # type: ignore[override]
        super().focusInEvent(event)
        self.focused.emit()
        self._cursor_changed()

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        super().focusOutEvent(event)
        self.mouse_selecting = False
        self.viewport().update()

    def inputMethodEvent(self, event) -> None:  # type: ignore[override]
        self.preedit = event.preeditString()
        self.preedit_cursor = len(self.preedit.encode("utf-16-le")) // 2
        for attribute in event.attributes():
            if attribute.type == QInputMethodEvent.Cursor:
                self.preedit_cursor = attribute.start
        super().inputMethodEvent(event)
        self.request_layout()

    def inputMethodQuery(self, query):  # type: ignore[override]
        if query == Qt.ImCursorRectangle:
            rect = self.cursorRect()
            return rect.translated(self.viewport().mapTo(self, QPoint()))
        return super().inputMethodQuery(query)

    @staticmethod
    def _horizontal_distance(line: QTextLine, x: float) -> float:
        return max(0, line.x() - x, x - line.x() - line.width())

    def _part_at(self, point: QPoint) -> RowPart | None:
        if self.reflow_timer.isActive():
            self._reflow()
        return min(self.parts, key=lambda item: (
            max(0, item.line.y() - point.y(), point.y() - item.line.y() - item.line.height()),
            self._horizontal_distance(item.line, point.x()),
        ), default=None)

    def _set_visual_cursor(self, cursor: QTextCursor, position: int, line: QTextLine | None, keep: bool) -> None:
        self.line_affinity = (position, line.lineNumber()) if line else None
        old_position = cursor.position()
        cursor.setPosition(position, QTextCursor.KeepAnchor if keep else QTextCursor.MoveAnchor)
        self.setTextCursor(cursor)
        if old_position == position:
            self._cursor_changed()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() not in (Qt.LeftButton, Qt.RightButton):
            super().mousePressEvent(event)
            return
        self.setFocus()
        part = self._part_at(event.position().toPoint())
        position = part.position_at(event.position().x()) if part else 0
        cursor = self.textCursor()
        self.mouse_selecting = event.button() == Qt.LeftButton
        self.vertical_x = None
        if self.mouse_selecting or not cursor.selectionStart() <= position < cursor.selectionEnd():
            keep = self.mouse_selecting and bool(event.modifiers() & Qt.ShiftModifier)
            self._set_visual_cursor(cursor, position, part.line if part else None, keep)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self.mouse_selecting and event.buttons() & Qt.LeftButton:
            part = self._part_at(event.position().toPoint())
            if part:
                self._set_visual_cursor(self.textCursor(), part.position_at(event.position().x()), part.line, True)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self.mouse_selecting:
            self.mouse_selecting = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.setFocus()
            cursor = self.textCursor()
            part = self._part_at(event.position().toPoint())
            self.line_affinity = None
            cursor.setPosition(part.position_at(event.position().x()) if part else 0)
            cursor.select(QTextCursor.WordUnderCursor)
            self.setTextCursor(cursor)
            self.mouse_selecting = False
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        key = event.key()
        visual_keys = (Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown)
        if key in visual_keys and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            if self.reflow_timer.isActive():
                self._reflow()
            if self._move_visually(key, bool(event.modifiers() & Qt.ShiftModifier)):
                event.accept()
                return
        self.vertical_x = None
        self.line_affinity = None
        super().keyPressEvent(event)

    def _move_visually(self, key: int, keep: bool) -> bool:
        caret = self._caret()
        if not caret or self.preedit:
            return False
        line, visual = caret
        cursor = self.textCursor()
        if key in (Qt.Key_Home, Qt.Key_End):
            self.vertical_x = None
            offset = line.textStart() + (line.textLength() if key == Qt.Key_End else 0)
            position = self.paragraphs[cursor.blockNumber()].document_position(offset)
        else:
            if self.vertical_x is None:
                self.vertical_x = line.cursorToX(visual)[0]
            step = -1 if key in (Qt.Key_Up, Qt.Key_PageUp) else 1
            options = [part for part in self.parts if (part.line.y() - line.y()) * step > 0]
            if not options:
                return False
            shift = 0
            if key in (Qt.Key_PageUp, Qt.Key_PageDown):
                shift = step * max(line.height(), self.visibleRegion().boundingRect().height() - line.height())
            target_y = line.y() + shift
            part = min(options, key=lambda item: (
                abs(item.line.y() - target_y), self._horizontal_distance(item.line, self.vertical_x),
            ))
            position = part.position_at(self.vertical_x)
            line = part.line
        self._set_visual_cursor(cursor, position, line, keep)
        return True

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()
