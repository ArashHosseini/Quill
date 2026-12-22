"""One local, chat-requested video playing on the companion's review surface."""
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QPixmap


@dataclass
class VideoClip:
    path: Path
    poster: QPixmap | None = None
    status: str = "Ready"


def project_video(root, filename):
    if root is None or not isinstance(filename, str) or not filename or len(filename) > 2048:
        return None
    try:
        # Check lexical containment before touching the filesystem, including UNC paths.
        path = Path(filename)
        if not path.is_absolute():
            path = root / path
        relative = path.relative_to(root)
        if (not relative.parts or any(p.startswith(".") or ":" in p for p in relative.parts)
                or path.suffix.lower() not in (".mp4", ".mov", ".webm", ".m4v")):
            return None
        if path.resolve(strict=True) == path and path.is_file():
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


class VideoPlayback(QObject):
    changed = Signal()
    frame = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.clip = None
        self.device = None
        self.sink.videoFrameChanged.connect(self.decoded)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.errorOccurred.connect(self.failed)
        self.player.playbackStateChanged.connect(lambda _: self.changed.emit())

    def start(self, clip):
        self.close_clip()
        self.clip = clip
        clip.status = "Loading video…"
        self.device = QFile(str(clip.path), self)
        if not self.device.open(QIODevice.ReadOnly):
            self.failed()
            return
        self.player.setSourceDevice(self.device, QUrl())
        self.player.play()
        self.changed.emit()

    def close_clip(self):
        self.clip = None
        self.player.stop()
        self.player.setSource(QUrl())
        if self.device:
            self.device.close()
            self.device.deleteLater()
            self.device = None

    def decoded(self, frame):
        if self.clip is None or not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        if max(image.width(), image.height()) > 1280:
            image = image.scaled(QSize(1280,1280), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.clip.status = "Playing"
        self.clip.poster = QPixmap.fromImage(image)
        self.frame.emit()

    def media_status(self, status):
        if self.clip and status == self.player.MediaStatus.EndOfMedia:
            self.clip.status = "Finished"
            self.changed.emit()

    def failed(self, *_):
        if self.clip:
            self.clip.status = "Video unavailable"
            self.changed.emit()

    def playing(self):
        return self.player.playbackState() == self.player.PlaybackState.PlayingState

    def toggle(self):
        if self.playing():
            self.player.pause()
        else:
            if self.player.mediaStatus() == self.player.MediaStatus.EndOfMedia:
                self.player.setPosition(0)
            self.player.play()
