"""Inspect identical regions from the three NVIDIA modes before viewport scaling."""
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout)
from portrait import MODES


def capture(view):
    """Render a fixed mesh through each production path with a fresh temporal history."""
    p = view.portrait
    if not view.ray_enabled:
        raise RuntimeError('Enable RTX lighting to compare Ray Reconstruction.')
    if p.caps & 3 != 3:
        raise RuntimeError(p.failure or 'This comparison needs NVIDIA DLSS and Ray Reconstruction.')
    view.makeCurrent()
    images = {}
    try:
        p.refine.stop()
        p.resize_delay.stop()
        p.pending = False
        scale = view.devicePixelRatioF()
        viewport = (0, 0, round(view.width()*scale), round(view.height()*scale))
        # Finish with the user's selected mode so the next interactive frame can reuse it.
        for mode in sorted((1,2,3), key=lambda m: m==view.quality):
            p.last = None
            p.frame = 0
            for _ in range(16):
                view.draw_scene(None, viewport, comparison_mode=mode)
                if p.aa != mode or not view.ray_enabled:
                    raise RuntimeError(p.failure or 'The requested GPU mode is unavailable.')
            # Present with the same tone mapping and focus, without the window downsample.
            target = view.ctx.simple_framebuffer(p.target, components=4)
            try:
                p.present(target, (0,0,*p.target))
                pixels = np.frombuffer(target.read(components=3,alignment=1),np.uint8)
                images[mode] = (p.size, pixels.reshape(p.target[1],p.target[0],3)[::-1].copy())
            finally:
                view.ctx.detect_framebuffer(view.defaultFramebufferObject()).use()
                target.release()
        return images
    finally:
        view.rate_key = None
        view.doneCurrent()
        view.update()


class ModeComparison(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.view = window.view
        self.setWindowTitle("Compare NVIDIA modes")
        self.setStyleSheet("QDialog {background: #191c20;} QLabel {color: #e4e9ef;}")
        self.images = {}
        self.panels = []
        self.labels = []
        self.center = np.array([.5,.5])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,16)
        layout.setSpacing(14)
        bar = QHBoxLayout()
        self.title = QLabel("Rendering the same pose in all three modes…")
        self.title.setStyleSheet("font-weight:600; font-size:16px;")
        bar.addWidget(self.title)
        bar.addStretch()
        self.difference = QCheckBox("Differences ×12")
        self.difference.setToolTip("Show absolute RGB differences from DLAA, amplified 12 times.")
        self.difference.toggled.connect(self.refresh)
        bar.addWidget(self.difference)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName("Comparison zoom")
        self.zoom.addItems(["1×","2×","4×","8×"])
        self.zoom.setCurrentIndex(0)
        self.zoom.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.zoom)
        layout.addLayout(bar)
        grid = QGridLayout()
        width = min(420,int((window.screen().availableGeometry().width()-110)/3))
        for i in range(3):
            title = QLabel(MODES[i+1])
            title.setStyleSheet("font-weight:600;")
            self.labels.append(title)
            grid.addWidget(title,0,i)
            panel = QLabel()
            panel.setFixedSize(width,round(width*.79))
            panel.setStyleSheet("background:#101216;")
            panel.setCursor(Qt.OpenHandCursor)
            panel.mousePressEvent = self.press
            panel.mouseMoveEvent = self.move_crop
            self.panels.append(panel)
            grid.addWidget(panel,1,i)
        layout.addLayout(grid)
        footer = QHBoxLayout()
        self.hint = QLabel("Drag any image to pan all three. Zoom to inspect the lashes and skin.")
        self.hint.setWordWrap(True)
        footer.addWidget(self.hint,1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        layout.addLayout(footer)
        QTimer.singleShot(0,self.load)

    def load(self):
        if not self.isVisible():
            return
        try:
            self.images = capture(self.view)
        except RuntimeError as err:
            self.title.setText("Comparison unavailable")
            self.hint.setText(str(err))
            return
        h,w = self.images[1][1].shape[:2]
        self.title.setText(f"Same pose   ·   {w} × {h} output")
        if not self.view.tongue_only:
            eyes = self.view.joint_frames[self.view.eye_aim.eyes,:3,3]
            clip = np.c_[eyes,np.ones(len(eyes))] @ self.view.mvp.T
            uv = .5 + clip[:,:2]/clip[:,3:4]*[.5,-.5]
            visible = (clip[:,3]>0) & ((uv>=0)&(uv<=1)).all(axis=1)
            if visible.any():
                self.center = uv[visible][np.argmin(clip[visible,3])]
        self.refresh()

    def press(self, event):
        self.origin = event.globalPosition()
        self.start = self.center.copy()

    def move_crop(self, event):
        if self.images and event.buttons() & Qt.LeftButton and hasattr(self,'origin'):
            delta = event.globalPosition()-self.origin
            h,w = self.images[1][1].shape[:2]
            self.center = self.start - np.array([delta.x()/w,delta.y()/h]) / (2**self.zoom.currentIndex())
            self.refresh()

    def refresh(self):
        if not self.images:
            return
        h,w = self.images[1][1].shape[:2]
        panel = self.panels[0]
        scale = 2**self.zoom.currentIndex()
        cw,ch = min(w,round(panel.width()/scale)),min(h,round(panel.height()/scale))
        x,y = np.clip(np.round(self.center*[w,h]-np.array([cw,ch])*.5),0,[w-cw,h-ch]).astype(int)
        self.center = np.array([(x+cw/2)/w,(y+ch/2)/h])
        baseline = self.images[1][1][y:y+ch,x:x+cw].astype(np.int16)
        for i,panel in enumerate(self.panels):
            (rw,rh),image = self.images[i+1]
            crop = image[y:y+ch,x:x+cw]
            subtitle = f"{rw} × {rh} input"
            if self.difference.isChecked():
                if i:
                    crop = np.minimum(255,12*np.abs(crop-baseline)).astype(np.uint8)
                    subtitle = "Absolute difference ×12"
                else:
                    subtitle = "Reference"
            self.labels[i].setText(f"{MODES[i+1]}\n{subtitle}")
            rgb = np.ascontiguousarray(crop)
            pix = QImage(rgb.data,cw,ch,3*cw,QImage.Format_RGB888)
            panel.setPixmap(QPixmap.fromImage(pix).scaled(panel.size(),Qt.IgnoreAspectRatio,Qt.FastTransformation))
