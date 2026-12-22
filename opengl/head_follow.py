"""Delayed, additive head motion for sustained off-center eye targets."""
import numpy as np
from scipy.spatial.transform import Rotation


class HeadFollow:
    def __init__(self, model):
        self.joint = list(model.joint_names).index("head")
        self.enabled = True
        self.delay = .18
        self.comfort = np.deg2rad([18., 14.])  # Yaw, elevation in head space.
        self.max_turn = np.deg2rad([50., 32.])
        self.reset()

    def reset(self):
        self.base = None
        self.output = None
        self.angle = np.zeros(2)
        self.velocity = np.zeros(2)
        self.previous_time = None
        self.direction = None
        self.since = None

    def step(self, view, joints, now):
        """Write the composed head pose and report whether another tick is needed."""
        joint = self.joint
        current = view.rotations[joint]
        if self.output is not None and not np.array_equal(current, self.output):
            self.reset()  # A manual edit establishes a new authored pose.
        aim = view.eye_aim
        if self.base is None:
            if not self.enabled or not aim.reference:
                return False
            self.base = current.copy()
        dt = 0 if self.previous_time is None else min(now - self.previous_time, .08)
        self.previous_time = now
        demand = np.zeros(2)
        if self.enabled and aim.reference:
            # Measure from the authored pose. Using the followed pose here would
            # switch the follow off as soon as the head helped the eyes.
            authored = view.rotations.copy()
            authored[joint] = self.base
            frames = view.model.joint_transforms_world(joints, authored, view.translation)
            rays = [aim.targets[j] - frames[j, :3, 3] for j in aim.reference]
            directions = [ray / np.linalg.norm(ray) for ray in rays if np.linalg.norm(ray) > 1e-6]
            if directions:
                x, y, z = frames[joint, :3, :3].T @ np.mean(directions, axis=0)
                demand = np.array([np.arctan2(x, z), np.arctan2(y, np.hypot(x, z))])

        # A question warrants turning to face the lens even at a slight orbit.
        attention = getattr(getattr(view,"performance",None),"attention",None)
        contact = getattr(attention,"contact",False)
        reach = np.linalg.norm(demand / (np.deg2rad(3.) if contact else self.comfort))
        threshold = .85 if self.direction is not None else 1.
        waiting = False
        goal = np.zeros(2)
        if reach >= threshold:
            direction = demand / np.linalg.norm(demand)
            if self.direction is None or self.direction @ direction < 0:
                self.since = now
            self.direction = direction
            waiting = now - self.since < self.delay
            if not waiting:
                goal = np.clip(demand * (1 - .75 / reach), -self.max_turn, self.max_turn)
        else:
            self.direction = self.since = None

        # Exact critically damped spring step for a fixed goal over this frame.
        rate = 11.
        error = self.angle - goal
        slope = self.velocity + rate * error
        decay = np.exp(-rate * dt)
        self.angle = goal + (error + slope * dt) * decay
        self.velocity = (self.velocity - rate * slope * dt) * decay
        moving = np.max(np.abs(self.angle - goal)) > 1e-4 or np.max(np.abs(self.velocity)) > 1e-3
        if not moving:
            self.angle = goal.copy()
            self.velocity.fill(0)
        yaw, elevation = self.angle
        if np.any(self.angle):
            offset = Rotation.from_euler("YX", [yaw, -elevation])
            if view.model.rotation_frame.value == "bone_aligned":
                bone = Rotation.from_matrix(view.model.bone_aligned_template_joint_orientations[joint])
                offset = bone.inv() * offset * bone
            current[:] = np.clip((Rotation.from_rotvec(self.base) * offset).as_rotvec(), -1.57, 1.57)
        else:
            current[:] = self.base
        self.output = current.copy()
        if not (waiting or moving or np.any(goal)):
            self.reset()
        return waiting or moving
