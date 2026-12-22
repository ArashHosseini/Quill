"""Surface attachments and inverse controls for the GNM v4 expression basis."""
from dataclasses import dataclass

import numpy as np
from gnm.shape import gnm_landmarks


@dataclass(frozen=True)
class Handle:
    name: str
    vertex: int
    region: str
    channel: int | None = None


class ExpressionRig:
    def __init__(self, model):
        names = model.expression_names
        self.channels = {
            region: np.array([i for i, name in enumerate(names) if name.startswith(prefix)])
            for region, prefix in [("left", "left_eye_region_"), ("right", "right_eye_region_"),
                                   ("mouth", "lower_face_region_"), ("tongue", "tongue"),
                                   ("pupil", "pupils_")]
        }
        basis = model.expression_basis
        template = model.template_vertex_positions
        self.direct = [None] * len(names)
        for region, channels in self.channels.items():
            group = {"tongue": "tongue", "pupil": "eye_interiors"}.get(region, "skin_exterior")
            candidates = model.vertex_group_indices(group)
            for i in channels:
                offsets = basis[i, candidates]
                anchor = candidates[np.einsum("ij,ij->i", offsets, offsets).argmax()]
                self.direct[i] = Handle(names[i], anchor, region, i)
        if any(handle is None for handle in self.direct):
            raise ValueError("Unmapped GNM expression channel")

        lm = gnm_landmarks.load_landmarks(gnm_landmarks.GNMLandmarksType.HEAD_SPARSE_68)
        vertices = lm.indices[np.arange(len(lm.indices)), lm.weights.argmax(axis=1)]
        self.face = []
        for i, name in [(17, "Outer brow"), (19, "Brow arch"), (21, "Inner brow"),
                        (22, "Inner brow"), (24, "Brow arch"), (26, "Outer brow"),
                        (37, "Upper lid"), (41, "Lower lid"), (44, "Upper lid"), (46, "Lower lid"),
                        (30, "Nose tip"), (31, "Nostril"), (35, "Nostril"),
                        (48, "Mouth corner"), (54, "Mouth corner"), (49, "Upper lip"),
                        (53, "Upper lip"), (56, "Lower lip"), (58, "Lower lip"),
                        (51, "Upper lip"), (57, "Lower lip"), (8, "Chin")]:
            vertex = vertices[i]
            side = "left" if template[vertex, 0] > 0 else "right"
            paired = i not in (30, 51, 57, 8)
            self.face.append(Handle(f"{side.title()} {name.lower()}" if paired else name,
                                    vertex, side if 17 <= i <= 26 or 36 <= i <= 47 else "mouth"))
        for side in ("left", "right"):
            ids = model.vertex_group_indices(side + "_cheek_region")
            midpoint = template[ids].mean(axis=0)
            anchor = ids[np.linalg.norm(template[ids] - midpoint, axis=1).argmin()]
            self.face.append(Handle(side.title() + " cheek", anchor, "mouth"))
        pupil = self.direct[self.channels["pupil"][0]]
        self.face.append(Handle("Pupil dilation · both eyes", pupil.vertex, "pupil", pupil.channel))

        ids = model.vertex_group_indices("tongue")
        self.tongue = []
        for label, point in [("Tip", (0, .233, .118)), ("Left edge", (.02, .235, .09)),
                             ("Right edge", (-.02, .235, .09)), ("Blade", (0, .24, .098)),
                             ("Back", (0, .24, .065))]:
            vertex = ids[np.linalg.norm(template[ids] - point, axis=1).argmin()]
            self.tongue.append(Handle("Tongue " + label.lower(), vertex, "tongue"))
        self.basis = basis

    def drag_map(self, handle, skin_rotations, other_handles):
        """Map world-space displacement to regional weights, softly holding nearby controls."""
        channels = self.channels[handle.region]
        anchors = [handle] + [other for other in other_handles if other != handle
                              and other.region == handle.region and other.channel is None]
        vertices = [h.vertex for h in anchors]
        columns = self.basis[channels[:, None], vertices].transpose(1, 2, 0)
        jacobian = skin_rotations[vertices] @ columns
        jacobian[1:] *= 0.30
        rows = jacobian.reshape(-1, len(channels)).astype(float)
        # Ridge damping limits amplification along poorly supported directions.
        damping = max(np.linalg.norm(rows[:3], ord=2) * 0.065, 0.00005)
        gram = rows @ rows.T
        gram.flat[::len(gram) + 1] += damping ** 2
        target = np.eye(len(gram), 3)
        return channels, rows.T @ np.linalg.solve(gram, target)
