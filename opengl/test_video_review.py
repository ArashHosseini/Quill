"""Companion video requests are explicit, thread-local and confined to the project."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companion_run import LivePipe
from video_review import project_video


class VideoReviewTests(unittest.TestCase):
    def test_only_project_media(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            project = root / "game"
            project.mkdir()
            clip = project / "Winning run.mp4"
            clip.touch()
            other = root / "other.mp4"
            other.touch()
            self.assertEqual(project_video(project, clip.name), clip)
            self.assertEqual(project_video(project, str(clip)), clip)
            for name in (str(other), "../other.mp4", ".private.mp4", "missing.mp4",
                         "file:stream.mp4", "https://example.com/v.mp4", "notes.py"):
                self.assertIsNone(project_video(project, name))
            self.assertIsNone(project_video(None, str(clip)))
            link = project / "linked.mp4"
            try:
                link.symlink_to(other)
            except OSError:
                return
            self.assertIsNone(project_video(project, str(link)))

    def test_pipe_routes_video_separately_from_terminal_output(self):
        pipe = LivePipe()
        pipe.read_rows = lambda: [json.dumps(row) for row in (
            ["PlayVideo", {"bad": "value"}], ["PlayVideo", "win.mp4"],
            ["Run", "id", "task", "ok", 0])]
        self.assertEqual(pipe.poll()["Run"].text, "ok")
        self.assertEqual(pipe.video_request, "win.mp4")
        pipe.close()
        self.assertIsNone(pipe.video_request)
