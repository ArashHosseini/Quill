"""Companion desktop regression with an isolated, synthetic event stream."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton

from chat_activity import ChatFeed, event_from_line, find_thread
from chat_catalog import Chat
from check_portrait import spin
from companion import LiveCompanion
from preview_data import SavedFiles
from viewer import HERE, Window, create_app, gnm_numpy


def row(kind, event="response_item", **kwargs):
    return json.dumps({"type": event, "payload": {"type": kind, **kwargs}}).encode()+b"\n"


def append(path, data):
    with path.open("ab") as stream:
        stream.write(data)


def public(text):
    return row("message", phase="commentary", role="assistant",
               content=[dict(type="output_text", text=text)])


def verify_feed(root):
    thread = "11223344-2233-4455-6677-112233445566"
    directory = root/"2026/01/01"
    directory.mkdir(parents=True)
    path = directory/f"rollout-example-{thread}.jsonl"
    path.touch()
    assert find_thread(thread, root) == path
    assert find_thread("*", root) is None and find_thread("0"*36, root) is None
    for kind in ("reasoning", "function_call_output", "custom_tool_call_output", "item_completed"):
        assert not event_from_line(row(kind, text="ignored"))
    for role, phase in (("developer", "commentary"), ("user", "commentary"),
                        ("assistant", "analysis"), ("assistant", None)):
        assert not event_from_line(row("message", role=role, phase=phase,
                                       content=[dict(type="output_text", text="ignored")]))
    feed = ChatFeed(path)
    line = public("Visible update")
    append(path, row("task_started", "event_msg")+line[:-4])
    feed.poll()
    assert feed.activity.state == "Listening" and not feed.activity.progress
    append(path, line[-4:]+b"broken\n"+b"z"*(feed.budget+1)+b"\n")
    feed.poll()
    assert feed.activity.progress == "Visible update"
    append(path, row("custom_tool_call", name="exec", input="await tools.web__run({})"))
    feed.poll()
    assert list(feed.activity.counts) == ["Web"]
    feed.poll()
    assert feed.activity.counts == {"Web": 1}
    path.write_bytes(row("turn_aborted", "event_msg"))
    feed.poll()
    assert feed.activity.state == "Stopped" and not feed.activity.counts
    path.unlink()
    feed.poll()
    assert not feed.connected
    path.write_bytes(row("task_started", "event_msg"))
    feed.poll()
    assert feed.connected and feed.activity.state == "Listening"
    return path


def verify_ui(window, path):
    source = path.parent/"motion.py"
    source.write_text("rate = 1\n")
    chat = Chat("11223344-2233-4455-6677-112233445566","Isolated rig",str(HERE.parent),0)
    with patch("companion_panel.find_thread", return_value=path), \
            patch("companion_panel.pairing") as settings, \
            patch("companion_panel.local_chats",return_value=[chat]), \
            patch("preview_cards.SavedFiles", lambda: SavedFiles(path.parent)):
        settings.return_value.value.return_value = chat.id
        window.launch_companion()
        window.show()
        spin(550)
    view = window.view
    panel = window.companion
    assert isinstance(view.performance, LiveCompanion) and panel.deck.enabled
    assert window.groups[0].isVisible() and not window.emotions.isVisible()
    append(path, public("Checking <b>activity</b> & gaze."))
    spin(340)
    assert panel.progress.toPlainText() == "Checking <b>activity</b> & gaze."
    deck = panel.deck
    memory = deck.memory
    def verify_gaze(obj):
        assert view.performance.look == obj.key, (view.performance.look,obj.key)
        point = obj.point(view.performance, obj.strength(view.elapsed))
        pixel = deck.points[obj.key]
        if obj.kind=="Code":
            reader = deck.cards[obj.key].reader
            assert memory.reading and reader.pixel and reader.follow.isChecked()
            point = memory.reading[3]
            pixel = reader.pixel
        error = np.linalg.norm(view.eye_aim.parent_position-point)
        assert error < .012, (obj.name, error)
        x,y,_,w = view.mvp @ np.r_[point,1.]
        projected = np.array([view.width()*(1+x/w), view.height()*(1-y/w)])*.5
        assert np.linalg.norm(pixel-projected)<5
        print(obj.name, "3D fixation error (mm)", round(error*1000,2), flush=True)

    for target, command in (
        ("Web", "await tools.web__run({})"),
        ("Files", "await tools.exec_command({cmd:'head -n 1 motion.py'})"),
        ("Review", "image(await tools.view_image({path:'Portrait-Smile.png'}))"),
        ("Code", "await tools.apply_patch('*** Begin Patch\n*** Update File: motion.py\n*** End Patch')"),
        ("Run", "await tools.exec_command({cmd:'bash launch-opengl.sh'})"),
        ("Tests", "await tools.exec_command({cmd:'python3 opengl/check_companion.py'})"),
    ):
        append(path, row("custom_tool_call", name="exec", input=command, call_id=target))
        if target == "Review":
            picture = (HERE.parent/"examples"/"Portrait-Smile.png").read_bytes()
            append(path, row("custom_tool_call_output", call_id=target, output=[
                dict(type="input_image", image_url="data:image/png;base64,"+base64.b64encode(picture).decode())]))
        elif target in ("Run", "Tests"):
            append(path, row("exec_command_output_delta", "event_msg", call_id=target, chunk="Starting…\n"))
            spin(300)
            assert "Starting" in deck.cards["job:"+target].diff.toPlainText()
            append(path, row("custom_tool_call_output", call_id=target,
                            output=json.dumps({"exit_code":0, "output":"Finished\n"})))
        if target == "Code":
            spin(230)
            assert deck.cards["file:motion.py"].key == "Files"
            source.write_text("rate = 2\n")
        spin(1050)
        obj = memory.items[memory.primary]
        assert obj.kind == view.performance.action == target, (target,obj.kind)
        card = deck.cards[obj.key]
        assert card.isVisible()
        if target == "Code":
            assert obj is motion
            assert "-rate = 1\n+rate = 2" in card.diff.toPlainText()
            card.expand.click()
            assert card.dialog.isVisible() and card.full.toPlainText() == card.diff.toPlainText()
            card.dialog.hide()
        elif target == "Web":
            assert not deck.processes and not card.expand.isEnabled()
        elif target == "Files":
            motion = obj
            assert card.subject.text() == "motion.py" and "rate = 1" in card.diff.toPlainText()
        elif target == "Review":
            portrait = obj
            home = portrait.local.copy()
            assert card.subject.text() == "Portrait-Smile.png" and not card.image.isNull()
        else:
            assert card.diff.toPlainText() == "Starting…\nFinished\n"
            assert "Exit 0" in card.title.text()
        assert np.isfinite(view.posed).all() and view.ctx.error == "GL_NO_ERROR"
        verify_gaze(obj)
    assert len({o.key for o in memory.items.values() if o.kind=="Tests"}) == 1
    for attempt, (code, target) in enumerate(((1,"Failed"), (0,"Recovered"))):
        cid = f"attempt-{attempt}"
        append(path, row("custom_tool_call", name="exec", call_id=cid,
                         input="await tools.exec_command({cmd:'python3 test_pose.py'})"))
        spin(325)
        if attempt:
            assert view.performance.cue.target == "Retry"
        append(path, row("custom_tool_call_output", call_id=cid,
                         output=json.dumps({"exit_code":code, "output":"1 failed" if code else "1 passed"})))
        spin(2220)
        assert view.performance.cue.target == target and target in panel.moments.text()
        moment = memory.items[view.performance.look]
        assert moment.name == target and moment.key in deck.labels
        verify_gaze(moment)
        if not attempt:
            append(path, public("I found the cause."))
            spin(700)
            assert view.performance.emotion == "Realization" and view.performance.look in deck.labels
    print("Passed failure, finding, retry and recovery targets.",flush=True)
    buttons = {b.text():b for b in window.findChildren(QPushButton)}
    buttons["Pause performance"].click()
    paused = view.elapsed
    append(path, row("task_complete", "event_msg"))
    spin(260)
    assert panel.feed.activity.state == "Tests"
    buttons["Randomize identity"].click()
    assert view.identity.any() and view.elapsed == paused
    buttons["Pause performance"].click()
    spin(450)
    assert panel.feed.activity.state == "Done" and view.elapsed > paused
    spin(7100)
    assert not deck.points and not deck.cards and portrait.key in memory.items
    append(path, row("task_started", "event_msg"))
    append(path, row("message",role="user",content=[dict(type="input_text",text="Show me Portrait-Smile.png again")]))
    spin(840)
    assert not panel.feed.activity.counts and not panel.feed.activity.progress
    assert memory.recalled and not deck.cards[portrait.key].image.isNull()
    verify_gaze(portrait)
    before = deck.monitor.plane.mapRectToScene(deck.monitor.sheet)
    view.yaw = 10
    view.update()
    spin(640)
    assert np.array_equal(home,portrait.local) and deck.monitor.plane.mapRectToScene(deck.monitor.sheet) == before
    verify_gaze(portrait)
    deck.cards[portrait.key].pin.click()
    assert portrait.pinned
    panel.select_memory(panel.recall.findData(motion.key))
    spin(730)
    verify_gaze(motion)
    buttons["Forget all"].click()
    spin(330)
    assert not memory.items and not deck.cards and panel.recall.count()==1
    checks = {c.text():c for c in window.findChildren(QCheckBox)}
    checks["Show activity targets"].setChecked(False)
    checks["Show live controllers"].setChecked(True)
    spin(240)
    assert not panel.deck.enabled and panel.deck.monitor.isHidden() and view.overlay.isVisible()
    source = next(c for c in window.findChildren(QComboBox) if c.accessibleName() == "Motion source")
    source.setCurrentIndex(source.findData("emotions"))
    spin(250)
    assert not panel.isVisible() and panel.feed is None and not panel.timer.isActive()
    assert window.emotion_caption.isVisible()
    window.mode_selector.setCurrentText("All handles")
    assert view.performance is None


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        path = verify_feed(Path(temp))
        print("Passed event filtering, partial reads, truncation and reconnect.", flush=True)
        app = create_app()
        window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
        try:
            verify_ui(window, path)
            print("Passed companion gaze, identity, request reset, pause and exit checks.", flush=True)
        finally:
            window.close()
