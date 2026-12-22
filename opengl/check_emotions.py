"""Desktop regression checks for the emotional sequence and live identity editor."""
from time import monotonic

import numpy as np
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton

from check_portrait import spin
from emotion_score import BEATS
from face_material import Appearance
from performance import FacePerformance
from viewer import HERE, Window, create_app, gnm_numpy


def verify_cycle(view):
    sequence = FacePerformance(view, np.random.default_rng(42))
    names = [beat.name for beat in BEATS]
    assert len(set(names)) == len(names)
    observed = []
    frames = round(sequence.duration * 60)
    for frame in range(frames):
        state, face, gaze, tilt = sequence.sample(frame / 60)
        if not observed or state != observed[-1]:
            observed.append(state)
        assert face.shape == (view.model.expression_dim,)
        assert np.isfinite(face).all() and np.abs(face).max() < 3
        assert np.isfinite(gaze).all() and np.isfinite(tilt).all()
    assert observed == names
    before = sequence.sample(sequence.duration - 1e-6)
    after = sequence.sample(sequence.duration + 1e-6)
    assert (before[0], after[0]) == (names[-1], names[0])
    for a, b in zip(before[1:], after[1:]):
        assert np.allclose(a, b, atol=1e-4)
    print(f"Checked {frames} frames across {len(names)} emotions and loop continuity.", flush=True)


def verify_controls(window):
    view = window.view
    editor = window.groups[0]
    caption = window.emotion_caption
    menu = window.emotions
    sequence = view.performance
    assert isinstance(sequence, FacePerformance) and view.playback.isActive()
    assert caption.isVisible() and caption.text() == view.stage
    assert caption.mapTo(window, QPoint()).y() >= view.mapTo(window, QPoint(0, view.height())).y()
    assert menu.isVisible() and menu.count() == len(BEATS)
    assert editor.isVisible() and editor.slider.isEnabled() and editor.scan.isVisible()
    buttons = {b.text(): b for b in window.findChildren(QPushButton)}
    arrows = {b.accessibleName(): b for b in window.findChildren(QPushButton)}
    editor.sampler.rng = np.random.default_rng(42)
    original_eye = sequence.eye_center.copy()
    original_gap = sequence.lids[0][1]
    start = view.elapsed
    buttons["Randomize identity"].click()
    assert view.performance is sequence and view.elapsed == start and view.playback.isActive()
    assert not np.allclose(sequence.eye_center, original_eye)
    assert not np.isclose(sequence.lids[0][1], original_gap)
    spin(180)
    assert np.array_equal(view.face_material.identity, view.identity) and view.elapsed > start
    view.elapsed = sequence.ends[0] - .06
    view.last_frame = monotonic()
    spin(270)
    assert caption.text() == BEATS[1].name and menu.currentIndex() == 1
    assert view.elapsed < sequence.stage_time(1)  # Updating the menu must not seek.
    buttons["Pause performance"].click()
    next(c for c in window.findChildren(QCheckBox) if c.text() == "Show live controllers").setChecked(False)
    for i, beat in enumerate(BEATS):
        menu.setCurrentIndex(i)
        spin(35)
        assert view.stage == caption.text() == beat.name and caption.isVisible()
        assert window.emotion_badge.isVisible() and window.emotion_badge.text()==beat.name
        assert view.elapsed == sequence.stage_time(i) and not view.playback.isActive()
        assert np.allclose(view.expression, sequence.sample(view.elapsed)[1])
        assert np.isfinite(view.posed).all() and view.ctx.error == "GL_NO_ERROR"
    arrows["Next emotion"].click()
    assert menu.currentIndex() == 0 and caption.text() == BEATS[0].name
    arrows["Previous emotion"].click()
    assert menu.currentIndex() == len(BEATS)-1 and caption.text() == BEATS[-1].name
    paused = view.elapsed
    face, look = view.identity.copy(), view.face_material.appearance
    buttons["Shuffle appearance"].click()
    assert np.array_equal(face, view.identity) and view.face_material.appearance.scan != look.scan
    editor.restore.click()
    assert view.face_material.appearance == look
    editor.expand.setChecked(True)
    assert len(editor.rows) == 253 and all(s.isEnabled() for s in editor.rows)
    editor.rows[0].setValue(550)
    spin(170)
    assert np.isclose(view.identity[0], .55) and view.elapsed == paused
    buttons["Reset identity"].click()
    assert not view.identity.any() and view.face_material.appearance == Appearance()
    assert np.allclose(sequence.eye_center, original_eye) and view.elapsed == paused
    source = next(c for c in window.findChildren(QComboBox) if c.accessibleName() == "Motion source")
    assert [source.itemData(i) for i in range(source.count())]==["emotions","companion"]
    for key in ("companion", "emotions"):
        index = source.findData(key)
        source.setCurrentIndex(index)
        spin(170)
        assert caption.isVisible() == menu.isVisible() == (key == "emotions")
        assert window.emotion_badge.isVisible() and window.emotion_badge.text()==view.stage
        assert window.randomize_identity.isVisible() and window.shuffle_appearance.isVisible()
        assert editor.isVisible() and not view.playback.isActive()
    window.mode_selector.setCurrentText("All handles")
    spin(150)
    assert not caption.isVisible() and not menu.isVisible() and editor.isVisible()
    assert not window.emotion_badge.isVisible()
    print("Passed live identity, captions, navigation, appearance and mode changes.", flush=True)


if __name__ == "__main__":
    app = create_app()
    window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
    try:
        verify_cycle(window.view)
        window.mode_selector.setCurrentText("Performance")
        window.show()
        spin(650)
        verify_controls(window)
    finally:
        window.close()
