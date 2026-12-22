"""Screen-space drawing for pickable expression controls attached to mesh vertices."""
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

COLORS = {"left": "#81dbc8", "right": "#81dbc8", "mouth": "#ffb783",
          "tongue": "#ff94b5", "pupil": "#f0d26c"}


# Nearby label positions, searched from the surface anchor outwards.
_angles = np.arange(16) * (2 * np.pi / 16)
_marker_offsets = np.vstack([np.zeros((1, 2)), *(r * np.column_stack((np.cos(_angles), np.sin(_angles)))
                                                for r in range(10, 111, 6))])


class RigOverlay(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.view = view
        self.points = np.empty((0, 2))
        self.handles = []
        self.hover = None
        self.opacity = 1.0

    def project(self, handles, vertices, matrix):
        self.handles = handles
        ids = [h.vertex for h in handles]
        clip = vertices[ids] @ matrix.T
        ndc = clip[:, :2] / clip[:, 3:4]
        self.points = (ndc * [1, -1] + 1) * [self.width()/2, self.height()/2]
        self.points[clip[:, 3] <= 0] = np.nan
        self.anchors = self.points.copy()
        if self.view.combined_handles:
            self.space_markers()
        self.update()

    def space_markers(self):
        # Keep small handles clear of pose rings and of each other. Short leaders
        # retain the exact attachment on the mesh, including inside the mouth.
        rig = self.view.pose_rig
        placed = list(rig.aim_points.values())
        order = list(range(len(self.points)))
        drag = self.view.drag
        if drag and "marker_offset" in drag:
            i = self.handles.index(drag["handle"])
            self.points[i] += drag["marker_offset"]
            placed.append(self.points[i])
            order.remove(i)
        # Test all fixed obstacles together. Resolve collisions with preceding
        # handles in the same order as picking, starting at each exact anchor.
        size = np.array([self.width(), self.height()])
        xy = self.anchors[:,None,:]+_marker_offsets
        x,y = xy[:,:,0],xy[:,:,1]
        valid = (x>=7)&(y>=7)&(x<=size[0]-7)&(y<=size[1]-7)
        for center,radius in zip(rig.centers,rig.radius):
            if np.isfinite(center).all():
                valid &= (x-center[0])**2+(y-center[1])**2 > (radius+9)**2
        if np.isfinite(rig.move_center).all():
            valid &= (abs(x-rig.move_center[0])>20)|(abs(y-rig.move_center[1])>20)
        if rig.gaze_point is not None:
            valid &= (abs(x-rig.gaze_point[0])>33)|(abs(y-rig.gaze_point[1])>20)
        for point in placed:
            valid &= (x-point[0])**2+(y-point[1])**2 >= 256
        inside = ((self.anchors>=0)&(self.anchors<=size)).all(axis=1)
        for i in order:
            if not inside[i]:
                continue
            if valid[i].any():
                self.points[i] = xy[i,valid[i].argmax()]
            px,py = self.points[i]
            valid[i+1:] &= (x[i+1:]-px)**2+(y[i+1:]-py)**2 >= 256

    def pick(self, point):
        if self.opacity == 0:
            return None
        if len(self.points):
            distances = np.linalg.norm(self.points - [point.x(), point.y()], axis=1)
            distances = np.nan_to_num(distances, nan=np.inf)
            i = distances.argmin()
            if distances[i] <= 9:
                return self.handles[i]
        if self.view.shows_pose and len(self.view.pose_rig.centers):
            return self.view.pose_rig.pick(point)
        return None

    def paintEvent(self, event):
        if self.opacity == 0:
            return
        painter = QPainter(self)
        painter.setOpacity(self.opacity)
        painter.setRenderHint(QPainter.Antialiasing)
        if self.view.shows_pose:
            selected = self.view.drag["handle"] if self.view.drag else self.hover
            self.view.pose_rig.draw(painter, selected)
        if self.view.combined_handles:
            for h, anchor, point in zip(self.handles, self.anchors, self.points):
                if np.linalg.norm(anchor - point) >= 1:
                    color = QColor(COLORS[h.region])
                    color.setAlpha(165)
                    painter.setPen(QPen(color, 1))
                    painter.drawLine(QPointF(*anchor), QPointF(*point))
        for h, xy in zip(self.handles, self.points):
            if not np.isfinite(xy).all():
                continue
            center = QPointF(*xy)
            selected = h == self.hover or (self.view.drag and h == self.view.drag["handle"])
            radius = 7 if selected else 5
            color = QColor("white" if selected else COLORS[h.region])
            painter.setBrush(QColor(30, 34, 36, 90))
            for stroke, width in [(QColor(20, 24, 25, 205), 3.6), (color, 1.6)]:
                painter.setPen(QPen(stroke, width))
                if h.channel is None:
                    painter.drawEllipse(center, radius, radius)
                else:
                    painter.drawPolygon(QPolygonF([center + QPointF(dx, dy) for dx, dy in
                                                   [(0, -radius-1), (radius+1, 0), (0, radius+1), (-radius-1, 0)]]))
            if selected or len(self.handles) == 1:
                label = h.name
                if h.channel is not None:
                    label += f"  {self.view.expression[h.channel]:+.2f}"
                rect = painter.fontMetrics().boundingRect(label).adjusted(-6, -3, 6, 3)
                rect.moveBottomLeft((center + QPointF(10, -5)).toPoint())
                rect.moveLeft(max(0, min(rect.left(), self.width() - rect.width())))
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("#263034"))
                painter.drawRoundedRect(rect, 4, 4)
                painter.setPen(Qt.white)
                painter.drawText(rect, Qt.AlignCenter, label)
