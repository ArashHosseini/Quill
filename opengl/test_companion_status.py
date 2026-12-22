"""Attention signals are derived only from supported chat events."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chat_activity import ChatFeed
from companion_status import Request, direct_request
from live_brief import context,evidence,waiting_caption


class StatusTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"selected"
        self.feed = ChatFeed(self.path)
        self.emit("task_started","event_msg")
        self.activity = self.feed.activity
        self.status = self.activity.status

    def emit(self,kind,event="response_item",**args):
        with self.path.open("a") as out:
            print(json.dumps(dict(type=event,payload=dict(type=kind,**args))),file=out)
        self.feed.poll()

    def call(self,name,cid,**args):
        self.emit("function_call",name=name,call_id=cid,arguments=json.dumps(args))

    def message(self,text,phase="commentary"):
        self.emit("message",role="assistant",phase=phase,content=[dict(type="output_text",text=text)])

    def test_delivery_is_not_an_answer(self):
        self.call("request_user_input_async","call_1",questions=[dict(title="Which camera?")])
        self.assertEqual(self.status.request.question,"Which camera?")
        self.emit("function_call_output",call_id="call_1",output='{"accepted":true}')
        self.call("exec_command","test",cmd="python3 test_pose.py")
        self.emit("function_call_output",call_id="test",output='{"exit_code":1,"output":"1 failed"}')
        self.assertEqual(self.status.level,"failed")
        self.assertEqual(self.status.request.key,"call_1")
        self.emit("message",role="user",content=[dict(type="input_text",text=
                  '<send_user_message_question_reply>["call_1","private answer"]</send_user_message_question_reply>')])
        self.assertIsNone(self.status.request)
        self.assertNotIn("private answer",repr(self.status.__dict__))

    def test_wait_starts_once_per_question(self):
        first = Request("call_camera", "Which camera?", seen_at=10.)
        self.activity.accept("Ask", first)
        self.activity.accept("Delivered", first.key)
        self.activity.accept("Ask", Request(first.key, first.question, seen_at=35.))
        self.activity.accept("Ask", Request("call_lens", "Which lens?", seen_at=50.))
        self.assertEqual(self.status.request.elapsed_seconds(75.8), 65)
        self.activity.accept("Answered", (first.key,))
        self.assertEqual(self.status.request.elapsed_seconds(75.8), 25)
        self.assertEqual(self.status.request.elapsed_seconds(49.), 0)

    def test_timer_format(self):
        for seconds, display in [(0,"00:00"), (59,"00:59"), (60,"01:00"),
                                 (84,"01:24"), (3600,"60:00"), (6001,"100:01")]:
            self.assertEqual(waiting_caption(seconds),
                             "YOUR TURN   "+display+"   ·   REPLY IN CODEX")

    def test_multiple_and_interrupted(self):
        self.call("request_user_input","call_a",questions=[dict(question="Which scene?")])
        self.call("request_user_input_async","call_b",questions=[dict(title="Which light?")])
        self.emit("function_call_output",call_id="call_a",output='{"answers":{}}')
        self.assertEqual(self.status.request.key,"call_b")
        self.emit("turn_aborted","event_msg")
        self.assertIsNone(self.status.request)

    def test_dismissal_follows_the_event_across_feeds(self):
        question = "Which angle should I use?"
        self.message(question,"final_answer")
        self.feed.dismiss_request()
        self.emit("task_complete","event_msg",last_agent_message=question)
        other = ChatFeed(self.path,summary_only=True)
        other.dismissed = self.feed.dismissed
        other.poll()
        self.assertIsNone(other.activity.status.request)
        self.emit("task_started","event_msg")
        self.message(question,"final_answer")
        other.poll()
        self.assertEqual(other.activity.status.request.question,question)

    def test_an_unrelated_followup_does_not_close_a_form(self):
        self.call("request_user_input_async","call_pick",questions=[dict(title="Which camera?")])
        self.emit("message",role="user",content=[dict(type="input_text",text="Also check the lens.")])
        self.assertEqual(self.status.request.key,"call_pick")
        self.emit("message",role="user",content=[dict(type="input_text",text=
                  '<send_user_message_question_reply>["call_other","zoom"]</send_user_message_question_reply>')])
        self.assertEqual(self.status.request.key,"call_pick")

    def test_only_direct_input(self):
        self.call("exec_command","cmd",cmd="python3 demo.py",sandbox_permissions="require_escalated",
                  justification="Could you approve the demo?")
        self.message("Please confirm your decision.","analysis")
        self.message("The test prints a question. Does the frame render?")
        self.emit("function_call_output",call_id="cmd",output="Please approve the changes.")
        self.assertIsNone(self.status.request)
        self.assertFalse(direct_request("Example. ```Please confirm this.```"))
        self.message("The clip is missing. Could you upload the source video?","final_answer")
        self.emit("task_complete","event_msg")
        self.assertIn("upload",self.status.request.question)
        self.emit("task_started","event_msg")
        self.assertIsNone(self.status.request)
        self.assertFalse(self.status.result)

    def test_explicit_approval(self):
        self.emit("exec_approval_request","event_msg",call_id="x",reason="Open the application?")
        self.assertEqual(self.status.request.kind,"Approval requested")
        self.emit("exec_approval_response","event_msg",call_id="unrelated")
        self.assertIsNotNone(self.status.request)
        self.emit("exec_approval_response","event_msg",call_id="x")
        self.assertIsNone(self.status.request)

    def test_wrapped_form_across_tool_wait(self):
        body = json.dumps(dict(questions=[dict(question="Which camera?")]))
        self.emit("custom_tool_call",name="exec",call_id="call_form",
                  input="text(await tools.message_user__request_user_input("+body+"))")
        self.assertEqual(self.status.request.question,"Which camera?")
        self.emit("custom_tool_call_output",call_id="call_form",output="Script running with cell ID 101")
        self.call("wait","wait_1",cell_id="101")
        self.assertEqual(self.status.request.key,"call_form")
        self.emit("function_call_output",call_id="wait_1",output="Script completed")
        self.assertIsNone(self.status.request)

    def test_basis_and_plan(self):
        self.call("update_plan","p",explanation="Compare the output with the baseline.",plan=[
            dict(status="completed",step="Load the rig"),
            dict(status="in_progress",step="Check gaze alignment"),
            dict(status="pending",step="Review results")])
        self.assertEqual(self.status.progress,"1/3 steps done")
        self.assertEqual(self.status.step,"Check gaze alignment")
        self.assertEqual(context(self.activity)[1],self.status.explanation)
        self.message("Checking gaze alignment to verify eye contact.")
        self.assertIn("WHY",context(self.activity)[0])
        self.call("exec_command","a",cmd="python3 test_pose.py")
        self.assertIn("test_pose.py",self.status.now)
        self.emit("function_call_output",call_id="a",output='{"exit_code":1,"output":"1 failed"}')
        self.call("exec_command","b",cmd="python3 test_camera.py")
        self.emit("function_call_output",call_id="b",output='{"exit_code":0,"output":"1 passed"}')
        self.assertIn("unresolved",evidence(self.activity)[0])
        self.call("exec_command","c",cmd="python3 test_pose.py")
        self.emit("function_call_output",call_id="c",output='{"exit_code":0,"output":"1 passed"}')
        self.assertNotIn("unresolved",evidence(self.activity)[0])
        self.assertEqual(self.status.level,"passed")

    def test_anonymous_monitor(self):
        self.call("exec_command","f",cmd="cat example.py")
        self.call("request_user_input_async","call_test",questions=[dict(title="Choose a view")])
        other = ChatFeed(self.path,summary_only=True)
        other.poll()
        self.assertFalse(other.activity.previews)
        self.assertFalse(other.details.calls)
        self.assertEqual(other.activity.status.request.question,"Choose a view")


if __name__=="__main__":
    unittest.main()
