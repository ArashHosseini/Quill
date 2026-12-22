"""Offline checks for destination filtering and saved-file diffs."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest

from chat_activity import ChatFeed, event_from_line
from page_snapshot import public_url
from preview_data import SavedFiles, edit_hints, edit_event, page_hint, project_root


SITE = "https://google.github.io/GNM/index.html#human-models"


def call(source):
    return json.dumps({"type":"response_item", "payload":{
        "type":"custom_tool_call", "name":"exec", "call_id":"web1", "input":source}}).encode()


class PreviewTest(unittest.TestCase):
    def test_confirmed_file_change_drives_live_diff(self):
        from activity_details import Results
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            details = Results(root)
            patch = "@@ -1 +1 @@\n-old\n+new"
            item = dict(type="FileChange",status="completed",changes={
                str(root/"edit.py"):dict(type="update",unified_diff=patch),
                str(root/"added.py"):dict(type="add",content="ready = True"),
                str(root/"secret.py"):dict(type="add",content="private"),
            })
            def read():
                return event_from_line(json.dumps(dict(type="event_msg",payload=dict(type="item_completed",item=item))).encode(),details=details)
            kind,edits = read()
            self.assertEqual(kind,"Code")
            self.assertEqual(edits.excerpts,(("edit.py","Saved diff",patch),("added.py","Saved diff","+ready = True")))
            item["status"] = "failed"
            self.assertIsNone(read())

    def test_scoped_edits(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(root,project_root(tmp))
            for value in ("", "/", str(Path.home()), str(root/"missing")):
                self.assertIsNone(project_root(value))
            patch = f"*** Begin Patch\n*** Update File: {root}/render.py\n@@\n-speed = 1\n+speed = 2\n*** End Patch"
            edit = edit_event(patch,root)
            self.assertEqual(edit.paths,("render.py",))
            self.assertIn("-speed = 1\n+speed = 2",edit.excerpts[0][2])
            self.assertFalse(edit_event(patch,root/"different"))
            self.assertFalse(edit_event("cd ../other && cat > x.py <<EOF\n1\nEOF",root))
            self.assertFalse(edit_event("cat > credentials.py <<EOF\n1\nEOF",root))
            cmd = "cat > camera.py <<'PY'\nzoom = 3\nPY"
            write = edit_event(json.dumps(dict(cmd=cmd,workdir=str(root/"src"))),root)
            self.assertEqual(write.excerpts,(("src/camera.py","Write","zoom = 3\n"),))
            append = edit_event("cd src && cat >> camera.py <<'PY'\nfps = 60\nPY",root)
            self.assertEqual(append.excerpts,(("src/camera.py","Append","fps = 60\n"),))

    def test_project_root_boundaries(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root/"project"
            real.mkdir()
            self.assertEqual(project_root(str(real)),real)
            self.assertIsNone(project_root(str(real/".."/"project")))
            self.assertIsNone(project_root(str(real/"missing")))
            shortcut = root/"PROJEC~1"
            try:
                shortcut.symlink_to(real,target_is_directory=True)
            except OSError as error:
                if getattr(error,"winerror",None)!=1314:
                    raise
            else:
                self.assertIsNone(project_root(str(shortcut)))

    def test_background_index(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"a.py").write_text("a = 1")
            try:
                (root/"private.py").symlink_to(root/"a.py")
            except OSError as error:
                if getattr(error,"winerror",None)!=1314:
                    raise
            source = SavedFiles(root,background=True)
            self.addCleanup(source.close)
            source.worker.join(timeout=3)
            self.assertFalse(source.worker.is_alive())
            self.assertNotIn("private.py",source.before)
            (root/"a.py").write_text("a = 2")
            source.watch(["a.py"])
            self.assertIn("-a = 1\n+a = 2",source.poll()[0].body)

    def test_visit(self):
        visit = call(f'const r=await tools.web__run({{open:[{{ref_id:"{SITE}"}}]}})')
        self.assertEqual(event_from_line(visit), ("Web", SITE))
        self.assertEqual(page_hint({"action":{"url":SITE}}, ""), SITE)
        self.assertEqual(page_hint({"name":"browser"}, f'tab.goto("{SITE}")'), SITE)
        for url in ("file:///etc/hosts", "http://example.org", "https://localhost/",
                    "https://192.168.0.1", "https://intranet.local/", "https://a:b@host.net/",
                    "https://test.example/?token=x", "https://a.example:8080/"):
            self.assertFalse(public_url(url))
        self.assertEqual(event_from_line(call('await tools.web__run({search_query:[{q:"'+SITE+'"}]})')),
                         ("Web", "search"))
        self.assertNotEqual(event_from_line(call('await tools.exec_command({cmd:"echo '+SITE+'"})'))[0], "Web")

    def test_reference(self):
        waiting = set()
        visit = call('await tools.web__run({open:[{ref_id:"turn1search0"}]})')
        self.assertEqual(event_from_line(visit, waiting), ("Web", ""))
        def result(id_):
            return json.dumps({"type":"response_item", "payload":{"type":"custom_tool_call_output",
                               "call_id":id_, "output":f"Heading ({SITE})\nturn2view0 [wordlim: 200]"}}).encode()
        self.assertIsNone(event_from_line(result("different"), waiting))
        self.assertEqual(event_from_line(result("web1"), waiting), ("Resolved", SITE))
        self.assertIsNone(event_from_line(result("web1"), waiting))

    def test_changes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root/"test.py"
            data.write_text("before\n")
            ignored = root/"hidden.py"
            ignored.write_text("unrelated\n")
            source = SavedFiles(root)
            stream = root/"chat.jsonl"
            stream.write_bytes(call("await tools.apply_patch(\x60*** Begin Patch\n*** Update File: test.py\n"
                                    "*** Add File: more.py\n*** End Patch\x60)") + b"\n")
            feed = ChatFeed(stream)
            feed.poll()
            _, action, hints = feed.activity.previews[-1]
            self.assertEqual(action, "Code")
            self.assertEqual(hints, ("test.py","more.py"))
            source.watch(hints)
            self.assertFalse(source.poll())
            ignored.write_text("still unrelated\n")
            self.assertFalse(source.poll())
            data.write_text("after\n")
            (root/"more.py").write_text("extra\n")
            a, b = source.poll()
            self.assertIn("-before\n+after", a.body)
            self.assertIn("+extra", b.body)
            self.assertFalse(source.poll())
            data.unlink()
            self.assertIn("-after", source.poll()[0].body)
            self.assertEqual(edit_hints("cat > other.py <<'PY'"), ("other.py",))
            self.assertEqual(edit_hints("sed -i 's/a/b/' src/file.py"), ("src/file.py",))
            self.assertFalse(edit_hints("cat > .env\n*** Update File: ../elsewhere.py"))
            self.assertIsNone(source.read("credentials.py"))
            self.assertIsNone(source.read("../test.py"))
            try:
                data.symlink_to(ignored)
            except OSError as error:
                if getattr(error,"winerror",None)!=1314:
                    raise
            self.assertIsNone(source.read("test.py"))


if __name__ == "__main__":
    unittest.main()
