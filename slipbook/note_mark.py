from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygon, QPolygonF, QRegion
from PySide6.QtWidgets import QAbstractButton, QWidget

if TYPE_CHECKING:
    from .sticky_notes import StickyNoteWindow


FOLD_SIZE = 24


class MarkCorner(QAbstractButton):
    def __init__(self, note: StickyNoteWindow, paper: QWidget) -> None:
        super().__init__(paper)
        self.note = note
        self.paper = paper
        self.setFixedSize(FOLD_SIZE + 5, FOLD_SIZE + 5)
        self.setCheckable(True)
        self.setChecked(note.marked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("便签标记")
        self.toggled.connect(self._mark_changed)
        self.clicked.connect(note.set_marked)
        note.marked_changed.connect(self.setChecked)
        note.color_changed.connect(self.update)
        paper.installEventFilter(self)
        self._mark_changed(note.marked)

    def _mark_changed(self, marked: bool) -> None:
        self.setToolTip("展开折角" if marked else "折起这张便签的左下角")
        self._fit_paper()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if event.type() == QEvent.Resize and watched is self.paper:
            self._fit_paper()
        return super().eventFilter(watched, event)

    def _fit_paper(self) -> None:
        width, height = self.paper.width(), self.paper.height()
        self.move(0, height - self.height())
        self.raise_()
        if self.isChecked():
            outline = QPolygon([QPoint(0, 0), QPoint(width, 0), QPoint(width, height),
                                QPoint(FOLD_SIZE, height), QPoint(0, height - FOLD_SIZE)])
            self.paper.setMask(QRegion(outline))
        elif not self.paper.mask().isEmpty():
            self.paper.clearMask()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        _, header, border = self.note.paper_colors
        marked = self.isChecked()
        focused = self.isEnabled() and self.hasFocus()
        active = self.isEnabled() and (self.underMouse() or focused)
        outline = QColor("#8c5d28") if marked or active else QColor(border).darker(117)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(outline.darker(120), 1.6) if focused else QPen(outline, 1))
            if marked:
                crease = self.height() - FOLD_SIZE
                flap = QPolygonF([QPointF(0, crease), QPointF(FOLD_SIZE, crease), QPointF(FOLD_SIZE, self.height())])
                shade = QLinearGradient(FOLD_SIZE, crease, FOLD_SIZE / 2, crease + FOLD_SIZE / 2)
                shade.setColorAt(0, QColor("#fff2d3"))
                shade.setColorAt(1, QColor("#dfae72"))
                painter.setBrush(shade)
                painter.drawPolygon(flap)
            else:
                size = 13 if active else 10
                bottom = self.height() - 2
                painter.setBrush(QColor(header))
                painter.drawPolygon(QPolygonF([QPointF(1, bottom - size), QPointF(1 + size, bottom), QPointF(1, bottom)]))
