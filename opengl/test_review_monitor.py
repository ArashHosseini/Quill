import unittest
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from activity_details import Detail
from preview_cards import COLORS, Card, PreviewDeck
from review_monitor import MonitorSurface, review_locations


class MonitorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = QWidget()
        self.view.yaw = 0
        self.view.resize(960,600)
        self.monitor = MonitorSurface(self.view)
        self.view.show()
        self.addCleanup(self.view.close)

    def test_camera_aligned_layout_reserves_chat_and_protects_eyes(self):
        history = QWidget(self.view)
        history.setGeometry(8,390,200,200)
        history.show()
        self.monitor.configure(self.view,history)
        sheet = self.monitor.sheet
        plane = self.monitor.plane
        bounds = plane.mapRectToScene(sheet)
        for yaw in (-80,0,45,95):
            self.view.yaw = yaw
            self.monitor.configure(self.view,history)
            for corner in ("topLeft","topRight","bottomRight","bottomLeft"):
                self.assertEqual(plane.mapToScene(getattr(sheet,corner)()),getattr(bounds,corner)())
        self.assertGreater(plane.mapToScene(sheet.topLeft()).x(),history.geometry().right())
        entries = [SimpleNamespace(kind=k,key=str(i),local=(.03*(-1)**i,.045-i*.013,.24)) for i,k in enumerate(
            ("Review","Web","Code","Run","Files","Moment","Tests"))]
        slots = self.monitor.slots(entries,entries[0],32,(180,340))
        main = slots[entries[0].key]
        self.assertGreaterEqual(main.left(),340)
        self.assertTrue(all(sheet.contains(rect) for rect in slots.values()))
        self.assertEqual(slots,self.monitor.slots(entries[::-1],entries[0],32,(180,340)))
        for i,entry in enumerate(entries):
            for other in entries[i+1:]:
                self.assertFalse(slots[entry.key].intersects(slots[other.key]))
        self.assertLess(slots["1"].right(),180)
        for entry in entries[1:]:
            small = slots[entry.key]
            self.assertLess(small.height(),main.height()*.5)
            self.assertFalse(small.intersects(main))
        self.view.resize(400,500)
        history.setGeometry(8,315,200,180)
        self.monitor.configure(self.view,history)
        self.assertLess(plane.mapToScene(self.monitor.sheet.bottomLeft()).y(),history.y())

    def test_transformed_card_click_and_empty_glass_input(self):
        mon = self.monitor
        mon.configure(self.view,None)
        card = Card(None,"Review")
        proxy = mon.attach(card,"asset")
        proxy.setGeometry(QRectF(380,130,320,210))
        card.page.setText("Image review")
        card.show()
        PreviewDeck.fade(card,1.,2.)
        mon.route_input([card])
        self.app.processEvents()
        seen = []
        mon.selected.connect(seen.append)
        pos = mon.mapFromScene(proxy.mapToScene(QPointF(card.page.geometry().center())))
        self.assertTrue(mon.mask().contains(pos))
        self.assertFalse(mon.mask().contains(mon.mapFromScene(mon.plane.mapToScene(QPointF(55,55)))))
        QTest.mouseClick(mon.viewport(),Qt.LeftButton,pos=pos)
        self.assertEqual(seen,["asset"])

    def test_only_cards_are_painted_over_the_portrait(self):
        mon = self.monitor
        mon.configure(self.view,None)
        self.view.setStyleSheet("background:#834529")
        self.app.processEvents()
        before = self.view.grab().toImage()
        card = Card(None,"Review")
        proxy = mon.attach(card,"asset")
        proxy.setGeometry(QRectF(40,40,220,110))
        card.show()
        PreviewDeck.fade(card,1.,2.)
        mon.route_input([card])
        self.app.processEvents()
        after = self.view.grab().toImage()
        bounds = mon.plane.mapRectToScene(mon.sheet)
        for pos in (bounds.topLeft(),bounds.center(),bounds.bottomRight(),
                    QPointF(bounds.center().x(),bounds.bottom())):
            self.assertEqual(after.pixelColor(pos.toPoint()),before.pixelColor(pos.toPoint()))
        inside = proxy.mapToScene(proxy.boundingRect().center()).toPoint()
        self.assertNotEqual(after.pixelColor(inside),before.pixelColor(inside))

    def test_every_card_composites_at_full_density_on_hover_or_open(self):
        mon = self.monitor
        mon.configure(self.view,None)
        for index,kind in enumerate(COLORS):
            with self.subTest(kind=kind):
                card = Card(None,kind)
                proxy = mon.attach(card,kind)
                proxy.setGeometry(QRectF(40,40,360,200))
                card.show()
                card.set_active(index%2==0)
                PreviewDeck.fade(card,1.,2.)
                mon.route_input([card])
                self.app.processEvents()
                resting = 1. if kind in ("Code","Files","Run","Tests") else .72
                outside = mon.mapFromScene(mon.plane.mapToScene(QPointF(15,15)))
                inside = mon.mapFromScene(proxy.mapToScene(QPointF(card.title.geometry().center())))
                QTest.mouseMove(mon.viewport(),outside)
                self.assertAlmostEqual(proxy.opacity(),resting)
                QTest.mouseMove(mon.viewport(),inside)
                self.assertEqual(proxy.opacity(),1.)
                QTest.mouseMove(mon.viewport(),outside)
                self.assertAlmostEqual(proxy.opacity(),resting)
                card.enlarge()
                PreviewDeck.fade(card,.6,1.)
                self.assertEqual(proxy.opacity(),1.)
                card.dialog.close()
                self.assertAlmostEqual(proxy.opacity(),resting*.6)
                card.hide()
                card.dialog.deleteLater()
                card.deleteLater()

    def test_terminal_preserves_columns_and_scrollback(self):
        for kind in ("Run","Tests"):
            with self.subTest(kind=kind):
                card = Card(self.view,kind)
                card.resize(240,160)
                card.show()
                lines = ["step    result  "+"x"*90 for _ in range(60)]
                item = Detail("run","exposure","\n".join(lines),"Running")
                card.terminal(item,None)
                self.app.processEvents()
                self.assertGreater(card.diff.horizontalScrollBar().maximum(),0)
                vertical = card.diff.verticalScrollBar()
                vertical.setValue(2)
                card.diff.horizontalScrollBar().setValue(12)
                item.text += "\nfinished"
                item.status = "Exit 0"
                card.terminal(item,"success")
                self.assertEqual(vertical.value(),2)
                self.assertEqual(card.diff.horizontalScrollBar().value(),12)
                self.assertEqual(card.full.toPlainText(),item.text)
                self.assertIn("Exit 0",card.title.text())
                self.assertTrue(card.full.isReadOnly())

    def test_review_fixations_use_displayed_content(self):
        card = Card(self.view,"Review")
        self.assertEqual(review_locations(card),((.5,.5),))
        pix = QPixmap(128,96)
        pix.fill(Qt.black)
        painter = QPainter(pix)
        painter.fillRect(10,8,21,17,QColor("white"))
        painter.end()
        card.image = pix
        points = review_locations(card)
        self.assertGreater(len(points),1)
        self.assertTrue(any(x<.4 and y<.4 for x,y in points))
        card.key = "Web"
        web = review_locations(card)
        self.assertLess(web[0][1],web[-1][1])
