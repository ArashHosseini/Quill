"""Use the spoken audio's transport position to drive sentence animation."""
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer


class SpeechAudio:
    def __init__(self, parent, report_error):
        self.output = QAudioOutput(parent)
        self.player = QMediaPlayer(parent)
        self.player.setAudioOutput(self.output)
        self.report_error = report_error
        self.player.errorOccurred.connect(self.error)
        self.reset()

    def reset(self):
        self.active = False
        self.failed = False
        self.duration = 0.
        self.observed = None
        self.anchor = 0.
        self.anchor_time = monotonic()
        self.last = 0.
        self.player.stop()
        self.player.setSource(QUrl())

    def load(self, path, duration):
        self.active = True
        self.duration = duration
        if QMediaDevices.defaultAudioOutput().isNull():
            self.error(None, "No audio output device is available.")
            return
        self.player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))

    def error(self, _, message):
        if self.active:
            self.failed = True
            self.report_error(message)

    def pause(self):
        if self.active:
            self.player.pause()
            self.observed = None

    def position(self, available):
        if not self.active or self.failed:
            return 0.
        if self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
            return self.duration
        # Qt can publish position in ~100 ms steps. Sample the media clock at
        # each change and interpolate between reports at the renderer frame rate.
        now = monotonic()
        observed = self.player.position()
        if self.observed != observed:
            self.anchor = observed/1000.
            self.anchor_time = now
            self.observed = observed
        position = self.anchor
        if self.player.isPlaying() and self.player.mediaStatus() == QMediaPlayer.MediaStatus.BufferedMedia:
            position += min(now-self.anchor_time, .12)
        position = min(self.duration, max(self.last, position))
        # Buffer upcoming expressions before playing, including after an underrun.
        complete = available >= self.duration-1e-6
        if self.player.isPlaying():
            if not complete and available-position < .09:
                self.pause()
        elif complete or available-position >= .35:
            self.anchor_time = now
            self.player.play()
        self.last = min(position, available)
        return self.last
