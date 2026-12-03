from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QInputMethodEvent,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextLayout,
    QTextLine,
    QTextOption,
)
from PySide6.QtWidgets import QApplication, QFrame, QMenu, QPlainTextEdit, QToolTip

from .comments import CommentStore, CommentThread
from .todos import TODO_DONE, TODO_OPEN, line_todo_box_column, normalize_shorthand_line

TEXT_MARGIN = 12
NOTE_GAP = 8
MIN_LINE_WIDTH = 38
BOOK_MIN_FLOW_WIDTH = 86


def open_spaces(
    width: int,
    y: int,
    height: int,
    obstacles: tuple[QRect, ...],
    min_width: int = MIN_LINE_WIDTH,
) -> list[tuple[int, int]]:
    margin = 9 if min_width == MIN_LINE_WIDTH else TEXT_MARGIN
    right = max(margin + 1, width - margin)
    blocked = sorted(
        (max(margin, rect.left()), min(right, rect.right() + 1))
        for rect in obstacles
        if rect.top() < y + height
        and rect.bottom() >= y
        and rect.right() >= margin
        and rect.left() < right
    )
    left = margin
    spaces = []
    for start, end in blocked:
        if start - left >= min_width:
            spaces.append((left, start - left))
        left = max(left, end)
    if right - left >= min(min_width, right - margin):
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
    """用原生文档处理输入和撤销，用书页的空闲位置绕排绘制同一份正文（支持纸纹与行内待办）."""

    height_changed = Signal(int)
    caret_moved = Signal(QRect)
    selection_dragged = Signal(QPoint)
    focused = Signal()
    comment_requested = Signal(str, QPoint, str)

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
        self.viewport().setMouseTracking(True)
        self.obstacles: tuple[QRect, ...] = ()
        self.paper_style: str = "lined"
        self._ink_color = QColor("#1E293B")
        self._muted_ink = QColor("#64748B")
        self._subtle_ink = QColor("#94A3B8")
        self._rule_color = QColor(203, 213, 225, 135)
        self._grid_color = QColor(148, 163, 184, 135)
        self._todo_open_color = QColor("#2563EB")
        self._todo_done_color = QColor("#10B981")
        self._accent_color = QColor("#2563EB")
        self._snap_x: list[int] = []
        self._snap_y: list[int] = []
        self._comment_store: CommentStore | None = None
        self._comment_target_id: str = ""
        self._quote_badges: list[tuple[QRectF, CommentThread]] = []
        self.paragraphs: list[Paragraph] = []
        self.parts: list[RowPart] = []
        self.height_needed = 0
        self.preedit = ""
        self.preedit_cursor = 0
        self.mouse_selecting = False
        self.vertical_x: float | None = None
        self.line_affinity: tuple[int, int] | None = None
        self.caret_visible = True
        self._normalizing = False
        self._flash_block: int = -1

        self.blink_timer = QTimer(self, interval=530)
        self.blink_timer.timeout.connect(self._toggle_caret_blink)
        self.reflow_timer = QTimer(self, singleShot=True, interval=0)
        self.reflow_timer.timeout.connect(self._reflow)
        self.textChanged.connect(self._on_text_changed)
        self.selectionChanged.connect(self.viewport().update)
        self.cursorPositionChanged.connect(self._cursor_changed)
        self.request_layout()

    def set_paper_style(self, style: str) -> None:
        if style != self.paper_style:
            self.paper_style = style
            self.viewport().update()

    def set_snap_guides(self, xs: list[int], ys: list[int]) -> None:
        if xs != self._snap_x or ys != self._snap_y:
            self._snap_x = xs
            self._snap_y = ys
            self.viewport().update()

    def bind_comments(self, store: CommentStore, target_id: str) -> None:
        self._comment_store = store
        self._comment_target_id = target_id
        self.viewport().update()

    def _quote_spans(self) -> list[tuple[int, int, CommentThread]]:
        if self._comment_store is None or not self._comment_target_id:
            return []
        return self._comment_store.quote_spans_in_text(
            self.toPlainText(),
            target_kind="diary_quote",
            target_id=self._comment_target_id,
        )

    def _quote_thread_at_doc_pos(self, doc_pos: int) -> CommentThread | None:
        for start, end, th in self._quote_spans():
            if start <= doc_pos <= end:
                return th
        return None

    def _badge_thread_at_point(self, pt: QPoint) -> CommentThread | None:
        ptf = QPointF(pt)
        for rect, th in self._quote_badges:
            if rect.adjusted(-3, -3, 3, 3).contains(ptf):
                return th
        return None

    def request_selection_or_line_comment(self) -> None:
        cursor = self.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n").strip()
        global_pt = self.viewport().mapToGlobal(self.cursorRect().bottomLeft())
        if selected:
            self.comment_requested.emit(selected, global_pt, "")
            return
        existing = self._quote_thread_at_doc_pos(cursor.position())
        if existing is not None:
            self.comment_requested.emit(existing.quote, global_pt, existing.thread_id)
            return
        line = cursor.block().text().lstrip("☐☑ ").strip()
        self.comment_requested.emit(line, global_pt, "")

    def apply_theme(self, theme) -> None:
        self._ink_color = QColor(theme.ink)
        self._muted_ink = QColor(theme.muted_ink)
        self._subtle_ink = QColor(theme.subtle_ink)
        self._rule_color = QColor(*theme.rule_rgba)
        self._grid_color = QColor(*theme.grid_rgba)
        self._todo_open_color = QColor(theme.todo_open_fg)
        self._todo_done_color = QColor(theme.todo_done_fg)
        self._accent_color = QColor(theme.accent)
        self.viewport().update()

    def set_obstacles(self, obstacles: tuple[QRect, ...]) -> None:
        if obstacles != self.obstacles:
            self.obstacles = obstacles
            self.request_layout()

    def show_document(self, document: QTextDocument) -> None:
        self.preedit = ""
        self.vertical_x = None
        self._flash_block = -1
        with QSignalBlocker(self):
            self.setDocument(document)
        self.request_layout()

    def _on_text_changed(self) -> None:
        if not self._normalizing:
            self._maybe_convert_shorthand()
        self.request_layout()

    def _maybe_convert_shorthand(self) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            return
        block = cursor.block()
        line = block.text()
        converted = normalize_shorthand_line(line)
        if converted is None:
            return
        new_line, delta = converted
        col = cursor.positionInBlock()
        self._normalizing = True
        try:
            edit = QTextCursor(block)
            edit.beginEditBlock()
            edit.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            edit.insertText(new_line)
            edit.endEditBlock()
            restored = QTextCursor(block)
            restored.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, max(0, min(len(new_line), col + delta)))
            self.setTextCursor(restored)
        finally:
            self._normalizing = False

    def toggle_current_line_todo(self) -> None:
        cursor = self.textCursor()
        doc = self.document()
        start_block = doc.findBlock(cursor.selectionStart())
        end_block = doc.findBlock(cursor.selectionEnd())
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        block = start_block
        while block.isValid():
            line = block.text()
            info = line_todo_box_column(line)
            block_cursor = QTextCursor(block)
            if info is not None:
                col, _ = info
                block_cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, col)
                remove_len = 2 if col + 1 < len(line) and line[col + 1] == " " else 1
                block_cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, remove_len)
                block_cursor.removeSelectedText()
            else:
                indent_len = len(line) - len(line.lstrip(" \t"))
                block_cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, indent_len)
                block_cursor.insertText(f"{TODO_OPEN} ")
            if block == end_block:
                break
            block = block.next()
        edit.endEditBlock()
        self.setFocus()

    def flash_line(self, line_index: int) -> None:
        block = self.document().findBlockByNumber(max(0, line_index))
        if not block.isValid():
            return
        if self.reflow_timer.isActive():
            self._reflow()
        cursor = QTextCursor(block)
        self.setTextCursor(cursor)
        self._flash_block = block.blockNumber()
        self.viewport().update()
        self.caret_moved.emit(self.cursorRect())

        def clear_flash() -> None:
            self._flash_block = -1
            self.viewport().update()

        QTimer.singleShot(1000, self, clear_flash)

    def _toggle_caret_blink(self) -> None:
        if not self.hasFocus():
            return
        self.caret_visible = not self.caret_visible
        self.viewport().update(self.cursorRect().adjusted(-3, -3, 5, 3))

    def _reset_caret_blink(self) -> None:
        self.caret_visible = True
        if self.hasFocus():
            self.blink_timer.start()

    def request_layout(self) -> None:
        self.reflow_timer.start()

    def _line_spacing(self) -> int:
        return ceil(QFontMetricsF(self.font()).lineSpacing()) + 5

    def _reflow(self) -> None:
        self.reflow_timer.stop()
        self.line_affinity = None
        self.paragraphs.clear()
        self.parts.clear()
        font = self.font()
        spacing = self._line_spacing()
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
                spaces = open_spaces(width, y, spacing, obstacles, min_width=BOOK_MIN_FLOW_WIDTH)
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
        needed = y + TEXT_MARGIN + spacing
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
            return QRect(round(line.cursorToX(position)[0]), round(line.y()), 2, ceil(line.height()))
        return QRect(TEXT_MARGIN, TEXT_MARGIN, 2, self.fontMetrics().height())

    def _cursor_changed(self) -> None:
        self._reset_caret_blink()
        self.viewport().update()
        if self.hasFocus():
            self.caret_moved.emit(self.cursorRect())
            QApplication.inputMethod().update(Qt.ImCursorRectangle)

    def _paint_paper_background(self, painter: QPainter, visible: QRect) -> None:
        if self.paper_style == "plain":
            return
        width = self.viewport().width()
        left = TEXT_MARGIN - 2
        right = max(left + 1, width - TEXT_MARGIN + 2)
        if self.paper_style == "lined":
            spacing = self._line_spacing()
            baseline_offset = ceil(QFontMetricsF(self.font()).ascent()) + 4
            first_k = max(0, (visible.top() - TEXT_MARGIN - baseline_offset) // spacing)
            y = TEXT_MARGIN + baseline_offset + first_k * spacing
            pen = QPen(self._rule_color, 1.0)
            painter.setPen(pen)
            while y <= visible.bottom() + spacing:
                painter.drawLine(left, y, right, y)
                y += spacing
        elif self.paper_style == "grid":
            step = 20
            start_x = max(left, (visible.left() // step) * step + 12)
            start_y = max(TEXT_MARGIN, (visible.top() // step) * step + 12)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self._grid_color)
            y = start_y
            while y <= visible.bottom() + step:
                x = start_x
                while x <= min(right, visible.right() + step):
                    painter.drawEllipse(QPointF(x, y), 1.05, 1.05)
                    x += step
                y += step

        if self._snap_x or self._snap_y:
            guide_c = QColor(self._accent_color)
            guide_c.setAlpha(155)
            painter.setPen(QPen(guide_c, 1.0, Qt.DashLine))
            for gx in self._snap_x:
                painter.drawLine(gx, visible.top(), gx, visible.bottom())
            for gy in self._snap_y:
                painter.drawLine(visible.left(), gy, visible.right(), gy)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        cursor = self.textCursor()
        selection = (cursor.selectionStart(), cursor.selectionEnd())
        visible = event.rect()
        quote_spans = self._quote_spans()
        self._quote_badges = []

        with QPainter(self.viewport()) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            self._paint_paper_background(painter, visible)
            painter.setPen(self._ink_color)
            for block_idx, para in enumerate(self.paragraphs):
                bounds = para.layout.boundingRect()
                if not bounds.intersects(visible):
                    continue
                if block_idx == self._flash_block:
                    flash_c = QColor(self._accent_color)
                    flash_c.setAlpha(48)
                    painter.fillRect(bounds.adjusted(-3, -1, 3, 2), flash_c)
                formats = []
                block_text = para.layout.text()

                # Inline quote comment highlights + end-of-quote clickable 💬 badge
                for q_start, q_end, q_thread in quote_spans:
                    ov_start = max(para.start, q_start)
                    ov_end = min(para.end, q_end)
                    if ov_end > ov_start:
                        vis_qs = para.visual_position(ov_start)
                        vis_qe = para.visual_position(ov_end)
                        q_fmt = QTextCharFormat()
                        q_fmt.setBackground(QColor(245, 158, 11, 52))
                        q_fmt.setFontUnderline(True)
                        q_fmt.setUnderlineColor(QColor("#D97706"))
                        formats.append(self._format_range(vis_qs, vis_qe - vis_qs, q_fmt))
                        if q_end <= para.end:
                            end_line = para.layout.lineForTextPosition(max(0, vis_qe - 1))
                            if end_line.isValid():
                                bx = min(float(self.viewport().width() - 34), end_line.cursorToX(vis_qe)[0] + 3)
                                by = end_line.y() + max(0.0, (end_line.height() - 16.0) / 2.0)
                                badge_rect = QRectF(bx, by, 30.0, 16.0)
                                self._quote_badges.append((badge_rect, q_thread))

                todo_info = line_todo_box_column(block_text)
                if todo_info is not None:
                    col, is_done = todo_info
                    vis_col = para.visual_position(para.start + col)
                    box_fmt = QTextCharFormat()
                    box_fmt.setForeground(self._todo_done_color if is_done else self._todo_open_color)
                    formats.append(self._format_range(vis_col, 1, box_fmt))
                    if is_done and len(block_text) > col + 1:
                        done_fmt = QTextCharFormat()
                        done_fmt.setForeground(self._muted_ink)
                        done_fmt.setFontStrikeOut(True)
                        formats.append(self._format_range(vis_col + 1, len(block_text) - col - 1, done_fmt))

                start = para.visual_position(max(para.start, selection[0]))
                end = para.visual_position(min(para.end, selection[1]))
                if end > start:
                    color = QTextCharFormat()
                    color.setBackground(self._accent_color)
                    color.setForeground(QColor("#FFFFFF"))
                    formats.append(self._format_range(start, end - start, color))
                if para.preedit_length:
                    style = QTextCharFormat()
                    style.setFontUnderline(True)
                    formats.append(self._format_range(para.preedit_at, para.preedit_length, style))
                para.layout.draw(painter, QPointF(), formats)

            # Draw inline clickable 💬N badges next to annotated sentences
            if self._quote_badges:
                badge_font = QFont("Microsoft YaHei UI", 8)
                badge_font.setBold(True)
                painter.setFont(badge_font)
                for b_rect, q_th in self._quote_badges:
                    painter.setPen(QPen(QColor(217, 119, 6, 165), 1))
                    painter.setBrush(QColor(254, 243, 199, 235))
                    painter.drawRoundedRect(b_rect, 7, 7)
                    painter.setPen(QColor("#B45309"))
                    painter.drawText(b_rect.toRect(), Qt.AlignCenter, f"💬{len(q_th.items)}")

            if self.hasFocus() and self.caret_visible:
                caret = self.cursorRect()
                painter.fillRect(caret, self._accent_color)
            elif self.document().isEmpty() and self.parts:
                line = self.parts[0].line
                painter.save()
                painter.setClipRect(line.rect())
                painter.setFont(self.font())
                painter.setPen(self._subtle_ink)
                hint = painter.fontMetrics().elidedText(
                    "点击书页直接写日记（输入 [] 空格建待办，选中文字右键可加批注）…",
                    Qt.ElideRight,
                    round(line.width()),
                )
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
        self._reset_caret_blink()
        self.focused.emit()
        self._cursor_changed()

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        super().focusOutEvent(event)
        self.blink_timer.stop()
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
        return min(
            self.parts,
            key=lambda item: (
                max(0, item.line.y() - point.y(), point.y() - item.line.y() - item.line.height()),
                self._horizontal_distance(item.line, point.x()),
            ),
            default=None,
        )

    def _todo_hit_at(self, point: QPoint) -> tuple[int, bool] | None:
        if self.reflow_timer.isActive():
            self._reflow()
        for part in self.parts:
            line = part.line
            if not (line.y() - 2 <= point.y() <= line.y() + line.height() + 2):
                continue
            para = part.paragraph
            block = self.document().findBlock(para.start)
            if not block.isValid():
                continue
            info = line_todo_box_column(block.text())
            if info is None:
                continue
            col, is_done = info
            vis_col = para.visual_position(para.start + col)
            if not (line.textStart() <= vis_col < line.textStart() + max(1, line.textLength())):
                continue
            x0 = line.cursorToX(vis_col)[0]
            x1 = line.cursorToX(vis_col + 1)[0]
            left, right = min(x0, x1) - 4, max(x0, x1) + 6
            if left <= point.x() <= right:
                return para.start + col, is_done
        return None

    def _set_visual_cursor(self, cursor: QTextCursor, position: int, line: QTextLine | None, keep: bool) -> None:
        self.line_affinity = (position, line.lineNumber()) if line else None
        old_position = cursor.position()
        cursor.setPosition(position, QTextCursor.KeepAnchor if keep else QTextCursor.MoveAnchor)
        self.setTextCursor(cursor)
        if old_position == position:
            self._cursor_changed()

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        menu: QMenu = self.createStandardContextMenu()
        first_act = menu.actions()[0] if menu.actions() else None
        pt = event.pos()
        global_pt = event.globalPos()
        part = self._part_at(pt)
        doc_pos = part.position_at(float(pt.x())) if part else 0
        hit_thread = self._badge_thread_at_point(pt) or self._quote_thread_at_doc_pos(doc_pos)
        selected = self.textCursor().selectedText().replace("\u2029", "\n").strip()

        custom_actions = []
        if hit_thread is not None:
            act_open = menu.addAction(f"💬 查看 / 追加批注（{len(hit_thread.items)} 条）…")
            act_open.triggered.connect(
                lambda _=False, th=hit_thread, gp=global_pt: self.comment_requested.emit(th.quote, gp, th.thread_id)
            )
            custom_actions.append(act_open)
        if selected:
            short = selected[:16] + ("…" if len(selected) > 16 else "")
            act_sel = menu.addAction(f"💬 批注选中正文「{short}」…")
            act_sel.triggered.connect(
                lambda _=False, q=selected, gp=global_pt: self.comment_requested.emit(q, gp, "")
            )
            custom_actions.append(act_sel)
        else:
            line_txt = self.textCursor().block().text().lstrip("☐☑ ").strip()
            if line_txt:
                short_ln = line_txt[:16] + ("…" if len(line_txt) > 16 else "")
                act_ln = menu.addAction(f"💬 批注当前行「{short_ln}」…")
                act_ln.triggered.connect(
                    lambda _=False, q=line_txt, gp=global_pt: self.comment_requested.emit(q, gp, "")
                )
                custom_actions.append(act_ln)
            act_page = menu.addAction("💬 添加本页批注 / 更新…")
            act_page.triggered.connect(lambda _=False, gp=global_pt: self.comment_requested.emit("", gp, ""))
            custom_actions.append(act_page)

        if first_act is not None and custom_actions:
            for act in custom_actions:
                menu.removeAction(act)
                menu.insertAction(first_act, act)
            menu.insertSeparator(first_act)
        menu.exec(global_pt)
        menu.deleteLater()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() not in (Qt.LeftButton, Qt.RightButton):
            super().mousePressEvent(event)
            return
        pt = event.position().toPoint()
        if event.button() == Qt.LeftButton:
            badge_th = self._badge_thread_at_point(pt)
            if badge_th is not None:
                self.comment_requested.emit(
                    badge_th.quote,
                    self.viewport().mapToGlobal(pt),
                    badge_th.thread_id,
                )
                event.accept()
                return
            if event.modifiers() & Qt.ControlModifier:
                part_probe = self._part_at(pt)
                if part_probe is not None:
                    q_th = self._quote_thread_at_doc_pos(part_probe.position_at(event.position().x()))
                    if q_th is not None:
                        self.comment_requested.emit(
                            q_th.quote,
                            self.viewport().mapToGlobal(pt),
                            q_th.thread_id,
                        )
                        event.accept()
                        return
            if not self.isReadOnly():
                hit = self._todo_hit_at(pt)
                if hit is not None:
                    doc_pos, is_done = hit
                    edit = QTextCursor(self.document())
                    edit.beginEditBlock()
                    edit.setPosition(doc_pos)
                    edit.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
                    edit.insertText(TODO_OPEN if is_done else TODO_DONE)
                    edit.endEditBlock()
                    event.accept()
                    return
        self.setFocus()
        part = self._part_at(pt)
        position = part.position_at(event.position().x()) if part else 0
        cursor = self.textCursor()
        self.mouse_selecting = event.button() == Qt.LeftButton
        self.vertical_x = None
        if self.mouse_selecting or not cursor.selectionStart() <= position < cursor.selectionEnd():
            keep = self.mouse_selecting and bool(event.modifiers() & Qt.ShiftModifier)
            self._set_visual_cursor(cursor, position, part.line if part else None, keep)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        pt = event.position().toPoint()
        if self.mouse_selecting and event.buttons() & Qt.LeftButton:
            part = self._part_at(pt)
            if part:
                self._set_visual_cursor(self.textCursor(), part.position_at(event.position().x()), part.line, True)
            self.selection_dragged.emit(pt)
            event.accept()
            return
        if not (event.buttons() & Qt.LeftButton):
            hit = self._todo_hit_at(pt)
            badge_th = self._badge_thread_at_point(pt)
            part_probe = self._part_at(pt)
            q_th = badge_th or (
                self._quote_thread_at_doc_pos(part_probe.position_at(event.position().x()))
                if part_probe
                else None
            )
            if hit or badge_th or (q_th and (event.modifiers() & Qt.ControlModifier)):
                self.viewport().setCursor(Qt.PointingHandCursor)
            else:
                self.viewport().setCursor(Qt.IBeamCursor)
            if q_th and q_th.latest_item:
                tip = f"💬 批注（共 {len(q_th.items)} 条）：{q_th.latest_item.text}\n（点击 💬 角标或右键打开）"
                QToolTip.showText(self.viewport().mapToGlobal(pt), tip, self.viewport())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self.mouse_selecting:
            self.mouse_selecting = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            if self._todo_hit_at(event.position().toPoint()) is not None:
                event.accept()
                return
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
        if (
            key in (Qt.Key_Return, Qt.Key_Enter)
            and not (event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier))
            and not self.textCursor().hasSelection()
        ):
            cursor = self.textCursor()
            block = cursor.block()
            line = block.text()
            info = line_todo_box_column(line)
            if info is not None:
                col, _ = info
                indent = line[:col]
                rest = line[col + 1 :].strip()
                if not rest and cursor.positionInBlock() >= col:
                    edit = QTextCursor(block)
                    edit.beginEditBlock()
                    edit.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                    edit.insertText(indent)
                    edit.endEditBlock()
                    event.accept()
                    return
                if cursor.positionInBlock() > col:
                    cursor.beginEditBlock()
                    cursor.insertText(f"\n{indent}{TODO_OPEN} ")
                    cursor.endEditBlock()
                    self.setTextCursor(cursor)
                    event.accept()
                    return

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
            part = min(
                options,
                key=lambda item: (
                    abs(item.line.y() - target_y),
                    self._horizontal_distance(item.line, self.vertical_x),
                ),
            )
            position = part.position_at(self.vertical_x)
            line = part.line
        self._set_visual_cursor(cursor, position, line, keep)
        return True

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()
