"""A camera-aligned glass display shared by the companion's interactive activity cards."""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF,
                           QRegion, QTransform)
from PySide6.QtWidgets import (QFrame, QGraphicsProxyWidget, QGraphicsScene, QGraphicsView, QLayout)


def corners(rect):
    return QPolygonF([rect.topLeft(),rect.topRight(),rect.bottomRight(),rect.bottomLeft()])


class CardProxy(QGraphicsProxyWidget):
    def hoverEnterEvent(self, event):
        super().hoverEnterEvent(event)
        self.widget().set_hovered(True)

    def hoverLeaveEvent(self, event):
        super().hoverLeaveEvent(event)
        self.widget().set_hovered(False)


class MonitorSurface(QGraphicsView):
    selected = Signal(str)

    def __init__(self, view):
        super().__init__(view)
        self.setScene(QGraphicsScene(self))
        self.plane = self.scene().addRect(QRectF(),Qt.NoPen,Qt.NoBrush)
        self.setFrameShape(QFrame.NoFrame)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setStyleSheet("background:transparent;border:0")
        self.viewport().setAutoFillBackground(False)
        self.setFocusPolicy(Qt.NoFocus)
        self.sheet = QRectF()
        self.transform_key = None
        self.reticle = None
        self.reticle_bounds = QRectF()
        self.hide()

    def configure(self, view, history):
        w,h = view.width(),view.height()
        left,right,top,bottom = w*.035,w*.968,h*.035,h*.956
        if history is not None and history.isVisible():
            if right-history.geometry().right()>390:
                left = history.geometry().right()+8
            else:
                graph = getattr(history,"graph",None)
                reserved = graph.y() if graph is not None and graph.isVisible() else history.y()
                bottom = max(top+45,reserved-6)
        key = (w,h,left,right,top,bottom)
        if key == self.transform_key:
            return
        self.transform_key = key
        self.setGeometry(view.rect())
        self.setSceneRect(0,0,w,h)
        self.sheet = QRectF(0,0,max(1,right-left),max(1,bottom-top))
        self.plane.setTransform(QTransform.fromTranslate(left,top))

    def attach(self, card, key):
        card.layout().setSizeConstraint(QLayout.SetNoConstraint)
        card.dialog.setParent(self.parentWidget().window(),Qt.Dialog)
        proxy = CardProxy(self.plane)
        proxy.setAcceptHoverEvents(True)
        proxy.setData(0,key)
        proxy.setWidget(card)
        card.setGraphicsEffect(None)
        card.opacity = proxy
        card.update_density()
        return proxy

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        key = None
        if isinstance(item,QGraphicsProxyWidget) and event.button()==Qt.LeftButton:
            card = item.widget()
            pos = item.mapFromScene(self.mapToScene(event.position().toPoint())).toPoint()
            if card and (card.title.geometry().contains(pos) or
                         (card.key in ("Review","Web") and card.page.geometry().contains(pos))):
                key = item.data(0)
        super().mousePressEvent(event)
        if key is not None:
            self.selected.emit(key)

    def slots(self, entries, focus, width_percent, eye_bounds=None):
        if not entries:
            return {}
        w,h = self.sheet.width(),self.sheet.height()
        margin = min(16.,w*.018,h*.04)
        gap = min(9.,margin*.7)
        usable = w-2*margin
        low,high = eye_bounds if eye_bounds else (w*.45,w*.55)
        # Keep a usable lane on both sides when orbit moves the face off-centre.
        split = max(w*.27,min(w*.73,(low+high)*.5))
        left = max(usable*.20,min(split-gap,low-gap)-margin)
        right = max(usable*.20,w-margin-max(split+gap,high+gap))
        lanes = [[],[]]
        for obj in entries:
            x,y,z = obj.local
            side = int(x>0)
            # Reverse the home-camera projection used when attention creates
            # this anchor. The same object keeps its side and reading height.
            elevation = .5-(y+.028)/(2*.296*(.476-z))
            lanes[side].append((float(elevation),obj))

        slots = {}
        for side,items in enumerate(lanes):
            if not items:
                continue
            items.sort(key=lambda item:(item[0],item[1].key))
            available = right if side else left
            heights = []
            for elevation,obj in items:
                if obj is focus:
                    visual = obj.kind in ("Review","Web")
                    base = min(available,usable*(.52 if visual else .34))
                    adjustment = usable*(width_percent-32)*.01
                    width = max(min(120.,available),min(usable*.75,base+adjustment))
                    height = h*(.58 if visual else .50)
                else:
                    width = min(available,usable*.235)
                    height = min(105.,h*.15)
                x = w-margin-width if side else margin
                slots[obj.key] = QRectF(x,0,width,height)
                heights.append(height)
            # Pack each side in anchor order. Leave isolated cards at their
            # remembered heights and compress crowded lanes on short screens.
            scale = min(1.,(h-2*margin-gap*(len(items)-1))/sum(heights))
            top = margin
            for (elevation,obj),height in zip(items,heights):
                rect = slots[obj.key]
                rect.setHeight(height*scale)
                rect.moveTop(max(top,h*elevation-rect.height()*.5))
                top = rect.bottom()+gap
            bottom = h-margin
            for _,obj in reversed(items):
                rect = slots[obj.key]
                if rect.bottom()>bottom:
                    rect.moveBottom(bottom)
                bottom = rect.top()-gap
        return slots

    def route_input(self, cards):
        mask = QRegion()
        for card in cards:
            if card.isHidden() or card.alpha<.24:
                continue
            proxy = card.graphicsProxyWidget()
            poly = proxy.mapToScene(corners(proxy.boundingRect())).toPolygon()
            mask |= QRegion(poly)
        if mask.isEmpty():
            self.hide()
        else:
            if mask!=self.mask():
                self.setMask(mask)
            self.show()

    def drawForeground(self, painter, rect):
        if self.reticle is None:
            return
        point = self.reticle
        bounds = self.reticle_bounds
        # Keep the word/image detail free. The small endpoint is the actual
        # fixation; the eye sits beside it, inside the card's input mask.
        dx = -17 if point.x()+31>bounds.right() else 17
        dy = 12 if point.y()-21<bounds.top() else -12
        eye = point+QPointF(dx,dy)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        dark = QColor(12,24,33,235)
        light = QColor(222,249,250)
        painter.setPen(QPen(dark,3))
        painter.drawLine(point,eye)
        painter.setPen(QPen(light,1.3))
        painter.drawLine(point,eye)
        painter.setBrush(light)
        painter.setPen(QPen(dark,1))
        painter.drawEllipse(point,2.1,2.1)
        painter.translate(eye)
        shape = QPainterPath(QPointF(-10,0))
        shape.cubicTo(-4,-8,4,-8,10,0)
        shape.cubicTo(4,8,-4,8,-10,0)
        painter.setBrush(dark)
        painter.setPen(QPen(light,1.6))
        painter.drawPath(shape)
        painter.setPen(Qt.NoPen)
        painter.setBrush(light)
        painter.drawEllipse(QPointF(),2.9,2.9)
        painter.restore()


def review_locations(card):
    """Normalized fixations on visible pixels, never on a hidden source image."""
    if card.image.isNull():
        return ((.5,.5),)
    if card.key=="Web":
        return ((.28,.22),(.64,.24),(.32,.44),(.65,.47),(.39,.67))
    image = card.image.toImage().scaled(64,48,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
    image = image.convertToFormat(QImage.Format_Grayscale8)
    gray = np.frombuffer(image.constBits(),np.uint8).reshape(48,image.bytesPerLine())[:,:64].astype(float)
    gy,gx = np.gradient(gray)
    edges = np.hypot(gx,gy)
    cells = [(edges[y:y+9,x:x+12].mean(),(x+6)/64,(y+4.5)/48)
             for y in range(3,39,9) for x in range(4,51,12)]
    points = [(.5,.5)]
    for energy,x,y in sorted(cells,reverse=True):
        if energy>1 and all(math.hypot(x-a,y-b)>.24 for a,b in points):
            points.append((x,y))
        if len(points)==4:
            break
    return tuple(points)
