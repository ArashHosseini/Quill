"""Desktop regression for live chat handoff using isolated settings and feeds."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QPushButton

from check_companion import append, public, row
from check_portrait import spin
from companion_panel import pair_chat
from preview_data import ROOT
from viewer import HERE, Window, create_app, gnm_numpy


def verify(window, home, settings):
    def make_chat(name, project):
        thread = str(uuid4())
        path = home/f"sessions/2026/01/01/rollout-example-{thread}.jsonl"
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(row("session_meta","session_meta",source="vscode",id=thread,cwd=str(project))
                         +row("task_started","event_msg")+public(name+" progress"))
        append(home/"session_index.jsonl",json.dumps(dict(id=thread,thread_name=name)).encode()+b"\n")
        return thread,path

    first, a = make_chat("First rig", ROOT)
    other = home/"other"
    other.mkdir()
    scene = other/"scene.py"
    scene.write_text("def update(camera):\n    camera.focus = 0.3\n    camera.smoothing = 0.1\n    return camera\n")
    second, b = make_chat("Second project", other)
    pair_chat(first)
    window.launch_companion()
    window.show()
    spin(640)
    panel = window.companion
    assert panel.thread==first and panel.feed.connected and panel.choose_chat.isVisible()
    append(a,row("custom_tool_call",name="exec",call_id="a",input="await tools.exec_command({cmd:'head -n 2 opengl/eye_aim.py'})"))
    spin(560)
    card = panel.deck.cards["file:opengl/eye_aim.py"]
    card.pin.click()
    card.expand.click()
    old_channel = panel.live.path
    assert old_channel.exists() and card.dialog.isVisible()

    def click(action, search=""):
        def interact():
            dialog = QApplication.activeModalWidget()
            if dialog is None:
                return
            dialog.query.setText(search)
            button = next((b for b in dialog.findChildren(QPushButton) if b.text()==action),None)
            if button and button.isEnabled():
                button.click()
            else:
                dialog.reject()
        QTimer.singleShot(100,interact)
        panel.choose_chat.click()
        spin(350)

    click("Cancel","second")
    assert panel.thread==first and card.dialog.isVisible()
    click("Connect","second")
    assert panel.thread==second and settings.value("companionThread")==second
    assert not old_channel.exists() and panel.live.path.exists()
    assert not panel.deck.cards and not panel.deck.memory.items and panel.deck.source.root==other
    assert panel.progress.toPlainText()=="Second project progress"
    append(a,public("This must never appear"))
    append(b,public("Selected conversation only"))
    append(b,row("custom_tool_call",name="exec",call_id="b",input="await eval(load('other_reader'))('head -n 2 opengl/eye_aim.py')"))
    append(b,row("custom_tool_call_output",call_id="b",output=json.dumps({"exit_code":0,"output":"Other project text"})))
    spin(650)
    assert panel.progress.toPlainText()=="Selected conversation only"
    assert panel.deck.cards["file:opengl/eye_aim.py"].diff.toPlainText()=="Other project text"
    append(b,row("custom_tool_call",name="exec",call_id="run",input="await eval(load('other_job'))('python3 scene.py')"))
    append(b,row("custom_tool_call_output",call_id="run",output="Script running with cell ID 47\nOutput:\n"))
    spin(360)
    append(b,row("custom_tool_call",name="wait",call_id="later",input='{"cell_id":"47"}'))
    append(b,row("custom_tool_call_output",call_id="later",output=[
        dict(type="input_text",text="Script completed\nOutput:\n"),
        dict(type="input_text",text=json.dumps(dict(exit_code=0,output="Frame complete")))]))
    spin(650)
    result = panel.deck.cards["job:run"]
    assert result.isVisible() and result.diff.toPlainText()=="Frame complete"
    assert "Exit 0" in result.title.text() and result.subject.text()=="scene.py"
    append(b,public("Adjusting the camera focus and smoothing the movement."))
    append(b,row("custom_tool_call",name="exec",call_id="save",
                 input=f"await tools.apply_patch('*** Begin Patch\n*** Update File: {scene}\n*** End Patch')"))
    spin(340)
    scene.write_text("def update(camera):\n    camera.focus = 0.6\n    camera.smoothing = 0.25\n    return camera\n")
    spin(660)
    card = panel.deck.cards["file:scene.py"]
    assert card.key=="Code" and "Saved" in card.title.text()
    assert "-    camera.focus = 0.3" in card.diff.toPlainText()
    assert "+    camera.focus = 0.6" in card.diff.toPlainText()
    width = card.width()
    assert width >= window.view.width()*.30
    panel.card_width.setValue(39)
    spin(460)
    assert card.width()>width+window.view.width()*.05
    panel.card_width.setValue(32)
    scene.write_text("def update(camera):\n    camera.focus = 0.8\n    return camera\n")
    spin(570)
    assert "-    camera.focus = 0.6" in card.diff.toPlainText()
    assert "+    camera.focus = 0.8" in card.diff.toPlainText()
    print("Passed external saved edits and adjustable card width.",flush=True)
    window.view.toggle_playback()
    click("Disconnect")
    assert not settings.contains("companionThread") and not panel.thread and panel.live.fd is None
    assert not panel.progress.toPlainText() and not panel.deck.cards
    window.view.toggle_playback()
    spin(420)
    assert "Disconnected" in panel.link.text()
    click("Connect",first)
    assert panel.thread==first and panel.feed.connected and panel.deck.source is not None
    assert panel.chat_name.text()=="First rig"
    print("Passed search, cancel, switch, pin cleanup, feed isolation, pause, disconnect and reconnect.",flush=True)


if __name__=="__main__":
    app = create_app()
    with TemporaryDirectory() as tmp:
        settings = QSettings(tmp+"/test.ini",QSettings.IniFormat)
        with patch.dict(os.environ,CODEX_HOME=tmp), patch("companion_panel.pairing",return_value=settings):
            window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
            try:
                verify(window,Path(tmp),settings)
            finally:
                window.close()
