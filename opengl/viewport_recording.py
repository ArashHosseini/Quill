"""Record the composited portrait widget through Qt's video encoder."""
import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic_ns

from PySide6.QtCore import QPoint, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QFileDialog, QLabel, QPushButton, QVBoxLayout, QWidget


FPS = 30


def fit_frame(image, size):
    """Preserve the starting video dimensions if the viewport is resized."""
    image.setDevicePixelRatio(1)
    if image.size() == size:
        return image.convertToFormat(QImage.Format_RGBX8888)
    frame = QImage(size, QImage.Format_RGBX8888)
    frame.fill(Qt.black)
    scaled = image.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter = QPainter(frame)
    painter.drawImage(QPoint((size.width()-scaled.width())//2,
                             (size.height()-scaled.height())//2), scaled)
    painter.end()
    return frame


class ViewportRecording(QWidget):
    finished = Signal()

    def __init__(self, view):
        super().__init__()
        self.view = view
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(2)
        self.button = QPushButton("Record viewport…")
        self.button.setToolTip("Save the portrait and its visible overlays as a silent MP4.")
        self.button.clicked.connect(self.toggle)
        layout.addWidget(self.button)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        self.notice.hide()
        layout.addWidget(self.notice)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(round(1000/FPS))
        self.timer.timeout.connect(self.capture)
        self.session = None
        self.temp = None
        self.stopping = False
        self.folder = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation)

    def toggle(self):
        if self.session is not None:
            self.stop()
            return
        dialog = QFileDialog(self, "Save viewport recording", self.folder, "MP4 video (*.mp4)")
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setDefaultSuffix("mp4")
        dialog.selectFile(datetime.now().strftime("Quill-%Y%m%d-%H%M%S.mp4"))
        if dialog.exec():
            self.start(Path(dialog.selectedFiles()[0]))

    def report(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def start(self, destination):
        if self.session is not None:
            return
        # The rest of the viewer still opens on machines without a multimedia backend.
        try:
            from PySide6.QtMultimedia import (QMediaCaptureSession, QMediaFormat,
                QMediaRecorder, QVideoFrame, QVideoFrameInput)
        except (ImportError, OSError):
            self.report("Recording needs the Qt Multimedia video backend.")
            return
        fmt = QMediaFormat(QMediaFormat.MPEG4)
        codecs = fmt.supportedVideoCodecs(QMediaFormat.Encode)
        codec = next((c for c in (QMediaFormat.VideoCodec.H264, QMediaFormat.VideoCodec.MPEG4)
                      if c in codecs), None)
        if codec is None:
            self.report("No compatible MP4 video encoder is available.")
            return
        image = self.view.grab().toImage()
        if image.isNull():
            self.report("The viewport is unavailable for capture.")
            return
        self.size = QSize(max(2,image.width()//2*2),max(2,image.height()//2*2))
        try:
            with NamedTemporaryFile(prefix=".quill-",suffix=".mp4",dir=destination.parent,
                                    delete=False) as file:
                self.temp = Path(file.name)
        except OSError:
            self.report("Could not create the video. Choose a writable folder.")
            return

        fmt.setVideoCodec(codec)
        self.destination = destination
        self.folder = str(destination.parent)
        self.failure = ""
        self.frames = 0
        self.stopping = False
        self.session = QMediaCaptureSession(self)
        self.encoder = QMediaRecorder(self.session)
        self.frame_type = QVideoFrame
        frame = QVideoFrame(fit_frame(image,self.size))
        surface = frame.surfaceFormat()
        surface.setFrameRate(FPS)
        self.input = QVideoFrameInput(surface,self.session)
        self.session.setVideoFrameInput(self.input)
        self.session.setRecorder(self.encoder)
        self.encoder.setMediaFormat(fmt)
        self.encoder.setQuality(QMediaRecorder.VeryHighQuality)
        self.encoder.setVideoFrameRate(FPS)
        self.encoder.setVideoResolution(self.size)
        self.encoder.setOutputLocation(QUrl.fromLocalFile(str(self.temp)))
        self.encoder.errorOccurred.connect(self.error)
        self.encoder.recorderStateChanged.connect(self.state_changed)
        self.started = monotonic_ns()
        self.report("")
        self.button.setText("Stop recording  00:00")
        self.timer.start()
        self.encoder.record()

    def capture(self):
        if self.stopping or not self.session:
            return
        elapsed = (monotonic_ns()-self.started)//1000
        image = self.view.grab().toImage()
        if not image.isNull():
            frame = self.frame_type(fit_frame(image,self.size))
            frame.setStartTime(elapsed if self.frames else 0)
            frame.setEndTime(elapsed + 1_000_000//FPS)
            if self.input.sendVideoFrame(frame):
                self.frames += 1
        if not self.frames and elapsed > 5_000_000:
            self.failure = "The encoder did not accept any viewport frames."
            self.stop()
            return
        seconds = elapsed//1_000_000
        self.button.setText(f"Stop recording  {seconds//60:02}:{seconds%60:02}")

    def error(self, *_):
        self.failure = "Recording failed. Check the video encoder and available disk space."
        self.stop()

    def state_changed(self, state):
        if state == self.encoder.RecorderState.StoppedState:
            self.timer.stop()
            QTimer.singleShot(0,self.finalize)

    def stop(self):
        if self.session is None or self.stopping:
            return
        self.stopping = True
        self.timer.stop()
        self.button.setEnabled(False)
        self.button.setText("Saving recording…")
        self.encoder.stop()
        if self.encoder.recorderState() == self.encoder.RecorderState.StoppedState:
            QTimer.singleShot(0,self.finalize)

    def finalize(self):
        if self.session is None or self.encoder.recorderState() != self.encoder.RecorderState.StoppedState:
            return
        self.timer.stop()
        result = self.failure
        keep_temp = False
        try:
            if not result and self.frames and self.temp.stat().st_size:
                try:
                    os.replace(self.temp,self.destination)
                except OSError:
                    keep_temp = True
                    result = f"Could not replace the destination. The video is saved as {self.temp.name} in the selected folder."
                else:
                    result = "Saved " + self.destination.name
            elif not result:
                result = "No video frames were recorded."
        except OSError:
            result = "Could not save the recording. Check the destination and available space."
        if not keep_temp:
            try:
                self.temp.unlink(missing_ok=True)
            except OSError:
                pass
        self.session.deleteLater()
        self.session = self.encoder = self.input = self.temp = None
        self.stopping = False
        self.button.setEnabled(True)
        self.button.setText("Record viewport…")
        self.report(result)
        self.finished.emit()
