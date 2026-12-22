"""Verify code review navigation with real Qt documents and scroll bars."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from attention import Attention
from code_reading import changed_rows, reading_plan
from edit_navigation import regions
from preview_cards import Card
from preview_data import change


def camera_edit(count):
    """Make isolated edits separated by enough context for individual hunks."""
    before = []
    after = []
    for frame in range(count):
        context = [f"    camera.hold({frame}, {step})" for step in range(8)]
        before.extend([f"    camera.set_focus({frame}, 0.25)", *context])
        after.extend([f"    camera.set_focus({frame}, 0.75)", *context])
    return change("camera.py", "\n".join(before), "\n".join(after))


class RegionTests(unittest.TestCase):
    def test_isolated_changes(self):
        edit = camera_edit(40)
        rows = changed_rows(edit)
        groups = regions(rows)
        self.assertEqual(len(groups), 40)
        self.assertTrue(all(group.last == group.first + 1 for group in groups))
        automatic = {step.block for step in reading_plan(edit)}
        group = next(group for group in groups if group.first not in automatic)
        stops = reading_plan(edit, group)
        self.assertEqual([step.block for step in stops], [group.first, group.last])
        self.assertEqual([step.label for step in stops],
                         [label for block, _, label in rows if group.contains(block)])

    def test_adjacent_changes(self):
        edit = change("test.py", "a\nb\nc", "x\ny\nz")
        groups = regions(changed_rows(edit))
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].last - groups[0].first, 5)
        self.assertEqual(regions([]), [])


class NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = QWidget()
        self.view.resize(920, 680)
        self.card = Card(self.view, "Code")
        self.card.resize(350, 190)
        self.reader = self.card.reader
        self.bar = self.reader.navigation
        self.memory = Attention()
        self.item = self.memory.store("camera", "Code", "camera.py", camera_edit(40), 1)
        self.view.show()
        self.card.show()
        self.card.display(self.item)
        self.card.enlarge()
        self.app.processEvents()

    def tearDown(self):
        self.card.dialog.close()
        self.view.close()
        self.view.deleteLater()
        self.app.processEvents()

    def check_position(self, index):
        self.app.processEvents()
        step = self.reader.tick(self.item, True, 2)
        self.assertEqual(self.bar.index, index)
        self.assertTrue(self.bar.groups[index].contains(step.block))
        for area in (self.card.diff, self.card.full):
            selection = area.extraSelections()[-1]
            cursor = selection.cursor
            self.assertEqual(cursor.blockNumber(), step.block)
            self.assertTrue(area.viewport().rect().intersects(area.cursorRect(cursor)))

    def test_jump_to_last_and_replay(self):
        self.assertFalse(self.bar.previous.isEnabled())
        self.reader.pause()
        for _ in range(39):
            self.bar.next.click()
        self.check_position(39)
        self.assertFalse(self.bar.next.isEnabled())
        self.assertTrue(self.reader.follow.isChecked())
        self.assertGreater(self.card.full.verticalScrollBar().value(), 0)
        self.assertEqual(self.bar.position.text(), "Change 40 of 40")
        self.bar.previous.click()
        self.check_position(38)
        self.bar.restart.click()
        self.check_position(0)
        self.assertEqual(self.reader.plan, reading_plan(self.item.data))
        self.assertEqual(self.card.diff.verticalScrollBar().value(), 0)

    def test_keyboard_and_new_save(self):
        self.card.dialog.activateWindow()
        self.card.full.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.card.full, Qt.Key_Down, Qt.AltModifier)
        self.check_position(1)
        QTest.keyClick(self.card.full, Qt.Key_Up, Qt.AltModifier)
        self.check_position(0)
        self.bar.next.click()
        self.item = self.memory.store("camera", "Code", "camera.py", camera_edit(1), 3)
        self.card.display(self.item)
        self.check_position(0)
        self.assertEqual(self.bar.position.text(), "Change 1 of 1")
        self.assertFalse(self.bar.next.isEnabled())
        self.card.dialog.hide()
        self.reader.tick(self.item, True, 3.2)
        self.assertGreater(self.reader.elapsed, 0)
        self.reader.restart.click()
        self.assertEqual(self.reader.index, 0)
        self.assertEqual(self.reader.elapsed, 0)

    def test_follow_after_manual_review(self):
        self.reader.tick(self.item, True, 1)
        self.reader.tick(self.item, True, 7)
        self.assertGreater(self.bar.index, 0)
        self.reader.pause()
        self.assertIsNone(self.reader.tick(self.item, True, 8))
        self.assertFalse(self.card.diff.extraSelections())
        self.bar.previous.click()
        self.assertTrue(self.reader.follow.isChecked())
        self.check_position(self.bar.index)
        self.assertTrue(self.reader.pixel)
        self.assertEqual(self.reader.elapsed, 0)

    def test_empty_document_disables_buttons(self):
        self.item = self.memory.store("camera", "Code", "camera.py", camera_edit(0), 5)
        self.item.data.body = ""
        self.card.display(self.item)
        for button in (self.bar.next, self.bar.previous, self.bar.restart, self.reader.restart):
            self.assertFalse(button.isEnabled())
        self.assertEqual(self.bar.position.text(), "No changed lines")
        self.assertIsNone(self.reader.tick(self.item, True, 6))


if __name__ == "__main__":
    unittest.main()
