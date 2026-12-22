"""Offline checks for locating the text that actually changed."""
import unittest
import numpy as np

from code_reading import reading_plan, unproject
from preview_data import Change, change


class ReadingTest(unittest.TestCase):
    def test_multiple_hunks(self):
        old = [f"value = {i}" for i in range(100)]
        new = old.copy()
        new[1] = "value = 42"
        new[89] = "value = 13"
        diff = change("test.py","\n".join(old),"\n".join(new))
        stops = reading_plan(diff)
        self.assertEqual([s.label for s in stops],["−L2","+L2","−L90","+L90"])
        lines = diff.body.splitlines()
        self.assertEqual([lines[s.block][s.start:s.end] for s in stops],["1","42","89","13"])

    def test_long_and_wrapped_edits(self):
        edit = change("example.py",None,"\n".join(f"line {i}" for i in range(300)))
        steps = reading_plan(edit)
        self.assertEqual(len(steps),18)
        self.assertEqual([s.label for s in steps[:3]],["+L1","+L2","+L3"])
        self.assertEqual(steps[-1].label,"+L300")
        self.assertEqual(reading_plan(Change("x","","Submitted write",0)),[])
        line = "😀 very_long_identifier = another_name + some_other_variable"
        steps = reading_plan(Change("x",line,"Submitted write",0))
        self.assertEqual(steps[0].start,3)
        self.assertEqual(steps[-1].end,len(line)+1)
        self.assertEqual(steps[-1].label,"Row 1")

    def test_middle_of_long_line(self):
        diff = change("test.py","return camera.follow(left, speed=0.4, delay=1.5)",
                      "return camera.follow(right, speed=0.4, delay=1.5)")
        lines = diff.body.splitlines()
        self.assertEqual([lines[s.block][s.start:s.end] for s in reading_plan(diff)],["left","right"])

    def test_camera_round_trip(self):
        mvp = np.array([[1.2,0,.2,.04],[0,2,0,0],[.1,0,1.3,-.08],[0,0,-1,.5]])
        anchor = np.array([-.05,.06,.2])
        for x,y in [(10,100),(800,410),(1300,971)]:
            p = unproject(mvp,anchor,(x,y),1500,1000)
            clip = mvp @ np.r_[p,1.]
            xy = (clip[:2]/clip[3]*[1,-1]+1)*[750,500]
            np.testing.assert_allclose(xy,[x,y],atol=1.e-5)
            self.assertAlmostEqual(clip[3],(mvp @ np.r_[anchor,1.])[3])
        self.assertIsNone(unproject(mvp,[0,0,.6],(0,0),1000,800))


if __name__=="__main__":
    unittest.main()
