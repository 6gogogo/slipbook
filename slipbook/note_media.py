from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QImageReader, QMovie, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget


IMAGE_FILES = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
VIDEO_FILES = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi")
MEDIA_FILTER = "媒体文件 (" + " ".join(f"*{suffix}" for suffix in (*IMAGE_FILES, *VIDEO_FILES)) + ")"


class NoteMedia(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.source = ""
        self.loaded = False
        self.still = QPixmap()
        self.movie: QMovie | None = None
        self.player = None
        self.video = None
        self.setMinimumHeight(38)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(2)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setTextFormat(Qt.PlainText)
        self.picture.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.picture.setWordWrap(True)
        self.picture.setAccessibleName("便签媒体预览")
        self.content.addWidget(self.picture, 1)
        self.play_button = QPushButton("播放视频")
        self.play_button.clicked.connect(self._toggle_playback)
        self.play_button.hide()
        self.content.addWidget(self.play_button, 0, Qt.AlignLeft)
        self.hide()

    def set_source(self, path: str) -> None:
        self.source = path
        self.loaded = False
        self.still = QPixmap()
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None
        if self.player:
            self.player.stop()
            self.player.setSource(QUrl())
            self.video.hide()
        self.picture.clear()
        self.picture.show()
        self.play_button.hide()
        self.setToolTip(path)
        self.setVisible(bool(path))
        if self.isVisible():
            self._prepare()

    def _prepare(self) -> None:
        if self.loaded or not self.source:
            return
        self.loaded = True
        path = Path(self.source)
        if not path.is_file():
            self.picture.setText("找不到媒体文件")
            return
        suffix = path.suffix.lower()
        if suffix in VIDEO_FILES:
            self.picture.setText(path.name)
            self.play_button.show()
        elif suffix == ".gif":
            self.movie = QMovie(str(path), parent=self)
            if self.movie.isValid():
                self.movie.frameChanged.connect(self._render_picture)
                self.movie.start()
            else:
                self.picture.setText("GIF 无法读取")
        else:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.width() > 1280 or size.height() > 1280:
                reader.setScaledSize(size.scaled(QSize(1280, 1280), Qt.KeepAspectRatio))
            self.still = QPixmap.fromImage(reader.read())
            if self.still.isNull():
                self.picture.setText("图片无法读取")
            else:
                self._render_picture()

    def _render_picture(self) -> None:
        image = self.movie.currentPixmap() if self.movie else self.still
        if not image.isNull() and not self.picture.size().isEmpty():
            self.picture.setPixmap(image.scaled(self.picture.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _toggle_playback(self) -> None:
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        from PySide6.QtMultimediaWidgets import QVideoWidget

        if self.player is None:
            self.player = QMediaPlayer(self)
            self.player.setAudioOutput(QAudioOutput(self.player))
            self.video = QVideoWidget()
            self.video.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            self.content.insertWidget(0, self.video, 1)
            self.player.setVideoOutput(self.video)
            self.player.playbackStateChanged.connect(self._update_play_button)
            self.player.errorOccurred.connect(self._playback_error)
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            return
        self.picture.hide()
        self.video.show()
        source = QUrl.fromLocalFile(self.source)
        if self.player.source() != source:
            self.player.setSource(source)
        self.player.play()

    def _update_play_button(self, state) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        playing = state == QMediaPlayer.PlayingState
        self.play_button.setText("暂停" if playing else "播放视频")

    def _playback_error(self, _code, message: str) -> None:
        if self.player.source() != QUrl.fromLocalFile(self.source):
            return
        self.video.hide()
        self.picture.show()
        self.picture.setText("视频无法播放")
        self.picture.setToolTip(message)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._prepare()
        if self.movie and self.movie.state() == QMovie.Paused:
            self.movie.setPaused(False)

    def hideEvent(self, event) -> None:  # type: ignore[override]
        if self.movie and self.movie.state() == QMovie.Running:
            self.movie.setPaused(True)
        if self.player:
            self.player.pause()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self._render_picture)
