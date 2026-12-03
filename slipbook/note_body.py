from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, QPoint, QSaveFile, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QImageReader,
    QKeyEvent,
    QMovie,
    QPainter,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextImageFormat,
    QTextLength,
)
from PySide6.QtWidgets import QDialog, QMenu, QTextEdit, QToolTip, QVBoxLayout

from .comments import CommentStore, CommentThread
from .note_media import IMAGE_FILES, VIDEO_FILES, NoteMedia
from .todos import (
    OBJECT_CHAR,
    TODO_DONE,
    TODO_OPEN,
    line_todo_box_column,
    normalize_shorthand_line,
    toggle_line_prefix,
)

SOURCE_PROPERTY = QTextFormat.UserProperty.value + 1
BODY_MIME = "application/x-attyn-note-body"
IMAGE_MIMES = ("image/png", "image/jpeg", "image/bmp", "image/webp")
PREVIEW_SIZE = QSize(352, 352)
InlineItems = list[dict[str, int | str]]


class InlineFiles:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.previews: dict[str, QImage] = {}

    def store(self, payload: QByteArray, extension: str) -> str:
        data = bytes(payload)
        if not data:
            raise OSError("剪贴板里的图片无法读取")
        self.folder.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(data).hexdigest() + extension
        path = self.folder / name
        if not path.is_file():
            output = QSaveFile(str(path))
            if not output.open(QIODevice.WriteOnly) or output.write(data) != len(data) or not output.commit():
                raise OSError(output.errorString())
        return "asset:" + name

    def path(self, source: str) -> Path | None:
        if source.startswith("asset:"):
            name = source[6:]
            if re.fullmatch(r"[a-f0-9]{64}\.(png|gif)", name):
                return self.folder / name
            return None
        path = Path(source)
        if path.is_absolute() and path.suffix.lower() in (*IMAGE_FILES, *VIDEO_FILES):
            return path
        return None

    def prune_unused(self, referenced_sources: set[str]) -> int:
        if not self.folder.is_dir():
            return 0
        kept_names = {
            src[6:]
            for src in referenced_sources
            if isinstance(src, str) and src.startswith("asset:")
        }
        removed = 0
        for item in self.folder.iterdir():
            if item.is_file() and re.fullmatch(r"[a-f0-9]{64}\.(png|gif)", item.name):
                if item.name not in kept_names:
                    try:
                        item.unlink()
                        self.previews.pop("asset:" + item.name, None)
                        removed += 1
                    except OSError:
                        pass
        return removed

    def preview(self, source: str) -> QImage:
        if source not in self.previews:
            path = self.path(source)
            if not path or not path.is_file():
                image = self._tile("附件文件找不到")
            elif path.suffix.lower() in VIDEO_FILES:
                image = self._tile("▶  " + path.name, "双击播放视频")
            else:
                reader = QImageReader(str(path))
                reader.setAutoTransform(True)
                size = reader.size()
                if size.width() > PREVIEW_SIZE.width() or size.height() > PREVIEW_SIZE.height():
                    reader.setScaledSize(size.scaled(PREVIEW_SIZE, Qt.KeepAspectRatio))
                image = reader.read()
                if image.isNull():
                    image = self._tile("图片无法读取")
            self.previews[source] = image
        return self.previews[source]

    @staticmethod
    def _tile(title: str, subtitle: str = "") -> QImage:
        image = QImage(218, 44 if subtitle else 30, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        with QPainter(image) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor("#f5edda"))
            painter.setPen(QColor("#b39d6c"))
            painter.drawRoundedRect(image.rect().adjusted(1, 1, -2, -2), 4, 4)
            painter.setPen(QColor("#40341f"))
            text = painter.fontMetrics().elidedText(title, Qt.ElideRight, 194)
            painter.drawText(11, 18, text)
            if subtitle:
                painter.setPen(QColor("#655339"))
                painter.drawText(11, 35, subtitle)
        return image


def document_content(document: QTextDocument) -> tuple[str, InlineItems]:
    text = document.toRawText().replace("\u2029", "\n").replace("\u2028", "\n")
    items: InlineItems = []
    if OBJECT_CHAR not in text:
        return text, items
    offset = 0
    block = document.firstBlock()
    while block.isValid():
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            value = fragment.text()
            fmt = fragment.charFormat()
            if fmt.isImageFormat() and isinstance(source := fmt.property(SOURCE_PROPERTY), str):
                items.extend(
                    {"offset": offset + index, "source": source}
                    for index, char in enumerate(value)
                    if char == OBJECT_CHAR
                )
            offset += len(value)
            fragments += 1
        offset += 1
        block = block.next()
    return text, items


class NoteBody(QTextEdit):
    paste_error = Signal(str)
    comment_requested = Signal(str, QPoint, str)

    def __init__(self, files: InlineFiles) -> None:
        super().__init__()
        self.files = files
        self.movies: dict[str, QMovie] = {}
        self._content: tuple[str, InlineItems] | None = None
        self._normalizing = False
        self._flash_selection: list[QTextEdit.ExtraSelection] = []
        self._comment_store: CommentStore | None = None
        self._comment_target_id: str = ""
        self.setAcceptRichText(False)
        self.viewport().setMouseTracking(True)
        self.textChanged.connect(self._body_changed)

    def bind_comments(self, store: CommentStore, note_id: str) -> None:
        self._comment_store = store
        self._comment_target_id = note_id
        self._refresh_decorations()

    def refresh_comment_highlights(self) -> None:
        self._refresh_decorations()

    def content(self) -> tuple[str, InlineItems]:
        if self._content is None:
            self._content = document_content(self.document())
        return self._content

    def set_content(self, text: str, items: InlineItems) -> None:
        if self.content() == (text, items):
            return
        document = self.document()
        document.setUndoRedoEnabled(False)
        cursor = QTextCursor(document)
        cursor.select(QTextCursor.Document)
        self._insert_content(cursor, text, items)
        document.setUndoRedoEnabled(True)
        self._refresh_decorations()

    def _insert_content(self, cursor: QTextCursor, text: str, items: InlineItems) -> None:
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        after = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            offset, source = item.get("offset"), item.get("source")
            if not isinstance(offset, int) or not isinstance(source, str):
                continue
            if not after <= offset < len(text) or text[offset] != OBJECT_CHAR or not self.files.path(source):
                continue
            cursor.insertText(text[after:offset], QTextCharFormat())
            self._insert_media(cursor, source)
            after = offset + 1
        cursor.insertText(text[after:], QTextCharFormat())
        cursor.setCharFormat(QTextCharFormat())
        cursor.endEditBlock()

    @staticmethod
    def _image_url(source: str) -> QUrl:
        token = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return QUrl("attyn-inline:" + token)

    def _insert_media(self, cursor: QTextCursor, source: str) -> None:
        url = self._image_url(source)
        self.document().addResource(QTextDocument.ImageResource, url, self.files.preview(source))
        fmt = QTextImageFormat()
        fmt.setName(url.toString())
        fmt.setMaximumWidth(QTextLength(QTextLength.PercentageLength, 100))
        fmt.setProperty(SOURCE_PROPERTY, source)
        path = self.files.path(source)
        if path and path.suffix.lower() in VIDEO_FILES:
            fmt.setAnchor(True)
            fmt.setAnchorHref(url.toString())
        cursor.insertImage(fmt)

    def _body_changed(self) -> None:
        if not self._normalizing:
            self._maybe_convert_shorthand()
        self._content = None
        self._refresh_decorations()
        if self.isVisible() or self.movies:
            self._update_movies()

    def _maybe_convert_shorthand(self) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            return
        block = cursor.block()
        line = block.text()
        if OBJECT_CHAR in line:
            return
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
            edit.insertText(new_line, QTextCharFormat())
            edit.endEditBlock()
            restored = QTextCursor(block)
            restored.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, max(0, min(len(new_line), col + delta)))
            self.setTextCursor(restored)
        finally:
            self._normalizing = False

    def _quote_spans(self) -> list[tuple[int, int, CommentThread]]:
        if self._comment_store is None or not self._comment_target_id:
            return []
        return self._comment_store.quote_spans_in_text(
            self.toPlainText(),
            target_kind="note_quote",
            target_id=self._comment_target_id,
        )

    def _quote_thread_at_pos(self, doc_pos: int) -> CommentThread | None:
        for start, end, th in self._quote_spans():
            if start <= doc_pos <= end:
                return th
        return None

    def _refresh_decorations(self) -> None:
        selections: list[QTextEdit.ExtraSelection] = list(self._flash_selection)
        for start, end, _ in self._quote_spans():
            q_sel = QTextEdit.ExtraSelection()
            q_cur = QTextCursor(self.document())
            q_cur.setPosition(start)
            q_cur.setPosition(end, QTextCursor.KeepAnchor)
            q_fmt = QTextCharFormat()
            q_fmt.setBackground(QColor(245, 158, 11, 52))
            q_fmt.setFontUnderline(True)
            q_fmt.setUnderlineColor(QColor("#D97706"))
            q_sel.cursor = q_cur
            q_sel.format = q_fmt
            selections.append(q_sel)

        block = self.document().firstBlock()
        while block.isValid():
            text = block.text()
            info = line_todo_box_column(text)
            if info is not None:
                col, is_done = info
                box_sel = QTextEdit.ExtraSelection()
                box_cursor = QTextCursor(block)
                box_cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, col)
                box_cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
                box_fmt = QTextCharFormat()
                box_fmt.setForeground(QColor("#10B981" if is_done else "#2563EB"))
                box_sel.cursor = box_cursor
                box_sel.format = box_fmt
                selections.append(box_sel)

                if is_done and len(text) > col + 1:
                    rest_sel = QTextEdit.ExtraSelection()
                    rest_cursor = QTextCursor(block)
                    rest_cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, col + 1)
                    rest_cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                    rest_fmt = QTextCharFormat()
                    rest_fmt.setForeground(QColor("#64748B"))
                    rest_fmt.setFontStrikeOut(True)
                    rest_sel.cursor = rest_cursor
                    rest_sel.format = rest_fmt
                    selections.append(rest_sel)
            block = block.next()
        self.setExtraSelections(selections)

    def flash_line(self, line_index: int) -> None:
        block = self.document().findBlockByNumber(max(0, line_index))
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        sel = QTextEdit.ExtraSelection()
        line_cursor = QTextCursor(block)
        line_cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(235, 198, 112, 110))
        sel.cursor = line_cursor
        sel.format = fmt
        self._flash_selection = [sel]
        self._refresh_decorations()

        def clear_flash() -> None:
            self._flash_selection = []
            self._refresh_decorations()

        QTimer.singleShot(950, self, clear_flash)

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
                block_cursor.insertText(f"{TODO_OPEN} ", QTextCharFormat())
            if block == end_block:
                break
            block = block.next()
        edit.endEditBlock()
        self.setFocus()

    def toggle_todo_at_line(self, line_index: int) -> bool:
        block = self.document().findBlockByNumber(line_index)
        if not block.isValid():
            return False
        info = line_todo_box_column(block.text())
        if info is None:
            return False
        col, is_done = info
        edit = QTextCursor(block)
        edit.beginEditBlock()
        edit.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, col)
        edit.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
        edit.insertText(TODO_OPEN if is_done else TODO_DONE, QTextCharFormat())
        edit.endEditBlock()
        return True

    def _todo_hit_at(self, point: QPoint) -> tuple[int, bool] | None:
        probe = self.cursorForPosition(point)
        block = probe.block()
        if not block.isValid():
            return None
        info = line_todo_box_column(block.text())
        if info is None:
            return None
        col, is_done = info
        box_cursor = QTextCursor(block)
        box_cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, col)
        rect_start = self.cursorRect(box_cursor)
        after_cursor = QTextCursor(block)
        after_cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, col + 1)
        rect_end = self.cursorRect(after_cursor)
        left = min(rect_start.left(), rect_end.left()) - 5
        right = max(rect_start.right(), rect_end.right(), left + self.fontMetrics().horizontalAdvance(TODO_OPEN) + 8) + 4
        top = min(rect_start.top(), rect_end.top()) - 3
        bottom = max(rect_start.bottom(), rect_end.bottom()) + 3
        if left <= point.x() <= right and top <= point.y() <= bottom:
            return block.position() + col, is_done
        return None

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if (
            event.key() in (Qt.Key_Return, Qt.Key_Enter)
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
                    edit.insertText(indent, QTextCharFormat())
                    edit.endEditBlock()
                    event.accept()
                    return
                if cursor.positionInBlock() > col:
                    cursor.beginEditBlock()
                    cursor.insertText(f"\n{indent}{TODO_OPEN} ", QTextCharFormat())
                    cursor.endEditBlock()
                    self.setTextCursor(cursor)
                    event.accept()
                    return
        super().keyPressEvent(event)

    def request_selection_or_line_comment(self) -> None:
        cursor = self.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n").replace(OBJECT_CHAR, "").strip()
        anchor_rect = self.cursorRect(cursor)
        global_pt = self.viewport().mapToGlobal(anchor_rect.bottomLeft())
        if selected:
            self.comment_requested.emit(selected, global_pt, "")
            return
        existing = self._quote_thread_at_pos(cursor.position())
        if existing is not None:
            self.comment_requested.emit(existing.quote, global_pt, existing.thread_id)
            return
        line = cursor.block().text().replace(OBJECT_CHAR, "").lstrip("☐☑ ").strip()
        self.comment_requested.emit(line, global_pt, "")

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        menu: QMenu = self.createStandardContextMenu()
        first_act = menu.actions()[0] if menu.actions() else None
        probe = self.cursorForPosition(event.pos())
        hit_thread = self._quote_thread_at_pos(probe.position())
        selected = self.textCursor().selectedText().replace("\u2029", "\n").replace(OBJECT_CHAR, "").strip()
        global_pt = event.globalPos()

        custom_actions = []
        if hit_thread is not None:
            act_open = menu.addAction(f"💬 查看 / 追加批注（{len(hit_thread.items)} 条）…")
            act_open.triggered.connect(
                lambda _=False, th=hit_thread, pt=global_pt: self.comment_requested.emit(th.quote, pt, th.thread_id)
            )
            custom_actions.append(act_open)
        if selected:
            short = selected[:16] + ("…" if len(selected) > 16 else "")
            act_sel = menu.addAction(f"💬 批注选中内容「{short}」…")
            act_sel.triggered.connect(
                lambda _=False, q=selected, pt=global_pt: self.comment_requested.emit(q, pt, "")
            )
            custom_actions.append(act_sel)
        else:
            act_note = menu.addAction("💬 添加便签更新 / 评论…")
            act_note.triggered.connect(lambda _=False, pt=global_pt: self.comment_requested.emit("", pt, ""))
            custom_actions.append(act_note)

        if first_act is not None and custom_actions:
            for act in custom_actions:
                menu.removeAction(act)
                menu.insertAction(first_act, act)
            menu.insertSeparator(first_act)
        menu.exec(global_pt)
        menu.deleteLater()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if not (event.buttons() & Qt.LeftButton):
            pt = event.position().toPoint()
            hit = self._todo_hit_at(pt)
            probe = self.cursorForPosition(pt)
            q_thread = self._quote_thread_at_pos(probe.position())
            if hit:
                self.viewport().setCursor(Qt.PointingHandCursor)
            elif q_thread and (event.modifiers() & Qt.ControlModifier):
                self.viewport().setCursor(Qt.PointingHandCursor)
            else:
                self.viewport().setCursor(Qt.IBeamCursor)
            if q_thread and q_thread.latest_item:
                latest = q_thread.latest_item.text
                tip = f"💬 批注（共 {len(q_thread.items)} 条）：{latest}\n（右键或 Ctrl+单击 打开）"
                QToolTip.showText(self.viewport().mapToGlobal(pt), tip, self.viewport())
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            pt = event.position().toPoint()
            if event.modifiers() & Qt.ControlModifier:
                probe = self.cursorForPosition(pt)
                q_thread = self._quote_thread_at_pos(probe.position())
                if q_thread is not None:
                    self.comment_requested.emit(
                        q_thread.quote,
                        self.viewport().mapToGlobal(pt),
                        q_thread.thread_id,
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
                    edit.insertText(TODO_OPEN if is_done else TODO_DONE, QTextCharFormat())
                    edit.endEditBlock()
                    event.accept()
                    return
        super().mousePressEvent(event)

    def _update_movies(self) -> None:
        sources = {item["source"] for item in self.content()[1]}
        for source in self.movies.keys() - sources:
            movie = self.movies.pop(source)
            movie.stop()
            movie.deleteLater()
        if not self.isVisible():
            return
        for source in sources:
            if source in self.movies:
                movie = self.movies[source]
                if movie.state() == QMovie.Paused:
                    movie.setPaused(False)
                continue
            path = self.files.path(source)
            if not path or path.suffix.lower() != ".gif" or not path.is_file():
                continue
            movie = QMovie(str(path), parent=self)
            if not movie.isValid():
                movie.deleteLater()
                continue
            self.movies[source] = movie
            movie.setScaledSize(self.files.preview(source).size())
            url = self._image_url(source)
            movie.frameChanged.connect(lambda _, animation=movie, key=url: self._update_frame(key, animation))
            movie.start()

    def _update_frame(self, url: QUrl, movie: QMovie) -> None:
        self.document().addResource(QTextDocument.ImageResource, url, movie.currentImage())
        self.viewport().update()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._update_movies()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        for movie in self.movies.values():
            if movie.state() == QMovie.Running:
                movie.setPaused(True)
        super().hideEvent(event)

    @staticmethod
    def _local_media(mime: QMimeData) -> list[str]:
        return [
            url.toLocalFile()
            for url in mime.urls()
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (*IMAGE_FILES, *VIDEO_FILES)
        ]

    def canInsertFromMimeData(self, source: QMimeData | None) -> bool:  # type: ignore[override]
        if source is None:
            return False
        return (
            source.hasFormat(BODY_MIME)
            or source.hasFormat("image/gif")
            or source.hasImage()
            or any(source.hasFormat(mime) for mime in IMAGE_MIMES)
            or bool(self._local_media(source))
            or super().canInsertFromMimeData(source)
        )

    def insertFromMimeData(self, source: QMimeData) -> None:  # type: ignore[override]
        cursor = self.textCursor()
        try:
            if source.hasFormat(BODY_MIME):
                value = json.loads(bytes(source.data(BODY_MIME)))
                if isinstance(value.get("text"), str) and isinstance(value.get("items"), list):
                    self._insert_content(cursor, value["text"], value["items"])
                    self.setTextCursor(cursor)
                    return
            local = self._local_media(source)
            if not local and source.hasFormat("image/gif"):
                local = [self.files.store(source.data("image/gif"), ".gif")]
            if not local:
                image = self._clipboard_image(source)
                if not image.isNull():
                    buffer = QBuffer()
                    buffer.open(QIODevice.WriteOnly)
                    if not image.save(buffer, "PNG"):
                        raise OSError("剪贴板里的图片无法保存")
                    local = [self.files.store(buffer.data(), ".png")]
            if local:
                text = "\n".join(OBJECT_CHAR for _ in local)
                self._insert_content(cursor, text, [{"offset": i * 2, "source": path} for i, path in enumerate(local)])
                self.setTextCursor(cursor)
                return
        except OSError as error:
            self.paste_error.emit(f"无法保存粘贴的图片：{error}")
            return
        except (ValueError, AttributeError):
            pass
        if source.hasText():
            cursor.insertText(source.text(), QTextCharFormat())
            self.setTextCursor(cursor)

    @staticmethod
    def _clipboard_image(source: QMimeData) -> QImage:
        image = source.imageData() if source.hasImage() else None
        if isinstance(image, QPixmap):
            image = image.toImage()
        if isinstance(image, QImage) and not image.isNull():
            return image
        for mime in IMAGE_MIMES:
            if source.hasFormat(mime):
                image = QImage.fromData(source.data(mime))
                if not image.isNull():
                    return image
        return QImage()

    def createMimeDataFromSelection(self) -> QMimeData:  # type: ignore[override]
        mime = QMimeData()
        document = QTextDocument()
        QTextCursor(document).insertFragment(self.textCursor().selection())
        text, items = document_content(document)
        mime.setText(text.replace(OBJECT_CHAR, "[附件]"))
        if items:
            mime.setData(BODY_MIME, json.dumps({"text": text, "items": items}).encode("utf-8"))
        return mime

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        anchor = self.anchorAt(event.position().toPoint())
        if event.button() == Qt.LeftButton and anchor.startswith("attyn-inline:"):
            for item in self.content()[1]:
                source = item["source"]
                if self._image_url(source).toString() == anchor:
                    path = self.files.path(source)
                    if path and path.suffix.lower() in VIDEO_FILES:
                        self._open_video(path)
                        return
        super().mouseDoubleClickEvent(event)

    def _open_video(self, path: Path) -> None:
        player_window = QDialog(self)
        player_window.setWindowTitle(path.name)
        player_window.resize(560, 365)
        layout = QVBoxLayout(player_window)
        player = NoteMedia()
        layout.addWidget(player)
        player.set_source(str(path))

        def play() -> None:
            if player.play_button.isVisible():
                player.play_button.click()

        QTimer.singleShot(80, player, play)
        player_window.exec()
        player_window.deleteLater()
