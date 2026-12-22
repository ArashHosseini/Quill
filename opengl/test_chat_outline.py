import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from chat_outline import ChatOutline, history_entry, message, read_batch


def event(role, text, phase=None):
    kind = "output_text" if role == "assistant" else "input_text"
    return dict(type="response_item",payload=dict(type="message",role=role,phase=phase,
                content=[dict(type=kind,text=text)]))


def row(*args):
    return json.dumps(event(*args)).encode() + b"\n"


class OutlineTests(unittest.TestCase):
    def test_file_history(self):
        changes = {"/example/source/view.py":{"type":"update"},
                   "C:\\example\\style.css":{"type":"add"},
                   "secret.txt":{"type":"add"}}
        item = {"type":"FileChange","changes":changes,"status":"completed"}
        def result(item):
            return history_entry({"type":"event_msg","payload":{
                "type":"item_completed","turn_id":"A","item":item}})

        self.assertEqual([row[1:] for row in result(item).files],
                         [("view.py","Modified"),("style.css","Added")])
        self.assertIsNone(result(dict(item,status="failed")))
        command = dict(type="CommandExecution",status="completed",exit_code=0,
                       command=["bash","-c","cat > view.py <<'END'\ncode\nEND"])
        self.assertEqual(result(command).files[0][1:],("view.py","Written"))
        self.assertIsNone(result(dict(command,exit_code=1)))
        self.assertIsNone(result(dict(command,command=["bash","-c","cat view.py"])))

    def test_floating_cards_and_late_files(self):
        app = QApplication.instance() or QApplication([])
        view = QWidget()
        view.resize(900,600)
        drawer = ChatOutline(view)
        self.addCleanup(drawer.executor.shutdown)
        def add(kind, **fields):
            drawer.append_entry(history_entry(dict(type="event_msg",payload=dict(type=kind,**fields))))
        for key in ("first","second"):
            add("task_started",turn_id=key)
            drawer.append_entry(message(event("user",key)))
            if key == "first":
                drawer.append_entry(message(event("assistant","Choose a light","commentary")))
                drawer.append_entry(message(event("user","Window light")))
        self.assertEqual(len(drawer.turns),2)
        self.assertEqual(len(drawer.turns[0]),3)
        change = dict(type="FileChange",status="completed",changes={"project/main.py":{"type":"update"}})
        for _ in range(2):
            add("item_completed",turn_id="first",item=change)
        view.show()
        drawer.toggle.click()
        drawer.refresh_cards()
        app.processEvents()
        self.assertIs(drawer.parentWidget(),view)
        self.assertGreaterEqual(drawer.y()-drawer.graph.geometry().bottom(),28)
        changed = [r for r in drawer.trails[0].rows if r.phase=="file"]
        self.assertEqual(len(changed),1)
        self.assertEqual(drawer.graph.row_label(changed[0]),"main.py  ·  Modified")
        drawer.privacy.enabled = True
        self.assertEqual(drawer.graph.row_label(changed[0]),"File 1  ·  Modified")
        drawer.privacy.enabled = False
        self.assertFalse(drawer.mask().contains(QPoint(0,0)))
        older = drawer.stack.hit_regions[0][0]
        QTest.mouseClick(drawer.stack,Qt.LeftButton,pos=QPoint(round(older.center().x()),round(older.top()+4)))
        self.assertEqual(drawer.selected,0)
        self.assertIn("Files changed (1)\nmain.py   ·   Modified",drawer.reader.toPlainText())
        self.assertNotIn("project/",drawer.reader.toPlainText())
        drawer.move_by(1)
        self.assertEqual(drawer.stack.cards[1][0][1],"Choose a light")
        self.assertIn("Choose a light",drawer.reader.toPlainText())
        drawer.move_by(2)
        self.assertIn("No recorded file changes",drawer.reader.toPlainText())
        drawer.search.setText("main.py")
        self.assertEqual(drawer.visible,[0])
        drawer.show_cards()
        view.resize(720,500)
        app.processEvents()
        self.assertEqual(drawer.geometry().bottom(),view.height()-9)
        view.close()

    def test_visibility(self):
        for role,phase in (("developer",None),("system",None),("assistant","analysis")):
            self.assertIsNone(message(event(role,"internal",phase)))
        self.assertIsNone(message(dict(type="response_item",payload=dict(type="reasoning"))))
        self.assertEqual(message(event("user","<send_user_message_question_reply>"
                                      '[{"answer":"Window light"}]'
                                      "</send_user_message_question_reply>"))[1],"Window light")
        self.assertNotIn("/home/",message(event("assistant","See /home/demo/example.py","commentary"))[1])

    def test_append_and_truncate(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"chat"
            first, second = row("user","First request"),row("assistant","Done","final_answer")
            p.write_bytes(first+second[:-1])
            key,end,reset,items = read_batch(p,None,0)
            self.assertEqual(len(items),1)
            self.assertEqual(end,len(first))
            with p.open("ab") as f:
                f.write(b"\n")
            _,end,reset,items = read_batch(p,key,end)
            self.assertFalse(reset)
            self.assertEqual(items[0][0],"Reply")
            p.write_bytes(first)
            self.assertTrue(read_batch(p,key,end)[2])

    def test_action_graph_pairs_parallel_calls_and_late_results(self):
        app = QApplication.instance() or QApplication([])
        view = QWidget()
        drawer = ChatOutline(view)
        self.addCleanup(drawer.executor.shutdown)
        def record(kind,**payload):
            entry = history_entry(dict(type="response_item",payload=dict(type=kind,**payload)))
            if entry:
                drawer.append_entry(entry)
        for turn_id in ("first","second"):
            drawer.append_entry(history_entry(dict(type="event_msg",payload=dict(type="task_started",turn_id=turn_id))))
            drawer.append_entry(message(event("user","Inspect the preview")))
            if turn_id=="first":
                record("function_call",name="exec_command",call_id="a",arguments="pytest")
                record("custom_tool_call",name="apply_patch",call_id="b",input="private-argument")
                drawer.append_entry(message(event("assistant","Checking the output","commentary")))
        record("custom_tool_call_output",call_id="b",output="private-output")
        record("function_call_output",call_id="a",output="private-output")
        rows = drawer.trails[0].rows
        self.assertEqual([r.phase for r in rows],["message","start","start","message","end","end"])
        self.assertEqual([r.lane for r in rows[1:3]],[1,2])
        self.assertEqual([r.lane for r in rows[-2:]],[2,1])
        self.assertNotIn("private",repr(rows))
        self.assertFalse(drawer.trails[0].pending)
        self.assertEqual(len(drawer.trails[1].rows),1)
        drawer.refresh_cards()
        self.assertIs(drawer.graph.trail,drawer.trails[1])
        drawer.move_by(-1)
        self.assertIs(drawer.graph.trail,drawer.trails[0])
        view.close()

    def test_drawer(self):
        app = QApplication.instance() or QApplication([])
        view = QWidget()
        view.resize(900,600)
        drawer = ChatOutline(view)
        self.addCleanup(drawer.executor.shutdown)
        view.show()
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"chat"
            p.write_bytes(row("user","Window light")+row("assistant","Test passed","final_answer")
                          +row("user","Change the lens"))
            drawer.bind(p)
            drawer.toggle.click()
            for _ in range(60):
                app.processEvents()
                drawer.poll()
                if len(drawer.turns)==2:
                    break
                QTest.qWait(20)
            self.assertEqual(drawer.selected,2)
            self.assertEqual(len(drawer.turns[0]),2)
            drawer.move_by(-1)
            self.assertEqual(drawer.selected,1)
            drawer.open_turn()
            self.assertIn("Test passed",drawer.reader.toPlainText())
            drawer.show_cards()
            drawer.search.setText("passed")
            self.assertEqual(drawer.visible,[1])
            with p.open("ab") as stream:
                stream.write(row("user","A later turn"))
            for _ in range(60):
                drawer.poll()
                if len(drawer.turns)==3:
                    break
                QTest.qWait(20)
            self.assertEqual(len(drawer.turns),3)
            self.assertEqual(drawer.selected,1)
            drawer.follow_latest()
            self.assertEqual(drawer.selected,3)
            drawer.bind(None)
            self.assertFalse(drawer.turns)
            self.assertFalse(drawer.reader.toPlainText())
            drawer.toggle.click()
            QTest.qWait(240)
            self.assertTrue(drawer.isHidden())
            view.close()
