"""Desktop test of camera contact, planner, and opt-in secondary alerts."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from PySide6.QtCore import QSettings,Qt,QTimer
from PySide6.QtWidgets import QApplication, QCheckBox

from check_companion import append,public,row
from check_portrait import spin
from companion_panel import pair_chat
from viewer import HERE,Window,create_app,gnm_numpy


def verify(w,home):
    def make_chat(name):
        uid = str(uuid4())
        path = home/f"sessions/2026/01/01/rollout-example-{uid}.jsonl"
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(row("session_meta","session_meta",source="vscode",id=uid,cwd=str(home))
                         +row("task_started","event_msg"))
        append(home/"session_index.jsonl",json.dumps(dict(id=uid,thread_name=name)).encode()+b"\n")
        return uid,path

    def call(name,cid,**data):
        return row("function_call",name=name,call_id=cid,arguments=json.dumps(data))

    def verify_contact():
        assert v.performance.action=="Input" and v.performance.look is None
        assert v.performance.attention.contact and not v.performance.reading
        camera = np.array(v.focus)+v.camera_rotation.T @ [0.,0.,v.distance]
        error = np.linalg.norm(v.eye_aim.parent_position-camera)
        print("Camera aim error (mm)",round(1000*error,2),flush=True)
        assert error<.006
        assert all(np.linalg.norm(v.eye_aim.targets[j]-camera)<.006 for j in v.eye_aim.eyes)
        assert w.emotion_badge.question.isVisible() and "YOUR TURN" in w.emotion_badge.question.text()

    first,a = make_chat("Portrait lighting")
    second,b = make_chat("Camera calibration")
    pair_chat(first)
    w.resize(1560,1000)
    w.launch_companion()
    w.show()
    spin(680)
    v,panel = w.view,w.companion
    assert not panel.watch.feeds
    badge = w.emotion_badge
    def aperture():
        return np.array([(gap+response @ v.expression[ids])/gap
                         for ids,gap,response,_ in v.performance.lids])
    assert badge.isVisible() and badge.text()==v.stage
    append(a,public("I’m considering how to light the portrait."))
    spin(1650)
    assert badge.text()=="Thinking" and max(aperture())<.06, aperture()
    assert badge.connection.geometry().left()>badge.geometry().right()
    assert abs(badge.geometry().united(badge.connection.geometry()).center().x()-v.width()/2)<2
    show = next(c for c in w.findChildren(QCheckBox) if c.text()=="Show emotion in viewport")
    show.click()
    assert not badge.isVisible()
    show.click()
    append(a,public("I’m thinking through the lighting options."))
    spin(1450)
    assert badge.text()=="Thinking" and max(aperture())<.06, aperture()
    append(a,call("request_user_input_async","call_interrupt",questions=[
        dict(title="Which shot needs the most detail?")]))
    spin(680)
    verify_contact()
    assert badge.text()=="Listening" and min(aperture())>.6
    append(a,row("message",role="user",content=[dict(type="input_text",text=
        '<send_user_message_question_reply>["call_interrupt","Close-up"]</send_user_message_question_reply>')]))
    print("Passed deep breathing, viewport label, interruption and eye contact.",flush=True)
    append(a,call("update_plan","plan",plan=[
        dict(step="Read skin materials",status="completed"),
        dict(step="Adjust the key light",status="in_progress"),
        dict(step="Render a comparison",status="pending")]))
    append(a,public("I’m adjusting the key light so you can see the fine detail around the eyes."))
    append(a,call("exec_command","tests",cmd="python3 test_lighting.py"))
    append(a,row("function_call_output",call_id="tests",output=json.dumps(dict(exit_code=0,output="7 passed"))))
    spin(380)
    append(a,call("exec_command","edit",cmd="cat > light.py <<'PY'\n"+"\n".join(
        f"key_light.set_intensity({n}, {n*.02:.2f})" for n in range(50))+"\nPY"))
    spin(1000)
    assert v.performance.reading and v.performance.look=="file:light.py"
    assert "1/3" in panel.brief.steps.text() and "passed" in panel.brief.result.text()
    assert w.emotion_badge.connection.isVisible() and "Live chat" in w.emotion_badge.connection.text()
    w.emotion_badge.connection.click()
    spin(100)
    assert panel.activity_window.isVisible() and panel.brief.bar.isVisible() and panel.brief.bar.value()==1 and panel.brief.bar.maximum()==3
    assert "WHY" in panel.brief.caption.text()
    panel.brief.more.click()
    spin(180)
    assert "Render a comparison" in panel.brief.log.toPlainText()
    panel.brief.details.hide()
    panel.activity_window.hide()
    append(a,call("request_user_input_async","call_pick",questions=[
        dict(title="Which lighting setup should I use for the final render?",options=["Studio","Daylight"])]))
    append(a,row("function_call_output",call_id="call_pick",output='{"accepted":true}'))
    spin(900)
    verify_contact()
    initial_caption = panel.brief.caption.text()
    spin(1650)
    assert panel.brief.caption.text()!=initial_caption and "00:" in panel.brief.caption.text()
    assert "Which lighting" in panel.progress.toPlainText()
    append(a,call("exec_command","read",cmd="head -n 10 light.py"))
    v.yaw = 24
    v.update()
    spin(1140)
    verify_contact()
    assert np.linalg.norm(v.follow.angle)>np.deg2rad(12)
    append(a,row("message",role="user",content=[dict(type="input_text",text=
        '<send_user_message_question_reply>["call_pick","Daylight"]</send_user_message_question_reply>')]))
    spin(550)
    assert v.performance.action!="Input" and not panel.alert
    assert "YOUR TURN" not in panel.brief.caption.text()
    assert v.performance.look=="file:light.py"
    v.yaw = 0
    v.update()

    def choose():
        d = QApplication.activeModalWidget()
        item = d.rows.topLevelItem(0)
        item.setCheckState(0,Qt.Checked)
        d.connect_button.click()
    QTimer.singleShot(90,choose)
    panel.watch.manage.click()
    assert list(panel.watch.feeds)==[second]
    append(b,call("request_user_input_async","call_view",questions=[dict(title="Which lens should I calibrate?")]))
    spin(1200)
    verify_contact()
    assert "Camera calibration" in panel.status.text() and "Which lens" in panel.progress.toPlainText()
    assert panel.thread==first and not panel.watch.feeds[second].activity.previews
    panel.brief.dismiss_button.click()
    spin(400)
    assert not panel.alert and v.performance.action!="Input"
    panel.watch.buttons[second].click()
    spin(700)
    assert panel.thread==second and list(panel.watch.chats)==[first]
    assert not panel.alert and v.performance.action!="Input"
    append(b,call("request_user_input_async","call_next",questions=[dict(title="Which lens should I calibrate?")]))
    spin(450)
    assert panel.alert and v.performance.action=="Input"
    append(b,row("turn_aborted","event_msg"))
    spin(400)
    assert not panel.alert
    assert v.ctx.error=="GL_NO_ERROR"
    print("Passed work, question, orbit, answer, background alert, dismissal and switch.",flush=True)


if __name__=="__main__":
    app=create_app()
    with TemporaryDirectory() as tmp:
        settings = QSettings(tmp+"/test.ini",QSettings.IniFormat)
        with patch.dict(os.environ,CODEX_HOME=tmp), patch("companion_panel.pairing",return_value=settings):
            w=Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
            try:
                verify(w,Path(tmp))
            finally:
                w.close()
