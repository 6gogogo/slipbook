from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .todos import TODO_DONE, TODO_OPEN, TodoEntry

if TYPE_CHECKING:
    from .sticky_notes import StickyNotes, StickyNoteWindow


class TodoRowWidget(QFrame):
    toggled = Signal(object)
    activated = Signal(object)

    def __init__(self, entry: TodoEntry, swatch: str) -> None:
        super().__init__()
        self.entry = entry
        self.setObjectName("TodoRow")
        self.setCursor(Qt.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(9, 7, 9, 7)
        row.setSpacing(8)

        self.check_btn = QToolButton()
        self.check_btn.setObjectName("TodoCheckBtn")
        self.check_btn.setText(TODO_DONE if entry.done else TODO_OPEN)
        self.check_btn.setProperty("done", entry.done)
        self.check_btn.setCursor(Qt.PointingHandCursor)
        self.check_btn.setFixedSize(24, 24)
        self.check_btn.setToolTip("点击切换完成状态")
        self.check_btn.clicked.connect(lambda: self.toggled.emit(self.entry))
        row.addWidget(self.check_btn, 0, Qt.AlignTop)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(2)

        self.text_label = QLabel(entry.content)
        self.text_label.setObjectName("TodoTextDone" if entry.done else "TodoTextOpen")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(Qt.PlainText)
        if entry.done:
            font = self.text_label.font()
            font.setStrikeOut(True)
            self.text_label.setFont(font)
        body.addWidget(self.text_label)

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

        jump_btn = QToolButton()
        jump_btn.setObjectName("TodoJumpBtn")
        jump_btn.setText("定位")
        jump_btn.setCursor(Qt.PointingHandCursor)
        jump_btn.setToolTip("跳转到原便签或对应书页")
        jump_btn.clicked.connect(lambda: self.activated.emit(self.entry))
        row.addWidget(jump_btn, 0, Qt.AlignVCenter)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit(self.entry)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TodoBoardWidget(QFrame):
    """双向同步待办清单看板（既可嵌入便签簿侧栏，也可放进独立桌面待办小窗）."""

    def __init__(self, notes: StickyNotes, *, compact: bool = False) -> None:
        super().__init__()
        self.notes = notes
        self.compact = compact
        self.status_filter = "open"
        self.scope_filter = "all"
        self.setObjectName("TodoBoard")

        self.setStyleSheet("""
            QFrame#TodoBoard { background: #fbf5e6; border-left: 1px solid #d7c7a5; }
            QLineEdit#QuickTodoInput {
                background: #fffdf8; border: 1px solid #d5c5a3; border-radius: 6px;
                padding: 6px 9px; color: #2c261c; font: 13px 'Microsoft YaHei UI';
            }
            QLineEdit#QuickTodoInput:focus { border-color: #a8823c; background: #ffffff; }
            QPushButton#TodoPill {
                background: #efe6d1; border: 1px solid #d6c8a8; border-radius: 11px;
                padding: 3px 9px; font: 11.5px 'Microsoft YaHei UI'; color: #544730;
            }
            QPushButton#TodoPill:checked {
                background: #38493e; border-color: #38493e; color: #fff7e2; font-weight: 600;
            }
            QPushButton#TodoActionBtn {
                background: #38493e; color: #fff6df; border: 0; border-radius: 6px;
                padding: 6px 11px; font: 600 12px 'Microsoft YaHei UI';
            }
            QPushButton#TodoActionBtn:hover { background: #465b4d; }
            QFrame#TodoRow {
                background: #fffdf7; border: 1px solid #e3d6ba; border-radius: 7px;
            }
            QFrame#TodoRow:hover { background: #fff8e6; border-color: #c7a96b; }
            QToolButton#TodoCheckBtn {
                border: 0; background: transparent; font: 16px 'Segoe UI Symbol'; color: #966927;
            }
            QToolButton#TodoCheckBtn[done="true"] { color: #4c7545; }
            QLabel#TodoTextOpen { color: #2a241b; font: 13px 'Microsoft YaHei UI'; }
            QLabel#TodoTextDone { color: #877c68; font: 13px 'Microsoft YaHei UI'; }
            QLabel#TodoMeta { color: #7c6f56; font: 11px 'Microsoft YaHei UI'; }
            QToolButton#TodoJumpBtn {
                border: 1px solid #dfd2b5; background: #f8f0dc; border-radius: 4px;
                padding: 2px 6px; font: 11px 'Microsoft YaHei UI'; color: #58492f;
            }
            QToolButton#TodoJumpBtn:hover { background: #eeddb7; border-color: #b79654; }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        if not compact:
            top = QHBoxLayout()
            title = QLabel("待办清单")
            title.setStyleSheet("font: 700 15px 'Microsoft YaHei UI'; color: #2d261a;")
            top.addWidget(title)
            self.summary_label = QLabel()
            self.summary_label.setStyleSheet("font: 11.5px 'Microsoft YaHei UI'; color: #75674c;")
            top.addWidget(self.summary_label)
            top.addStretch()
            pop_btn = QPushButton("弹出桌面小窗")
            pop_btn.setCursor(Qt.PointingHandCursor)
            pop_btn.setStyleSheet(
                "QPushButton { background: #f4ebd6; border: 1px solid #cbb992; border-radius: 5px; "
                "padding: 3px 8px; font: 11.5px 'Microsoft YaHei UI'; color: #463a25; }"
                "QPushButton:hover { background: #eadbc0; }"
            )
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
        self.quick_input.setPlaceholderText("＋ 输入新待办，回车添加…")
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
        self.scope_btn = QPushButton("范围：全本")
        self.scope_btn.setObjectName("TodoPill")
        self.scope_btn.setCursor(Qt.PointingHandCursor)
        self.scope_btn.setToolTip("点击切换：全本 / 仅当前页 / 仅桌面便签")
        self.scope_btn.clicked.connect(self._cycle_scope)
        filter_row.addWidget(self.scope_btn)
        root.addLayout(filter_row)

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

        self.notes.todos_changed.connect(self.refresh)
        self.refresh()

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
        labels = {"all": "范围：全本", "spread": "范围：当前页", "desktop": "范围：桌面签"}
        idx = (order.index(self.scope_filter) + 1) % len(order)
        self.scope_filter = order[idx]
        self.scope_btn.setText(labels[self.scope_filter])
        self.refresh()

    def refresh(self) -> None:
        all_items = self.notes.collect_all_todos()
        if self.scope_filter == "spread":
            scoped = [item for item in all_items if item.spread == self.notes.active_spread]
        elif self.scope_filter == "desktop":
            scoped = [item for item in all_items if item.on_desktop]
        else:
            scoped = all_items

        open_items = [item for item in scoped if not item.done]
        done_items = [item for item in scoped if item.done]
        self.status_buttons["open"].setText(f"未完成 {len(open_items)}")
        self.status_buttons["all"].setText(f"全部 {len(scoped)}")
        self.status_buttons["done"].setText(f"已完成 {len(done_items)}")
        self.summary_label.setText(f"剩余 {len(open_items)} 项")

        if self.status_filter == "open":
            shown = open_items
        elif self.status_filter == "done":
            shown = done_items
        else:
            shown = open_items + done_items

        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            if widget := child.widget():
                widget.deleteLater()

        if not shown:
            empty = QLabel(
                "当前没有待办事项\n\n可在上方直接添加，或在任意便签 / 书页日记里\n输入 [] 加空格创建待办勾选行。"
                if not scoped
                else ("没有未完成的待办，全部搞定了！" if self.status_filter == "open" else "还没有已完成的待办。")
            )
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet("color: #85775d; font: 12.5px 'Microsoft YaHei UI'; padding: 28px 10px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        for item in shown:
            swatch = self.notes.color_swatch(item.color)
            row = TodoRowWidget(item, swatch)
            row.toggled.connect(self.notes.toggle_todo_entry)
            row.activated.connect(self._jump_to_entry)
            self.list_layout.addWidget(row)
        self.list_layout.addStretch()

    def _jump_to_entry(self, entry: TodoEntry) -> None:
        self.notes.jump_to_todo(entry, prefer_desktop=self.compact)


class TodoFloatingWindow(QWidget):
    """可常驻贴在桌面上的独立待办清单小窗."""

    def __init__(self, notes: StickyNotes) -> None:
        window_type = Qt.Tool if notes.tray else Qt.Window
        super().__init__(None, window_type | Qt.FramelessWindowHint)
        self.notes = notes
        self._drag_origin = QPoint()
        self._drag_geom = QRect()
        self.setObjectName("TodoFloatingWindow")
        self.setWindowTitle("待办清单 · Slipbook")
        self.setMinimumSize(280, 260)
        self.resize(336, 440)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        self.setStyleSheet("""
            QWidget#TodoFloatingWindow {
                background: #fbf5e6; border: 1px solid #bda982;
            }
            QFrame#TodoFloatHeader {
                background: #334339; border-bottom: 1px solid #26332b;
            }
            QLabel#TodoFloatTitle {
                color: #fff6df; font: 700 13px 'Microsoft YaHei UI';
            }
            QLabel#TodoFloatCount {
                background: rgba(255, 244, 214, 34); color: #ffeec7;
                border-radius: 8px; padding: 1px 7px; font: 600 11px 'Microsoft YaHei UI';
            }
            QToolButton#TodoHeaderBtn {
                background: transparent; border: 0; border-radius: 4px; color: #f5ead0;
                font: 12px 'Microsoft YaHei UI';
            }
            QToolButton#TodoHeaderBtn:hover { background: rgba(255, 255, 255, 28); }
            QToolButton#TodoHeaderBtn:checked { background: rgba(235, 198, 112, 65); color: #fff9e8; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

        self.header = QFrame()
        self.header.setObjectName("TodoFloatHeader")
        self.header.setFixedHeight(36)
        self.header.setCursor(Qt.SizeAllCursor)
        bar = QHBoxLayout(self.header)
        bar.setContentsMargins(10, 0, 6, 0)
        bar.setSpacing(5)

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
        book_btn.setText("便签簿")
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
        self.board.setStyleSheet(self.board.styleSheet() + "QFrame#TodoBoard { border-left: 0; }")
        layout.addWidget(self.board, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(10, 0, 2, 2)
        hint = QLabel("直接勾选将同步回原便签或日记")
        hint.setStyleSheet("color: #8b7c61; font: 11px 'Microsoft YaHei UI';")
        footer.addWidget(hint, 1)
        grip = QSizeGrip(self)
        grip.setFixedSize(14, 14)
        footer.addWidget(grip)
        layout.addLayout(footer)

        self.header.installEventFilter(self)
        self.notes.todos_changed.connect(self._update_count)
        self._update_count()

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
    """全局「归档盒」与「纸篓」侧栏（跨所有页码集中管理，不再散落在不同页）."""

    def __init__(self, notes: StickyNotes, *, trash_mode: bool) -> None:
        super().__init__()
        self.notes = notes
        self.trash_mode = trash_mode
        self.setObjectName("CollectionDrawer")
        self.setStyleSheet("""
            QFrame#CollectionDrawer { background: #fbf5e6; border-left: 1px solid #d7c7a5; }
            QFrame#DrawerCard {
                background: #fffdf8; border: 1px solid #e1d4b7; border-radius: 7px;
            }
            QFrame#DrawerCard:hover { border-color: #bfa065; background: #fff9ea; }
            QPushButton#DrawerMiniBtn {
                background: #f5ecda; border: 1px solid #d7c7a6; border-radius: 5px;
                padding: 3px 8px; font: 11.5px 'Microsoft YaHei UI'; color: #4a3d27;
            }
            QPushButton#DrawerMiniBtn:hover { background: #eadbc0; border-color: #b49453; }
            QPushButton#DrawerDangerBtn {
                background: #fbeae6; border: 1px solid #e2b8ae; border-radius: 5px;
                padding: 3px 8px; font: 11.5px 'Microsoft YaHei UI'; color: #8c3428;
            }
            QPushButton#DrawerDangerBtn:hover { background: #f6d5cd; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        top = QHBoxLayout()
        heading = QLabel("纸篓" if trash_mode else "归档盒")
        heading.setStyleSheet("font: 700 15px 'Microsoft YaHei UI'; color: #2d261a;")
        top.addWidget(heading)
        self.count_label = QLabel()
        self.count_label.setStyleSheet("font: 11.5px 'Microsoft YaHei UI'; color: #786a50;")
        top.addWidget(self.count_label)
        top.addStretch()
        if trash_mode:
            self.empty_trash_btn = QPushButton("清空纸篓")
            self.empty_trash_btn.setObjectName("DrawerDangerBtn")
            self.empty_trash_btn.setCursor(Qt.PointingHandCursor)
            self.empty_trash_btn.clicked.connect(self.notes.empty_trash)
            top.addWidget(self.empty_trash_btn)
        root.addLayout(top)

        subtitle = QLabel(
            "所有页移入纸篓的便签都在这里，恢复后会回到原书页。"
            if trash_mode
            else "暂时收起的便签统一存放在此，随时可放回原书页或桌面。"
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #7c6f56; font: 11.5px 'Microsoft YaHei UI';")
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
            empty.setStyleSheet("color: #88795f; font: 12.5px 'Microsoft YaHei UI'; padding: 32px 8px;")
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
            swatch = QLabel("■")
            swatch.setStyleSheet(f"color: {note.paper_colors[1]}; font-size: 13px;")
            head.addWidget(swatch)
            title = QLabel(note.display_title())
            title.setTextFormat(Qt.PlainText)
            title.setStyleSheet("font: 600 12.5px 'Microsoft YaHei UI'; color: #2f281c;")
            head.addWidget(title, 1)
            page_no = note.book_spread * 2 + (1 if note.book_page == "left" else 2)
            loc = QLabel(f"原第 {page_no} 页")
            loc.setStyleSheet("color: #84755b; font: 11px 'Microsoft YaHei UI';")
            head.addWidget(loc)
            vbox.addLayout(head)

            snippet_raw = " ".join(note.editor.toPlainText().splitlines()).strip()
            if snippet_raw:
                snippet = QLabel(snippet_raw[:90] + ("…" if len(snippet_raw) > 90 else ""))
                snippet.setWordWrap(True)
                snippet.setTextFormat(Qt.PlainText)
                snippet.setStyleSheet("color: #5b513f; font: 12px 'Microsoft YaHei UI';")
                vbox.addWidget(snippet)

            actions = QHBoxLayout()
            actions.addStretch()
            if self.trash_mode:
                restore_btn = QPushButton("恢复到原页")
                restore_btn.setObjectName("DrawerMiniBtn")
                restore_btn.setCursor(Qt.PointingHandCursor)
                restore_btn.clicked.connect(lambda _=False, n=note: self.notes.book.restore_note(n))
                actions.addWidget(restore_btn)

                burn_btn = QPushButton("永久烧毁")
                burn_btn.setObjectName("DrawerDangerBtn")
                burn_btn.setCursor(Qt.PointingHandCursor)
                burn_btn.clicked.connect(lambda _=False, n=note, c=card: self.notes.delete_note(n, c))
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
    """全局搜索与折角标记筛选侧栏（同时检索书页日记正文与全状态便签）."""

    def __init__(self, notes: StickyNotes) -> None:
        super().__init__()
        self.notes = notes
        self.setObjectName("SearchDrawer")
        self.setStyleSheet("""
            QFrame#SearchDrawer { background: #fbf5e6; border-left: 1px solid #d7c7a5; }
            QPushButton#SearchHit {
                background: #fffdf8; border: 1px solid #e1d4b7; border-radius: 7px;
                padding: 8px 10px; text-align: left; font: 12.5px 'Microsoft YaHei UI'; color: #2d261a;
            }
            QPushButton#SearchHit:hover { background: #fff7e2; border-color: #c29d52; }
            QLabel#SearchSection {
                color: #6b5c42; font: 700 11.5px 'Microsoft YaHei UI'; padding-top: 4px;
            }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(6)

        self.header_label = QLabel("搜索结果")
        self.header_label.setStyleSheet("font: 700 15px 'Microsoft YaHei UI'; color: #2d261a;")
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

        if not note_hits and not diary_hits:
            empty = QLabel("没有找到匹配的便签或日记内容。")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet("color: #88795f; font: 12.5px 'Microsoft YaHei UI'; padding: 32px 8px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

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
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(244, 168)
        border = "#c59438" if self.is_active else "#cbbba0"
        width = "2px" if self.is_active else "1px"
        bg = "#fff9ea" if self.is_active else "#f7f0df"
        self.setStyleSheet(
            f"QFrame {{ background: {bg}; border: {width} solid {border}; border-radius: 8px; }}"
            "QFrame:hover { border-color: #ab7e2c; background: #fffaf0; }"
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
                "QToolButton { background: rgba(160,60,45,22); color: #8c3428; border: 0; border-radius: 10px; font-weight: bold; }"
                "QToolButton:hover { background: rgba(160,60,45,55); }"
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
        spread = self.notes.spreads[self.index]
        meta = self.notes.spread_meta(self.index)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            book_rect = QRectF(12, 10, self.width() - 24, 114)
            mid_x = book_rect.center().x()
            painter.setPen(QPen(QColor("#d4c4a4"), 1))
            painter.setBrush(QColor("#fffcf4"))
            painter.drawRoundedRect(book_rect, 4, 4)
            painter.drawLine(QPoint(round(mid_x), round(book_rect.top())), QPoint(round(mid_x), round(book_rect.bottom())))

            for side_idx, side in enumerate(("left", "right")):
                half = QRectF(
                    book_rect.left() + (0 if side_idx == 0 else book_rect.width() / 2),
                    book_rect.top(),
                    book_rect.width() / 2,
                    book_rect.height(),
                )
                lines = [ln for ln in spread[side].splitlines() if ln.strip()]
                painter.setPen(QPen(QColor("#cab998"), 1.2))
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
                        painter.setBrush(QColor("#d89d48"))
                        painter.drawPolygon(
                            QPolygonF([
                                QPoint(round(card_r.left()), round(card_r.bottom() - 5)),
                                QPoint(round(card_r.left() + 5), round(card_r.bottom())),
                                QPoint(round(card_r.left()), round(card_r.bottom())),
                            ])
                        )

            font = QFont("Microsoft YaHei UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#332a1d"))
            p_label = f"第 {self.index * 2 + 1}–{self.index * 2 + 2} 页"
            if self.is_active:
                p_label += " · 当前"
            painter.drawText(QRect(12, 128, self.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, p_label)

            sub_parts = [h for h in (meta.left_header.strip(), meta.right_header.strip()) if h]
            sub = " / ".join(sub_parts) if sub_parts else f"{len(self.page_notes)} 张便签"
            font_sub = QFont("Microsoft YaHei UI", 8)
            painter.setFont(font_sub)
            painter.setPen(QColor("#786a50"))
            elided = painter.fontMetrics().elidedText(sub, Qt.ElideRight, self.width() - 24)
            painter.drawText(QRect(12, 145, self.width() - 24, 16), Qt.AlignLeft | Qt.AlignVCenter, elided)


class SpreadOverviewDialog(QDialog):
    """双页缩略图目录总览（支持跳页、新建今日页、安全删除空白页）."""

    def __init__(self, notes: StickyNotes, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.notes = notes
        self.setWindowTitle("便签簿目录总览")
        self.resize(820, 500)
        self.setStyleSheet("""
            QDialog { background: #334239; }
            QLabel#OverviewTitle { color: #fff5dc; font: 700 18px 'Microsoft YaHei UI'; }
            QPushButton#OverviewBtn {
                background: #fffdf8; border: 1px solid #d5c7ab; border-radius: 6px;
                padding: 6px 13px; font: 600 12.5px 'Microsoft YaHei UI'; color: #31291c;
            }
            QPushButton#OverviewBtn:hover { background: #f8ecd2; border-color: #b79652; }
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
