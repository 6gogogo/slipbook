from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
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

from .models import PAPER_STYLES, today_stamp
from .note_drawers import (
    CollectionDrawerWidget,
    SearchDrawerWidget,
    SpreadOverviewDialog,
    TodoBoardWidget,
)
from .note_paper import NoteSheet, PaperNote
from .note_writing import PageWriting

if TYPE_CHECKING:
    from .sticky_notes import StickyNotes, StickyNoteWindow


class BookSpineWidget(QWidget):
    """书本中缝装订阴影与折痕线."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(18)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        rect = self.rect()
        with QPainter(self) as painter:
            grad = QLinearGradient(rect.left(), 0, rect.right(), 0)
            grad.setColorAt(0.0, QColor(185, 168, 136, 95))
            grad.setColorAt(0.42, QColor(98, 84, 60, 145))
            grad.setColorAt(0.5, QColor(68, 57, 39, 185))
            grad.setColorAt(0.58, QColor(98, 84, 60, 145))
            grad.setColorAt(1.0, QColor(185, 168, 136, 95))
            painter.fillRect(rect, grad)

            mid = rect.center().x()
            painter.setPen(QPen(QColor(255, 248, 232, 80), 1, Qt.DashLine))
            painter.drawLine(mid, rect.top() + 10, mid, rect.bottom() - 10)


class BookSpreadFrame(QFrame):
    """承载左右书页、中缝阴影与外侧动态纸叠厚度的实体书框."""

    def __init__(self, book: NoteBook) -> None:
        super().__init__()
        self.book = book
        self.setObjectName("BookSpreadFrame")

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        total = len(self.book.notes.spreads)
        current = self.book.notes.active_spread
        left_layers = min(5, current)
        right_layers = min(5, max(0, total - 1 - current))
        inner = self.contentsRect()

        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            for i in range(left_layers, 0, -1):
                x = inner.left() - i * 2 - 1
                shade = QColor("#efe4ca").darker(100 + i * 4)
                painter.setPen(QPen(QColor("#c8b896"), 1))
                painter.setBrush(shade)
                painter.drawRoundedRect(QRect(x, inner.top() + i, 5, inner.height() - i * 2), 2, 2)

            for i in range(right_layers, 0, -1):
                x = inner.right() + i * 2 - 3
                shade = QColor("#efe4ca").darker(100 + i * 4)
                painter.setPen(QPen(QColor("#c8b896"), 1))
                painter.setBrush(shade)
                painter.drawRoundedRect(QRect(x, inner.top() + i, 5, inner.height() - i * 2), 2, 2)


class NoteBook(QWidget):
    def __init__(self, notes: StickyNotes) -> None:
        super().__init__()
        self.notes = notes
        self.setWindowTitle("Slipbook · 便签簿")
        self.setObjectName("NoteBook")
        self.setMinimumSize(700, 420)
        self.resize(1040, 620)
        self.sheets: dict[str, NoteSheet] = {}
        self.page_editors: dict[str, PageWriting] = {}
        self.header_edits: dict[str, QLineEdit] = {}
        self.folio_labels: dict[str, QLabel] = {}
        self.pages: dict[NoteSheet, QFrame] = {}
        self.drop_target: NoteSheet | None = None
        self.active_drawer: str | None = None

        self.setStyleSheet("""
            QWidget#NoteBook { background: #2f3e36; }
            QWidget { color: #28251f; font: 13.5px 'Microsoft YaHei UI'; }
            QLabel#BookHeading { color: #fff5dc; font-size: 19px; font-weight: 700; letter-spacing: 0.5px; }
            QLabel#FolioNumber { color: #9c8c6c; font: 700 12px 'Georgia'; padding: 0 2px; }
            QLineEdit#PageHeaderEdit {
                background: transparent; border: 0; border-bottom: 1px solid rgba(186, 168, 132, 90);
                color: #5a4d36; font: 600 12.5px 'Microsoft YaHei UI'; padding: 2px 4px;
                placeholder-text-color: #a79879;
            }
            QLineEdit#PageHeaderEdit:focus {
                border-bottom: 1px solid #b58d43; background: rgba(255, 250, 236, 150);
            }
            QToolButton#StampTodayBtn {
                background: transparent; border: 1px solid rgba(186, 168, 132, 95); border-radius: 4px;
                color: #7d6d50; font: 11px 'Microsoft YaHei UI'; padding: 1px 6px;
            }
            QToolButton#StampTodayBtn:hover { background: #f4ead2; color: #4b3e27; border-color: #b89858; }
            QLabel#DropHint { color: #e8dec5; font-size: 12px; }
            QLabel#BookSaveError { color: #ffcdc0; font-size: 12px; }
            QFrame#BookSpreadFrame {
                background: #24312a; border: 1px solid #1d2822; border-radius: 11px;
            }
            QFrame#LeftPage {
                background: #fffaf0; border: 1px solid #dccdb0;
                border-right: 0; border-radius: 8px 0px 0px 8px;
            }
            QFrame#RightPage {
                background: #fffaf0; border: 1px solid #dccdb0;
                border-left: 0; border-radius: 0px 8px 8px 0px;
            }
            QFrame#LeftPage[receiving="true"], QFrame#RightPage[receiving="true"] {
                background: #fff2cc; border-color: #c59a45;
            }
            QLineEdit#SearchNotes {
                padding: 5px 10px; background: #fffdf8; border: 1px solid #cfc1a3; border-radius: 6px;
                color: #2b251c; font-size: 12.5px;
            }
            QLineEdit#SearchNotes:focus { border-color: #cca04b; background: #ffffff; }
            QPlainTextEdit#PageWriting { background: transparent; border: 0; }
            QScrollArea#PaperScroll { background: transparent; border: 0; }
            QWidget#NoteSheet, QWidget#PaperViewport { background: transparent; }
            QPushButton {
                background: #fffdf8; border: 1px solid #d4c7ac; border-radius: 6px;
                padding: 5px 11px; font-size: 12.5px; color: #30291d;
            }
            QPushButton:hover, QPushButton:focus { background: #f8eed6; border-color: #b99953; }
            QPushButton:disabled { background: #dfd7c5; color: #877c64; border-color: #c4baa4; }
            QPushButton#TopTogglePill {
                background: rgba(255, 249, 234, 24); border: 1px solid rgba(235, 222, 192, 65);
                border-radius: 13px; padding: 4px 11px; color: #f2e7cc; font-size: 12px;
            }
            QPushButton#TopTogglePill:hover { background: rgba(255, 249, 234, 48); }
            QPushButton#TopTogglePill:checked {
                background: #f5e6c3; border-color: #dfb96c; color: #2b2418; font-weight: 600;
            }
            QPushButton#PrimaryNewBtn {
                background: #e9cf90; border: 1px solid #cfa957; border-radius: 6px;
                padding: 5px 13px; color: #2a2112; font-weight: 700;
            }
            QPushButton#PrimaryNewBtn:hover { background: #f1da9f; }
            QPushButton#PageOverviewBtn {
                background: rgba(255, 249, 234, 22); border: 1px solid rgba(235, 222, 192, 65);
                border-radius: 6px; padding: 5px 11px; color: #fff4d9; font-weight: 600;
            }
            QPushButton#PageOverviewBtn:hover { background: rgba(255, 249, 234, 48); }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 11)
        root.setSpacing(9)

        # ── Top Toolbar ──
        toolbar = QHBoxLayout()
        toolbar.setSpacing(7)
        heading = QLabel("便签簿")
        heading.setObjectName("BookHeading")
        toolbar.addWidget(heading)
        toolbar.addSpacing(4)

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

        toolbar.addStretch()

        self.search = QLineEdit()
        self.search.setObjectName("SearchNotes")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("搜索便签")
        self.search.setPlaceholderText("搜索便签或全书日记…")
        self.search.setMinimumWidth(190)
        self.search.setMaximumWidth(245)
        toolbar.addWidget(self.search, 1)

        self.drawer_buttons: dict[str, QPushButton] = {}
        for key, text, tip in (
            ("todos", "☑ 待办", "展开/收起待办清单总览（支持弹出桌面待办小窗）"),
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
        body.setSpacing(10)

        self.spread_frame = BookSpreadFrame(self)
        spread_outer = QHBoxLayout(self.spread_frame)
        spread_outer.setContentsMargins(13, 8, 13, 9)
        spread_outer.setSpacing(0)

        for side, label, name in (("left", "左页", "LeftPage"), ("right", "右页", "RightPage")):
            page = QFrame()
            page.setObjectName(name)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(14, 9, 14, 10)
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

            if side == "left":
                header_bar.addWidget(folio)
                header_bar.addWidget(header_edit, 1)
                header_bar.addWidget(stamp_btn)
            else:
                header_bar.addWidget(stamp_btn)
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
                spread_outer.addWidget(BookSpineWidget())

        self.active_sheet = self.sheets["left"]
        body.addWidget(self.spread_frame, 1)

        # Collapsible Drawer Host
        self.drawer_host = QFrame()
        self.drawer_host.setFixedWidth(316)
        self.drawer_host.setStyleSheet(
            "QFrame { border-radius: 8px; border: 1px solid #1e2a23; background: #fbf5e6; }"
        )
        drawer_vbox = QVBoxLayout(self.drawer_host)
        drawer_vbox.setContentsMargins(0, 0, 0, 0)
        drawer_vbox.setSpacing(0)
        self.drawer_stack = QStackedWidget()
        self.todo_drawer = TodoBoardWidget(self.notes)
        self.archive_drawer = CollectionDrawerWidget(self.notes, trash_mode=False)
        self.trash_drawer = CollectionDrawerWidget(self.notes, trash_mode=True)
        self.search_drawer = SearchDrawerWidget(self.notes)
        self.drawer_pages = {
            "todos": self.todo_drawer,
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

        self._sync_page_headers()
        self._update_hint()
        self._update_page_count()
        self._update_drawer_badges()

        self.search.textChanged.connect(self._search_notes)
        self.notes.todos_changed.connect(self._update_drawer_badges)

        QShortcut(QKeySequence.Find, self, activated=self.search.setFocus)
        QShortcut(QKeySequence.New, self, activated=self._new_note)
        QShortcut(QKeySequence.Close, self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+PgUp"), self, activated=lambda: self._turn_relative(-1))
        QShortcut(QKeySequence("Ctrl+PgDown"), self, activated=lambda: self._turn_relative(1))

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
        archived_cnt = sum(1 for w in self.notes.windows if w.archived and not w.trashed)
        trashed_cnt = sum(1 for w in self.notes.windows if w.trashed)
        self.drawer_buttons["todos"].setText(f"☑ 待办 {pending_todos}" if pending_todos else "☑ 待办")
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
                if (
                    self._matches(note, query)
                    and (not marked_only or note.marked)
                )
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

    def _turn_to(self, index: int) -> None:
        if index == self.notes.active_spread or not 0 <= index < len(self.notes.spreads):
            return
        if any(sheet.writing.hasFocus() for sheet in self.sheets.values()):
            QApplication.inputMethod().commit()
        self.highlight_sheet(None)
        self.notes.active_spread = index
        for sheet in self.sheets.values():
            sheet.show_spread(index)
        self._reset_scrollbars()
        self.refresh()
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
            if line_index is not None:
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
            hint = "当前页无匹配卡片 · 可在右侧查看全书日记与跨页搜索结果"
        else:
            hint = "直接点击书页写日记 · 输入 [] 空格建待办 · 抓左上把手拖便签"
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
