"""Interactive GPU smoke test. Run directly in a desktop session with the GNM venv."""
from time import monotonic
import numpy as np
from PySide6.QtCore import QEventLoop, Qt, QPoint, QTimer
from PySide6.QtWidgets import QCheckBox, QPushButton, QSlider
from PySide6.QtTest import QTest
from viewer import HERE, Window, create_app, gnm_numpy
from mode_compare import ModeComparison


def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def drag(view, point, dx, dy):
    start = QPoint(*np.rint(point).astype(int))
    end = start+QPoint(dx,dy)
    before = view.posed
    QTest.mousePress(view, Qt.LeftButton, pos=start)
    assert view.drag is not None
    QTest.mouseMove(view, end)
    QTest.mouseRelease(view, Qt.LeftButton, pos=end)
    spin(200)
    assert not np.array_equal(before,view.posed)


def verify(window):
    view = window.view
    pipeline = view.portrait
    def checkbox(label):
        return next(c for c in window.findChildren(QCheckBox) if c.text()==label)

    def verify_image():
        view.makeCurrent()
        try:
            assert view.ctx.error=='GL_NO_ERROR'
            for tex in (pipeline.output, pipeline.intermediate) if pipeline.fg else (pipeline.output,):
                rgb = np.frombuffer(tex.read(),np.float16).reshape(-1,4)[::97,:3].astype('f4')
                assert np.isfinite(rgb).all() and rgb.std()>.01
        finally:
            view.doneCurrent()

    assert view.ray_enabled and pipeline.caps==7, view.status.text()
    assert window.quality_selector.currentText()=="DLSS Quality" and pipeline.aa==2
    assert checkbox("DLSS Frame Generation").isChecked() and view.frame_gen and not pipeline.fg
    drag(view, view.overlay.points[0], 10, 7)
    drag(view, view.pose_rig.gaze_point, 20, -8)
    window.mode_selector.setCurrentText("Tongue handles")
    spin(350)
    drag(view, view.overlay.points[0], 8, 8)
    window.mode_selector.setCurrentText("All handles")
    spin(250)
    window.video_import.open_path(HERE.parent/"takes/GNM-sample-01.npz")
    spin(350)
    assert not checkbox("Show live controllers").isChecked()
    assert not view.overlay.isVisible() and pipeline.fg
    window.groups[0].randomize()
    assert np.allclose(view.performance.joints,view.model.joint_positions_bind_pose(view.identity))
    spin(350)
    # A playback timer can deliver a new pose just before spin exits. Render
    # that queued pose before taking the reference for the comparison dialog.
    if view.dirty:
        # A queued generated frame would present the old pose instead of
        # deforming the mesh for the frame being compared.
        pipeline.pending = False
        view.grabFramebuffer()
        assert not view.dirty
    before = view.posed.copy()
    result = {}
    def inspect():
        dialog = window.findChild(ModeComparison)
        if dialog is None:
            return
        try:
            result["paused"] = not view.playback.isActive()
            images = dialog.images
            result["input"] = [images[i][0] for i in (1,2,3)]
            result["changed"] = all(not np.array_equal(images[1][1],images[i][1]) for i in (2,3))
            result["same_pose"] = np.array_equal(before,view.posed)
            dialog.difference.setChecked(True)
            dialog.zoom.setCurrentIndex(1)
        finally:
            dialog.close()
    QTimer.singleShot(500,inspect)
    next(b for b in window.findChildren(QPushButton) if b.text()=="Compare NVIDIA modes").click()
    assert result==dict(paused=True, input=[(3840,2160),(2560,1440),(3840,2160)],changed=True,same_pose=True),result
    spin(300)
    assert view.playback.isActive() and pipeline.aa==view.quality==2
    checkbox("Uncap playback rendering").setChecked(True)
    assert view.playback.interval()==1
    for quality, generate in [(2,True),(1,False),(2,False),(3,False),(1,True)]:
        checkbox("Show live controllers").setChecked(not generate)
        checkbox("DLSS Frame Generation").setChecked(generate)
        window.quality_selector.setCurrentIndex(quality)
        spin(900)
        start = pipeline.frame
        t = monotonic()
        spin(2600)
        fps = (pipeline.frame-start)/(monotonic()-t)
        print(pipeline.status(), f'{fps:.1f} real frames/s', flush=True)
        assert pipeline.aa==quality and bool(pipeline.fg)==generate
        assert view.ray_enabled and fps>0 and "rendered FPS" in view.render_info.text()
        if not generate:
            assert view.overlay.isVisible() and view.shows_pose
            assert len(view.overlay.handles)==len(view.rig.face)+len(view.rig.tongue)
        verify_image()
    checkbox("Show live controllers").setChecked(True)
    checkbox("Uncap playback rendering").setChecked(False)
    assert view.playback.interval()==16
    timeline = next(s for s in window.findChildren(QSlider) if s.accessibleName()=='Video timeline')
    timeline.setValue(840)
    spin(350)
    assert not view.playback.isActive() and view.elapsed==.84 and not pipeline.fg
    posed = view.posed.copy()
    next(b for b in window.findChildren(QPushButton) if b.text()=="Edit current pose").click()
    spin(400)
    assert view.performance is None
    assert np.allclose(view.posed,posed,atol=.00005),np.abs(view.posed-posed).max()
    drag(view,view.overlay.points[0],12,-5)
    next(b for b in window.findChildren(QPushButton) if b.text()=="Reset expression").click()
    spin(250)
    assert not view.expression.any()
    window.resize(1255,830)
    spin(500)
    assert pipeline.target != (3840,2160)
    window.resize(1575,720)
    spin(600)
    assert pipeline.target==(3840,2160),pipeline.target
    verify_image()
    checkbox('RTX lighting').setChecked(False)
    window.quality_selector.setCurrentIndex(3)
    spin(250)
    assert pipeline.aa==1 and "Enable RTX" in view.render_info.text()
    window.quality_selector.setCurrentIndex(0)
    spin(250)
    assert not view.ray_enabled and not pipeline.aa
    print('Passed NVIDIA reconstruction, playback, editing, resize and raster fallback.')


if __name__ == '__main__':
    app = create_app()
    w = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/'models/v4_0/gnm_head.npz'))
    w.setWindowTitle("Quill · Automated rendering check")
    w.resize(1575,720)
    w.show()
    try:
        spin(500)
        verify(w)
    finally:
        w.close()
