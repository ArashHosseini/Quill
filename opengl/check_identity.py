"""Desktop regression test for changing identity during video playback and in every rig mode."""
from check_portrait import spin
from face_material import Appearance, SCANS
import numpy as np
from performance import CapturedPerformance, interpolate
from viewer import HERE, Window, create_app, gnm_numpy, QSlider, QCheckBox, QPushButton


def verify(window):
    view = window.view
    model = view.model
    editor = window.groups[0]
    assert window.mode_selector.currentText() == 'All handles' and editor.isVisible()
    assert editor.scan.isVisible() and editor.scan.count()==len(view.face_material.scan_names)
    window.video_import.open_path(HERE.parent/"takes/GNM-sample-01.npz")
    spin(750)
    clip = view.performance
    assert isinstance(clip, CapturedPerformance) and view.playback.isActive()
    assert editor.isVisible() and editor.slider.isEnabled() and not editor.number.isReadOnly()
    assert all(not g.slider.isEnabled() and g.number.isReadOnly() for g in window.groups[1:])
    editor.expand.setChecked(True)
    spin(250)
    assert len(editor.rows) == editor.selector.count() == model.identity_dim == 253
    randomize = window.randomize_identity
    shuffle = window.shuffle_appearance
    assert randomize.isVisible() and shuffle.isVisible()
    editor.sampler.rng = np.random.default_rng(42)
    editor.slider.setValue(350)
    manual = view.identity.copy()
    start = view.elapsed
    for _ in range(6):
        old = view.identity.copy()
        original = view.face_material.appearance
        frame = view.elapsed
        randomize.click()
        look = view.face_material.appearance
        assert look.scan != original.scan and editor.scan.currentIndex() == look.scan
        assert look.tone != original.tone and look.iris != original.iris and look.offset != original.offset
        assert view.elapsed==frame and view.playback.isActive()
        assert not np.array_equal(old,view.identity)
        assert np.allclose([row.value()/1000 for row in editor.rows],view.identity)
        assert np.allclose(clip.joints,model.joint_positions_bind_pose(view.identity))
        spin(130)
        assert view.face_material.appearance == look
        assert np.array_equal(view.face_material.identity,view.identity)
        assert np.allclose(view.expression,interpolate(clip.take.face,clip.take.interval(view.elapsed)))
        assert np.isfinite(view.posed).all()
        editor.restore.click()
        assert np.array_equal(view.identity,manual)
        assert view.face_material.appearance == original
    assert view.elapsed>start
    print('Randomization and restore passed during playback.',flush=True)
    start = view.elapsed
    expected = np.linspace(-126,126,253,dtype=int)
    expected[126] = 15
    for i, (row, value) in enumerate(zip(editor.rows,expected)):
        assert row.isEnabled() and row.accessibleName() == model.identity_names[i]
        row.setValue(int(value))
        assert editor.selector.currentIndex() == i and editor.slider.value() == value
        if i%12 == 0:
            spin(32)
    spin(300)
    assert view.elapsed>start
    assert view.performance is clip and view.playback.isActive()
    assert np.allclose(view.identity,expected/1000)
    assert np.allclose(view.expression,interpolate(clip.take.face,clip.take.interval(view.elapsed)))
    assert np.allclose(clip.joints,model.joint_positions_bind_pose(view.identity))
    assert np.array_equal(view.face_material.identity,view.identity)
    assert np.isfinite(view.posed).all() and np.isfinite(view.face_material.activity).all()
    print('All 253 channels edited during playback.',flush=True)
    visible = next(c for c in window.findChildren(QCheckBox) if c.text()=='Show live controllers')
    visible.setChecked(False)
    editor.selector.setCurrentIndex(0)
    editor.number.setValue(1.25)
    spin(220)
    assert editor.isVisible() and editor.rows[0].value()==1250 and view.identity[0]==1.25
    visible.setChecked(True)
    timeline = next(s for s in window.findChildren(QSlider) if s.accessibleName()=='Video timeline')
    timeline.setValue(840)
    spin(250)
    before = view.posed.copy()
    def gpu_material():
        view.makeCurrent()
        try:
            return [np.frombuffer(t.read(),np.float16).reshape(-1,4)[::43].astype('f4')
                    for t in (view.portrait.diffuse,view.portrait.normals)]
        finally:
            view.doneCurrent()

    diffuse, normals = gpu_material()
    # Keep every other parameter fixed, including tone and procedural layers.
    captures = [diffuse]
    for i in range(1,len(SCANS)):
        editor.scan.setCurrentIndex(i)
        spin(350)
        assert view.face_material.appearance == Appearance(scan=i)
        assert np.array_equal(before,view.posed) and view.elapsed == .84
        sample, _ = gpu_material()
        assert all(np.abs(sample-other).mean() > .001 for other in captures)
        captures.append(sample)
    editor.restore.click()
    assert editor.scan.currentIndex()==len(SCANS)-2
    editor.scan.setCurrentIndex(0)
    print('Compared GPU diffuse outputs on the same pose for',SCANS,flush=True)
    shuffle.click()
    spin(350)
    look = view.face_material.appearance
    assert look.scan != 0 and view.elapsed == .84
    assert np.allclose(before,view.posed,atol=1.e-6)
    changed_diffuse, changed_normals = gpu_material()
    assert np.abs(changed_diffuse-diffuse).mean() > .005
    assert np.abs(changed_normals-normals).mean() > .001
    editor.restore.click()
    assert view.face_material.appearance == Appearance()
    assert editor.scan.currentIndex()==0
    editor.restore.click()
    assert view.face_material.appearance == look
    randomize.click()
    spin(180)
    assert not view.playback.isActive() and view.elapsed==.84
    assert np.max(abs(before-view.posed))>.001 and np.allclose(view.expression,interpolate(clip.take.face,clip.take.interval(.84)))
    editor.restore.click()
    spin(180)
    assert view.face_material.appearance == look
    assert np.allclose(before,view.posed,atol=1.e-6)
    editor.slider.setValue(-1500)
    spin(250)
    assert view.face_material.appearance == look
    assert not view.playback.isActive() and view.elapsed==.84 and view.identity[0]==-1.5
    assert np.max(abs(before-view.posed))>.001 and np.allclose(view.expression,interpolate(clip.take.face,clip.take.interval(.84)))
    assert np.allclose(clip.joints,model.joint_positions_bind_pose(view.identity))
    assert len(view.eye_aim.targets)==2 and view.shows_pose
    view.makeCurrent()
    try:
        # Read back actual GPU bind vertices.
        bind = np.frombuffer(view.storage[7].read(),np.float32).reshape(-1,4)[:,:3]
        reference = model.template_vertex_positions+np.einsum('i,ijk->jk',view.identity,model.vertex_identity_basis)
        assert np.allclose(bind,reference,atol=1.e-6)
        assert view.ctx.error=='GL_NO_ERROR'
    finally:
        view.doneCurrent()
    view.toggle_playback()
    spin(300)
    next(b for b in window.findChildren(QPushButton) if b.text()=='Reset identity').click()
    spin(300)
    assert not view.identity.any() and all(row.value()==0 for row in editor.rows)
    assert view.face_material.appearance == Appearance()
    assert view.playback.isActive() and view.elapsed>.84
    editor.rows[0].setValue(650)
    spin(160)
    window.mode_selector.setCurrentText('All handles')
    spin(160)
    assert np.isclose(view.identity[0],.65)
    assert editor.isVisible() and editor.slider.isEnabled()
    old = view.identity.copy()
    editor.scan.setCurrentIndex(2)
    spin(180)
    assert editor.scan.isVisible() and view.face_material.appearance == Appearance(scan=2)
    assert np.array_equal(old,view.identity)
    randomize.click()
    spin(220)
    assert view.shows_pose and not np.array_equal(old,view.identity)
    assert editor.scan.currentIndex()!=2
    assert np.array_equal(view.face_material.identity,view.identity)
    editor.restore.click()
    spin(200)
    assert np.array_equal(old,view.identity)
    assert view.face_material.appearance == Appearance(scan=2)
    for i in range(window.mode_selector.count()):
        window.mode_selector.setCurrentIndex(i)
        spin(130)
        assert randomize.isVisible() and shuffle.isVisible()
        old = view.identity.copy()
        randomize.click()
        assert not np.array_equal(old,view.identity)
        shape = view.identity.copy()
        scan = view.face_material.appearance.scan
        shuffle.click()
        assert np.array_equal(shape,view.identity)
        assert scan != view.face_material.appearance.scan
        spin(110)
        assert np.isfinite(view.posed).all() and view.ctx.error=='GL_NO_ERROR'
    print('Passed GPU geometry, live reset, visibility, pause/resume and manual-mode checks.')


if __name__ == '__main__':
    app = create_app()
    window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/'models/v4_0/gnm_head.npz'))
    window.show()
    try:
        spin(350)
        verify(window)
    finally:
        window.close()
