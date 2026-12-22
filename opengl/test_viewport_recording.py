from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import cv2
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from viewport_recording import ViewportRecording, fit_frame


class ViewportRecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_resize_preserves_aspect_and_physical_pixel_dimensions(self):
        image = QImage(200,100,QImage.Format_RGB32)
        image.fill(Qt.red)
        image.setDevicePixelRatio(2)
        frame = fit_frame(image,QSize(100,100))
        self.assertEqual(frame.size(),QSize(100,100))
        self.assertEqual(frame.devicePixelRatio(),1)
        self.assertEqual(frame.pixelColor(50,20),Qt.black)
        self.assertEqual(frame.pixelColor(50,26),Qt.red)

    def test_encode_overlay_and_finish_before_replacing_destination(self):
        self.check_recording()

    def test_completed_video_survives_replace_failure(self):
        self.check_recording(block_replace=True)

    def check_recording(self, block_replace=False):
        view = QWidget()
        view.resize(241,161)
        view.setStyleSheet("background:#182fa0")
        label = QLabel("Overlay",view)
        label.setGeometry(10,10,100,35)
        label.setStyleSheet("background:#c02034")
        view.show()
        self.addCleanup(view.close)
        panel = ViewportRecording(view)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"demo.mp4"
            path.write_bytes(b"existing file")
            panel.start(path)
            if not panel.session and ("backend" in panel.notice.text() or "encoder" in panel.notice.text()):
                self.skipTest("MP4 encoding unavailable")
            self.assertIsNotNone(panel.session)
            self.assertEqual(path.read_bytes(),b"existing file")
            for _ in range(120):
                QTest.qWait(20)
                if panel.frames >= 3:
                    break
            self.assertGreaterEqual(panel.frames,3)
            size = panel.size
            view.resize(180,200)
            QTest.qWait(120)
            temporary = panel.temp
            with patch("viewport_recording.os.replace", side_effect=PermissionError) if block_replace else nullcontext():
                panel.stop()
                for _ in range(200):
                    if panel.session is None:
                        break
                    QTest.qWait(10)
            self.assertIsNone(panel.session)
            if block_replace:
                self.assertEqual(path.read_bytes(),b"existing file")
                self.assertIn(temporary.name,panel.notice.text())
                path = temporary
            else:
                self.assertEqual(panel.notice.text(),"Saved demo.mp4")
                self.assertEqual(list(path.parent.iterdir()),[path])
            video = cv2.VideoCapture(str(path))
            try:
                ok, first = video.read()
                self.assertTrue(ok)
                self.assertEqual(first.shape[:2],(size.height(),size.width()))
                h,w = first.shape[:2]
                red,blue = first[h//10,w//12],first[3*h//4,3*w//4]
                self.assertGreater(int(red[2])-int(red[0]),75)
                self.assertGreater(int(blue[0])-int(blue[2]),75)
                last = first
                while True:
                    ok,frame = video.read()
                    if not ok:
                        break
                    last = frame
                self.assertLess(int(last[h//2,w//40].max()),25)
            finally:
                video.release()
