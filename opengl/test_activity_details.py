"""Offline regression checks for the paired chat's read, review and terminal events."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from activity_details import clean
from chat_activity import ChatFeed
from companion_run import LivePipe, USE_QT


class ResultsTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/"events"
        self.feed = ChatFeed(self.path)
        self.write("task_started", event="event_msg")

    def write(self, kind, event="response_item", **kwargs):
        with self.path.open("ab") as stream:
            stream.write(json.dumps(dict(type=event, payload=dict(type=kind, **kwargs))).encode()+b"\n")
        self.feed.poll()

    def call(self, cmd, cid="call"):
        self.write("custom_tool_call", call_id=cid, name="exec", input="text(await tools.exec_command("+json.dumps({"cmd":cmd})+"))")

    def result(self, text, cid="call"):
        self.write("custom_tool_call_output", call_id=cid, output=[
            dict(type="input_text", text="Script completed\nWall time 0.1 seconds\nOutput:\n"),
            dict(type="input_text", text=text)])

    @property
    def latest(self):
        return self.feed.activity.previews[-1][2]

    def test_reads(self):
        self.call("sed -n '30,49p' opengl/viewer.py")
        self.assertEqual(self.latest.paths, ("opengl/viewer.py",))
        self.assertEqual(self.latest.focus, (30,49))
        self.call("cat opengl/{preview_cards,preview_data}.py")
        self.assertEqual(self.latest.paths, ("opengl/preview_cards.py","opengl/preview_data.py"))
        self.call("rg -n 'Web' opengl/chat_activity.py")
        self.result("42: Web")
        self.assertEqual(self.latest.text, "42: Web")
        self.assertFalse(self.latest.paths)

    def test_chunk_pairing(self):
        self.call("python3 opengl/test_previews.py")
        self.result(json.dumps({"session_id":842, "output":"first\n"}))
        self.call("echo hello","other")
        self.result("hello","other")
        self.write("custom_tool_call", name="exec", input='await eval(load("poll"))(842)',call_id="poll")
        self.result(json.dumps({"exit_code":1, "output":"last\n"}),"poll")
        self.assertEqual(self.latest.text, "first\nlast\n")
        self.assertEqual(self.latest.status, "Exit 1")
        self.assertEqual(self.feed.activity.counts, {"Run":1,"Tests":1})
        self.assertFalse(self.feed.details.sessions)
        self.assertEqual(self.feed.activity.previews[-1][1],"Tests")

    def test_project_defined_helpers(self):
        self.write("custom_tool_call",call_id="read",name="exec",
                   input="await eval(load('any_project_reader'))('head -n 2 app.py')")
        self.write("custom_tool_call",call_id="job",name="exec",
                   input="await eval(load('gpu_job'))('python3 render.py')")
        self.result("line 1\nline 2","read")
        self.assertEqual(self.latest.paths,("app.py",))
        self.assertEqual(self.latest.text,"line 1\nline 2")
        self.write("custom_tool_call_output",call_id="job",output=[
            dict(type="input_text",text="Script completed\nWall time 0.1 seconds\nOutput:\n"),
            dict(type="input_text",text="Running render"),
            dict(type="input_text",text=json.dumps(dict(output="All done",exit_code=0)))])
        self.assertEqual((self.latest.label,self.latest.text,self.latest.status),
                         ("render.py","Running render\nAll done","Exit 0"))
        self.write("custom_tool_call",call_id="hidden",name="exec",
                   input="await eval(load('anything'))('cat .env')")
        self.result("sensitive content","hidden")
        self.assertEqual(self.latest.status,"Hidden")
        self.assertNotIn("sensitive content",self.latest.text)

    def test_async_wrapper_and_image_result(self):
        self.write("custom_tool_call",call_id="start",name="exec",
                   input="await eval(load('my_runner'))('preview.png')")
        self.write("custom_tool_call_output",call_id="start",
                   output="Script running with cell ID 316\nOutput:\n")
        self.assertEqual(self.latest.status,"Running")
        self.write("custom_tool_call",call_id="resume",name="wait",input='{"cell_id":"316"}')
        image = "data:image/png;base64,"+"A"*650000
        self.write("custom_tool_call_output",call_id="resume",output=[
            dict(type="input_text",text="Script completed\nOutput:\n"),
            dict(type="input_text",text="image generated"),
            dict(type="input_image",image_url=image)])
        self.feed.poll()
        self.assertEqual((self.latest.id,self.latest.status,self.latest.text),("start","Returned","image generated"))
        self.assertEqual(self.latest.images,(image,))
        self.assertEqual(self.latest.image_paths,("preview.png",))
        self.assertFalse(self.feed.details.cells)

    def test_no_unmatched_or_sensitive_data(self):
        self.call("cat .env")
        self.result("secret value")
        self.result("other output","other")
        self.assertEqual(self.latest.status,"Hidden")
        self.call("python3 viewer.py")
        self.result("log\nMY_API_KEY=example\n\x1b[32mPASS\x1b[0m\n")
        self.assertNotIn("example", self.latest.text)
        self.assertIn("PASS", self.latest.text)
        self.assertNotIn("\x1b", self.latest.text)
        self.call("pytest","old")
        self.write("task_started",event="event_msg")
        self.result("late","old")
        self.assertFalse(self.feed.activity.previews)
        self.assertNotIn("sensitive",clean("Authorization: Bearer sensitive"))

    def test_review(self):
        self.write("custom_tool_call",name="exec",call_id="pic",input="await eval(load('img'))('/tmp/gnm-face.png')")
        data = "data:image/png;base64," + "A" * 650000
        self.write("custom_tool_call_output",call_id="pic", output=[dict(type="input_image", image_url=data)])
        self.feed.poll()
        self.assertEqual(self.latest.paths,("gnm-face.png",))
        self.assertEqual(len(self.latest.images),1)

    def test_line_before_exit(self):
        thread = str(uuid4())
        if USE_QT:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance() or QApplication([])
        pipe = LivePipe()
        pipe.open(thread)
        self.addCleanup(pipe.close)
        if USE_QT:
            self.assertIsNotNone(pipe.receiver, "Could not open the local output listener")
            self.assertTrue(pipe.receiver.marker.is_file())
        cmd = [sys.executable, str(Path(__file__).with_name("companion_run.py")), "--tests",
               sys.executable, "-c", "print('first'); input(); print('last')"]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                env=dict(os.environ, CODEX_THREAD_ID=thread))
        try:
            until = monotonic()+4
            while monotonic()<until:
                if USE_QT:
                    app.processEvents()
                updates = pipe.poll()
                if "Tests" in updates and "first" in updates["Tests"].text:
                    break
                sleep(.02)
            self.assertIsNone(proc.poll())
            self.assertIn("Tests",updates,
                          f"No live line before exit. Received channels: {list(pipe.items)}")
            self.assertEqual(updates["Tests"].text, "first\n")
            self.assertEqual(proc.communicate(input=b"\n", timeout=4)[0].replace(b"\r\n",b"\n"), b"first\nlast\n")
            end = None
            until = monotonic()+2
            while monotonic()<until:
                if USE_QT:
                    app.processEvents()
                end = pipe.poll().get("Tests",end)
                if end and end.status=="Exit 0":
                    break
                sleep(.01)
            self.assertEqual((end.status,end.text), ("Exit 0","first\nlast\n"))
        finally:
            if proc.poll() is None:
                proc.communicate(input=b"\n", timeout=4)


if __name__ == "__main__":
    unittest.main()
