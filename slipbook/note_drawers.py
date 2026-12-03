from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .comments import CommentThread, format_comment_time
from .note_disposal import HoldBurnButton
from .themes import BookTheme, build_drawer_stylesheet, build_todo_window_stylesheet
from .todos import (
    TODO_DONE,
    TODO_OPEN,
    TodoEntry,
    completion_day_bucket,
    format_daily_done_report,
    format_due_badge,
    format_todo_timeline,
)

if TYPE_CHECKING:
    from .sticky_notes import StickyNotes, StickyNoteWindow


def populate_due_presets_menu(menu: QMenu, current_due: str, setter) -> None:
    now = datetime.now()
    presets = [
        ("15 分钟后", (now + timedelta(minutes=15)).isoformat(timespec="seconds")),
        ("30 分钟后", (now + timedelta(minutes=30)).isoformat(timespec="seconds")),
        ("1 小时后", (now + timedelta(hours=1)).isoformat(timespec="seconds")),
        (
            "今天 18:00",
            now.replace(hour=18, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
            if now.hour < 18
            else (now + timedelta(hours=2)).isoformat(timespec="seconds"),
        ),
        (
            "明天 09:30",
            (now + timedelta(days=1)).replace(hour=9, minute=30, second=0, microsecond=0).isoformat(timespec="seconds"),
        ),
    ]
    for label, iso_val in presets:
        menu.addAction(label, lambda _=False, v=iso_val: setter(v))
    if current_due:
        menu.addSeparator()
        menu.addAction("清除提醒时间", lambda: setter(""))


class TodoRowWidget(QFrame):
    toggled = Signal(object)
    star_toggled = Signal(object)
    due_changed = Signal(object, str)
    comment_clicked = Signal(object, QPoint)
    activated = Signal(object)

    def __init__(self, entry: TodoEntry, swatch: str, comment_thread: CommentThread | None = None) -> None:
        super().__init__()
        self.entry = entry
        self.comment_thread = comment_thread
        self.setObjectName("TodoRow")
        self.setCursor(Qt.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(9, 7, 9, 7)
        row.setSpacing(7)

        self.check_btn = QToolButton()
        self.check_btn.setObjectName("TodoCheckBtn")
        self.check_btn.setText(TODO_DONE if entry.done else TODO_OPEN)
        self.check_btn.setProperty("done", entry.done)
        self.check_btn.setCursor(Qt.PointingHandCursor)
        self.check_btn.setFixedSize(22, 22)
        self.check_btn.setToolTip("点击切换完成状态")
        self.check_btn.clicked.connect(lambda: self.toggled.emit(self.entry))
        row.addWidget(self.check_btn, 0, Qt.AlignTop)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(3)

        top_line = QHBoxLayout()
        top_line.setContentsMargins(0, 0, 0, 0)
        top_line.setSpacing(5)

        self.text_label = QLabel(entry.content)
        self.text_label.setObjectName("TodoTextDone" if entry.done else "TodoTextOpen")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(Qt.PlainText)
        if entry.done:
            font = self.text_label.font()
            font.setStrikeOut(True)
            self.text_label.setFont(font)
        top_line.addWidget(self.text_label, 1)

        if entry.due_at:
            due_text, overdue = format_due_badge(entry.due_at, done=entry.done)
            if due_text:
                due_lbl = QLabel(due_text)
                due_lbl.setObjectName("TodoDueBadge")
                due_lbl.setProperty("overdue", overdue)
                top_line.addWidget(due_lbl, 0, Qt.AlignTop)
        body.addLayout(top_line)

        # Timestamp line (加入时间 / 完成时间 / 耗时 / 挂起天数)
        timeline_str, is_stale = format_todo_timeline(entry.created_at, entry.completed_at)
        time_lbl = QLabel(timeline_str)
        time_lbl.setObjectName("TodoTimeInfo")
        time_lbl.setProperty("stale", is_stale)
        time_lbl.setTextFormat(Qt.PlainText)
        body.addWidget(time_lbl)

        # Latest progress update / comment inline preview
        if comment_thread is not None and comment_thread.latest_item is not None:
            latest = comment_thread.latest_item
            t_short = format_comment_time(latest.created_at)
            extra = f"（共 {len(comment_thread.items)} 条）" if len(comment_thread.items) > 1 else ""
            preview_txt = latest.text.replace("\n", " ")
            if len(preview_txt) > 54:
                preview_txt = preview_txt[:54] + "…"
            c_lbl = QLabel(f"↳ {t_short}：{preview_txt}{extra}")
            c_lbl.setObjectName("TodoCommentPreview")
            c_lbl.setWordWrap(True)
            c_lbl.setTextFormat(Qt.PlainText)
            body.addWidget(c_lbl)

        meta = QHBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(5)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {swatch}; font-size: 10px;")
        meta.addWidget(dot)

        page_num = entry.spread * 2 + (1 if entry.side == "left" else 2)
        loc = f"第 {page_num} 页 · {entry.source_title}"
        if entry.on_desktop:
            loc += " · 桌面"
        if entry.archived_note:
            loc += " · 已归档"
        source_lbl = QLabel(loc)
        source_lbl.setObjectName("TodoMeta")
        source_lbl.setTextFormat(Qt.PlainText)
        meta.addWidget(source_lbl, 1)
        body.addLayout(meta)
        row.addLayout(body, 1)

        right_col = QHBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(2)

        self.star_btn = QToolButton()
        self.star_btn.setObjectName("TodoStarBtn")
        self.star_btn.setText("★" if entry.starred else "☆")
        self.star_btn.setProperty("starred", entry.starred)
        self.star_btn.setCursor(Qt.PointingHandCursor)
        self.star_btn.setFixedSize(22, 22)
        self.star_btn.setToolTip("置顶为今日重点")
        self.star_btn.clicked.connect(lambda: self.star_toggled.emit(self.entry))
        right_col.addWidget(self.star_btn)

        c_count = len(comment_thread.items) if comment_thread is not None else 0
        self.comment_btn = QToolButton()
        self.comment_btn.setObjectName("TodoCommentBtn")
        self.comment_btn.setText(f"💬{c_count}" if c_count > 0 else "💬")
        self.comment_btn.setProperty("hasComments", c_count > 0)
        self.comment_btn.setCursor(Qt.PointingHandCursor)
        self.comment_btn.setToolTip("记录或查看该待办的跟进进展 / 评论")
        self.comment_btn.clicked.connect(
            lambda: self.comment_clicked.emit(
                self.entry,
                self.comment_btn.mapToGlobal(self.comment_btn.rect().bottomLeft()),
            )
        )
        right_col.addWidget(self.comment_btn)

        self.due_btn = QToolButton()
        self.due_btn.setObjectName("TodoJumpBtn")
        self.due_btn.setText("⏰")
        self.due_btn.setCursor(Qt.PointingHandCursor)
        self.due_btn.setToolTip("设置定时提醒")
        self.due_btn.clicked.connect(self._open_due_menu)
        right_col.addWidget(self.due_btn)

        jump_btn = QToolButton()
        jump_btn.setObjectName("TodoJumpBtn")
        jump_btn.setText("定位")
        jump_btn.setCursor(Qt.PointingHandCursor)
        jump_btn.setToolTip("跳转到原便签或对应书页")
        jump_btn.clicked.connect(lambda: self.activated.emit(self.entry))
        right_col.addWidget(jump_btn)
        row.addLayout(right_col)

    def _open_due_menu(self) -> None:
        menu = QMenu(self)
        populate_due_presets_menu(
            menu,
            self.entry.due_at,
            lambda val: self.due_changed.emit(self.entry, val),
        )
        menu.exec(self.due_btn.mapToGlobal(self.due_btn.rect().bottomLeft()))

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit(self.entry)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TodoBoardWidget(QFrame):
    """双向同步待办清单看板（含加入/完成时间、耗时、置顶、提醒、按日完成分组与日报写入）."""

    def __init__(self, notes: StickyNotes, *, compact: bool = False) -> None:
        super().__init__()
        self.notes = notes
        self.compact = compact
        self.status_filter = "open"
        self.scope_filter = "all"
        self.sort_mode = "smart"
        self.setObjectName("TodoBoard")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        if not compact:
            top = QHBoxLayout()
            title = QLabel("待办清单")
            title.setObjectName("DrawerHeading")
            top.addWidget(title)
            self.summary_label = QLabel()
            self.summary_label.setObjectName("DrawerSub")
            top.addWidget(self.summary_label)
            top.addStretch()
            pop_btn = QPushButton("弹出桌面小窗")
            pop_btn.setObjectName("DrawerMiniBtn")
            pop_btn.setCursor(Qt.PointingHandCursor)
            pop_btn.clicked.connect(self.notes.open_todo_window)
            top.addWidget(pop_btn)
            root.addLayout(top)
        else:
            self.summary_label = QLabel()
            self.summary_label.hide()

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        self.quick_input = QLineEdit()
        self.quick_input.setObjectName("QuickTodoInput")
        self.quick_input.setPlaceholderText("＋ 输入新待办，回车记录加入时间…")
        self.quick_input.returnPressed.connect(self._submit_quick_todo)
        quick_row.addWidget(self.quick_input, 1)
        add_btn = QPushButton("添加")
        add_btn.setObjectName("TodoActionBtn")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(self._submit_quick_todo)
        quick_row.addWidget(add_btn)
        root.addLayout(quick_row)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(4)
        self.status_group = QButtonGroup(self)
        self.status_buttons: dict[str, QPushButton] = {}
        for key, label in (("open", "未完成"), ("all", "全部"), ("done", "已完成")):
            btn = QPushButton(label)
            btn.setObjectName("TodoPill")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if key == "open":
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, k=key: self._set_status_filter(k))
            self.status_group.addButton(btn)
            self.status_buttons[key] = btn
            filter_row.addWidget(btn)

        filter_row.addStretch()
        self.sort_btn = QPushButton("排序：重点")
        self.sort_btn.setObjectName("TodoPill")
        self.sort_btn.setCursor(Qt.PointingHandCursor)
        self.sort_btn.setToolTip("切换排序：重点优先 / 最新加入 / 挂起最久 / 最近完成")
        self.sort_btn.clicked.connect(self._cycle_sort)
        filter_row.addWidget(self.sort_btn)

        self.scope_btn = QPushButton("全本")
        self.scope_btn.setObjectName("TodoPill")
        self.scope_btn.setCursor(Qt.PointingHandCursor)
        self.scope_btn.setToolTip("切换范围：全本 / 当前页 / 桌面签")
        self.scope_btn.clicked.connect(self._cycle_scope)
        filter_row.addWidget(self.scope_btn)
        root.addLayout(filter_row)

        # Daily Done Review Bar
        self.review_bar = QFrame()
        review_layout = QHBoxLayout(self.review_bar)
        review_layout.setContentsMargins(0, 0, 0, 0)
        review_layout.setSpacing(6)
        self.review_status = QLabel()
        self.review_status.setObjectName("DrawerSub")
        review_layout.addWidget(self.review_status, 1)

        write_diary_btn = QPushButton("写入今日书页日记")
        write_diary_btn.setObjectName("DrawerMiniBtn")
        write_diary_btn.setCursor(Qt.PointingHandCursor)
        write_diary_btn.setToolTip("将今天已完成的事项与耗时一键归档进当前书页日记")
        write_diary_btn.clicked.connect(self._write_done_to_diary)
        review_layout.addWidget(write_diary_btn)

        copy_report_btn = QPushButton("复制日报")
        copy_report_btn.setObjectName("DrawerMiniBtn")
        copy_report_btn.setCursor(Qt.PointingHandCursor)
        copy_report_btn.clicked.connect(self._copy_done_report)
        review_layout.addWidget(copy_report_btn)
        self.review_bar.hide()
        root.addWidget(self.review_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget#TodoListContainer { background: transparent; border: 0; }")
        self.container = QWidget()
        self.container.setObjectName("TodoListContainer")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 2, 2, 4)
        self.list_layout.setSpacing(6)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.apply_theme(self.notes.theme)
        self.notes.todos_changed.connect(self.refresh)
        self.notes.comments_changed.connect(self.refresh)
        self.notes.theme_changed.connect(self.apply_theme)
        self.refresh()

    def apply_theme(self, theme: BookTheme) -> None:
        self.setStyleSheet(build_drawer_stylesheet(theme))

    def _submit_quick_todo(self) -> None:
        text = self.quick_input.text().strip()
        if not text:
            return
        self.quick_input.clear()
        self.notes.quick_add_todo(text)

    def _set_status_filter(self, key: str) -> None:
        self.status_filter = key
        self.refresh()

    def _cycle_scope(self) -> None:
        order = ("all", "spread", "desktop")
        labels = {"all": "全本", "spread": "当前页", "desktop": "桌面签"}
        idx = (order.index(self.scope_filter) + 1) % len(order)
        self.scope_filter = order[idx]
        self.scope_btn.setText(labels[self.scope_filter])
        self.refresh()

    def _cycle_sort(self) -> None:
        order = ("smart", "newest", "oldest", "done_recent")
        labels = {
            "smart": "排序：重点",
            "newest": "排序：最新加入",
            "oldest": "排序：挂起最久",
            "done_recent": "排序：最近完成",
        }
        idx = (order.index(self.sort_mode) + 1) % len(order)
        self.sort_mode = order[idx]
        self.sort_btn.setText(labels[self.sort_mode])
        self.refresh()

    def _sort_items(self, items: list[TodoEntry], *, for_done: bool = False) -> list[TodoEntry]:
        if for_done or self.sort_mode == "done_recent":
            return sorted(items, key=lambda e: (e.completed_at or "", e.created_at or ""), reverse=True)
        if self.sort_mode == "newest":
            return sorted(items, key=lambda e: e.created_at or "", reverse=True)
        if self.sort_mode == "oldest":
            return sorted(items, key=lambda e: e.created_at or "9999")
        # smart: starred first, then has due_at (earliest first), then newest created
        return sorted(
            items,
            key=lambda e: (
                0 if e.starred else 1,
                0 if e.due_at else 1,
                e.due_at or "9999",
            ),
        )

    def _write_done_to_diary(self) -> None:
        ok = self.notes.write_today_done_to_diary()
        self.review_status.setText("✓ 已写入今日书页日记" if ok else "今天暂无完成项")
        QTimer.singleShot(2000, self, self.refresh)

    def _copy_done_report(self) -> None:
        report = format_daily_done_report(
            self.notes.collect_all_todos(),
            latest_comment_for=self.notes.latest_todo_comment_text,
        )
        if report:
            QApplication.clipboard().setText(report)
            self.review_status.setText("✓ 已复制日报到剪贴板")
            QTimer.singleShot(2000, self, self.refresh)

    def refresh(self) -> None:
        all_items = self.notes.collect_all_todos()
        if self.scope_filter == "spread":
            scoped = [item for item in all_items if item.spread == self.notes.active_spread]
        elif self.scope_filter == "desktop":
            scoped = [item for item in all_items if item.on_desktop]
        else:
            scoped = all_items

        open_items = self._sort_items([item for item in scoped if not item.done], for_done=False)
        done_items = self._sort_items([item for item in scoped if item.done], for_done=True)
        self.status_buttons["open"].setText(f"未完成 {len(open_items)}")
        self.status_buttons["all"].setText(f"全部 {len(scoped)}")
        self.status_buttons["done"].setText(f"已完成 {len(done_items)}")
        self.summary_label.setText(f"待办 {len(open_items)} · 已完 {len(done_items)}")

        today_report = format_daily_done_report(all_items)
        show_review = bool(today_report) and self.status_filter in ("done", "all")
        self.review_bar.setVisible(show_review)
        if show_review:
            today_cnt = sum(
                1 for e in all_items if e.done and completion_day_bucket(e.completed_at) == "今天完成"
            )
            self.review_status.setText(f"今日已完成 {today_cnt} 项")

        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            if widget := child.widget():
                widget.deleteLater()

        if self.status_filter == "open":
            shown = open_items
        elif self.status_filter == "done":
            shown = done_items
        else:
            shown = open_items + done_items

        if not shown:
            empty = QLabel(
                "还没有待办事项\n\n在上方输入回车即可记录加入时间，或在任意便签 / 书页里\n输入 [] 加空格创建待办项。"
                if not scoped
                else ("没有未完成的待办，干得漂亮！" if self.status_filter == "open" else "还没有已完成的待办。")
            )
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setObjectName("DrawerSub")
            empty.setStyleSheet("padding: 28px 10px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        if self.status_filter == "done":
            current_bucket = ""
            for item in done_items:
                bucket = completion_day_bucket(item.completed_at)
                if bucket != current_bucket:
                    current_bucket = bucket
                    hdr = QLabel(f"── {bucket} ──")
                    hdr.setObjectName("DoneDateHeader")
                    self.list_layout.addWidget(hdr)
                self._append_row(item)
        else:
            for item in shown:
                self._append_row(item)

        self.list_layout.addStretch()

    def _append_row(self, item: TodoEntry) -> None:
        swatch = self.notes.color_swatch(item.color)
        c_thread = self.notes.comments.for_todo(item.ledger_key)
        row = TodoRowWidget(item, swatch, comment_thread=c_thread)
        row.toggled.connect(self.notes.toggle_todo_entry)
        row.star_toggled.connect(self.notes.toggle_todo_star)
        row.due_changed.connect(self.notes.set_todo_due)
        row.comment_clicked.connect(
            lambda ent, pt: self.notes.open_todo_comment_popup(ent, pt, parent=self)
        )
        row.activated.connect(self._jump_to_entry)
        self.list_layout.addWidget(row)

    def _jump_to_entry(self, entry: TodoEntry) -> None:
        self.notes.jump_to_todo(entry, prefer_desktop=self.compact)


class TodoFloatingWindow(QWidget):
    """可常驻贴在桌面上的独立高颜值待办清单小窗."""

    def __init__(self, notes: StickyNotes) -> None:
        window_type = Qt.Tool if notes.tray else Qt.Window
        super().__init__(None, window_type | Qt.FramelessWindowHint)
        self.notes = notes
        self._drag_origin = QPoint()
        self._drag_geom = QRect()
        self.setObjectName("TodoFloatingWindow")
        self.setWindowTitle("待办清单 · Slipbook")
        self.setMinimumSize(300, 280)
        self.resize(368, 480)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

        self.header = QFrame()
        self.header.setObjectName("TodoFloatHeader")
        self.header.setFixedHeight(38)
        self.header.setCursor(Qt.SizeAllCursor)
        bar = QHBoxLayout(self.header)
        bar.setContentsMargins(12, 0, 7, 0)
        bar.setSpacing(6)

        title = QLabel("☑ 待办清单")
        title.setObjectName("TodoFloatTitle")
        title.setAttribute(Qt.WA_TransparentForMouseEvents)
        bar.addWidget(title)

        self.count_badge = QLabel("0")
        self.count_badge.setObjectName("TodoFloatCount")
        self.count_badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        bar.addWidget(self.count_badge)
        bar.addStretch()

        book_btn = QToolButton()
        book_btn.setObjectName("TodoHeaderBtn")
        book_btn.setText("📖 便签簿")
        book_btn.setCursor(Qt.PointingHandCursor)
        book_btn.setToolTip("打开双页便签簿")
        book_btn.setFixedHeight(26)
        book_btn.clicked.connect(self.notes.open_book)
        bar.addWidget(book_btn)

        self.pin_btn = QToolButton()
        self.pin_btn.setObjectName("TodoHeaderBtn")
        self.pin_btn.setText("\ue718")
        self.pin_btn.setFont(QFont("Segoe MDL2 Assets", 10))
        self.pin_btn.setCheckable(True)
        self.pin_btn.setChecked(True)
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.setFixedSize(26, 26)
        self.pin_btn.setToolTip("取消置顶 / 置顶")
        self.pin_btn.toggled.connect(self._toggle_pin)
        bar.addWidget(self.pin_btn)

        close_btn = QToolButton()
        close_btn.setObjectName("TodoHeaderBtn")
        close_btn.setText("×")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedSize(26, 26)
        close_btn.setToolTip("收起待办小窗")
        close_btn.clicked.connect(self.close)
        bar.addWidget(close_btn)
        layout.addWidget(self.header)

        self.board = TodoBoardWidget(notes, compact=True)
        layout.addWidget(self.board, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(12, 2, 3, 3)
        self.footer_hint = QLabel("自动记录加入与完成时间 · 点击定位回原处")
        self.footer_hint.setObjectName("DrawerSub")
        footer.addWidget(self.footer_hint, 1)
        grip = QSizeGrip(self)
        grip.setFixedSize(14, 14)
        footer.addWidget(grip)
        layout.addLayout(footer)

        self.header.installEventFilter(self)
        self.apply_theme(self.notes.theme)
        self.notes.todos_changed.connect(self._update_count)
        self.notes.theme_changed.connect(self.apply_theme)
        self._update_count()

    def apply_theme(self, theme: BookTheme) -> None:
        self.setStyleSheet(build_todo_window_stylesheet(theme) + build_drawer_stylesheet(theme))

    def _update_count(self) -> None:
        pending = sum(1 for item in self.notes.collect_all_todos() if not item.done)
        self.count_badge.setText(f"{pending} 待办" if pending else "全部完成")

    def _toggle_pin(self, pinned: bool) -> None:
        geom = self.geometry()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, pinned)
        self.setGeometry(geom)
        self.show()
        self.notes.save_timer.start()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self.header:
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._drag_origin = event.globalPosition().toPoint()
                self._drag_geom = self.geometry()
                return True
            if event.type() == QEvent.MouseMove and event.buttons() & Qt.LeftButton and self._drag_geom.isValid():
                self.move(self._drag_geom.topLeft() + (event.globalPosition().toPoint() - self._drag_origin))
                return True
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._drag_geom = QRect()
                self.notes.save_timer.start()
                return True
        return super().eventFilter(watched, event)

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        self.notes.save_timer.start()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.notes.save_timer.start()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if not self.notes.quitting:
            self.hide()
            self.notes.save_timer.start()
            event.ignore()
            return
        super().closeEvent(event)


class CollectionDrawerWidget(QFrame):
    """全局「归档盒」与「纸篓」侧栏（支持无弹窗长按烧毁）."""

    def __init__(self, notes: StickyNotes, *, trash_mode: bool) -> None:
        super().__init__()
        self.notes = notes
        self.trash_mode = trash_mode
        self.setObjectName("CollectionDrawer")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        top = QHBoxLayout()
        heading = QLabel("纸篓" if trash_mode else "归档盒")
        heading.setObjectName("DrawerHeading")
        top.addWidget(heading)
        self.count_label = QLabel()
        self.count_label.setObjectName("DrawerSub")
        top.addWidget(self.count_label)
        top.addStretch()
        if trash_mode:
            self.empty_trash_btn = HoldBurnButton("🔥 按住清空", self)
            self.empty_trash_btn.setObjectName("DrawerDangerBtn")
            self.empty_trash_btn.burned.connect(self.notes.empty_trash_now)
            top.addWidget(self.empty_trash_btn)
        root.addLayout(top)

        subtitle = QLabel(
            "所有页移入纸篓的便签都在这里，恢复后会回到原书页。"
            if trash_mode
            else "暂时收起的便签统一存放在此，随时可放回原书页或桌面。"
        )
        subtitle.setWordWrap(True)
        subtitle.setObjectName("DrawerSub")
        root.addWidget(subtitle)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget#DrawerList { background: transparent; border: 0; }")
        self.container = QWidget()
        self.container.setObjectName("DrawerList")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 2, 2, 4)
        self.list_layout.setSpacing(7)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.apply_theme(self.notes.theme)
        self.notes.theme_changed.connect(self.apply_theme)

    def apply_theme(self, theme: BookTheme) -> None:
        self.setStyleSheet(build_drawer_stylesheet(theme))

    def refresh(self) -> None:
        if self.trash_mode:
            items = [w for w in reversed(self.notes.windows) if w.trashed]
            self.empty_trash_btn.setEnabled(bool(items))
        else:
            items = [w for w in reversed(self.notes.windows) if w.archived and not w.trashed]

        self.count_label.setText(f"共 {len(items)} 张")
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            if widget := child.widget():
                widget.deleteLater()

        if not items:
            empty = QLabel("纸篓是空的。" if self.trash_mode else "还没有归档的便签。")
            empty.setAlignment(Qt.AlignCenter)
            empty.setObjectName("DrawerSub")
            empty.setStyleSheet("padding: 32px 8px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        for note in items:
            card = QFrame()
            card.setObjectName("DrawerCard")
            vbox = QVBoxLayout(card)
            vbox.setContentsMargins(10, 8, 10, 8)
            vbox.setSpacing(5)

            head = QHBoxLayout()
            swatch = QLabel("●")
            swatch.setStyleSheet(f"color: {note.paper_colors[2]}; font-size: 13px;")
            head.addWidget(swatch)
            title = QLabel(note.display_title())
            title.setTextFormat(Qt.PlainText)
            title.setStyleSheet("font-weight: 600; font-size: 12.5px;")
            head.addWidget(title, 1)
            page_no = note.book_spread * 2 + (1 if note.book_page == "left" else 2)
            loc = QLabel(f"原第 {page_no} 页")
            loc.setObjectName("DrawerSub")
            head.addWidget(loc)
            vbox.addLayout(head)

            snippet_raw = " ".join(note.editor.toPlainText().splitlines()).strip()
            if snippet_raw:
                snippet = QLabel(snippet_raw[:90] + ("…" if len(snippet_raw) > 90 else ""))
                snippet.setWordWrap(True)
                snippet.setTextFormat(Qt.PlainText)
                snippet.setObjectName("DrawerSub")
                vbox.addWidget(snippet)

            actions = QHBoxLayout()
            actions.addStretch()
            if self.trash_mode:
                restore_btn = QPushButton("恢复到原页")
                restore_btn.setObjectName("DrawerMiniBtn")
                restore_btn.setCursor(Qt.PointingHandCursor)
                restore_btn.clicked.connect(lambda _=False, n=note: self.notes.book.restore_note(n))
                actions.addWidget(restore_btn)

                burn_btn = HoldBurnButton("🔥 按住烧毁", card)
                burn_btn.setObjectName("DrawerDangerBtn")
                burn_btn.burned.connect(lambda n=note, c=card: self.notes.burn_note_now(n, c))
                actions.addWidget(burn_btn)
            else:
                back_btn = QPushButton("放回原书页")
                back_btn.setObjectName("DrawerMiniBtn")
                back_btn.setCursor(Qt.PointingHandCursor)
                back_btn.clicked.connect(lambda _=False, n=note: self.notes.book.toggle_archived(n))
                actions.addWidget(back_btn)

                desk_btn = QPushButton("贴到桌面")
                desk_btn.setObjectName("DrawerMiniBtn")
                desk_btn.setCursor(Qt.PointingHandCursor)
                desk_btn.clicked.connect(lambda _=False, n=note: self.notes.book.take_out(n))
                actions.addWidget(desk_btn)

                trash_btn = QPushButton("移到纸篓")
                trash_btn.setObjectName("DrawerDangerBtn")
                trash_btn.setCursor(Qt.PointingHandCursor)
                trash_btn.clicked.connect(lambda _=False, n=note, c=card: self.notes.move_to_trash(n, c))
                actions.addWidget(trash_btn)

            vbox.addLayout(actions)
            self.list_layout.addWidget(card)
        self.list_layout.addStretch()


class SearchDrawerWidget(QFrame):
    """全局搜索与折角标记筛选侧栏."""

    def __init__(self, notes: StickyNotes) -> None:
        super().__init__()
        self.notes = notes
        self.setObjectName("SearchDrawer")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(6)

        self.header_label = QLabel("搜索结果")
        self.header_label.setObjectName("DrawerHeading")
        root.addWidget(self.header_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget#SearchList { background: transparent; border: 0; }")
        self.container = QWidget()
        self.container.setObjectName("SearchList")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 2, 2, 4)
        self.list_layout.setSpacing(6)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.apply_theme(self.notes.theme)
        self.notes.theme_changed.connect(self.apply_theme)

    def apply_theme(self, theme: BookTheme) -> None:
        self.setStyleSheet(build_drawer_stylesheet(theme))

    def refresh(self, query: str, *, marked_only: bool = False) -> None:
        q = query.strip().casefold()
        self.header_label.setText("折角标记筛选" if (marked_only and not q) else "全书搜索结果")

        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            if widget := child.widget():
                widget.deleteLater()

        note_hits: list[StickyNoteWindow] = []
        for note in reversed(self.notes.windows):
            if note.trashed:
                continue
            if marked_only and not note.marked:
                continue
            if not q or q in note.display_title().casefold() or q in note.editor.toPlainText().casefold():
                note_hits.append(note)

        diary_hits: list[tuple[int, str, int, str]] = []
        if q and not marked_only:
            for spread_idx, spread in enumerate(self.notes.spreads):
                meta = self.notes.spread_meta(spread_idx)
                for side in ("left", "right"):
                    header_text = meta.left_header if side == "left" else meta.right_header
                    if header_text and q in header_text.casefold():
                        diary_hits.append((spread_idx, side, 0, f"[页眉] {header_text}"))
                    for line_idx, line in enumerate(spread[side].splitlines()):
                        if q in line.casefold():
                            diary_hits.append((spread_idx, side, line_idx, line.strip()))
                            break

        comment_hits: list[tuple[CommentThread, str]] = []
        if q and not marked_only:
            for th in self.notes.comments.threads:
                matched_txt = next(
                    (it.text for it in reversed(th.items) if q in it.text.casefold()),
                    "",
                )
                if not matched_txt and th.quote and q in th.quote.casefold() and th.latest_item:
                    matched_txt = th.latest_item.text
                if matched_txt:
                    comment_hits.append((th, matched_txt))

        if not note_hits and not diary_hits and not comment_hits:
            empty = QLabel("没有找到匹配的便签、日记或批注内容。")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setObjectName("DrawerSub")
            empty.setStyleSheet("padding: 32px 8px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        if comment_hits:
            sec = QLabel(f"💬 进展与批注命中（{len(comment_hits)}）")
            sec.setObjectName("SearchSection")
            self.list_layout.addWidget(sec)
            for th, txt in comment_hits:
                desc = self.notes.describe_comment_target(th)
                snip = txt.replace("\n", " ")[:54] + ("…" if len(txt) > 54 else "")
                btn = QPushButton(f"{desc}\n💬 {snip}")
                btn.setObjectName("SearchHit")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _=False, thread=th: self.notes.jump_to_comment_thread(thread))
                self.list_layout.addWidget(btn)

        if diary_hits:
            sec = QLabel(f"📖 书页日记命中（{len(diary_hits)}）")
            sec.setObjectName("SearchSection")
            self.list_layout.addWidget(sec)
            for spread_idx, side, line_idx, line_preview in diary_hits:
                page_no = spread_idx * 2 + (1 if side == "left" else 2)
                snippet = line_preview[:56] + ("…" if len(line_preview) > 56 else "")
                btn = QPushButton(f"第 {page_no} 页日记\n{snippet}")
                btn.setObjectName("SearchHit")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(
                    lambda _=False, s=spread_idx, sd=side, ln=line_idx: self.notes.book.jump_to_diary(s, sd, ln)
                )
                self.list_layout.addWidget(btn)

        if note_hits:
            sec = QLabel(f"📝 便签命中（{len(note_hits)}）")
            sec.setObjectName("SearchSection")
            self.list_layout.addWidget(sec)
            for note in note_hits:
                page_no = note.book_spread * 2 + (1 if note.book_page == "left" else 2)
                tags = [f"第 {page_no} 页"]
                if note.marked:
                    tags.append("折角标记")
                if note.completed:
                    tags.append("已完成")
                if note.archived:
                    tags.append("已归档")
                body = " ".join(note.editor.toPlainText().splitlines()).strip()
                preview = (body[:52] + "…") if len(body) > 52 else body
                label = f"{note.display_title()}  ({' · '.join(tags)})"
                if preview and preview != note.display_title():
                    label += f"\n{preview}"
                btn = QPushButton(label)
                btn.setObjectName("SearchHit")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _=False, n=note: self.notes.book.jump_to_note(n))
                self.list_layout.addWidget(btn)

        self.list_layout.addStretch()


class SpreadThumbnailCard(QFrame):
    selected = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, notes: StickyNotes, index: int) -> None:
        super().__init__()
        self.notes = notes
        self.index = index
        self.is_active = index == notes.active_spread
        t = notes.theme
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(244, 168)
        border = t.accent if self.is_active else t.card_border
        width = "2px" if self.is_active else "1px"
        bg = t.card_bg
        self.setStyleSheet(
            f"QFrame {{ background: {bg}; border: {width} solid {border}; border-radius: 10px; }}"
            f"QFrame:hover {{ border-color: {t.accent}; background: {t.card_hover_bg}; }}"
        )

        spread = notes.spreads[index]
        meta = notes.spread_meta(index)
        self.page_notes = [
            w for w in notes.windows if not w.trashed and not w.archived and w.book_spread == index
        ]
        is_blank = (
            len(notes.spreads) > 1
            and not spread["left"].strip()
            and not spread["right"].strip()
            and not meta.left_header.strip()
            and not meta.right_header.strip()
            and not any(w.book_spread == index and not w.trashed for w in notes.windows)
        )
        if is_blank:
            del_btn = QToolButton(self)
            del_btn.setText("×")
            del_btn.setToolTip("删除这组空白页")
            del_btn.setCursor(Qt.PointingHandCursor)
            del_btn.setFixedSize(20, 20)
            del_btn.move(self.width() - 25, 5)
            del_btn.setStyleSheet(
                "QToolButton { background: rgba(225,29,72,22); color: #E11D48; border: 0; border-radius: 10px; font-weight: bold; }"
                "QToolButton:hover { background: rgba(225,29,72,55); }"
            )
            del_btn.clicked.connect(lambda: self.delete_requested.emit(self.index))

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.selected.emit(self.index)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        t = self.notes.theme
        spread = self.notes.spreads[self.index]
        meta = self.notes.spread_meta(self.index)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            book_rect = QRectF(12, 10, self.width() - 24, 112)
            mid_x = book_rect.center().x()
            painter.setPen(QPen(QColor(t.page_border), 1))
            painter.setBrush(QColor(t.page_bg))
            painter.drawRoundedRect(book_rect, 5, 5)
            painter.drawLine(QPoint(round(mid_x), round(book_rect.top())), QPoint(round(mid_x), round(book_rect.bottom())))

            for side_idx, side in enumerate(("left", "right")):
                half = QRectF(
                    book_rect.left() + (0 if side_idx == 0 else book_rect.width() / 2),
                    book_rect.top(),
                    book_rect.width() / 2,
                    book_rect.height(),
                )
                lines = [ln for ln in spread[side].splitlines() if ln.strip()]
                painter.setPen(QPen(QColor(t.subtle_ink), 1.2))
                for row in range(min(6, len(lines))):
                    y = half.top() + 16 + row * 12
                    w = min(half.width() - 16, max(18.0, len(lines[row]) * 3.2))
                    painter.drawLine(QPoint(round(half.left() + 8), round(y)), QPoint(round(half.left() + 8 + w), round(y)))

                side_notes = [n for n in self.page_notes if n.book_page == side]
                for idx, note in enumerate(side_notes[:6]):
                    paper, _, border = note.paper_colors
                    bx = note.book_position[0] if note.book_position else (12 + (idx % 2) * 140)
                    by = note.book_position[1] if note.book_position else (12 + (idx // 2) * 110)
                    nx = half.left() + 6 + min(half.width() - 32, bx * 0.17)
                    ny = half.top() + 14 + min(half.height() - 28, by * 0.17)
                    card_r = QRectF(nx, ny, 24, 19)
                    painter.setPen(QPen(QColor(border), 0.9))
                    painter.setBrush(QColor(paper))
                    painter.drawRoundedRect(card_r, 2, 2)
                    if note.marked:
                        painter.setBrush(QColor("#F59E0B"))
                        painter.drawPolygon(
                            QPolygonF(
                                [
                                    QPoint(round(card_r.left()), round(card_r.bottom() - 5)),
                                    QPoint(round(card_r.left() + 5), round(card_r.bottom())),
                                    QPoint(round(card_r.left()), round(card_r.bottom())),
                                ]
                            )
                        )

            font = QFont("Microsoft YaHei UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(t.ink))
            p_label = f"第 {self.index * 2 + 1}–{self.index * 2 + 2} 页"
            if self.is_active:
                p_label += " · 当前"
            painter.drawText(QRect(12, 126, self.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, p_label)

            sub_parts = [h for h in (meta.left_header.strip(), meta.right_header.strip()) if h]
            sub = " / ".join(sub_parts) if sub_parts else f"{len(self.page_notes)} 张便签"
            font_sub = QFont("Microsoft YaHei UI", 8)
            painter.setFont(font_sub)
            painter.setPen(QColor(t.muted_ink))
            elided = painter.fontMetrics().elidedText(sub, Qt.ElideRight, self.width() - 24)
            painter.drawText(QRect(12, 144, self.width() - 24, 16), Qt.AlignLeft | Qt.AlignVCenter, elided)


class SpreadOverviewDialog(QDialog):
    """双页缩略图目录总览."""

    def __init__(self, notes: StickyNotes, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.notes = notes
        t = notes.theme
        self.setWindowTitle("便签簿目录总览")
        self.resize(830, 510)
        self.setStyleSheet(f"""
            QDialog {{ background: {t.desk_bg}; }}
            QLabel#OverviewTitle {{ color: {t.ink}; font: 700 18px 'Microsoft YaHei UI'; }}
            QPushButton#OverviewBtn {{
                background: {t.pill_bg}; border: 1px solid {t.pill_border}; border-radius: 7px;
                padding: 6px 13px; font: 600 12.5px 'Microsoft YaHei UI'; color: {t.pill_fg};
            }}
            QPushButton#OverviewBtn:hover {{ background: {t.pill_hover_bg}; border-color: {t.accent}; }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 15, 18, 15)
        root.setSpacing(12)

        bar = QHBoxLayout()
        title = QLabel("📖 手帐页码目录")
        title.setObjectName("OverviewTitle")
        bar.addWidget(title)
        bar.addStretch()

        today_btn = QPushButton("＋ 新建今日页")
        today_btn.setObjectName("OverviewBtn")
        today_btn.setCursor(Qt.PointingHandCursor)
        today_btn.clicked.connect(self._add_today_spread)
        bar.addWidget(today_btn)

        blank_btn = QPushButton("＋ 新增空白页")
        blank_btn.setObjectName("OverviewBtn")
        blank_btn.setCursor(Qt.PointingHandCursor)
        blank_btn.clicked.connect(self._add_blank_spread)
        bar.addWidget(blank_btn)
        root.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget#OverviewGrid { background: transparent; border: 0; }")
        self.grid_host = QWidget()
        self.grid_host.setObjectName("OverviewGrid")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(2, 2, 2, 2)
        self.grid.setSpacing(12)
        self.scroll.setWidget(self.grid_host)
        root.addWidget(self.scroll, 1)

        self._populate()

    def _populate(self) -> None:
        while self.grid.count():
            child = self.grid.takeAt(0)
            if widget := child.widget():
                widget.deleteLater()

        for index in range(len(self.notes.spreads)):
            card = SpreadThumbnailCard(self.notes, index)
            card.selected.connect(self._select_spread)
            card.delete_requested.connect(self._delete_spread)
            self.grid.addWidget(card, index // 3, index % 3)

    def _select_spread(self, index: int) -> None:
        if self.notes.book:
            self.notes.book.turn_to_spread(index)
        self.accept()

    def _add_today_spread(self) -> None:
        if self.notes.book:
            self.notes.book.add_today_spread()
        self.accept()

    def _add_blank_spread(self) -> None:
        if self.notes.book:
            self.notes.book._add_spread()
        self.accept()

    def _delete_spread(self, index: int) -> None:
        if self.notes.delete_blank_spread(index):
            if self.notes.book:
                self.notes.book.reload_spreads()
            self._populate()
