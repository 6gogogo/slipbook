from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, QSaveFile, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QImage, QImageReader, QMovie, QPainter, QPixmap,
    QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextImageFormat, QTextLength,
)
from PySide6.QtWidgets import QDialog, QTextEdit, QVBoxLayout, QWidget

from .note_media import IMAGE_FILES, VIDEO_FILES, NoteMedia


OBJECT_CHAR = "\ufffc"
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
                items.extend({"offset": offset + index, "source": source}
                             for index, char in enumerate(value) if char == OBJECT_CHAR)
            offset += len(value)
            fragments += 1
        offset += 1
        block = block.next()
    return text, items


class NoteBody(QTextEdit):
    paste_error = Signal(str)

    def __init__(self, files: InlineFiles) -> None:
        super().__init__()
        self.files = files
        self.movies: dict[str, QMovie] = {}
        self._content: tuple[str, InlineItems] | None = None
        self.setAcceptRichText(False)
        self.textChanged.connect(self._body_changed)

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
        if self.files.path(source).suffix.lower() in VIDEO_FILES:
            fmt.setAnchor(True)
            fmt.setAnchorHref(url.toString())
        cursor.insertImage(fmt)

    def _body_changed(self) -> None:
        self._content = None
        if self.isVisible() or self.movies:
            self._update_movies()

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
        return [url.toLocalFile() for url in mime.urls()
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (*IMAGE_FILES, *VIDEO_FILES)]

    def canInsertFromMimeData(self, source: QMimeData | None) -> bool:  # type: ignore[override]
        if source is None:
            return False
        return (source.hasFormat(BODY_MIME) or source.hasFormat("image/gif") or source.hasImage()
                or any(source.hasFormat(mime) for mime in IMAGE_MIMES)
                or bool(self._local_media(source)) or super().canInsertFromMimeData(source))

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
