from __future__ import annotations

from math import pi, sin

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget


class NoteDisposal(QWidget):
    def __init__(self, source: QWidget, paper_color: str, *, trash: bool) -> None:
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.paper = source.grab().toImage()
        self.paper_color = QColor(paper_color)
        self.is_trash = trash
        self.progress = 0.0

        origin = QRect(source.mapToGlobal(QPoint()), source.size())
        screen = QApplication.screenAt(origin.center()) or source.screen()
        bounds = screen.availableGeometry()
        side = origin.right() + 55 if origin.right() + 80 <= bounds.right() else origin.left() - 48
        target = QPoint(max(bounds.left() + 25, min(bounds.right() - 25, side)),
                        max(bounds.top() + 30, min(bounds.bottom() - 29, origin.bottom() - 6)))
        area = origin.united(QRect(target - QPoint(20, 28), target + QPoint(20, 22))) if trash else origin
        area = area.adjusted(-32, -45, 32, 24).intersected(bounds)
        self.setGeometry(area)
        self.note_rect = QRectF(origin.translated(-area.topLeft()))
        self.bin_center = QPointF(target - area.topLeft())

        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(670 if trash else 650)
        self.animation.setEasingCurve(QEasingCurve.Linear)
        self.animation.valueChanged.connect(self._advance)
        self.animation.finished.connect(self.close)

    def play(self) -> None:
        self.show()
        self.animation.start()

    def _advance(self, progress: float) -> None:
        self.progress = progress
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            if self.is_trash:
                self._crumple(painter)
            else:
                self._burn(painter)

    def _burn(self, painter: QPainter) -> None:
        rect = self.note_rect
        t = self.progress
        edge_y = rect.bottom() - rect.height() * t
        points = [QPointF(rect.left() + rect.width() * i / 18,
                          edge_y + 4 * sin(i * 1.83 + t * 15) + 3 * sin(i * 0.87)) for i in range(19)]
        edge = QPainterPath(points[0])
        for point in points[1:]:
            edge.lineTo(point)
        remaining = QPainterPath(edge)
        remaining.lineTo(rect.topRight())
        remaining.lineTo(rect.topLeft())
        remaining.closeSubpath()

        painter.save()
        painter.setClipRect(rect)
        if edge_y > rect.top():
            painter.save()
            painter.setClipPath(remaining, Qt.IntersectClip)
            painter.drawImage(rect, self.paper)
            painter.restore()
        painter.setPen(QPen(QColor(82, 45, 26, 230), 7))
        painter.drawPath(edge)
        painter.setPen(QPen(QColor(230, 91, 43, 235), 3))
        painter.drawPath(edge.translated(0, 2))
        painter.setPen(QPen(QColor(255, 206, 107, 245), 1.5))
        painter.drawPath(edge.translated(0, 3))
        painter.restore()

        painter.setPen(Qt.NoPen)
        for index in range(13):
            phase = (t * 2.1 + index / 13) % 1
            color = QColor(240, 125 + (index % 4) * 21, 61, round(200 * (1 - phase) * (1 - t * t)))
            painter.setBrush(color)
            point = points[(index * 7) % len(points)] + QPointF(sin(index + t * 8) * 13 * phase, -32 * phase)
            painter.drawEllipse(point, 1.2 + (index % 3) * .55, 1.2 + (index % 3) * .55)

    def _crumple(self, painter: QPainter) -> None:
        t = self.progress
        center = self.note_rect.center()
        if t < .4:
            progress = t / .4
            painter.save()
            painter.translate(center)
            painter.rotate(-17 * progress + 5 * sin(progress * pi * 3))
            width = self.note_rect.width() * (1 - progress) ** 2 + 23 * progress
            height = self.note_rect.height() * (1 - progress) + 21 * progress
            scrunched = QRectF(-width / 2, -height / 2, width, height)
            painter.setOpacity(1 - progress * .43)
            painter.drawImage(scrunched, self.paper)
            painter.setOpacity(progress)
            painter.setPen(QPen(self.paper_color.darker(143), 1.2))
            painter.drawLine(scrunched.topLeft(), QPointF(2, 1))
            painter.drawLine(QPointF(2, 1), scrunched.bottomRight())
            painter.restore()
        elif t < .91:
            traveled = (t - .4) / .51
            mouth = self.bin_center - QPointF(0, 10)
            ball = center * (1 - traveled) + mouth * traveled
            ball += QPointF(0, -sin(traveled * pi) * 52)
            painter.save()
            painter.translate(ball)
            painter.rotate(traveled * 210)
            painter.scale(1 - traveled * .53, 1 - traveled * .53)
            painter.setBrush(self.paper_color)
            painter.setPen(QPen(self.paper_color.darker(156), 1.2))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in (
                (-10, -4), (-6, -10), (1, -8), (7, -10), (11, -3), (9, 6), (3, 10), (-7, 8), (-11, 3),
            )]))
            painter.drawPolyline(QPolygonF([QPointF(-7, 3), QPointF(-2, -3), QPointF(5, 1), QPointF(7, 5)]))
            painter.restore()
        self._draw_bin(painter, min(1, t * 5, (1 - t) * 12))

    def _draw_bin(self, painter: QPainter, opacity: float) -> None:
        painter.save()
        painter.setOpacity(opacity)
        painter.translate(self.bin_center)
        painter.setPen(QPen(QColor("#46584a"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(QColor("#d9e4d6"))
        painter.drawPolygon(QPolygonF([QPointF(-14, -7), QPointF(14, -7), QPointF(11, 15), QPointF(-11, 15)]))
        painter.drawLine(QPointF(-17, -9), QPointF(17, -9))
        painter.drawLine(QPointF(-5, -13), QPointF(5, -13))
        painter.drawLine(QPointF(-5, -2), QPointF(-4, 10))
        painter.drawLine(QPointF(5, -2), QPointF(4, 10))
        painter.restore()
