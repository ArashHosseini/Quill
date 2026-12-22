"""GPU material previews for the same posed mesh as the portrait."""
import ctypes as ct
import numpy as np

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QMatrix4x4, QOpenGLContext
from PySide6.QtOpenGL import QOpenGLTextureBlitter
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QPushButton

from face_material import VIEWS


class MapTargets:
    """One small six-attachment framebuffer, shared with the strip by texture ID."""
    size = 320

    def __init__(self, view):
        size = (self.size,self.size)
        self.maps = [view.ctx.texture(size,4) for _ in VIEWS[1:]]
        self.depth = view.ctx.depth_renderbuffer(size)
        self.fbo = view.ctx.framebuffer(self.maps,self.depth)
        # Qt gives each QOpenGLWidget its own context. Queue GPU waits in
        # both directions so neither context overwrites an in-flight image.
        address = view.context().getProcAddress
        self.insert = ct.CFUNCTYPE(ct.c_void_p,ct.c_uint,ct.c_uint)(address(b'glFenceSync'))
        self.wait = ct.CFUNCTYPE(None,ct.c_void_p,ct.c_uint,ct.c_uint64)(address(b'glWaitSync'))
        self.delete = ct.CFUNCTYPE(None,ct.c_void_p)(address(b'glDeleteSync'))
        self.fence = None

    def acquire(self):
        if self.fence:
            self.wait(self.fence,0,0xffffffffffffffff)  # GL_TIMEOUT_IGNORED
            self.delete(self.fence)
            self.fence = None

    def submit(self):
        self.fence = self.insert(0x9117,0)  # GL_SYNC_GPU_COMMANDS_COMPLETE
        QOpenGLContext.currentContext().functions().glFlush()

    def render(self, view, model_view):
        self.acquire()
        self.fbo.use()
        self.fbo.clear(.095,.137,.175,1.,depth=1.)
        # The thumbnails are square regardless of the main viewport aspect.
        # Use the same camera transform without the temporal sampling offset.
        projection = QMatrix4x4()
        projection.perspective(33.,1.,.02,4.)
        program = view.program
        program["projection_view"].write(np.asarray((projection*model_view).data(),dtype="f4"))
        program["sample_offset"] = (0.,0.)
        program["inspect_map"] = -1
        view.vao.render()
        program["inspect_map"] = view.map_view
        program["sample_offset"] = view.portrait.jitter
        program["projection_view"].write(view.mvp.T.tobytes())
        self.submit()

    def release(self):
        self.acquire()
        self.fbo.release()
        self.depth.release()
        for texture in self.maps:
            texture.release()


class MapStrip(QOpenGLWidget):
    """Display the shared textures below the portrait, outside DLSS history."""
    selected = Signal(int)
    short_names = ("Albedo","Normal","ORM","SSS","Wrinkles","Height")

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.buttons = []
        self.rectangles = []
        self.setFixedHeight(170)
        self.setStyleSheet("""
            QPushButton { text-align:bottom center; color:#d5e1ec; background:transparent;
                font-size:13px; font-weight:500; border:1px solid #304658;
                border-radius:7px; padding:0 0 5px 0; }
            QPushButton:hover { border-color:#81a9c7; color:white; }
            QPushButton:checked { border:2px solid #76dccc; color:#87eadc; }
        """)
        for index,name in enumerate(VIEWS[1:],1):
            button = QPushButton(name,self)
            button.setAccessibleName(name+" map preview")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(name+" · Click to inspect, click again to return to the portrait.")
            button.clicked.connect(lambda checked,i=index:self.selected.emit(i if checked else 0))
            self.buttons.append(button)
        self.hide()

    def selection(self, index):
        for i,button in enumerate(self.buttons,1):
            button.setChecked(i==index)

    def initializeGL(self):
        self.blit = QOpenGLTextureBlitter()
        if not self.blit.create():
            raise RuntimeError("Could not initialize the map preview renderer.")
        self.context().aboutToBeDestroyed.connect(self.cleanup)

    def cleanup(self):
        self.makeCurrent()
        self.blit.destroy()
        self.doneCurrent()

    def resizeGL(self, w, h):
        count = len(self.buttons)
        gap = 8 if w>=620 else 3
        width = min((w-(count+1)*gap)//count,round(h*1.35))
        edge = min(width-6,h-37)
        left = (w-count*width-(count-1)*gap)//2
        self.rectangles.clear()
        for i,button in enumerate(self.buttons):
            x = left+i*(width+gap)
            button.setGeometry(x,5,width,h-10)
            label = VIEWS[i+1] if width>=174 else self.short_names[i]
            button.setText(button.fontMetrics().elidedText(label,Qt.ElideRight,width-6))
            self.rectangles.append(QRect(x+(width-edge)//2,8,edge,edge))

    def paintGL(self):
        gl = self.context().functions()
        gl.glClearColor(.049,.079,.114,1.)
        gl.glClear(0x4000)
        targets = self.view.map_targets
        if targets is None:
            return
        targets.acquire()
        self.blit.bind()
        for texture,rect in zip(targets.maps,self.rectangles):
            transform = self.blit.targetTransform(rect,self.rect())
            self.blit.blit(texture.glo,transform,QOpenGLTextureBlitter.OriginBottomLeft)
        self.blit.release()
        targets.submit()
