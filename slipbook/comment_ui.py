from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .comments import CommentItem, CommentThread, TargetKind, format_comment_time
from .themes import BookTheme, build_drawer_stylesheet

if TYPE_CHECKING:
    from .sticky_notes import StickyNotes


def _popup_stylesheet(t: BookTheme) -> str:
    return f"""
        QFrame#CommentPopupCard {{
            background: {t.drawer_bg};
            border: 1px solid {t.spread_frame_border};
            border-radius: 10px;
        }}
        QLabel#PopupTitle {{ color: {t.ink}; font: 700 13px 'Microsoft YaHei UI'; }}
        QLabel#PopupQuote {{
            background: {t.card_bg}; border-left: 3px solid {t.accent};
            border-radius: 4px; padding: 5px 8px;
            color: {t.muted_ink}; font: 12px 'Microsoft YaHei UI';
        }}
        QFrame#CommentBubble {{
            background: {t.card_bg}; border: 1px solid {t.card_border}; border-radius: 8px;
        }}
        QLabel#CommentTime {{ color: {t.subtle_ink}; font: 11px 'Microsoft YaHei UI'; }}
        QLabel#CommentBody {{ color: {t.ink}; font: 12.5px 'Microsoft YaHei UI'; }}
        QLabel#CommentQuoteTag {{
            color: {t.accent}; font: 600 11px 'Microsoft YaHei UI';
        }}
        QToolButton#CommentActionBtn {{
            background: transparent; border: 0; border-radius: 4px;
            color: {t.muted_ink}; font: 11px 'Microsoft YaHei UI'; padding: 1px 5px;
        }}
        QToolButton#CommentActionBtn:hover {{ background: {t.pill_hover_bg}; color: {t.ink}; }}
        QToolButton#CommentDeleteBtn {{
            background: transparent; border: 0; border-radius: 4px;
            color: {t.subtle_ink}; font: 11px 'Microsoft YaHei UI'; padding: 1px 5px;
        }}
        QToolButton#CommentDeleteBtn:hover {{ background: rgba(225, 29, 72, 22); color: #E11D48; }}
        QPlainTextEdit#CommentInput {{
            background: {t.input_bg}; border: 1px solid {t.input_border}; border-radius: 7px;
            padding: 5px 8px; color: {t.ink}; font: 12.5px 'Microsoft YaHei UI';
        }}
        QPlainTextEdit#CommentInput:focus {{ border-color: {t.input_focus_border}; }}
        QPushButton#SendCommentBtn {{
            background: {t.primary_bg}; color: {t.primary_fg}; border: 0; border-radius: 6px;
            padding: 5px 13px; font: 600 12px 'Microsoft YaHei UI';
        }}
        QPushButton#SendCommentBtn:hover {{ background: {t.primary_hover_bg}; }}
        QPushButton#CancelEditBtn {{
            background: {t.pill_bg}; color: {t.pill_fg}; border: 1px solid {t.pill_border};
            border-radius: 6px; padding: 5px 10px; font: 11.5px 'Microsoft YaHei UI';
        }}
    """


class CommentPopup(QDialog):
    """轻量气泡批注 / 进展更新弹窗（支持单线程、整签多线程汇总、追加、编辑、删除）."""

    def __init__(
        self,
        notes: StickyNotes,
        *,
        target_kind: TargetKind,
        target_id: str,
        header_title: str,
        quote: str = "",
        thread_id: str = "",
        aggregate_note_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.notes = notes
        self.target_kind: TargetKind = target_kind
        self.target_id = target_id
        self.quote = quote.strip()
        self.thread_id = thread_id
        self.aggregate_note_id = aggregate_note_id
        self._editing_target: tuple[str, str] | None = None

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(372, 390)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 12)

        self.card = QFrame()
        self.card.setObjectName("CommentPopupCard")
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(15, 23, 42, 48))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        top = QHBoxLayout()
        self.title_label = QLabel(header_title)
        self.title_label.setObjectName("PopupTitle")
        self.title_label.setWordWrap(True)
        top.addWidget(self.title_label, 1)

        close_btn = QToolButton()
        close_btn.setObjectName("CommentActionBtn")
        close_btn.setText("×")
        close_btn.setFixedSize(22, 22)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        top.addWidget(close_btn)
        root.addLayout(top)

        if self.quote:
            q_preview = self.quote if len(self.quote) <= 76 else (self.quote[:76] + "…")
            quote_lbl = QLabel(f"❝ {q_preview} ❞")
            quote_lbl.setObjectName("PopupQuote")
            quote_lbl.setWordWrap(True)
            quote_lbl.setTextFormat(Qt.PlainText)
            root.addWidget(quote_lbl)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget#PopupItemsHost { background: transparent; border: 0; }")
        self.host = QWidget()
        self.host.setObjectName("PopupItemsHost")
        self.list_layout = QVBoxLayout(self.host)
        self.list_layout.setContentsMargins(0, 2, 2, 2)
        self.list_layout.setSpacing(6)
        self.scroll.setWidget(self.host)
        root.addWidget(self.scroll, 1)

        # Composer
        self.input_box = QPlainTextEdit()
        self.input_box.setObjectName("CommentInput")
        self.input_box.setPlaceholderText("输入进展更新或批注（Enter 发送，Shift+Enter 换行）…")
        self.input_box.setFixedHeight(64)
        self.input_box.installEventFilter(self)
        root.addWidget(self.input_box)

        btn_row = QHBoxLayout()
        self.mode_hint = QLabel("自动附带当前时间")
        self.mode_hint.setObjectName("CommentTime")
        btn_row.addWidget(self.mode_hint, 1)

        self.cancel_edit_btn = QPushButton("取消编辑")
        self.cancel_edit_btn.setObjectName("CancelEditBtn")
        self.cancel_edit_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_edit_btn.clicked.connect(self._cancel_edit)
        self.cancel_edit_btn.hide()
        btn_row.addWidget(self.cancel_edit_btn)

        self.send_btn = QPushButton("记录更新")
        self.send_btn.setObjectName("SendCommentBtn")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self._submit)
        btn_row.addWidget(self.send_btn)
        root.addLayout(btn_row)

        self.card.setStyleSheet(_popup_stylesheet(self.notes.theme))
        self.refresh()
        self.input_box.setFocus()

    def popup_at(self, global_pos: QPoint) -> None:
        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        x = max(bounds.left() + 8, min(global_pos.x() - 40, bounds.right() - self.width() - 8))
        y = global_pos.y() + 10
        if y + self.height() > bounds.bottom() - 8:
            y = max(bounds.top() + 8, global_pos.y() - self.height() - 6)
        self.move(x, y)
        self.show()
        self.activateWindow()
        self.input_box.setFocus()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self.input_box and event.type() == QEvent.KeyPress:
            if (
                event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and not (event.modifiers() & Qt.ShiftModifier)
            ):
                self._submit()
                return True
        return super().eventFilter(watched, event)

    def _collect_threads(self) -> list[CommentThread]:
        store = self.notes.comments
        if self.aggregate_note_id:
            return store.for_note_all(self.aggregate_note_id)
        if self.thread_id:
            th = store.get_thread(self.thread_id)
            return [th] if th else []
        th = store.find_or_get_singleton(self.target_kind, self.target_id, self.quote)
        return [th] if th else []

    def refresh(self) -> None:
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            if w := child.widget():
                w.deleteLater()

        threads = self._collect_threads()
        rows: list[tuple[CommentThread, CommentItem]] = []
        for th in threads:
            for it in th.items:
                rows.append((th, it))
        rows.sort(key=lambda pair: pair[1].created_at)

        if not rows:
            empty = QLabel("还没有记录 · 在下方写下第一条进展更新或批注吧")
            empty.setObjectName("CommentTime")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet("padding: 24px 8px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        for th, item in rows:
            bubble = QFrame()
            bubble.setObjectName("CommentBubble")
            vbox = QVBoxLayout(bubble)
            vbox.setContentsMargins(9, 7, 9, 7)
            vbox.setSpacing(4)

            meta_row = QHBoxLayout()
            meta_row.setContentsMargins(0, 0, 0, 0)
            time_lbl = QLabel(format_comment_time(item.created_at, edited_at=item.updated_at))
            time_lbl.setObjectName("CommentTime")
            meta_row.addWidget(time_lbl, 1)

            edit_btn = QToolButton()
            edit_btn.setObjectName("CommentActionBtn")
            edit_btn.setText("编辑")
            edit_btn.setCursor(Qt.PointingHandCursor)
            edit_btn.clicked.connect(lambda _=False, tid=th.thread_id, iid=item.item_id, txt=item.text: self._start_edit(tid, iid, txt))
            meta_row.addWidget(edit_btn)

            del_btn = QToolButton()
            del_btn.setObjectName("CommentDeleteBtn")
            del_btn.setText("删除")
            del_btn.setCursor(Qt.PointingHandCursor)
            del_btn.clicked.connect(lambda _=False, tid=th.thread_id, iid=item.item_id: self._delete_item(tid, iid))
            meta_row.addWidget(del_btn)
            vbox.addLayout(meta_row)

            if self.aggregate_note_id and th.quote:
                q_short = th.quote if len(th.quote) <= 36 else (th.quote[:36] + "…")
                q_tag = QLabel(f"❝ {q_short} ❞")
                q_tag.setObjectName("CommentQuoteTag")
                q_tag.setWordWrap(True)
                q_tag.setTextFormat(Qt.PlainText)
                vbox.addWidget(q_tag)

            body_lbl = QLabel(item.text)
            body_lbl.setObjectName("CommentBody")
            body_lbl.setWordWrap(True)
            body_lbl.setTextFormat(Qt.PlainText)
            body_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            vbox.addWidget(body_lbl)

            self.list_layout.addWidget(bubble)

        self.list_layout.addStretch()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _start_edit(self, thread_id: str, item_id: str, current_text: str) -> None:
        self._editing_target = (thread_id, item_id)
        self.input_box.setPlainText(current_text)
        self.mode_hint.setText("正在修改该条记录")
        self.send_btn.setText("保存修改")
        self.cancel_edit_btn.show()
        self.input_box.setFocus()

    def _cancel_edit(self) -> None:
        self._editing_target = None
        self.input_box.clear()
        self.mode_hint.setText("自动附带当前时间")
        self.send_btn.setText("记录更新")
        self.cancel_edit_btn.hide()

    def _delete_item(self, thread_id: str, item_id: str) -> None:
        if self.notes.delete_comment_item(thread_id, item_id):
            if self._editing_target == (thread_id, item_id):
                self._cancel_edit()
            self.refresh()

    def _submit(self) -> None:
        content = self.input_box.toPlainText().strip()
        if not content:
            return
        if self._editing_target is not None:
            tid, iid = self._editing_target
            self.notes.edit_comment_item(tid, iid, content)
            self._cancel_edit()
        else:
            res = self.notes.add_comment_message(
                self.target_kind,
                self.target_id,
                content,
                quote=self.quote,
                thread_id=self.thread_id,
            )
            if res is not None and not self.aggregate_note_id:
                self.thread_id = res[0].thread_id
            self.input_box.clear()
        self.refresh()


class ActivityDrawerWidget(QFrame):
    """全书「进展更新与批注动态」汇总抽屉：集中回看所有待办进展、便签补充与正文眉批."""

    def __init__(self, notes: StickyNotes) -> None:
        super().__init__()
        self.notes = notes
        self.kind_filter = "all"
        self.setObjectName("CollectionDrawer")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        top = QHBoxLayout()
        heading = QLabel("动态与批注")
        heading.setObjectName("DrawerHeading")
        top.addWidget(heading)
        self.count_label = QLabel()
        self.count_label.setObjectName("DrawerSub")
        top.addWidget(self.count_label)
        top.addStretch()
        root.addLayout(top)

        pills = QHBoxLayout()
        pills.setSpacing(4)
        self.filter_group = QButtonGroup(self)
        for key, label in (("all", "全部"), ("todo", "待办进展"), ("notes_diary", "正文与便签")):
            btn = QPushButton(label)
            btn.setObjectName("TodoPill")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if key == "all":
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self.filter_group.addButton(btn)
            pills.addWidget(btn)
        pills.addStretch()
        root.addLayout(pills)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QWidget#ActivityList { background: transparent; border: 0; }")
        self.container = QWidget()
        self.container.setObjectName("ActivityList")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 2, 2, 4)
        self.list_layout.setSpacing(7)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.apply_theme(self.notes.theme)
        self.notes.theme_changed.connect(self.apply_theme)
        self.notes.comments_changed.connect(self.refresh)

    def apply_theme(self, theme: BookTheme) -> None:
        self.setStyleSheet(build_drawer_stylesheet(theme))

    def _set_filter(self, key: str) -> None:
        self.kind_filter = key
        self.refresh()

    def refresh(self) -> None:
        pairs = self.notes.comments.all_recent_items()
        if self.kind_filter == "todo":
            pairs = [(th, it) for th, it in pairs if th.target_kind == "todo"]
        elif self.kind_filter == "notes_diary":
            pairs = [(th, it) for th, it in pairs if th.target_kind != "todo"]

        self.count_label.setText(f"共 {len(pairs)} 条")
        while self.list_layout.count():
            child = self.list_layout.takeAt(0)
            if w := child.widget():
                w.deleteLater()

        if not pairs:
            empty = QLabel(
                "还没有任何进展更新或批注\n\n"
                "· 在待办项右侧点 💬 可记录推进进展\n"
                "· 在便签顶栏点 💬 可追加后续更新\n"
                "· 在书页日记或便签中选中文字右键可加划词批注"
            )
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setObjectName("DrawerSub")
            empty.setStyleSheet("padding: 28px 10px;")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        t = self.notes.theme
        for th, item in pairs:
            card = QFrame()
            card.setObjectName("DrawerCard")
            card.setCursor(Qt.PointingHandCursor)
            vbox = QVBoxLayout(card)
            vbox.setContentsMargins(10, 8, 10, 8)
            vbox.setSpacing(4)

            head = QHBoxLayout()
            source_desc = self.notes.describe_comment_target(th)
            src_lbl = QLabel(source_desc)
            src_lbl.setTextFormat(Qt.PlainText)
            src_lbl.setStyleSheet(f"font-weight: 600; font-size: 11.5px; color: {t.accent};")
            head.addWidget(src_lbl, 1)

            tm_lbl = QLabel(format_comment_time(item.created_at, edited_at=item.updated_at))
            tm_lbl.setObjectName("DrawerSub")
            head.addWidget(tm_lbl)
            vbox.addLayout(head)

            if th.quote:
                q_short = th.quote if len(th.quote) <= 48 else (th.quote[:48] + "…")
                qlbl = QLabel(f"❝ {q_short} ❞")
                qlbl.setWordWrap(True)
                qlbl.setTextFormat(Qt.PlainText)
                qlbl.setObjectName("DrawerSub")
                vbox.addWidget(qlbl)

            body = QLabel(item.text)
            body.setWordWrap(True)
            body.setTextFormat(Qt.PlainText)
            vbox.addWidget(body)

            act_row = QHBoxLayout()
            act_row.addStretch()
            jump_btn = QPushButton("跳转定位")
            jump_btn.setObjectName("DrawerMiniBtn")
            jump_btn.setCursor(Qt.PointingHandCursor)
            jump_btn.clicked.connect(lambda _=False, thread=th: self.notes.jump_to_comment_thread(thread))
            act_row.addWidget(jump_btn)
            vbox.addLayout(act_row)

            self.list_layout.addWidget(card)

        self.list_layout.addStretch()
