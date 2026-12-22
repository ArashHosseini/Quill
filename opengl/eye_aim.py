"""Independent world-space eye targets for GNM Head."""
import numpy as np
from scipy.spatial.transform import Rotation


class EyeAim:
    def __init__(self, model):
        self.model = model
        names = list(model.joint_names)
        self.eyes = [names.index(name) for name in ("left_eye", "right_eye")]
        pupils = model.vertex_group_indices("pupils")
        ids = [np.intersect1d(pupils, model.vertex_group_indices(names[j])) for j in self.eyes]
        # Average the same pupil vertices used by the renderer before skinning.
        self.neutral = np.array([model.template_vertex_positions[i].mean(0) for i in ids])
        self.identity_basis = np.stack([model.vertex_identity_basis[:, i].mean(1) for i in ids], axis=1)
        self.expression_basis = np.stack([model.expression_basis[:, i].mean(1) for i in ids], axis=1)
        self.targets = {}
        self.parent_position = None
        self.reference = {}  # Manual eye orientation when the artist grabs a target.
        self.distance = {j: .20 for j in self.eyes}

    def grab_parent(self, rotations):
        """Engage both look-at constraints and snapshot offsets at mouse-down."""
        for j in self.eyes:
            self.reference.setdefault(j, rotations[j].copy())
        return {j: self.targets[j] - self.parent_position for j in self.eyes}

    def move_parent(self, position, offsets):
        self.parent_position = position
        for j, offset in offsets.items():
            self.targets[j] = position + offset

    def release(self, joint):
        self.reference.pop(joint, None)

    def reset(self):
        self.reference.clear()
        self.parent_position = None
        for j in self.eyes:
            self.distance[j] = .20

    def solve(self, view, joints, frames):
        """Return whether the supplied joint rotations were changed by tracking."""
        m = self.model
        pupils = (self.neutral + np.einsum("i,iec->ec", view.identity, self.identity_basis)
                  + np.einsum("i,iec->ec", view.expression, self.expression_basis))
        changed = False
        for eye, j in enumerate(self.eyes):
            forward = pupils[eye] - joints[j]
            forward /= max(np.linalg.norm(forward), 1e-10)
            origin = frames[j, :3, 3]
            if j not in self.reference:
                self.targets[j] = origin + self.distance[j] * (frames[j, :3, :3] @ forward)
                continue
            ray = self.targets[j] - origin
            length = np.linalg.norm(ray)
            if length < 1e-6:
                continue  # The direction is undefined at the pivot.
            self.distance[j] = length
            basis = np.eye(3)
            if m.rotation_frame.value == "bone_aligned":
                basis = m.bone_aligned_template_joint_orientations[j]
            parent = frames[m.joint_parent_indices[j], :3, :3]
            desired = basis.T @ parent.T @ (ray / length)
            reference = Rotation.from_rotvec(self.reference[j])
            start = reference.apply(basis.T @ forward)
            axis = np.cross(start, desired)
            sine = np.linalg.norm(axis)
            cosine = np.dot(start, desired)
            if sine < 1e-8 and cosine < 0:
                # A half turn admits many axes. Choose one perpendicular to gaze.
                axis = np.cross(start, np.eye(3)[np.argmin(np.abs(start))])
                axis /= np.linalg.norm(axis)
            else:
                axis /= max(sine, 1e-12)
            swing = Rotation.from_rotvec(axis * np.arctan2(sine, cosine))
            value = (swing * reference).as_rotvec().astype("f4")
            if not np.array_equal(value, view.rotations[j]):
                view.rotations[j] = value
                changed = True
        if self.parent_position is None:
            self.parent_position = np.mean([self.targets[j] for j in self.eyes], axis=0).astype(float)
        return changed
