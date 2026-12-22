"""Desktop test of edited-line gaze under scrolling, resize and camera movement."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QAbstractSlider

from check_companion import append, public, row
from check_portrait import spin
from companion_panel import pair_chat
from viewer import HERE, Window, create_app, gnm_numpy


def verify(window, home):
    thread = str(uuid4())
    path = home/f"sessions/2026/01/01/rollout-example-{thread}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(row("session_meta","session_meta",source="vscode",id=thread,cwd=str(home))
                     +row("task_started","event_msg"))
    pair_chat(thread)
    window.resize(1560,1000)
    window.launch_companion()
    window.show()
    spin(640)
    view = window.view
    panel = window.companion
    deck = panel.deck
    append(path,public("Adjusting the camera timing and checking each keyframe."))
    spin(300)
    name = "camera_path.py"
    source = home/name
    append(path,row("custom_tool_call",name="exec",call_id="save",
                    input=f"await tools.apply_patch('*** Begin Patch\n*** Add File: {source}\n*** End Patch')"))
    spin(300)
    lines = ["def animate(camera):"]+[f"    camera.keyframe({i:3}, distance={2.5+i*.1:.2f})" for i in range(1,100)]
    source.write_text("\n".join(lines))
    spin(390)
    card = deck.cards["file:"+name]
    reader = card.reader
    assert len(reader.plan)==18
    seen = set()
    y = []
    errors = []
    bar = card.diff.verticalScrollBar()
    while reader.elapsed<7.55:
        spin(55)
        assert reader.follow.isChecked() and view.playback.isActive()
        perf = view.performance
        assert reader.pixel is not None, (reader.index,bar.value(),perf.look)
        assert deck.monitor.reticle is not None
        assert np.allclose((deck.monitor.reticle.x(),deck.monitor.reticle.y()),reader.pixel,atol=.5)
        assert len(card.diff.extraSelections())==2
        if reader.index==4:
            panel.card_width.setValue(28)
        if reader.index==8:
            view.yaw=7
            view.update()
        if perf.reading and perf.reading[2]==reader.plan[reader.index] and view.elapsed-perf.look_since>.24:
            clip = view.mvp @ np.r_[view.eye_aim.parent_position,1.]
            xy = (clip[:2]/clip[3]*[1,-1]+1)*[view.width()/2,view.height()/2]
            err = np.linalg.norm(xy-reader.pixel)
            errors.append(err)
            seen.add(reader.index)
            y.append(reader.pixel[1])
    print("Verified",len(seen),"settled fixations, max error (px)",round(max(errors),2),flush=True)
    assert len(seen)>=12 and np.median(errors)<4 and np.ptp(y)>20 and bar.value()>20, (len(seen), np.median(errors), np.ptp(y), bar.value())
    assert reader.plan[reader.index].label=="+L100"
    card.expand.click()
    spin(190)
    assert card.full.isVisible() and card.full.verticalScrollBar().value()>0
    card.dialog.hide()
    bar.triggerAction(QAbstractSlider.SliderPageStepSub)
    spin(300)
    before = bar.value()
    assert not reader.follow.isChecked() and not card.diff.extraSelections()
    spin(270)
    assert bar.value()==before
    reader.follow.click()
    spin(330)
    assert reader.follow.isChecked() and bar.value()>before
    lines[-1]="    camera.stop()"
    source.write_text("\n".join(lines))
    spin(800)
    assert "+    camera.stop()" in card.diff.toPlainText()
    assert view.performance.look=="file:"+name and reader.pixel and reader.index<4
    verify_navigation(window, source, lines, card)
    assert view.ctx.error=="GL_NO_ERROR"
    print("Passed scrolling, wrap, resize, orbit, enlarged card, manual pause, resume and new save.",flush=True)


def verify_navigation(window, source, lines, card):
    """Measure the eye target after user-directed jumps in the expanded view."""
    view = window.view
    reader = card.reader
    nav = reader.navigation
    view.yaw = 0
    view.update()

    # Keep enough unchanged context between edits for independent diff hunks.
    frames = list(range(2, 98, 9))
    for frame in frames:
        lines[frame] = f"    camera.keyframe({frame:3}, distance=0.25)"
    source.write_text("\n".join(lines))
    spin(480)
    card.expand.click()
    spin(160)
    assert nav.isVisible() and len(nav.groups) == len(frames)
    assert nav.position.text().endswith(f"of {len(frames)}")

    def verify_current(index):
        spin(350)
        assert nav.index == index
        step = reader.plan[reader.index]
        assert nav.groups[index].contains(step.block)
        assert view.performance.reading[2] == step
        assert reader.pixel is not None
        clip = view.mvp @ np.r_[view.eye_aim.parent_position, 1.]
        projected = (clip[:2] / clip[3] * [1, -1] + 1) * [view.width()/2, view.height()/2]
        assert np.linalg.norm(projected-reader.pixel) < 6
        for area in (card.diff, card.full):
            selection = area.extraSelections()[-1]
            cursor = selection.cursor
            assert cursor.blockNumber() == step.block
            assert area.viewport().rect().intersects(area.cursorRect(cursor))

    reader.pause()
    while nav.next.isEnabled():
        nav.next.click()
    verify_current(len(frames)-1)
    assert card.diff.verticalScrollBar().value() > 0
    nav.previous.click()
    verify_current(len(frames)-2)
    nav.restart.click()
    verify_current(0)
    assert card.diff.verticalScrollBar().value() == 0
    card.dialog.hide()
    reader.restart.click()
    verify_current(0)
    print("Passed directed gaze, previous, next and replay in both preview sizes.",flush=True)


if __name__=="__main__":
    app = create_app()
    with TemporaryDirectory() as tmp:
        settings = QSettings(tmp+"/test.ini",QSettings.IniFormat)
        with patch.dict(os.environ,CODEX_HOME=tmp), patch("companion_panel.pairing",return_value=settings):
            window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
            try:
                verify(window,Path(tmp))
            finally:
                window.close()
