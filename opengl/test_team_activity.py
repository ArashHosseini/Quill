import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from time import monotonic, sleep
from uuid import uuid4

from PySide6.QtWidgets import QApplication, QWidget

from chat_outline import ChatOutline
from team_activity import TeamDecoder, TeamState


def call(key, tool, **args):
    return {"type":"response_item","payload":{"type":"function_call","call_id":key,
            "name":tool,"arguments":json.dumps(args)}}


def result(key, **data):
    return {"type":"response_item","payload":{"type":"function_call_output","call_id":key,
            "output":json.dumps(data)}}


def event(event_type, **fields):
    return {"type":"event_msg","payload":{"type":event_type,**fields}}


class TeamTests(unittest.TestCase):
    def setUp(self):
        self.decoder = TeamDecoder()
        self.team = TeamState()

    def feed(self,*records):
        changes = []
        for record in records:
            entry = self.decoder.decode(record)
            if entry:
                changes.extend(self.team.apply(entry))
        return changes

    def test_explicit_and_mailbox_waits_have_independent_lifetimes(self):
        self.feed(call("a","collaboration.spawn_agent",task_name="render",message="Inspect exposure"),
                  result("a",task_name="/root/render",nickname="Iris"),
                  call("b","list_agents"),result("b",agents=[
                      {"agent_name":"/root/render","agent_status":"running"},
                      {"agent_name":"/root/tests","agent_status":"running"}]))
        self.assertEqual(self.team.summary(False),["Iris · Running · Inspect exposure","tests · Running"])
        self.feed(call("w1","functions.wait",ids=["/root/render"]),
                  call("w2","collaboration.wait_agent",timeout_ms=1000),
                  call("cell","functions.wait",cell_id="other"))
        self.assertEqual(self.team.summary(False)[:2],["Main waiting for Iris","Main waiting for any subagent update"])
        changes = self.feed(result("w2",timed_out=True))
        self.assertIn("Wait timed out",changes[-1][0])
        self.assertIn("Main waiting for Iris",self.team.summary(False))
        self.feed(result("w1",status={"/root/render":{"completed":"internal result details"}}))
        self.assertEqual(self.team.summary(False),["Iris · Completed · Inspect exposure","tests · Running"])
        self.assertEqual(self.team.summary(True),["Agent 1 · Completed","Agent 2 · Running"])

    def test_duplicate_formats_and_followup(self):
        agent = str(uuid4())
        self.feed(call("task","spawn_agent",message="Check sound",task_name="sound"),
                  result("task",task_name="/root/sound"),
                  event("collab_agent_spawn_end",call_id="task",new_thread_id=agent,
                        new_agent_nickname="Echo",prompt="Check sound",status="running"),
                  call("follow","followup_task",target="sound",message="Check timing"),
                  result("follow",submission_id="accepted"))
        self.assertEqual(self.team.summary(False),["Echo · Running · Check timing"])
        self.decoder.parent = "main"
        item = dict(type="CollabAgentToolCall",id="waiter",tool="wait",
                    receiver_thread_ids=[agent],sender_thread_id="main")
        self.feed(event("item_started",item=dict(item,sender_thread_id=agent)))
        self.assertFalse(self.team.waits)
        self.feed(event("item_started",item=item))
        self.assertIn("Main waiting for Echo",self.team.summary(False))
        self.feed(event("item_completed",item=dict(item,agents_states={agent:{"errored":"private details"}})))
        self.assertEqual(self.team.summary(False),["Echo · Failed · Check timing"])
        self.feed(call("bad","spawn_agent",message="Fake assignment"),result("bad",error="failed"))
        self.assertEqual(len(self.team.agents),1)
        self.feed(call("w","wait_agent"),event("turn_aborted"))
        self.assertFalse(self.team.waits)

    def test_open_assignments_follow_reports_during_a_mailbox_wait(self):
        wait = "Main waiting for any subagent update"
        self.feed(call("mail", "wait_agent"))
        self.assertEqual(self.team.summary(False), [wait])

        self.feed(call("first", "spawn_agent", message="Review rendering"),
                  result("first", task_name="/root/render", nickname="Iris"),
                  call("second", "spawn_agent", message="Check playback"),
                  result("second", task_name="/root/playback", nickname="Echo"))
        self.assertEqual(self.team.summary(False)[:2], [wait, "Open assignments · Iris, Echo"])
        self.assertEqual(self.team.summary(True), [wait, "Open assignments · Agent 1, Agent 2",
                                                   "Agent 1 · Assigned", "Agent 2 · Assigned"])
        self.feed(call("progress", "list_agents"), result("progress", agents=[
            {"agent_name":"/root/render", "agent_status":{"completed":"Review finished"}},
            {"agent_name":"/root/playback", "agent_status":"running"}]))
        self.assertEqual(self.team.summary(False)[:2], [wait, "Open assignments · Echo"])
        self.assertEqual(self.team.summary(True)[:2], [wait, "Open assignments · Agent 2"])

        self.feed(result("mail", timed_out=False),
                  call("named", "functions.wait", ids=["/root/playback"]))
        self.assertEqual(self.team.summary(False), ["Main waiting for Echo",
                         "Iris · Completed · Review rendering", "Echo · Running · Check playback"])

    def test_shared_nicknames_in_live_graph_and_tooltips(self):
        app = QApplication.instance() or QApplication([])
        view = QWidget()
        drawer = ChatOutline(view)
        drawer.team = self.team
        view.resize(1050, 750)
        view.show()
        drawer.toggle.click()

        def visible_labels():
            drawer.refresh_cards()
            app.processEvents()
            listing = drawer.graph.team
            self.assertTrue(listing.isVisible())
            items = [listing.item(i) for i in range(listing.count())]
            for item in items:
                self.assertIn(item.text(), item.toolTip())
            return [item.text() for item in items]

        try:
            self.feed(call("a", "spawn_agent", message="Review rendering"),
                      result("a", task_name="/root/render", nickname="Iris"))
            self.assertEqual(visible_labels(), ["Iris · Assigned · Review rendering"])
            self.feed(call("b", "spawn_agent", message="Check playback"),
                      result("b", task_name="/root/playback", nickname="Iris"),
                      call("mail", "wait_agent"),
                      call("named", "functions.wait", ids=["/root/playback", "playback", "/root/render"]))
            mailbox = "Main waiting for any subagent update"
            first, second = "Iris (Agent 1)", "Iris (Agent 2)"
            named = f"Main waiting for {second}, {first}"
            self.assertEqual(visible_labels(), [
                mailbox, f"Open assignments · {first}, {second}", named,
                first+" · Assigned · Review rendering", second+" · Assigned · Check playback"])
            self.assertFalse(drawer.graph.grab().isNull())

            self.feed(call("progress", "list_agents"), result("progress", agents=[
                {"agent_name":"/root/playback", "agent_status":{"completed":"Done"}}]))
            self.assertEqual(visible_labels(), [
                mailbox, "Open assignments · "+first, named,
                first+" · Assigned · Review rendering", second+" · Completed · Check playback"])
            drawer.privacy.enabled = True
            drawer.privacy_changed()
            self.assertEqual(visible_labels(), [
                mailbox, "Open assignments · Agent 1", "Main waiting for Agent 2, Agent 1",
                "Agent 1 · Assigned", "Agent 2 · Completed"])
            for index in range(drawer.graph.team.count()):
                tip = drawer.graph.team.item(index).toolTip()
                for hidden in ("Iris", "rendering", "playback"):
                    self.assertNotIn(hidden, tip)
        finally:
            drawer.toggle.setChecked(False)
            drawer.executor.shutdown()
            view.close()

    def test_selected_goal_live_status_and_privacy_in_graph(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            directory = home/"sessions"/"2026"/"01"/"01"
            directory.mkdir(parents=True)
            selected,other = str(uuid4()),str(uuid4())
            path = directory/("rollout-"+selected+".jsonl")
            db = sqlite3.connect(home/"goals_1.sqlite")
            try:
                db.execute("CREATE TABLE thread_goals(thread_id TEXT, objective TEXT,status TEXT)")
                db.executemany("INSERT INTO thread_goals VALUES(?,?,?)",
                               [(selected,"Check exposure","active"),(other,"Another goal","active")])
                db.commit()
                with path.open("w",encoding="utf-8") as stream:
                    for row in [event("task_started",turn_id="one"),
                                {"type":"response_item","payload":{"type":"message","role":"user",
                                 "content":[{"type":"input_text","text":"Check the scene"}]}},
                                call("a","spawn_agent",message="Inspect the shader"),
                                result("a",agent_id=str(uuid4()),nickname="Lumen"),
                                call("w","wait_agent")]:
                        stream.write(json.dumps(row)+"\n")
                view = QWidget()
                drawer = ChatOutline(view)
                view.resize(950,700)
                view.show()
                try:
                    drawer.bind(path)
                    drawer.toggle.click()
                    graph = drawer.graph
                    def refresh_until(predicate):
                        until = monotonic()+4
                        while not predicate() and monotonic()<until:
                            drawer.poll()
                            app.processEvents()
                            sleep(.01)
                        self.assertTrue(predicate())
                    refresh_until(lambda: bool(graph.team_lines))
                    self.assertTrue(graph.isVisible())
                    self.assertIn("Goal · active · Check exposure",graph.team_lines)
                    self.assertIn("Lumen · Assigned · Inspect the shader",graph.team_lines)
                    self.assertIn("Main waiting for any subagent update",graph.team_lines)
                    self.assertIn("Open assignments · Lumen",graph.team_lines)
                    self.assertFalse(graph.grab().isNull())
                    drawer.privacy.enabled = True
                    drawer.privacy_changed()
                    self.assertEqual(graph.team_lines,["Goal · active","Main waiting for any subagent update",
                                                      "Open assignments · Agent 1","Agent 1 · Assigned"])
                    for i in range(graph.team.count()):
                        self.assertNotIn("shader",graph.team.item(i).toolTip())
                    rows = [r for r in graph.trail.rows if r.phase=="team"]
                    self.assertTrue(rows)
                    self.assertTrue(all("Lumen" not in graph.row_label(r) for r in rows))
                    db.execute("DELETE FROM thread_goals WHERE thread_id=?",(selected,))
                    db.commit()
                    refresh_until(lambda: "Goal · active" not in graph.team_lines)
                    self.assertFalse(any(s.startswith("Goal") for s in graph.team_lines))
                    second = directory/("rollout-"+other+".jsonl")
                    second.touch()
                    drawer.bind(second)
                    self.assertEqual(graph.team_lines,[])
                    drawer.privacy.enabled = False
                    refresh_until(lambda: bool(graph.team_lines))
                    self.assertEqual(graph.team_lines,["Goal · active · Another goal"])
                finally:
                    drawer.toggle.setChecked(False)
                    drawer.executor.shutdown()
                    view.close()
            finally:
                db.close()
