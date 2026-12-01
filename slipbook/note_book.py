from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
    QTabBar, QVBoxLayout, QWidget,
)

from .note_paper import NoteSheet

if TYPE_CHECKING:
    from .note_writing import PageWriting
    from .sticky_notes import StickyNotes, StickyNoteWindow


TRASH_TAB = 3


class NoteBook(QWidget):
    def __init__(self, notes: StickyNotes) -> None:
        super().__init__()
        self.notes = notes
        self.setWindowTitle("Attyn 便签簿")
        self.setObjectName("NoteBook")
        self.setMinimumSize(620, 360)
        self.resize(940, 540)
        self.sheets: dict[str, NoteSheet] = {}
        self.page_editors: dict[str, PageWriting] = {}
        self.pages: dict[NoteSheet, QFrame] = {}
        self.drop_target: NoteSheet | None = None
        self.setStyleSheet("""
            QWidget#NoteBook { background: #38463d; }
            QWidget { color: #28251f; font: 14px 'Microsoft YaHei UI'; }
            QLabel#BookHeading { color: #fff4d9; font-size: 21px; font-weight: bold; }
            QLabel#PageLabel { color: #756749; font-size: 12px; }
            QLabel#DropHint { color: #f0e5c9; font-size: 12px; }
            QLabel#BookSaveError { color: #ffcdc0; font-size: 12px; }
            QLabel#PageCount { color: #fff4d9; font-size: 12px; padding: 0 5px; }
            QFrame#LeftPage, QFrame#RightPage { background: #fff9e9; border: 1px solid #d9caaa; }
            QFrame#LeftPage { border-radius: 8px 2px 2px 8px; border-left: 4px solid #ddcfad; }
            QFrame#RightPage { border-radius: 2px 8px 8px 2px; border-right: 4px solid #ddcfad; }
            QFrame#LeftPage[receiving="true"], QFrame#RightPage[receiving="true"] {
                background: #fff2cb; border-color: #c59a45;
            }
            QLineEdit#SearchNotes { padding: 6px 9px; background: #fffefa; border: 1px solid #ddd0b1; border-radius: 5px; }
            QPlainTextEdit#PageWriting { background: transparent; border: 0; }
            QScrollArea#PaperScroll { background: transparent; border: 0; }
            QWidget#NoteSheet, QWidget#PaperViewport { background: transparent; }
            QTabBar::tab { background: #eae2d0; border: 1px solid #cbbf9f; border-radius: 4px;
                margin-right: 4px; padding: 5px 11px; }
            QTabBar::tab:selected { background: #eedeba; border-color: #ac8e4d; }
            QPushButton { background: #fffefa; border: 1px solid #d8d1c4; border-radius: 6px; padding: 6px 12px; }
            QPushButton:hover, QPushButton:focus { background: #f9f0d9; border-color: #b69b56; }
            QPushButton:disabled { background: #e9e0cb; color: #80745a; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 15, 18, 13)
        root.setSpacing(10)
        toolbar = QHBoxLayout()
        heading = QLabel("便签簿")
        heading.setObjectName("BookHeading")
        toolbar.addWidget(heading)
        toolbar.addSpacing(10)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        for label in ("在用", "已完成", "归档", "纸篓"):
            self.tabs.addTab(label)
        toolbar.addWidget(self.tabs)
        toolbar.addStretch()

        self.search = QLineEdit()
        self.search.setObjectName("SearchNotes")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("搜索便签")
        self.search.setPlaceholderText("搜索标题或正文")
        self.search.setMaximumWidth(250)
        toolbar.addWidget(self.search, 1)
        new_button = QPushButton("＋ 新建便签")
        new_button.clicked.connect(self._new_note)
        toolbar.addWidget(new_button)
        root.addLayout(toolbar)

        spread = QHBoxLayout()
        spread.setSpacing(3)
        for side, label, name in (("left", "左页", "LeftPage"), ("right", "右页", "RightPage")):
            page = QFrame()
            page.setObjectName(name)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(12, 8, 12, 10)
            layout.setSpacing(2)
            caption = QLabel(label)
            caption.setObjectName("PageLabel")
            layout.addWidget(caption)
            sheet = NoteSheet(self, side, label)
            self.page_editors[side] = sheet.writing
            layout.addWidget(sheet, 1)
            self.sheets[side] = sheet
            self.pages[sheet] = page
            spread.addWidget(page, 1)
        self.active_sheet = self.sheets["left"]
        root.addLayout(spread, 1)

        self.hint = QLabel()
        self.hint.setObjectName("DropHint")
        footer = QHBoxLayout()
        footer.addWidget(self.hint, 1)
        self.save_error = QLabel()
        self.save_error.setObjectName("BookSaveError")
        footer.addWidget(self.save_error)
        self.previous_button = QPushButton("‹ 上一页")
        self.previous_button.setToolTip("往前翻一组左右页（Ctrl+PgUp）")
        self.previous_button.clicked.connect(lambda: self._turn_relative(-1))
        footer.addWidget(self.previous_button)
        self.page_count = QLabel()
        self.page_count.setObjectName("PageCount")
        footer.addWidget(self.page_count)
        self.next_button = QPushButton("下一页 ›")
        self.next_button.setToolTip("往后翻一组左右页（Ctrl+PgDn）")
        self.next_button.clicked.connect(lambda: self._turn_relative(1))
        footer.addWidget(self.next_button)
        add_button = QPushButton("＋ 加页")
        add_button.setToolTip("在书末新增一组空白左右页")
        add_button.clicked.connect(self._add_spread)
        footer.addWidget(add_button)
        root.addLayout(footer)
        self._update_hint()
        self._update_page_count()
        self.search.textChanged.connect(self._search_notes)
        self.tabs.currentChanged.connect(self._change_section)
        QShortcut(QKeySequence.Find, self, activated=self.search.setFocus)
        QShortcut(QKeySequence.New, self, activated=self._new_note)
        QShortcut(QKeySequence.Close, self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+PgUp"), self, activated=lambda: self._turn_relative(-1))
        QShortcut(QKeySequence("Ctrl+PgDown"), self, activated=lambda: self._turn_relative(1))

    def refresh(self) -> None:
        query = self.search.text().strip().casefold()
        category = self.tabs.currentIndex()
        page = [note for note in reversed(self.notes.windows)
                if note.book_spread == self.notes.active_spread and self._category(note) == category]
        for sheet in self.sheets.values():
            notes = [note for note in page if note.book_page == sheet.side]
            matches = [
                note for note in notes
                if self._matches(note, query)
                or (note in sheet.cards and sheet.cards[note].is_interacting())
            ]
            sheet.refresh(notes, matches)
        self._update_hint()
        self._update_page_count()

    @staticmethod
    def _matches(note: StickyNoteWindow, query: str) -> bool:
        return not query or query in note.display_title().casefold() or query in note.editor.toPlainText().casefold()

    def _search_notes(self) -> None:
        query = self.search.text().strip().casefold()
        if query:
            category = self.tabs.currentIndex()
            matches = {note.book_spread for note in self.notes.windows
                       if self._category(note) == category and self._matches(note, query)}
            if matches and self.notes.active_spread not in matches:
                closest = min(matches, key=lambda index: (abs(self.notes.active_spread - index), index))
                self._turn_to(closest)
                return
        self.refresh()

    def _change_section(self) -> None:
        self.refresh()
        for sheet in self.sheets.values():
            sheet.horizontalScrollBar().setValue(0)
            sheet.verticalScrollBar().setValue(0)

    @staticmethod
    def _spread_label(index: int) -> str:
        return f"第 {index * 2 + 1}–{index * 2 + 2} 页"

    def _update_page_count(self) -> None:
        index = self.notes.active_spread
        total = len(self.notes.spreads)
        self.page_count.setText(f"{self._spread_label(index)} / 共 {total * 2} 页")
        self.previous_button.setEnabled(index > 0)
        self.next_button.setEnabled(index + 1 < total)

    def _turn_relative(self, step: int) -> None:
        self._turn_to(self.notes.active_spread + step)

    def _turn_to(self, index: int) -> None:
        if index == self.notes.active_spread or not 0 <= index < len(self.notes.spreads):
            return
        if any(sheet.writing.hasFocus() for sheet in self.sheets.values()):
            QApplication.inputMethod().commit()
        self.highlight_sheet(None)
        self.notes.active_spread = index
        for sheet in self.sheets.values():
            sheet.show_spread(index)
        self._change_section()
        self.notes.save_timer.start()

    def _add_spread(self) -> None:
        self.search.clear()
        self.notes.spreads.append({"left": "", "right": ""})
        self._turn_to(len(self.notes.spreads) - 1)

    def populate_spread_menu(self, menu: QMenu, window: StickyNoteWindow) -> None:
        for index in range(len(self.notes.spreads)):
            if index != window.book_spread:
                action = menu.addAction(self._spread_label(index))
                action.triggered.connect(lambda checked=False, target=index: self._move_to_spread(window, target))

    def _move_to_spread(self, window: StickyNoteWindow, index: int) -> None:
        window.book_spread = index
        window.book_position = None
        self._show_note(window)
        window.changed.emit()

    @staticmethod
    def _category(window: StickyNoteWindow) -> int:
        if window.trashed:
            return TRASH_TAB
        return 2 if window.archived else int(window.completed)

    def _show_note(self, window: StickyNoteWindow) -> None:
        self.search.clear()
        self._turn_to(window.book_spread)
        self.tabs.setCurrentIndex(self._category(window))
        self.refresh()
        sheet = self.sheets[window.book_page]
        sheet.ensureWidgetVisible(sheet.cards[window], 10, 10)

    def _new_note(self) -> None:
        target = self.active_sheet
        window = self.notes.new_note(in_book=True)
        window.book_page = target.side
        self._show_note(window)
        target.cards[window].editor.setFocus()

    def toggle_completed(self, window: StickyNoteWindow) -> None:
        window.set_completed(not window.completed)
        self._show_note(window)

    def toggle_archived(self, window: StickyNoteWindow) -> None:
        if self.notes.set_archived(window, not window.archived):
            self._show_note(window)

    def show_trash(self) -> None:
        self.search.clear()
        self.tabs.setCurrentIndex(TRASH_TAB)
        locations = {note.book_spread for note in self.notes.windows if note.trashed}
        if locations and self.notes.active_spread not in locations:
            self._turn_to(min(locations))

    def restore_note(self, window: StickyNoteWindow) -> None:
        if self.notes.restore_from_trash(window):
            self._show_note(window)

    def other_sheet(self, sheet: NoteSheet) -> NoteSheet:
        return self.sheets["right" if sheet.side == "left" else "left"]

    def sheet_at(self, point: QPoint) -> NoteSheet | None:
        if self.isVisible() and not self.isMinimized() and self.tabs.currentIndex() != TRASH_TAB:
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
            hint = f"松开贴到{self.drop_target.label}"
        elif self.search.text().strip() and not any(sheet.cards for sheet in self.sheets.values()):
            hint = "本组没有匹配的便签"
        elif self.tabs.currentIndex() == TRASH_TAB:
            hint = "通过便签的 ⋯ 恢复或永久删除" if any(sheet.cards for sheet in self.sheets.values()) else "这一组的纸篓是空的"
        else:
            hint = "点击书页写日记 · 拖动便签时正文会绕排"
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
        position = target.position_at(point, QPoint(18, 16), window)
        window.book_page = target.side
        window.book_spread = self.notes.active_spread
        window.book_position = (position.x(), position.y())
        if self.notes.stow(window):
            self.active_sheet = target
            self._show_note(window)
        else:
            window.book_spread, window.book_page, window.book_position = previous

    def place_card(self, window: StickyNoteWindow, sheet: NoteSheet, position: QPoint | None = None) -> None:
        window.book_spread = self.notes.active_spread
        window.book_page = sheet.side
        window.book_position = (position.x(), position.y()) if position is not None else None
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
        if self.tabs.currentIndex() != self._category(window):
            self._show_note(window)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        for sheet in self.sheets.values():
            for card in sheet.cards.values():
                card.cancel_drag()
        self.highlight_sheet(None)
        super().closeEvent(event)
