from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEasingCurve, QPoint, QRect, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .comment_ui import ActivityDrawerWidget
from .models import PAPER_STYLES, today_stamp
from .note_drawers import (
    CollectionDrawerWidget,
    SearchDrawerWidget,
    SpreadOverviewDialog,
    TodoBoardWidget,
)
from .note_paper import NoteSheet, PaperNote
from .note_writing import PageWriting
from .themes import THEMES, BookTheme, build_book_stylesheet

if TYPE_CHECKING:
    from .sticky_notes import StickyNotes, StickyNoteWindow


def _swatch_icon(hex_color: str) -> QIcon:
    pix = QPixmap(16, 16)
    pix.fill(Qt.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(0, 0, 0, 45), 1))
        p.setBrush(QColor(hex_color))
        p.drawEllipse(1, 1, 14, 14)
    return QIcon(pix)


class BookSpineWidget(QWidget):
    """书本中缝柔和装订折痕与阴影."""

    def __init__(self, book: NoteBook) -> None:
        super().__init__()
        self.book = book
        self.setFixedWidth(16)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        t = self.book.notes.theme
        rect = self.rect()
        outer = QColor(*t.spine_outer_rgba)
        mid_c = QColor(*t.spine_mid_rgba)
        clear = QColor(outer.red(), outer.green(), outer.blue(), 0)
        with QPainter(self) as painter:
            grad = QLinearGradient(rect.left(), 0, rect.right(), 0)
            grad.setColorAt(0.0, clear)
            grad.setColorAt(0.35, outer)
            grad.setColorAt(0.5, mid_c)
            grad.setColorAt(0.65, outer)
            grad.setColorAt(1.0, clear)
            painter.fillRect(rect, grad)


class PageTurnSweepOverlay(QWidget):
    """轻量丝滑的翻页光影扫过动画层."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._progress = 0.0
        self._direction = 1
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self.hide)
        self.hide()

    def trigger(self, direction: int) -> None:
        p = self.parentWidget()
        if p is None:
            return
        self._direction = 1 if direction >= 0 else -1
        self.setGeometry(p.rect())
        self.raise_()
        self._progress = 0.0
        self.show()
        self._anim.stop()
        self._anim.start()

    def _step(self, val: float) -> None:
        self._progress = float(val)
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        w, h = self.width(), self.height()
        p = self._progress
        band_w = max(60.0, w * 0.22)
        cx = (w * (1.0 - p)) if self._direction > 0 else (w * p)
        alpha = round(68 * (1.0 - p))
        with QPainter(self) as painter:
            grad = QLinearGradient(cx - band_w / 2, 0, cx + band_w / 2, 0)
            grad.setColorAt(0.0, QColor(15, 23, 42, 0))
            grad.setColorAt(0.45, QColor(15, 23, 42, alpha))
            grad.setColorAt(0.6, QColor(255, 255, 255, round(alpha * 1.3)))
            grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(QRect(0, 0, w, h), grad)


class BookSpreadFrame(QFrame):
    """承载左右书页、中缝阴影、动态纸叠厚度与弥散阴影的书框."""

    def __init__(self, book: NoteBook) -> None:
        super().__init__()
        self.book = book
        self.setObjectName("BookSpreadFrame")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(15, 23, 42, 30))
        self.setGraphicsEffect(shadow)
        self.sweep_overlay = PageTurnSweepOverlay(self)

    def play_page_turn(self, direction: int) -> None:
        self.sweep_overlay.trigger(direction)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        t = self.book.notes.theme
        total = len(self.book.notes.spreads)
        current = self.book.notes.active_spread
        left_layers = min(4, current)
        right_layers = min(4, max(0, total - 1 - current))
        inner = self.contentsRect()

        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            for i in range(left_layers, 0, -1):
                x = inner.left() - i * 2
                shade = QColor(t.stack_paper).darker(100 + i * 3)
                painter.setPen(QPen(QColor(t.stack_border), 1))
                painter.setBrush(shade)
                painter.drawRoundedRect(QRect(x, inner.top() + i + 2, 5, inner.height() - (i + 2) * 2), 2, 2)

            for i in range(right_layers, 0, -1):
                x = inner.right() + i * 2 - 4
                shade = QColor(t.stack_paper).darker(100 + i * 3)
                painter.setPen(QPen(QColor(t.stack_border), 1))
                painter.setBrush(shade)
                painter.drawRoundedRect(QRect(x, inner.top() + i + 2, 5, inner.height() - (i + 2) * 2), 2, 2)


class NoteBook(QWidget):
    def __init__(self, notes: StickyNotes) -> None:
        super().__init__()
        self.notes = notes
        self.setWindowTitle("Slipbook · 便签簿")
        self.setObjectName("NoteBook")
        self.setMinimumSize(760, 460)
        self.resize(1100, 650)
        self.sheets: dict[str, NoteSheet] = {}
        self.page_editors: dict[str, PageWriting] = {}
        self.header_edits: dict[str, QLineEdit] = {}
        self.folio_labels: dict[str, QLabel] = {}
        self.pages: dict[NoteSheet, QFrame] = {}
        self.drop_target: NoteSheet | None = None
        self.active_drawer: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 13, 18, 12)
        root.setSpacing(10)

        # ── Top Toolbar ──
        toolbar = QHBoxLayout()
        toolbar.setSpacing(7)
        heading = QLabel("便签簿")
        heading.setObjectName("BookHeading")
        toolbar.addWidget(heading)
        toolbar.addSpacing(4)

        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("TopTogglePill")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("切换界面与手帐主题配色")
        self.theme_btn.clicked.connect(self._open_theme_menu)
        toolbar.addWidget(self.theme_btn)

        self.show_completed_btn = QPushButton("显示已完成")
        self.show_completed_btn.setObjectName("TopTogglePill")
        self.show_completed_btn.setCheckable(True)
        self.show_completed_btn.setChecked(self.notes.show_completed_on_page)
        self.show_completed_btn.setCursor(Qt.PointingHandCursor)
        self.show_completed_btn.setToolTip("是否在书页上显示已完成的便签")
        self.show_completed_btn.toggled.connect(self._toggle_show_completed)
        toolbar.addWidget(self.show_completed_btn)

        self.marked_filter_btn = QPushButton("折角标记")
        self.marked_filter_btn.setObjectName("TopTogglePill")
        self.marked_filter_btn.setCheckable(True)
        self.marked_filter_btn.setCursor(Qt.PointingHandCursor)
        self.marked_filter_btn.setToolTip("筛选整本书中折了左下角标记的重点便签")
        self.marked_filter_btn.toggled.connect(self._on_marked_filter_toggled)
        toolbar.addWidget(self.marked_filter_btn)

        self.workflow_btn = QPushButton("⚡ 快捷整理")
        self.workflow_btn.setObjectName("TopTogglePill")
        self.workflow_btn.setCursor(Qt.PointingHandCursor)
        self.workflow_btn.setToolTip("每日开工 / 收工整理与导出动作")
        self.workflow_btn.clicked.connect(self._open_workflow_menu)
        toolbar.addWidget(self.workflow_btn)

        toolbar.addStretch()

        self.search = QLineEdit()
        self.search.setObjectName("SearchNotes")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("搜索便签")
        self.search.setPlaceholderText("搜索便签或全书日记…")
        self.search.setMinimumWidth(185)
        self.search.setMaximumWidth(235)
        toolbar.addWidget(self.search, 1)

        self.drawer_buttons: dict[str, QPushButton] = {}
        for key, text, tip in (
            ("todos", "☑ 待办", "展开/收起待办清单（含加入与完成时间、进展评论、弹出桌面小窗）"),
            ("activity", "💬 动态", "查看全书所有待办进展、便签补充与正文批注记录"),
            ("archive", "归档盒", "查看所有已归档收起的便签"),
            ("trash", "纸篓", "查看所有移入纸篓的便签"),
        ):
            btn = QPushButton(text)
            btn.setObjectName("TopTogglePill")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, k=key: self.toggle_drawer(k))
            self.drawer_buttons[key] = btn
            toolbar.addWidget(btn)

        new_button = QPushButton("＋ 新建便签")
        new_button.setObjectName("PrimaryNewBtn")
        new_button.setCursor(Qt.PointingHandCursor)
        new_button.clicked.connect(self._new_note)
        toolbar.addWidget(new_button)
        root.addLayout(toolbar)

        # ── Main Body: Open Book Spread + Collapsible Right Drawer ──
        body = QHBoxLayout()
        body.setSpacing(12)

        self.spread_frame = BookSpreadFrame(self)
        spread_outer = QHBoxLayout(self.spread_frame)
        spread_outer.setContentsMargins(12, 8, 12, 9)
        spread_outer.setSpacing(0)

        for side, label, name in (("left", "左页", "LeftPage"), ("right", "右页", "RightPage")):
            page = QFrame()
            page.setObjectName(name)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(15, 10, 15, 10)
            layout.setSpacing(4)

            header_bar = QHBoxLayout()
            header_bar.setContentsMargins(2, 0, 2, 2)
            header_bar.setSpacing(6)

            folio = QLabel()
            folio.setObjectName("FolioNumber")
            self.folio_labels[side] = folio

            header_edit = QLineEdit()
            header_edit.setObjectName("PageHeaderEdit")
            header_edit.setMaxLength(50)
            header_edit.setPlaceholderText(f"{label} · 填写日期或主题…")
            header_edit.textEdited.connect(lambda txt, s=side: self.notes.set_page_header(s, txt))
            self.header_edits[side] = header_edit

            stamp_btn = QToolButton()
            stamp_btn.setObjectName("StampTodayBtn")
            stamp_btn.setText("今日")
            stamp_btn.setCursor(Qt.PointingHandCursor)
            stamp_btn.setToolTip("填入今日日期")
            stamp_btn.clicked.connect(lambda _=False, s=side: self._stamp_today(s))

            page_comment_btn = QToolButton()
            page_comment_btn.setObjectName("StampTodayBtn")
            page_comment_btn.setText("💬")
            page_comment_btn.setCursor(Qt.PointingHandCursor)
            page_comment_btn.setToolTip(f"查看或添加{label}批注 / 更新")
            page_comment_btn.clicked.connect(
                lambda _=False, s=side, b=page_comment_btn: self._open_page_comments(s, b)
            )

            if side == "left":
                header_bar.addWidget(folio)
                header_bar.addWidget(header_edit, 1)
                header_bar.addWidget(page_comment_btn)
                header_bar.addWidget(stamp_btn)
            else:
                header_bar.addWidget(stamp_btn)
                header_bar.addWidget(page_comment_btn)
                header_bar.addWidget(header_edit, 1)
                header_bar.addWidget(folio)

            layout.addLayout(header_bar)

            sheet = NoteSheet(self, side, label)
            self.page_editors[side] = sheet.writing
            layout.addWidget(sheet, 1)
            self.sheets[side] = sheet
            self.pages[sheet] = page
            spread_outer.addWidget(page, 1)
            if side == "left":
                spread_outer.addWidget(BookSpineWidget(self))

        self.active_sheet = self.sheets["left"]
        body.addWidget(self.spread_frame, 1)

        # Collapsible Drawer Host
        self.drawer_host = QFrame()
        self.drawer_host.setObjectName("DrawerHostFrame")
        self.drawer_host.setFixedWidth(346)
        drawer_vbox = QVBoxLayout(self.drawer_host)
        drawer_vbox.setContentsMargins(0, 0, 0, 0)
        drawer_vbox.setSpacing(0)
        self.drawer_stack = QStackedWidget()
        self.todo_drawer = TodoBoardWidget(self.notes)
        self.activity_drawer = ActivityDrawerWidget(self.notes)
        self.archive_drawer = CollectionDrawerWidget(self.notes, trash_mode=False)
        self.trash_drawer = CollectionDrawerWidget(self.notes, trash_mode=True)
        self.search_drawer = SearchDrawerWidget(self.notes)
        self.drawer_pages = {
            "todos": self.todo_drawer,
            "activity": self.activity_drawer,
            "archive": self.archive_drawer,
            "trash": self.trash_drawer,
            "search": self.search_drawer,
        }
        for widget in self.drawer_pages.values():
            self.drawer_stack.addWidget(widget)
        drawer_vbox.addWidget(self.drawer_stack, 1)
        self.drawer_host.hide()
        body.addWidget(self.drawer_host)
        root.addLayout(body, 1)

        # ── Bottom Stationery & Navigation Bar ──
        self.hint = QLabel()
        self.hint.setObjectName("DropHint")
        footer = QHBoxLayout()
        footer.setSpacing(7)
        footer.addWidget(self.hint, 1)

        self.save_error = QLabel()
        self.save_error.setObjectName("BookSaveError")
        footer.addWidget(self.save_error)

        export_btn = QPushButton("📷 导出手帐图")
        export_btn.setObjectName("TopTogglePill")
        export_btn.setCursor(Qt.PointingHandCursor)
        export_btn.setToolTip("将当前双页手帐（含文字绕排与贴纸）导出为高清 PNG 图片")
        export_btn.clicked.connect(lambda: self.export_spread_image())
        footer.addWidget(export_btn)

        self.paper_style_btn = QPushButton()
        self.paper_style_btn.setObjectName("TopTogglePill")
        self.paper_style_btn.setCursor(Qt.PointingHandCursor)
        self.paper_style_btn.setToolTip("切换当前页纸张底纹（横线 / 点阵 / 空白）")
        self.paper_style_btn.clicked.connect(self._cycle_paper_style)
        footer.addWidget(self.paper_style_btn)

        insert_todo_btn = QPushButton("☑ 设为待办行")
        insert_todo_btn.setObjectName("TopTogglePill")
        insert_todo_btn.setCursor(Qt.PointingHandCursor)
        insert_todo_btn.setToolTip("将当前光标所在日记行或便签行转为待办复选框")
        insert_todo_btn.clicked.connect(self._insert_todo_in_focused_editor)
        footer.addWidget(insert_todo_btn)

        comment_sel_btn = QPushButton("💬 批注 / 更新")
        comment_sel_btn.setObjectName("TopTogglePill")
        comment_sel_btn.setCursor(Qt.PointingHandCursor)
        comment_sel_btn.setToolTip("对当前选中的文字、所在行或便签添加批注 / 进展更新")
        comment_sel_btn.clicked.connect(self._comment_in_focused_editor)
        footer.addWidget(comment_sel_btn)

        self.previous_button = QPushButton("‹ 上一页")
        self.previous_button.setCursor(Qt.PointingHandCursor)
        self.previous_button.setToolTip("往前翻一组左右页（Ctrl+PgUp）")
        self.previous_button.clicked.connect(lambda: self._turn_relative(-1))
        footer.addWidget(self.previous_button)

        self.page_count = QPushButton()
        self.page_count.setObjectName("PageOverviewBtn")
        self.page_count.setCursor(Qt.PointingHandCursor)
        self.page_count.setToolTip("点击打开全书双页缩略图目录总览")
        self.page_count.clicked.connect(self.open_spread_overview)
        footer.addWidget(self.page_count)

        self.next_button = QPushButton("下一页 ›")
        self.next_button.setCursor(Qt.PointingHandCursor)
        self.next_button.setToolTip("往后翻一组左右页（Ctrl+PgDn）")
        self.next_button.clicked.connect(lambda: self._turn_relative(1))
        footer.addWidget(self.next_button)

        add_button = QPushButton("＋ 加页")
        add_button.setCursor(Qt.PointingHandCursor)
        add_button.setToolTip("在书末新增一组空白左右页")
        add_button.clicked.connect(self._add_spread)
        footer.addWidget(add_button)
        root.addLayout(footer)

        self.apply_theme(self.notes.theme)
        self._sync_page_headers()
        self._update_hint()
        self._update_page_count()
        self._update_drawer_badges()

        self.search.textChanged.connect(self._search_notes)
        self.notes.todos_changed.connect(self._update_drawer_badges)
        self.notes.comments_changed.connect(self._update_drawer_badges)
        self.notes.theme_changed.connect(self.apply_theme)

        QShortcut(QKeySequence.Find, self, activated=self.search.setFocus)
        QShortcut(QKeySequence.New, self, activated=self._new_note)
        QShortcut(QKeySequence.Close, self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+PgUp"), self, activated=lambda: self._turn_relative(-1))
        QShortcut(QKeySequence("Ctrl+PgDown"), self, activated=lambda: self._turn_relative(1))

    # ── Theme & Menus ──
    def apply_theme(self, theme: BookTheme) -> None:
        self.setStyleSheet(build_book_stylesheet(theme))
        short_name = theme.name.split("·")[0].strip()
        self.theme_btn.setIcon(_swatch_icon(theme.swatch))
        self.theme_btn.setText(f"主题 · {short_name}")
        for sheet in self.sheets.values():
            sheet.writing.apply_theme(theme)
        self.spread_frame.update()

    def _open_theme_menu(self) -> None:
        menu = QMenu(self)
        for key, theme in THEMES.items():
            act = menu.addAction(_swatch_icon(theme.swatch), theme.name)
            act.setCheckable(True)
            act.setChecked(self.notes.theme_key == key)
            act.triggered.connect(lambda _=False, k=key: self.notes.set_theme(k))
        menu.exec(self.theme_btn.mapToGlobal(self.theme_btn.rect().bottomLeft()))

    def _open_workflow_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("☀ 开工：把本页折角便签全部贴到桌面", self.deploy_marked_to_desktop)
        menu.addAction("🌙 收工：把桌面所有便签一键收回书页", self.recall_all_desktop_notes)
        menu.addSeparator()
        menu.addAction("📝 复盘：将今日已完成待办写入当前书页日记", self._write_today_done_action)
        menu.addAction("📅 新建今日日期书页", self.add_today_spread)
        menu.addSeparator()
        menu.addAction("☑ 弹出独立桌面待办小窗", self.notes.open_todo_window)
        menu.addAction("📷 导出当前双页为高清 PNG…", lambda: self.export_spread_image())
        menu.exec(self.workflow_btn.mapToGlobal(self.workflow_btn.rect().bottomLeft()))

    def deploy_marked_to_desktop(self) -> int:
        cnt = 0
        for w in self.notes.windows:
            if not w.trashed and not w.archived and w.book_spread == self.notes.active_spread and w.marked:
                w.set_pinned(True)
                self.notes.reveal(w)
                cnt += 1
        self.refresh()
        self.hint.setText(f"已将本页 {cnt} 张折角重点便签贴到桌面" if cnt else "本页暂无折了左下角标记的便签")
        return cnt

    def recall_all_desktop_notes(self) -> int:
        cnt = 0
        for w in self.notes.windows:
            if w.isVisible() and not w.trashed:
                self.notes.stow(w)
                cnt += 1
        self.refresh()
        self.hint.setText(f"已将 {cnt} 张桌面便签全部收回书页" if cnt else "当前桌面上没有打开的便签")
        return cnt

    def _write_today_done_action(self) -> None:
        ok = self.notes.write_today_done_to_diary()
        self.hint.setText("✓ 已将今日完成事项归档进书页日记" if ok else "今天还没有已勾选完成的待办事项")

    def export_spread_image(self, target_path: Path | None = None) -> bool:
        if target_path is None:
            default_name = f"Slipbook_第{self.notes.active_spread * 2 + 1}-{self.notes.active_spread * 2 + 2}页_{datetime.now().strftime('%Y%m%d_%H%M')}.png"
            selected, _ = QFileDialog.getSaveFileName(
                self,
                "导出双页手帐高清图",
                str(Path.home() / "Desktop" / default_name),
                "PNG 图片 (*.png)",
            )
            if not selected:
                return False
            target_path = Path(selected)

        scale = 2.0
        size = self.spread_frame.size()
        image = QImage(
            max(1, round(size.width() * scale)),
            max(1, round(size.height() * scale)),
            QImage.Format_ARGB32_Premultiplied,
        )
        image.setDevicePixelRatio(scale)
        image.fill(QColor(self.notes.theme.desk_bg))
        with QPainter(image) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            self.spread_frame.render(painter, QPoint())

        ok = image.save(str(target_path), "PNG")
        self.hint.setText(f"✓ 已导出高清手帐图：{target_path.name}" if ok else "导出图片失败")
        return ok

    def trash_button_global_center(self) -> QPoint | None:
        btn = self.drawer_buttons.get("trash")
        if btn is not None and self.isVisible() and not self.isMinimized():
            return btn.mapToGlobal(btn.rect().center())
        return None

    def pulse_trash_button(self) -> None:
        btn = self.drawer_buttons.get("trash")
        if btn is None:
            return
        self._update_drawer_badges()
        orig = btn.styleSheet()
        btn.setStyleSheet("background: #E11D48; color: #FFFFFF; border-radius: 14px; padding: 4px 11px; font-weight: 700;")
        QTimer.singleShot(280, btn, lambda: btn.setStyleSheet(orig))

    # ── Drawers & Filters ──
    def toggle_drawer(self, name: str | None) -> None:
        if name is not None and self.active_drawer == name:
            name = None
        self.active_drawer = name
        for key, btn in self.drawer_buttons.items():
            btn.setChecked(key == name)
        if name != "search" and self.marked_filter_btn.isChecked() and not self.search.text().strip():
            self.marked_filter_btn.blockSignals(True)
            self.marked_filter_btn.setChecked(False)
            self.marked_filter_btn.blockSignals(False)

        if name is None:
            self.drawer_host.hide()
            return

        self.drawer_stack.setCurrentWidget(self.drawer_pages[name])
        self._refresh_active_drawer()
        self.drawer_host.show()

    def _refresh_active_drawer(self) -> None:
        if self.active_drawer == "todos":
            self.todo_drawer.refresh()
        elif self.active_drawer == "activity":
            self.activity_drawer.refresh()
        elif self.active_drawer == "archive":
            self.archive_drawer.refresh()
        elif self.active_drawer == "trash":
            self.trash_drawer.refresh()
        elif self.active_drawer == "search":
            self.search_drawer.refresh(
                self.search.text(),
                marked_only=self.marked_filter_btn.isChecked(),
            )

    def _update_drawer_badges(self) -> None:
        pending_todos = sum(1 for item in self.notes.collect_all_todos() if not item.done)
        comment_cnt = len(self.notes.comments.all_recent_items())
        archived_cnt = sum(1 for w in self.notes.windows if w.archived and not w.trashed)
        trashed_cnt = sum(1 for w in self.notes.windows if w.trashed)
        self.drawer_buttons["todos"].setText(f"☑ 待办 {pending_todos}" if pending_todos else "☑ 待办")
        self.drawer_buttons["activity"].setText(f"💬 动态 {comment_cnt}" if comment_cnt else "💬 动态")
        self.drawer_buttons["archive"].setText(f"归档盒 {archived_cnt}" if archived_cnt else "归档盒")
        self.drawer_buttons["trash"].setText(f"纸篓 {trashed_cnt}" if trashed_cnt else "纸篓")

    def _toggle_show_completed(self, checked: bool) -> None:
        self.notes.show_completed_on_page = checked
        self.notes.save_timer.start()
        self.refresh()

    def _on_marked_filter_toggled(self, checked: bool) -> None:
        if checked:
            self.active_drawer = "search"
            for btn in self.drawer_buttons.values():
                btn.setChecked(False)
            self.drawer_stack.setCurrentWidget(self.search_drawer)
            self.search_drawer.refresh(self.search.text(), marked_only=True)
            self.drawer_host.show()
        elif not self.search.text().strip() and self.active_drawer == "search":
            self.toggle_drawer(None)
        self.refresh()

    def _stamp_today(self, side: str) -> None:
        edit = self.header_edits[side]
        stamp = today_stamp()
        current = edit.text().strip()
        if not current:
            new_val = stamp
        elif stamp not in current:
            new_val = f"{stamp} · {current}"
        else:
            new_val = current
        edit.setText(new_val)
        self.notes.set_page_header(side, new_val)

    def _cycle_paper_style(self) -> None:
        styles = tuple(PAPER_STYLES.keys())
        current = self.notes.active_spread_meta.paper_style
        next_style = styles[(styles.index(current) + 1) % len(styles)] if current in styles else "lined"
        self.notes.set_paper_style(next_style)
        for sheet in self.sheets.values():
            sheet.writing.set_paper_style(next_style)
        self._update_page_count()

    def _insert_todo_in_focused_editor(self) -> None:
        focus = QApplication.focusWidget()
        for sheet in self.sheets.values():
            for card in sheet.cards.values():
                if focus is card.editor or card.editor.isAncestorOf(focus):
                    card.editor.toggle_current_line_todo()
                    return
        for sheet in self.sheets.values():
            if focus is sheet.writing or sheet.writing.isAncestorOf(focus):
                sheet.writing.toggle_current_line_todo()
                return
        self.active_sheet.writing.toggle_current_line_todo()

    def _comment_in_focused_editor(self) -> None:
        focus = QApplication.focusWidget()
        for sheet in self.sheets.values():
            for card in sheet.cards.values():
                if focus is card.editor or card.editor.isAncestorOf(focus):
                    card.editor.request_selection_or_line_comment()
                    return
        for sheet in self.sheets.values():
            if focus is sheet.writing or sheet.writing.isAncestorOf(focus):
                sheet.writing.request_selection_or_line_comment()
                return
        self.active_sheet.writing.request_selection_or_line_comment()

    def _open_page_comments(self, side: str, button: QToolButton) -> None:
        pt = button.mapToGlobal(button.rect().bottomLeft())
        self.notes.open_diary_comment_popup(
            self.notes.active_spread,
            side,
            "",
            pt,
            parent=self,
        )

    def open_spread_overview(self) -> None:
        dialog = SpreadOverviewDialog(self.notes, self)
        dialog.exec()
        dialog.deleteLater()

    # ── Refresh & Search ──
    def _visible_on_spread(self, note: StickyNoteWindow) -> bool:
        if note.trashed or note.archived:
            return False
        if note.completed and not self.notes.show_completed_on_page:
            return False
        return True

    def refresh(self) -> None:
        query = self.search.text().strip().casefold()
        marked_only = self.marked_filter_btn.isChecked()
        page = [
            note
            for note in reversed(self.notes.windows)
            if note.book_spread == self.notes.active_spread and self._visible_on_spread(note)
        ]
        for sheet in self.sheets.values():
            notes = [note for note in page if note.book_page == sheet.side]
            matches = [
                note
                for note in notes
                if (self._matches(note, query) and (not marked_only or note.marked))
                or (note in sheet.cards and sheet.cards[note].is_interacting())
            ]
            sheet.refresh(notes, matches)
        self._sync_page_headers()
        self._update_hint()
        self._update_page_count()
        self._update_drawer_badges()
        if self.drawer_host.isVisible():
            self._refresh_active_drawer()
        self.spread_frame.update()

    @staticmethod
    def _matches(note: StickyNoteWindow, query: str) -> bool:
        return (
            not query
            or query in note.display_title().casefold()
            or query in note.editor.toPlainText().casefold()
        )

    def _search_notes(self) -> None:
        raw_query = self.search.text()
        query = raw_query.strip().casefold()
        if query:
            if self.active_drawer != "search":
                self.active_drawer = "search"
                for btn in self.drawer_buttons.values():
                    btn.setChecked(False)
                self.drawer_stack.setCurrentWidget(self.search_drawer)
                self.drawer_host.show()
            self.search_drawer.refresh(raw_query, marked_only=self.marked_filter_btn.isChecked())

            matches = {
                note.book_spread
                for note in self.notes.windows
                if self._visible_on_spread(note) and self._matches(note, query)
            }
            if not matches:
                matches = {
                    idx
                    for idx, sp in enumerate(self.notes.spreads)
                    if query in sp["left"].casefold() or query in sp["right"].casefold()
                }
            if matches and self.notes.active_spread not in matches:
                closest = min(matches, key=lambda index: (abs(self.notes.active_spread - index), index))
                self._turn_to(closest)
                return
        elif self.active_drawer == "search" and not self.marked_filter_btn.isChecked():
            self.toggle_drawer(None)
        self.refresh()

    def _reset_scrollbars(self) -> None:
        for sheet in self.sheets.values():
            sheet.horizontalScrollBar().setValue(0)
            sheet.verticalScrollBar().setValue(0)

    def _sync_page_headers(self) -> None:
        idx = self.notes.active_spread
        meta = self.notes.active_spread_meta
        self.folio_labels["left"].setText(f"{idx * 2 + 1:02d}")
        self.folio_labels["right"].setText(f"{idx * 2 + 2:02d}")
        for side, val in (("left", meta.left_header), ("right", meta.right_header)):
            edit = self.header_edits[side]
            if not edit.hasFocus() and edit.text() != val:
                edit.setText(val)

    @staticmethod
    def _spread_label(index: int) -> str:
        return f"第 {index * 2 + 1}–{index * 2 + 2} 页"

    def _update_page_count(self) -> None:
        index = self.notes.active_spread
        total = len(self.notes.spreads)
        style_name = PAPER_STYLES.get(self.notes.active_spread_meta.paper_style, "横线页")
        self.paper_style_btn.setText(f"纸纹：{style_name}")
        self.page_count.setText(f"📖 {self._spread_label(index)} / 共 {total * 2} 页")
        self.previous_button.setEnabled(index > 0)
        self.next_button.setEnabled(index + 1 < total)

    def _turn_relative(self, step: int) -> None:
        self._turn_to(self.notes.active_spread + step)

    def turn_to_spread(self, index: int) -> None:
        self._turn_to(index)

    def flip_spread_during_drag(self, step: int, dragged_note: StickyNoteWindow) -> None:
        target_idx = self.notes.active_spread + step
        if not (0 <= target_idx < len(self.notes.spreads)):
            return
        dragged_note.book_spread = target_idx
        self._turn_to(target_idx)

    def _turn_to(self, index: int) -> None:
        if index == self.notes.active_spread or not 0 <= index < len(self.notes.spreads):
            return
        direction = 1 if index > self.notes.active_spread else -1
        if any(sheet.writing.hasFocus() for sheet in self.sheets.values()):
            QApplication.inputMethod().commit()
        self.highlight_sheet(None)
        self.notes.active_spread = index
        for sheet in self.sheets.values():
            sheet.show_spread(index)
        self._reset_scrollbars()
        self.refresh()
        if self.isVisible():
            self.spread_frame.play_page_turn(direction)
        self.notes.save_timer.start()

    def reload_spreads(self) -> None:
        for sheet in self.sheets.values():
            sheet.documents.clear()
            sheet.show_spread(self.notes.active_spread)
        self._reset_scrollbars()
        self.refresh()

    def _add_spread(self) -> None:
        self.search.clear()
        self.notes.add_spread()
        self._turn_to(len(self.notes.spreads) - 1)

    def add_today_spread(self) -> None:
        self.search.clear()
        self.notes.add_spread(left_header=today_stamp())
        self._turn_to(len(self.notes.spreads) - 1)

    def populate_spread_menu(self, menu: QMenu, window: StickyNoteWindow) -> None:
        for index in range(len(self.notes.spreads)):
            if index != window.book_spread:
                action = menu.addAction(self._spread_label(index))
                action.triggered.connect(lambda _=False, target=index: self._move_to_spread(window, target))

    def _move_to_spread(self, window: StickyNoteWindow, index: int) -> None:
        window.book_spread = index
        window.book_position = None
        self._show_note(window)
        window.changed.emit()

    # ── Note Operations & Navigation ──
    def _show_note(self, window: StickyNoteWindow) -> None:
        if window.completed and not self.notes.show_completed_on_page:
            self.show_completed_btn.setChecked(True)
        self.search.clear()
        if self.marked_filter_btn.isChecked() and not window.marked:
            self.marked_filter_btn.setChecked(False)
        self._turn_to(window.book_spread)
        self.refresh()
        sheet = self.sheets[window.book_page]
        if window in sheet.cards:
            sheet.ensureWidgetVisible(sheet.cards[window], 14, 14)

    def jump_to_note(self, window: StickyNoteWindow, *, line_index: int | None = None) -> None:
        if window.trashed:
            self.show_trash()
            return
        if window.archived:
            self.toggle_drawer("archive")
            return
        if window.completed and not self.notes.show_completed_on_page:
            self.show_completed_btn.setChecked(True)
        if self.marked_filter_btn.isChecked() and not window.marked:
            self.marked_filter_btn.blockSignals(True)
            self.marked_filter_btn.setChecked(False)
            self.marked_filter_btn.blockSignals(False)
        self._turn_to(window.book_spread)
        self.refresh()
        sheet = self.sheets[window.book_page]
        card: PaperNote | None = sheet.cards.get(window)
        if card is not None:
            sheet.ensureWidgetVisible(card, 18, 18)
            card.flash()
            if line_index is not None and not window.polaroid_mode:
                card.editor.flash_line(line_index)

    def jump_to_diary(self, spread_idx: int, side: str, line_index: int) -> None:
        self._turn_to(spread_idx)
        self.refresh()
        sheet = self.sheets["right" if side == "right" else "left"]
        sheet.writing.setFocus()
        sheet.writing.flash_line(line_index)

    def _new_note(self) -> None:
        target = self.active_sheet
        window = self.notes.new_note(in_book=True)
        window.book_page = target.side
        self._show_note(window)
        if window in target.cards:
            target.cards[window].editor.setFocus()

    def toggle_completed(self, window: StickyNoteWindow) -> None:
        window.set_completed(not window.completed)
        self.refresh()

    def toggle_archived(self, window: StickyNoteWindow) -> None:
        was_archived = window.archived
        if self.notes.set_archived(window, not was_archived):
            if was_archived:
                self._show_note(window)
                sheet = self.sheets[window.book_page]
                if window in sheet.cards:
                    sheet.cards[window].flash()
            else:
                self.refresh()

    def stow_from_desktop(self, window: StickyNoteWindow) -> None:
        self.notes.stow(window)
        self.refresh()

    def show_trash(self) -> None:
        self.toggle_drawer("trash")

    def open_todos_drawer(self) -> None:
        if self.active_drawer != "todos":
            self.toggle_drawer("todos")

    def restore_note(self, window: StickyNoteWindow) -> None:
        if self.notes.restore_from_trash(window):
            self._show_note(window)
            sheet = self.sheets[window.book_page]
            if window in sheet.cards:
                sheet.cards[window].flash()

    def other_sheet(self, sheet: NoteSheet) -> NoteSheet:
        return self.sheets["right" if sheet.side == "left" else "left"]

    def sheet_at(self, point: QPoint) -> NoteSheet | None:
        if self.isVisible() and not self.isMinimized():
            return next((sheet for sheet in self.sheets.values() if sheet.contains(point)), None)
        return None

    def highlight_sheet(self, target: NoteSheet | None) -> None:
        if target is self.drop_target:
            return
        previous, self.drop_target = self.drop_target, target
        for sheet in (previous, target):
            if sheet is not None:
                page = self.pages[sheet]
                page.setProperty("receiving", sheet is target)
                page.style().unpolish(page)
                page.style().polish(page)
        self._update_hint()

    def _update_hint(self) -> None:
        if self.drop_target:
            hint = f"松开即可贴到{self.drop_target.label}"
        elif self.search.text().strip() and not any(sheet.cards for sheet in self.sheets.values()):
            hint = "当前页无匹配卡片 · 右侧可查看全书日记与跨页搜索结果"
        else:
            hint = "点击书页写日记 · 输入 [] 空格建待办 · 拖入图片自动变拍立得贴纸"
        self.hint.setText(hint)

    def offer_drop(self, point: QPoint) -> None:
        self.highlight_sheet(self.sheet_at(point))

    def finish_drop(self, window: StickyNoteWindow, point: QPoint, original: QRect) -> None:
        target = self.sheet_at(point)
        self.highlight_sheet(None)
        if target is None:
            return
        window.setGeometry(original)
        previous = window.book_spread, window.book_page, window.book_position
        position = target.position_at(point, QPoint(18, 16), window, allow_expand=True)
        window.book_page = target.side
        window.book_spread = self.notes.active_spread
        window.book_position = (position.x(), position.y())
        self.notes.bump_z_order(window)
        if self.notes.stow(window):
            self.active_sheet = target
            self._show_note(window)
        else:
            window.book_spread, window.book_page, window.book_position = previous

    def place_card(self, window: StickyNoteWindow, sheet: NoteSheet, position: QPoint | None = None) -> None:
        window.book_spread = self.notes.active_spread
        window.book_page = sheet.side
        window.book_position = (position.x(), position.y()) if position is not None else None
        self.notes.bump_z_order(window)
        self.active_sheet = sheet
        self.refresh()
        if window in sheet.cards:
            sheet.cards[window].raise_()
        window.changed.emit()

    def take_out(self, window: StickyNoteWindow, point: QPoint | None = None) -> None:
        if window.archived and not self.notes.set_archived(window, False):
            return
        window.docked_edge = ""
        window.set_pinned(True)
        if point is not None:
            window.move(point - QPoint(18, 16))
        self.notes.reveal(window)
        self.refresh()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        for sheet in self.sheets.values():
            for card in sheet.cards.values():
                card.cancel_drag()
        self.highlight_sheet(None)
        super().closeEvent(event)
