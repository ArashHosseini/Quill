"""Chat listing never needs to replay a conversation to identify its title."""
from pathlib import Path
import json
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from chat_catalog import local_chats


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.folder = self.home/"sessions/2026/01/01"
        self.folder.mkdir(parents=True)

    def test_only_local_user_chats(self):
        db = sqlite3.connect(self.home/"state_5.sqlite")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE threads(id,source,thread_source,archived,name,title,cwd)")
        def insert(kind="user",archived=0,local=True):
            uid = str(uuid4())
            db.execute("INSERT INTO threads VALUES(?,?,?,?,?,?,?)",
                       (uid,"vscode",kind,archived,"New name","Old name","/test/project"))
            path = self.folder/f"rollout-x-{uid}.jsonl"
            if local:
                path.write_bytes(b"Unparsed events")
            return uid,path
        uid,path = insert()
        sidebar,_ = insert("agent_created_thread")
        insert(archived=1)
        insert("guardian_review")
        insert("subagent")
        insert(local=False)
        _,link = insert(local=False)
        try:
            link.symlink_to(path)
        except OSError as error:
            if getattr(error,"winerror",None)!=1314:
                raise
        db.commit()
        entries = local_chats(self.home)
        self.assertCountEqual([(c.id,c.title,c.folder) for c in entries],
                              [(key,"New name","project") for key in (uid,sidebar)])
        self.assertEqual(db.execute("SELECT count(*) FROM threads").fetchone()[0],7)

    def test_legacy_index_filters_background_sessions(self):
        uid,worker = str(uuid4()),str(uuid4())
        for key,source in ((uid,"cli"),(worker,{"subagent":"review"})):
            payload = dict(source=source,id=key,cwd="/test/scene")
            (self.folder/f"rollout-x-{key}.jsonl").write_text(json.dumps(dict(type="session_meta",payload=payload))+"\n")
        index = [dict(id=uid,thread_name="Original"),dict(id=worker,thread_name="Worker"),dict(id=uid,thread_name="Renamed")]
        (self.home/"session_index.jsonl").write_text("\n".join(map(json.dumps,index))+"\n{partial")
        self.assertEqual([(c.id,c.title) for c in local_chats(self.home)],[(uid,"Renamed")])

    def test_empty(self):
        self.assertEqual(local_chats(self.home),[])


if __name__=="__main__":
    unittest.main()
