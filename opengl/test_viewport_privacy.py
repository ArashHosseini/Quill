import unittest

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QWidget

from activity_details import Detail
from attention import Entry
from chat_outline import FileChanges
from companion_panel import CompanionPanel
from preview_cards import Card
from preview_data import Change
from viewport_privacy import ViewportPrivacy, code_structure


PRIVATE = ("fixtureUser", "example.invalid", "391582675", "MockGPU", "fixtureSecret")
SAMPLE = "fixtureUser /home/fixtureUser/project C:\\Users\\fixtureUser https://example.invalid/repo 391582675 MockGPU fixtureSecret"


class PrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = QWidget()
        self.private = ViewportPrivacy()
        self.private.enabled = True
        self.addCleanup(self.view.close)

    def assert_private(self, text):
        for marker in PRIVATE:
            self.assertNotIn(marker,text)
        self.assertNotIn("/home/",text)
        self.assertNotIn("C:\\",text)

    def test_code_and_gaze_use_the_same_safe_lines(self):
        body = "\n".join(["@@ -391582675 +391582675 @@ "+SAMPLE,
            "-    fixtureUser = 391582675",'+    fixtureUser = helper("fixtureSecret")',
            "+    api_key = 'fixtureSecret'", "+    # "+SAMPLE,
            "+    return fixtureUser", "opaque fixtureSecret", ""])
        output = code_structure(body)
        self.assert_private(output)
        self.assertEqual(len(output.split("\n")),len(body.split("\n")))
        self.assertIn("+    return v1",output)
        self.assertIn("[private line]",output)
        entry = Entry("key","Code",SAMPLE,np.zeros(3),0,data=Change(SAMPLE,body,SAMPLE,2))
        card = Card(self.view,"Code")
        card.display(entry)
        card.display(entry,self.private)
        self.assertEqual(card.diff.toPlainText(),output)
        self.assertEqual(card.full.toPlainText(),output)
        self.assertEqual(card.reader.change.body,output)
        self.assertTrue(card.reader.plan)
        self.assertEqual(entry.data.body,body)
        self.assert_private(card.dialog.windowTitle()+card.subject.toolTip()+card.title.text())
        card.display(entry)
        self.assertEqual(card.diff.toPlainText(),body)

    def test_unlabeled_identifiers_and_removed_readme_lines(self):
        for line in ("-Used a MockGPU 391582675 with fixtureUser",
                     "+author = 'fixtureUser@example.invalid'",
                     '+source = "https://example.invalid/repo/actions/runs/391582675"',
                     "+record = abcdef09_391582675",
                     "+value = opaqueFixtureMaterial",
                     "+++" + SAMPLE):
            with self.subTest(line=line):
                text = code_structure(line)
                self.assert_private(text)
                self.assertNotIn("opaqueFixtureMaterial",text)
                self.assertNotIn("abcdef09",text)

    def test_all_preview_types_and_uncensored_pixels(self):
        image = QPixmap(32,32)
        image.fill(Qt.red)
        payloads = {"Files":Change(SAMPLE,SAMPLE,SAMPLE,0),
                    "Tests":Detail(SAMPLE,SAMPLE,"FAILED\n"+SAMPLE,"Exit 1"),
                    "Run":Detail(SAMPLE,SAMPLE,SAMPLE,"Exit 0"),
                    "Task":SAMPLE,"Review":image,
                    "Web":("https://example.invalid/fixtureUser",SAMPLE,image)}
        for kind,data in payloads.items():
            with self.subTest(kind=kind):
                entry = Entry("key",kind,SAMPLE,np.zeros(3),0,data=data)
                card = Card(self.view,kind)
                card.display(entry)
                card.display(entry,self.private)
                texts = [card.dialog.windowTitle()]
                for widget in card.findChildren(QWidget):
                    texts.append(widget.toolTip())
                    if isinstance(widget,QLabel):texts.append(widget.text())
                    if isinstance(widget,QPlainTextEdit):texts.append(widget.toPlainText())
                self.assert_private("\n".join(texts))
                if kind in ("Review","Web"):
                    self.assertTrue(card.image.isNull())
                    self.assertTrue(card.page.pixmap().isNull())
                    self.assertTrue(card.full.pixmap().isNull())
                if kind=="Tests":self.assertIn("Failed",card.title.text())

    def test_toggle_clears_live_cards_reader_search_and_transcript(self):
        panel = CompanionPanel(self.view)
        drawer = panel.outline
        self.addCleanup(drawer.executor.shutdown)
        drawer.append_entry(("You",SAMPLE,"12:00"))
        drawer.append_entry(FileChanges("",((SAMPLE,SAMPLE,"Modified"),)))
        drawer.refresh_cards()
        drawer.open_turn()
        drawer.search.setText("fixtureUser")
        card = Card(self.view,"Files")
        panel.deck.cards["key"] = card
        card.dialog.show()
        panel.set_privacy(True)
        self.assertTrue(card.isHidden() and card.dialog.isHidden())
        self.assertEqual(drawer.search.text(),"")
        self.assertTrue(drawer.search.isHidden())
        self.assert_private(drawer.reader.toPlainText())
        self.assertIn("File 1",drawer.reader.toPlainText())
        self.assert_private(str(drawer.stack.cards))
        drawer.append_entry(("Update",SAMPLE,"12:01"))
        drawer.refresh_cards()
        self.assert_private(drawer.reader.toPlainText())
        self.assertIn("Progress update",drawer.reader.toPlainText())
        panel.set_privacy(False)
        self.assertIn(SAMPLE,drawer.reader.toPlainText())
