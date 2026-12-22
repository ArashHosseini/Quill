"""Nonblocking local video import and reusable take selection for the rig viewer."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PySide6.QtCore import QProcess, Qt, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog, QPushButton

from performance import MotionTake

HERE = Path(__file__).resolve().parent


class VideoImportButton(QPushButton):
    loaded = Signal(object, str)

    def __init__(self):
        super().__init__("Import video or take…")
        self.job = QProcess(self)
        self.job.readyReadStandardOutput.connect(self.progress)
        self.job.readyReadStandardError.connect(self.read_errors)
        self.job.finished.connect(self.finished)
        self.job.errorOccurred.connect(self.process_error)
        self.clicked.connect(self.choose)
        self.temp = None

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import a performance", "",
            "Videos and GNM takes (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.npz);;All files (*)")
        if path:
            self.open_path(Path(path))

    def open_path(self, path):
        if self.temp is not None:
            return
        if path.suffix.lower() == ".npz":
            try:
                take = MotionTake(path)
            except Exception as error:
                QMessageBox.warning(self, "Cannot open take", str(error))
            else:
                self.loaded.emit(take, str(path))
            return
        self.path = path
        self.cancelled = False
        self.errors = ""
        try:
            self.directory = HERE.parent / "takes"
            self.directory.mkdir(exist_ok=True)
            self.temp = TemporaryDirectory(prefix=".import-", dir=self.directory)
        except OSError as error:
            QMessageBox.warning(self, "Cannot create take", str(error))
            return
        self.output = Path(self.temp.name) / "take.npz"
        self.dialog = QProgressDialog("Tracking one face in " + path.name, "Cancel", 0, 0, self.window())
        self.dialog.setWindowTitle("Video to controllers")
        self.dialog.setWindowModality(Qt.WindowModal)
        self.dialog.setAutoClose(False)
        self.dialog.setAutoReset(False)
        self.dialog.canceled.connect(self.cancel)
        self.dialog.show()
        self.setEnabled(False)
        self.job.start(sys.executable, [str(HERE/"video_capture.py"), str(path), str(self.output)])

    def cancel(self):
        self.cancelled = True
        self.job.kill()

    def progress(self):
        while self.job.canReadLine():
            fields = bytes(self.job.readLine()).split()
            if len(fields) == 2 and all(s.isdigit() for s in fields):
                frame, count = map(int, fields)
                self.dialog.setMaximum(max(0,count))
                self.dialog.setValue(frame if count else 0)

    def read_errors(self):
        self.errors = (self.errors + bytes(self.job.readAllStandardError()).decode(errors="replace"))[-6000:]

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.errors = self.job.errorString()
            self.finished(1, QProcess.CrashExit)

    def finished(self, code, status):
        self.read_errors()
        self.dialog.hide()
        self.dialog.deleteLater()
        try:
            if self.cancelled:
                return
            if code or status != QProcess.NormalExit:
                lines = self.errors.strip().splitlines()
                raise ValueError(lines[-1] if lines else "The video tracking process stopped.")
            take = MotionTake(self.output)
            saved = self.directory / f"{self.path.stem[:80]}-{uuid4().hex[:12]}.npz"
            self.output.rename(saved)
            self.loaded.emit(take, str(saved))
        except Exception as error:
            QMessageBox.warning(self, "Video import failed", str(error))
        finally:
            self.temp.cleanup()
            self.temp = None
            self.setEnabled(True)
