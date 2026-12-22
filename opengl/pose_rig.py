"""Camera-relative manipulators for GNM joint rotations and global translation."""
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen
from scipy.spatial.transform import Rotation


@dataclass(frozen=True)
class PoseHandle:
    joint: int
    action: str


class PoseRig:
    def __init__(self, names, parents):
        self.names = list(names)
        self.parents = parents
        self.root = list(parents).index(-1)
        self.centers = np.empty((0, 2))
        self.radius = np.array([18 if "eye" in n else 26 for n in names])
        self.aim_points = {}
        self.gaze = PoseHandle(self.root, "gaze")
        self.gaze_point = None
        self.move = PoseHandle(self.root, "move")

    def project(self, matrix, pivots, size, targets, parent_position):
        clip = pivots @ matrix[:, :3].T + matrix[:, 3]
        self.centers = (clip[:, :2] / clip[:, 3:4] * [1, -1] + 1) * size / 2
        self.centers[clip[:, 3] <= 0] = np.nan
        self.move_center = self.centers[self.root] + [-56, 8]
        self.aim_points.clear()
        self.aim_anchors = {}
        for j, target in targets.items():
            clip = matrix[:, :3] @ target + matrix[:, 3]
            if not np.isfinite(self.centers[j]).all():
                continue
            screen = self.centers[j].copy()
            if clip[3] > .001:
                screen = (clip[:2] / clip[3] * [1, -1] + 1) * size / 2
            anchor = np.clip(screen, 14, size-14)
            self.aim_anchors[j] = anchor
            # Keep selectable handles for coincident targets and foreshortened
            # aim lines. A short leader connects any displaced handle.
            offsets = [(0, 0), (0, -36), (36, 0), (-36, 0), (0, 36),
                       (-42, -38), (42, -38), (42, 38), (-42, 38)]
            for offset in offsets:
                point = np.clip(anchor + offset, 14, size-14)
                if np.any(np.linalg.norm(self.centers - point, axis=1) < self.radius + 13):
                    continue
                if np.max(np.abs(point - self.move_center)) < 22:
                    continue
                if all(np.linalg.norm(point - p) >= 24 for p in self.aim_points.values()):
                    break
            self.aim_points[j] = point

        self.gaze_point = None
        if self.aim_points:
            clip = matrix[:, :3] @ parent_position + matrix[:, 3]
            anchor = np.mean(list(self.aim_points.values()), axis=0)
            if clip[3] > .001:
                anchor = (clip[:2] / clip[3] * [1, -1] + 1) * size / 2
            # Reserve enough room for the label and the child targets even
            # when all three project to a single pixel.
            anchor = np.clip(anchor, [26, 13], size-[26, 13])
            offsets = [(0, 0), (0, -30), (0, 30), (-58, 0), (58, 0)]
            offsets.extend((x, y) for y in range(-90, 91, 30) for x in range(-108, 109, 36))
            def clearance(centers, point):
                return np.linalg.norm(np.maximum(np.abs(centers-point) - [24, 11], 0), axis=-1)
            for offset in offsets:
                point = np.clip(anchor + offset, [26, 13], size-[26, 13])
                if np.any(clearance(self.centers, point) < self.radius + 6):
                    continue
                if clearance(self.move_center, point) < 18 or np.any(clearance(list(self.aim_points.values()), point) < 14):
                    continue
                self.gaze_point = point
                break

    def pick(self, point):
        xy = np.array([point.x(), point.y()])
        if self.gaze_point is not None and np.all(np.abs(xy-self.gaze_point) <= [24, 11]):
            return self.gaze
        for j, center in self.aim_points.items():
            if np.linalg.norm(xy - center) <= 11:
                return PoseHandle(j, "aim")
        if np.max(np.abs(xy - self.move_center)) <= 12:
            return self.move
        distances = np.linalg.norm(self.centers - xy, axis=1)
        errors = np.abs(distances - self.radius)
        candidates = np.flatnonzero(distances <= self.radius + 5)
        if candidates.size:
            # At overlapping projections prefer a visible stroke or its center.
            j = int(candidates[np.nanargmin(np.minimum(errors, distances)[candidates])])
            return PoseHandle(j, "roll" if distances[j] >= self.radius[j] - 5 else "turn")
        return None

    def draw(self, painter, selected):
        if not len(self.centers):
            return
        painter.setBrush(Qt.NoBrush)
        if self.gaze_point is not None:
            center = QPointF(*self.gaze_point)
            painter.setPen(QPen(QColor("#a987cc"), 1, Qt.DotLine))
            for point in self.aim_points.values():
                painter.drawLine(center, QPointF(*point))
            box = QRectF(center.x()-24, center.y()-11, 48, 22)
            painter.setPen(QPen(QColor("white" if selected == self.gaze else "#dcc2ff"), 1.8))
            painter.setBrush(QColor(48, 33, 63, 235))
            painter.drawRoundedRect(box, 7, 7)
            painter.drawText(box, Qt.AlignCenter, "Gaze")
        for j, xy in self.aim_points.items():
            center = QPointF(*xy)
            color = QColor("white" if selected == PoseHandle(j, "aim") else "#d2a3ff")
            painter.setPen(QPen(color, 1.3, Qt.DashLine))
            anchor = QPointF(*self.aim_anchors[j])
            painter.drawLine(QPointF(*self.centers[j]), anchor)
            painter.drawLine(anchor, center)
            painter.setBrush(QColor(34, 24, 42, 185))
            painter.setPen(QPen(color, 2))
            painter.drawRect(QRectF(center.x()-8, center.y()-8, 16, 16))
            painter.drawText(QRectF(center.x()-8, center.y()-8, 16, 16), Qt.AlignCenter, self.names[j][0].upper())
        painter.setBrush(Qt.NoBrush)
        for j, xy in enumerate(self.centers):
            if not np.isfinite(xy).all():
                continue
            center = QPointF(*xy)
            r = float(self.radius[j])
            active = isinstance(selected, PoseHandle) and selected.joint == j and selected != self.move
            for color, width in [(QColor(20, 28, 32, 205), 3.8),
                                 (QColor("white" if active else "#83ded5"), 1.65)]:
                painter.setPen(QPen(color, width))
                painter.drawEllipse(center, r, r)
                for dx, dy in [(5, 0), (0, 5)]:
                    step = QPointF(dx, dy)
                    painter.drawLine(center-step, center+step)
                painter.drawLine(center+QPointF(0, -r+3), center+QPointF(0, -r-3))
            if active or "eye" not in self.names[j]:
                painter.drawText(center + QPointF(r+5, 4), self.names[j].replace("_", " ").title())
        if np.isfinite(self.move_center).all():
            center = QPointF(*self.move_center)
            end = QPointF(*self.centers[self.root])
            color = QColor("white" if selected == self.move else "#f2c774")
            painter.setPen(QPen(color, 1.5))
            painter.drawLine(center + QPointF(11, 0), end - QPointF(self.radius[self.root], 0))
            painter.setBrush(QColor(30, 34, 36, 140))
            painter.drawRoundedRect(QRectF(center.x()-10, center.y()-10, 20, 20), 2, 2)
            painter.drawLine(center-QPointF(5, 0), center+QPointF(5, 0))
            painter.drawLine(center-QPointF(0, 5), center+QPointF(0, 5))
            painter.drawText(center+QPointF(-26, 28), "Position")

    def begin(self, view, handle, point, depth):
        j = handle.joint
        parent = self.parents[j]
        frame = view.joint_frames[parent, :3, :3] if parent >= 0 else np.eye(3)
        if view.model.rotation_frame.value == "bone_aligned":
            frame = frame @ view.model.bone_aligned_template_joint_orientations[j]
        pivot = view.joint_frames[j, :3, 3]
        offsets = None
        if handle == self.gaze:
            pivot = view.eye_aim.parent_position.copy()
            offsets = view.eye_aim.grab_parent(view.rotations)
        elif handle.action == "aim":
            pivot = view.eye_aim.targets[j].copy()
            view.eye_aim.reference.setdefault(j, view.rotations[j].copy())
        clip_w = max(.02, abs(view.mvp[3, :3] @ pivot + view.mvp[3, 3]))
        scale = 2 * clip_w / (view.height() * np.linalg.norm(view.mvp[1, :3]))
        return dict(handle=handle, point=point, depth=depth, scale=scale,
                    center=self.centers[j].copy(), basis=view.camera_rotation.T.copy(),
                    joint_frame=frame.copy(), initial_rotation=view.rotations[j].copy(),
                    child_offsets=offsets,
                    initial_position=pivot.copy() if handle.action in ("aim", "gaze") else view.translation.copy())

    def apply(self, view, drag, point):
        handle = drag["handle"]
        delta = point - drag["point"]
        dx, dy = delta.x(), delta.y()
        basis = drag["basis"]
        if handle.action in ("move", "aim", "gaze"):
            offset = np.array([0, 0, -dy] if drag["depth"] else [dx, -dy, 0])
            position = drag["initial_position"] + basis @ offset * drag["scale"]
            if handle == self.gaze:
                view.eye_aim.move_parent(position, drag["child_offsets"])
            elif handle.action == "aim":
                view.eye_aim.targets[handle.joint] = position
            else:
                view.translation[:] = np.clip(position, -.2, .2)
            return
        if handle.action == "roll":
            start = drag["point"]
            a = np.array([start.x(), start.y()]) - drag["center"]
            b = a + [dx, dy]
            # Screen Y increases downward, reversing the signed angle.
            angle = np.arctan2(a[1]*b[0] - a[0]*b[1], a @ b)
            screen_rotation = [0, 0, angle]
        else:
            screen_rotation = [dy * .009, dx * .009, 0]
        axis_angle = drag["joint_frame"].T @ (basis @ screen_rotation)
        rotation = Rotation.from_rotvec(axis_angle) * Rotation.from_rotvec(drag["initial_rotation"])
        view.eye_aim.release(handle.joint)
        limit = np.pi if handle.joint in view.eye_aim.eyes else 1.57
        view.rotations[handle.joint] = np.clip(rotation.as_rotvec(), -limit, limit)
