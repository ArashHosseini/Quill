"""Event-to-expression tests with no GPU, chat file or live process required."""
import json
import unittest

from activity_details import Detail, Results
from chat_activity import Activity, event_from_line
from emotion_score import BEATS
from reactions import BASE, QuietPause, chat_cue, progress_cue, verdict
from performance import thinking_lids


class ReactionTest(unittest.TestCase):
    def setUp(self):
        self.activity = Activity()
        self.activity.accept("Listening","")

    def job(self, id_, label="test_gaze.py", status="Exit 1", text="", action="Tests"):
        item = Detail(id_, label, status="Running")
        self.activity.accept(action, item)
        item.status, item.text = status, text
        self.activity.accept("Detail", (action,item))
        return self.activity.reactions.current

    def test_all_authored_emotions_reachable(self):
        cues = list(BASE.values())
        cues += [chat_cue(s) for s in ("I am sad", "thanks", "I love it", "Are you sure?",
                                       "haha", "That's a joke", "Still broken", "Why?")]
        cues += [progress_cue(s) for s in ("I found the root cause.", "My mistake.", "I'm blocked.",
                                           "An unexpected result came back.")]
        cues += [self.job(str(i)) for i in range(4)]
        cues += [self.job("5",status="Exit 139"),self.job("6", status="Exit 124"),
                 self.job("7",status="Exit 0")]
        names = {name for cue in cues for name in cue.emotions}
        self.assertEqual(names, {beat.name for beat in BEATS})
        self.assertEqual(len(names), 37)

    def test_retry_and_duplicate_output(self):
        self.assertEqual(self.job("first").emotions[:2], ("Surprise","Concern"))
        self.activity.accept("Detail", ("Tests",Detail("mirror","python",status="Exit 1",mirrored=True)))
        self.assertEqual(sum(self.activity.reactions.failed.values()),1)
        self.activity.accept("Update","I found the root cause.")
        self.assertEqual(self.activity.reactions.current.emotions[0],"Realization")
        self.assertEqual(self.job("other","test_camera.py","Exit 0").title,"Checks passed")
        self.assertTrue(self.activity.reactions.failed)
        self.assertEqual(self.job("retry",status="Exit 0").emotions[:2],("Relief","Delight"))
        self.assertEqual(list(self.activity.moments)[-2:], ["Retry","Recovered"])
        self.assertFalse(self.activity.reactions.failed)
        self.activity.accept("Listening","")
        self.assertEqual(list(self.activity.moments),["New request"])

    def test_quiet_pause_only_during_active_work(self):
        quiet = QuietPause()
        a = self.activity
        self.assertFalse(quiet.active(a,0,True,False))
        self.assertFalse(quiet.active(a,20,True,False))  # historical request
        a.accept("Update","Checking the camera.")
        self.assertFalse(quiet.active(a,21,True,False))
        self.assertFalse(quiet.active(a,24,True,False))
        self.assertTrue(quiet.active(a,26,True,False))
        self.assertFalse(quiet.active(a,27,True,True))  # recalled a card
        self.assertFalse(quiet.active(a,28,True,False))
        self.assertFalse(quiet.active(a,50,False,False))  # awaiting input elsewhere
        a.accept("Tests",Detail("check","suite",status="Running"))
        self.assertFalse(quiet.active(a,51,True,False))
        self.assertFalse(quiet.active(a,81,True,False))
        a.accept("Update","I’m thinking through two possibilities.")
        self.assertFalse(quiet.active(a,82,True,False))
        self.assertTrue(quiet.active(a,82.6,True,False))
        for action in ("Reply","Done","Stopped"):
            a.accept(action,"")
            self.assertFalse(quiet.active(a,83,True,False))
            self.assertFalse(quiet.active(a,103,True,False))

    def test_breathing_lids(self):
        self.assertEqual([thinking_lids(t) for t in (0.,1.,3.,4.5,6.,8.6)], [0,1,1,0,1,0])
        values = [thinking_lids(i/60) for i in range(517)]
        self.assertTrue(all(0<=v<=1 for v in values))
        self.assertLess(max(abs(v-u) for u,v in zip(values,values[1:])), .07)

    def test_result_evidence(self):
        for text, status, expected in [
            ("0 failed, 12 passed", "Exit 0","success"),
            ("12 passed, 0 failed, 1 warning in 0.1s", "Returned","success"),
            ("3 passed, 2 skipped, 1 warning, 2 errors in 1.1s", "Returned","failure"),
            ("1 passed, 1 failed in 0.2s", "Returned","failure"),
            ("0 passed, 2 skipped", "Returned",None),
            ("2 passed, 1 xfailed in 0.07s", "Returned","success"),
            ("Ran 0 tests in 0s\nOK", "Exit 0","empty"),
            ("=== no tests ran in 0.1s ===","Exit 5","empty"),
            ("FAILED (failures=1)","Returned","failure"),
            ("...\nRan 4 tests in 0.01s\nOK","Returned","success"),
            ("1 failed", "Running",None),
            ("the test would fail", "Returned",None),
            ("=== 8 passed in 0.1s ===","Returned","success"),
            ("", "Exit 130","stopped"),
            ("Segmentation fault", "Exit 139","crash"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(verdict("Tests",Detail("a","suite",text,status)),expected)
        for text in ("If I found the cause", "I haven't found the solution", "I'll try a fix"):
            self.assertIsNone(progress_cue(text))

    def test_mixed_pytest_summary(self):
        # A returned summary can be the only evidence when a tool omits its exit code.
        summary = "===== 12 passed, 1 error in 0.41s ====="
        cue = self.job("suite-1", status="Returned", text=summary)
        self.assertEqual(cue.title, "Checks failed")
        rerun = self.job("suite-2", status="Returned", text="===== 13 passed in 0.40s =====")
        self.assertEqual(rerun.title, "Checks recovered")

    def test_chat_classification_without_echo(self):
        line = json.dumps({"type":"response_item","payload":{
            "type":"message","role":"user","content":[{"type":"input_text","text":"Can you fix XYZ123?"}]}}).encode()
        event = event_from_line(line,details=Results())
        self.activity.accept(*event)
        self.assertEqual(self.activity.reactions.current.target,"Question")
        self.assertNotIn("XYZ123", repr(event))
        self.assertFalse(self.activity.progress)
        self.activity.accept("Update", "I fixed the issue.")
        self.assertEqual(self.activity.reactions.current.target, "Fix found")

    def test_late_result(self):
        self.activity.accept("Tests", Detail("old","a"))
        self.job("new","b","Exit 0")
        self.activity.accept("Detail", ("Tests", Detail("old","a",status="Exit 1")))
        self.assertEqual(self.activity.reactions.current.title, "Checks passed")
        self.activity.accept("Stopped","")
        self.assertEqual(self.activity.reactions.current, BASE["Stopped"])


if __name__ == "__main__":
    unittest.main()
