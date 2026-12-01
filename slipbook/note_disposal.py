from __future__ import annotations

from math import pi, sin
from typing import Callable

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRect, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QPushButton, QWidget


class HoldBurnButton(QPushButton):
    """长按 0.8 秒蓄力点火烧毁按钮（按住期间发红冒火星，松手即熄灭取消，无需生硬系统弹窗）."""

    burned = Signal()

    def __init__(self, text: str = "🔥 按住烧毁", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._base_text = text
        self._progress = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("按住 0.8 秒点火烧毁（中途松手立即取消）")
        self.setFixedHeight(25)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(780)
        self._anim.setEasingCurve(QEasingCurve.InQuad)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self._on_ignited)

    def _on_progress(self, value: float) -> None:
        self._progress = float(value)
        self.update()

    def _on_ignited(self) -> None:
        if self._progress >= 0.99:
            self._progress = 0.0
            self.update()
            self.burned.emit()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self._progress = 0.01
            self._anim.stop()
            self._anim.start()
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            if self._anim.state() == QVariantAnimation.Running:
                self._anim.stop()
                self._progress = 0.0
                self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if self._anim.state() == QVariantAnimation.Running:
            self._anim.stop()
            self._progress = 0.0
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if self._progress <= 0.0:
            super().paintEvent(event)
            return

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        t = self._progress
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor("#E11D48"), 1.2))
            painter.setBrush(QColor(45, 20, 18, 225))
            painter.drawRoundedRect(rect, 5, 5)

            fill_w = max(4.0, rect.width() * t)
            grad = QLinearGradient(rect.left(), 0, rect.left() + fill_w, 0)
            grad.setColorAt(0.0, QColor("#DC2626"))
            grad.setColorAt(0.7, QColor("#EA580C"))
            grad.setColorAt(1.0, QColor("#FACC15"))
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(QRectF(rect.left(), rect.top(), fill_w, rect.height()), 5, 5)

            for i in range(6):
                sx = rect.left() + min(rect.width() - 4, fill_w * (0.4 + 0.1 * i))
                sy = rect.bottom() - 3 - ((t * 18 + i * 4) % max(6.0, rect.height() - 4))
                painter.setBrush(QColor(255, 225, 130, 210))
                painter.drawEllipse(QPointF(sx, sy), 1.3, 1.3)

            font = QFont("Microsoft YaHei UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#FFFBEB"))
            painter.drawText(self.rect(), Qt.AlignCenter, "松手取消 · 点火中…")


class InlineBurnBanner(QWidget):
    """嵌在便签底部的无弹窗点火确认条：长按 0.8s 烧毁，点取消或失焦自动收起."""

    confirmed = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QHBoxLayout

        self.setFixedHeight(32)
        self.setStyleSheet(
            "QWidget { background: rgba(30, 22, 20, 232); border-top: 1px solid #DC2626; border-radius: 0 0 5px 5px; }"
            "QPushButton#CancelBurn { background: transparent; color: #E5E7EB; border: 1px solid rgba(255,255,255,55); "
            "border-radius: 4px; padding: 2px 8px; font: 11px 'Microsoft YaHei UI'; }"
            "QPushButton#CancelBurn:hover { background: rgba(255,255,255,25); }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 3, 6, 3)
        row.setSpacing(6)
        self.hold_btn = HoldBurnButton("🔥 按住 0.8s 彻底烧毁", self)
        self.hold_btn.setStyleSheet(
            "QPushButton { background: #B91C1C; color: #FFFBEB; border: 0; border-radius: 4px; "
            "padding: 2px 9px; font: 600 11px 'Microsoft YaHei UI'; }"
            "QPushButton:hover { background: #DC2626; }"
        )
        self.hold_btn.burned.connect(self._done)
        row.addWidget(self.hold_btn, 1)

        cancel = QPushButton("取消")
        cancel.setObjectName("CancelBurn")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.hide)
        row.addWidget(cancel)
        self.hide()

    def arm(self) -> None:
        p = self.parentWidget()
        if p is not None:
            self.setGeometry(1, p.height() - self.height() - 1, p.width() - 2, self.height())
            self.raise_()
        self.show()

    def _done(self) -> None:
        self.hide()
        self.confirmed.emit()


class NoteDisposal(QWidget):
    def __init__(
        self,
        source: QWidget,
        paper_color: str,
        *,
        trash: bool,
        target_global: QPoint | None = None,
        on_landed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.paper = source.grab().toImage()
        self.paper_color = QColor(paper_color)
        self.is_trash = trash
        self.has_external_target = target_global is not None
        self.on_landed = on_landed
        self.progress = 0.0

        origin = QRect(source.mapToGlobal(QPoint()), source.size())
        screen = QApplication.screenAt(origin.center()) or source.screen()
        bounds = screen.availableGeometry()

        if trash and target_global is not None:
            target = target_global
        else:
            side = origin.right() + 55 if origin.right() + 80 <= bounds.right() else origin.left() - 48
            target = QPoint(
                max(bounds.left() + 25, min(bounds.right() - 25, side)),
                max(bounds.top() + 30, min(bounds.bottom() - 29, origin.bottom() - 6)),
            )

        area = origin.united(QRect(target - QPoint(28, 36), target + QPoint(28, 28))) if trash else origin
        arc_pad = 95 if (trash and target_global is not None) else 45
        area = area.adjusted(-36, -arc_pad, 36, 30).intersected(bounds)
        self.setGeometry(area)
        self.note_rect = QRectF(origin.translated(-area.topLeft()))
        self.bin_center = QPointF(target - area.topLeft())

        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(700 if trash else 660)
        self.animation.setEasingCurve(QEasingCurve.OutCubic if trash else QEasingCurve.Linear)
        self.animation.valueChanged.connect(self._advance)
        self.animation.finished.connect(self._finish)

    def play(self) -> None:
        self.show()
        self.animation.start()

    def _advance(self, progress: float) -> None:
        self.progress = float(progress)
        self.update()

    def _finish(self) -> None:
        if self.on_landed is not None:
            self.on_landed()
        self.close()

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
        points = [
            QPointF(
                rect.left() + rect.width() * i / 18,
                edge_y + 4 * sin(i * 1.83 + t * 15) + 3 * sin(i * 0.87),
            )
            for i in range(19)
        ]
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
        painter.setPen(QPen(QColor(235, 88, 36, 240), 3.2))
        painter.drawPath(edge.translated(0, 2))
        painter.setPen(QPen(QColor(255, 214, 102, 245), 1.6))
        painter.drawPath(edge.translated(0, 3))
        painter.restore()

        painter.setPen(Qt.NoPen)
        for index in range(15):
            phase = (t * 2.2 + index / 15) % 1
            color = QColor(245, 130 + (index % 4) * 22, 55, round(210 * (1 - phase) * (1 - t * t)))
            painter.setBrush(color)
            point = points[(index * 7) % len(points)] + QPointF(sin(index + t * 8) * 14 * phase, -36 * phase)
            painter.drawEllipse(point, 1.3 + (index % 3) * 0.55, 1.3 + (index % 3) * 0.55)

    def _crumple(self, painter: QPainter) -> None:
        t = self.progress
        center = self.note_rect.center()
        if t < 0.36:
            progress = t / 0.36
            painter.save()
            painter.translate(center)
            painter.rotate(-19 * progress + 5 * sin(progress * pi * 3))
            width = self.note_rect.width() * (1 - progress) ** 2 + 24 * progress
            height = self.note_rect.height() * (1 - progress) + 22 * progress
            scrunched = QRectF(-width / 2, -height / 2, width, height)
            painter.setOpacity(1 - progress * 0.38)
            painter.drawImage(scrunched, self.paper)
            painter.setOpacity(progress)
            painter.setPen(QPen(self.paper_color.darker(140), 1.2))
            painter.drawLine(scrunched.topLeft(), QPointF(2, 1))
            painter.drawLine(QPointF(2, 1), scrunched.bottomRight())
            painter.restore()
        elif t < 0.94:
            traveled = (t - 0.36) / 0.58
            mouth = self.bin_center if self.has_external_target else (self.bin_center - QPointF(0, 10))
            dist = (mouth - center).manhattanLength()
            arc_height = min(115.0, max(52.0, dist * 0.22))
            ball = center * (1 - traveled) + mouth * traveled
            ball += QPointF(0, -sin(traveled * pi) * arc_height)
            painter.save()
            painter.translate(ball)
            painter.rotate(traveled * 260)
            scale = 1 - traveled * 0.45
            painter.scale(scale, scale)
            painter.setBrush(self.paper_color)
            painter.setPen(QPen(self.paper_color.darker(150), 1.2))
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(x, y)
                        for x, y in (
                            (-10, -4),
                            (-6, -10),
                            (1, -8),
                            (7, -10),
                            (11, -3),
                            (9, 6),
                            (3, 10),
                            (-7, 8),
                            (-11, 3),
                        )
                    ]
                )
            )
            painter.drawPolyline(QPolygonF([QPointF(-7, 3), QPointF(-2, -3), QPointF(5, 1), QPointF(7, 5)]))
            painter.restore()

        if not self.has_external_target:
            self._draw_bin(painter, min(1.0, t * 5, (1 - t) * 12))
        elif t > 0.72:
            ring_p = (t - 0.72) / 0.28
            painter.save()
            painter.setPen(QPen(QColor(59, 130, 246, round(180 * (1 - ring_p))), 2))
            painter.setBrush(Qt.NoBrush)
            radius = 10 + ring_p * 20
            painter.drawEllipse(self.bin_center, radius, radius)
            painter.restore()

    def _draw_bin(self, painter: QPainter, opacity: float) -> None:
        painter.save()
        painter.setOpacity(opacity)
        painter.translate(self.bin_center)
        painter.setPen(QPen(QColor("#475569"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(QColor("#E2E8F0"))
        painter.drawPolygon(QPolygonF([QPointF(-14, -7), QPointF(14, -7), QPointF(11, 15), QPointF(-11, 15)]))
        painter.drawLine(QPointF(-17, -9), QPointF(17, -9))
        painter.drawLine(QPointF(-5, -13), QPointF(5, -13))
        painter.drawLine(QPointF(-5, -2), QPointF(-4, 10))
        painter.drawLine(QPointF(5, -2), QPointF(4, 10))
        painter.restore()
