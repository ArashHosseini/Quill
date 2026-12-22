"""Offline regression for chat-driven object identity, aging and recall."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from attention import Attention, terms, topics
from chat_activity import Activity, ChatFeed, event_from_line
from preview_cards import PreviewDeck


class AttentionTests(unittest.TestCase):
    def setUp(self):
        self.memory = Attention()

    def test_return_and_compare(self):
        m = self.memory
        a = m.store("a","Review","Portrait-Smile.png",None,0)
        b = m.store("b","Review","Portrait-Studio.png",None,1)
        home = a.local.copy()
        self.assertNotEqual(a.local[2],b.local[2])
        self.assertEqual(len(m.visible(1,8)),2)
        self.assertGreater(a.strength(9),a.strength(18))
        self.assertEqual(m.visible(25,8),[])
        self.assertEqual(m.match(terms("What about the clock?"),26),[])
        self.assertEqual(m.match(terms("Show that earlier image again"),26),["b"])
        m.release(27)
        self.assertEqual(m.visible(31,8),[])
        found = m.match(terms("Compare Portrait-Smile.png and Portrait-Studio.png"),32)
        self.assertEqual(set(found),{"a","b"})
        self.assertIsNot(m.fixation(32),m.fixation(34))
        self.assertIsNone(m.fixation(42))
        np.testing.assert_array_equal(a.local,home)

    def test_glance_returns_to_recent_activity_then_back_to_primary(self):
        m = self.memory
        prior = m.store("command","Run","Build",None,0)
        focus = m.store("photo","Review","Portrait",None,2)
        self.assertIs(m.fixation(2.5),focus)
        self.assertIs(m.fixation(4.5),prior)
        self.assertIs(m.fixation(5.5),focus)
        m.contact = True
        self.assertIsNone(m.fixation(4.5))

    def test_context_and_edits(self):
        m = self.memory
        m.context = topics("Checking skin shading and lighting.")
        obj = m.store("file:f","Files","render.py","before",1)
        self.assertIs(obj,m.store("file:f","Code","render.py","diff",2))
        m.context = topics("Inspecting pupil movement.")
        m.store("file:g","Files","eye.py","body",4)
        self.assertEqual(m.match(terms("Back to skin shading"),35),[obj.key])
        self.assertEqual(m.fixation(36).data,"diff")
        self.assertEqual(m.match(terms("eye.py"),37),["file:g"])

    def test_bound_and_pin(self):
        m = self.memory
        locked = m.store("0","Review","keep.png",None,0)
        locked.pinned = True
        for i in range(1,75):
            m.store(str(i),"Review" if i>48 else "Files",str(i),None,i)
        self.assertLessEqual(len(m.items),48)
        self.assertEqual(sum(o.kind=="Review" for o in m.items.values()),12)
        self.assertIn(locked,m.visible(75,3))
        m.release(76,complete=True)
        self.assertEqual(m.visible(87,8),[locked])
        m._trim(2000)
        self.assertEqual(list(m.items),["0"])

    def test_fixation_has_priority(self):
        m = self.memory
        for i in range(12):
            m.store(str(i),"Files",str(i),None,i)
        self.assertEqual(len(m.visible(12,8)),8)
        note = m.store("badge","Moment","Recovered",None,12,historic=True)
        note.touched,note.release,note.span = 12,16,4
        m.badge = note.key
        self.assertIs(m.fixation(14),note)
        self.assertIs(m.visible(14,3)[0],note)

    def test_custom_task(self):
        payload = dict(type="custom_tool_call",name="exec",input="await tools.mcp__custom__make_report({query:'private'})")
        event = event_from_line(json.dumps(dict(type="response_item",payload=payload)).encode())
        self.assertEqual(event,("Task","make report"))
        a = Activity()
        a.accept(*event)
        self.assertEqual(a.previews[-1][1:],event)

    def test_thread_tail_and_website_recall_offline(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"chat.jsonl"
            def emit(kind,**payload):
                typ = "event_msg" if kind.startswith("task") else "response_item"
                with path.open("a") as f:
                    print(json.dumps(dict(type=typ,payload=dict(type=kind,**payload))),file=f)
            url = "https://example.org/landscapes"
            emit("web_search_call",action=dict(url=url))
            emit("task_started")
            feed = ChatFeed(path)
            feed.poll()
            with patch.object(PreviewDeck,"visit") as visit:
                deck = PreviewDeck(None)
                deck.memory = self.memory
                deck.enabled = True
                class View:
                    elapsed = 1
                    def width(self): return 1000
                    def height(self): return 800
                deck.view = View()
                with patch("preview_cards.SavedFiles") as source:
                    deck.source = source()
                    deck.refresh(feed.activity)
                    self.assertFalse(self.memory.visible(1,8))
                    emit("message",role="user",content=[dict(type="input_text",text="Show that earlier website again")])
                    feed.poll()
                    deck.refresh(feed.activity)
                    self.assertEqual(self.memory.primary,"url:"+url)
                    self.assertFalse(feed.activity.references)
                    visit.assert_not_called()
                    emit("web_search_call",action=dict(url=url))
                    feed.poll()
                    deck.refresh(feed.activity)
                    visit.assert_called_once()
                    deck.clear()
                    deck.refresh(feed.activity)
                    self.assertFalse(self.memory.items)


if __name__ == "__main__":
    unittest.main()
