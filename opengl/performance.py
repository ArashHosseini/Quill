"""A timed reaction performance for the GNM expression and gaze rigs."""
from bisect import bisect_right

import numpy as np
from emotion_score import BEATS, LANDMARK_OFFSETS
from scipy.spatial.transform import Rotation, Slerp
from gnm.shape import gnm_landmarks
from gnm.shape.semantic_sampler import Expression as E, ExpressionSampler


def ease(x):
    x = float(np.clip(x, 0, 1))
    return x * x * x * (10 + x * (-15 + 6*x))


def thinking_lids(age):
    """Unhurried closure, a short look down between breaths, then refocus."""
    first = ease((age-.18)/.48) * (1-ease((age-3.52)/.74))
    second = ease((age-4.81)/.58) * (1-ease((age-6.64)/.85))
    return first + second


def stabilize_head(time, rotations, tracked):
    """Smooth captured orientation on the source clock before playback or seeking."""
    q = Rotation.from_rotvec(rotations).as_quat()
    valid = np.ones(len(time), dtype=bool) if tracked is None else tracked.astype(bool).copy()
    indices = np.flatnonzero(valid)
    # Bridge a brief loss only if the two sightings are close in time and angle.
    for k in np.flatnonzero(np.diff(indices) > 1):
        a, b = indices[k:k+2]
        if time[b]-time[a] <= .21 and abs(q[a] @ q[b]) > np.cos(np.deg2rad(15)):
            bridge = Slerp(time[[a,b]], Rotation.from_quat(q[[a,b]]))
            q[a+1:b] = bridge(time[a+1:b]).as_quat()
            valid[a+1:b] = True

    # Quaternions q and -q denote the same orientation. Keep adjacent samples
    # on the same hemisphere before averaging, including across 180-degree turns.
    dot = np.sum(q[1:]*q[:-1], axis=1)
    q[1:] *= np.cumprod(np.where(dot < 0, -1., 1.))[:,None]
    cuts = (valid[1:] != valid[:-1]) | (np.diff(time) > .21) | (np.abs(dot) < np.cos(np.deg2rad(15)))
    bounds = np.r_[0, np.flatnonzero(cuts)+1, len(time)]
    out = q.copy()
    sigma = .072  # Seconds. A centered window avoids delaying the head behind the face.
    for start, end in zip(bounds[:-1], bounds[1:]):
        if not valid[start]:
            if start:
                out[start:end] = out[start-1]
            continue
        times = time[start:end]
        lo = times.searchsorted(times-3*sigma) + start
        hi = times.searchsorted(times+3*sigma, side="right") + start
        for i, (a,b) in enumerate(zip(lo,hi), start):
            weights = np.exp(-.5*((time[a:b]-time[i])/sigma)**2)
            mean = weights @ q[a:b]
            out[i] = mean/np.linalg.norm(mean)
    return out


class MotionTake:
    """Timed expression, head pose and binocular gaze curves for GNM Head v4."""
    def __init__(self, path):
        with np.load(path, allow_pickle=False) as data:
            self.time = data["time"]
            self.face = data["expression"]
            self.head = data["head"]
            self.gaze = data["gaze"]
            self.translation = data["translation"]
            self.source = str(data["source"]) if "source" in data else None
            self.tracked = data["tracked"] if "tracked" in data else None
            self.stage_frames = data["stage_frames"] if "stage_frames" in data else np.array([], dtype=int)
            self.stage_names = data["stage_names"] if "stage_names" in data else np.array([], dtype=str)
            duration = float(data["duration"]) if "duration" in data else None
        n = len(self.time)
        if n < 2 or self.time.shape != (n,) or self.time[0] != 0 or not np.all(np.diff(self.time)>0):
            raise ValueError("The take must contain increasing frame times starting at zero.")
        for values, shape in ((self.time, (n,)), (self.face,(n,383)), (self.head,(n,3)),
                              (self.gaze,(n,2,3)), (self.translation,(n,3))):
            if values.shape != shape or not np.isfinite(values).all():
                raise ValueError("The motion curves do not match GNM Head v4.")
        if self.tracked is not None and self.tracked.shape != (n,):
            raise ValueError("Invalid tracking mask.")
        if (self.stage_frames.ndim != 1 or self.stage_names.shape != self.stage_frames.shape
                or self.stage_frames.dtype.kind not in "iu" or self.stage_names.dtype.kind != "U"
                or (self.stage_frames.size and (self.stage_frames[0] != 0 or self.stage_frames[-1] >= n
                        or np.any(self.stage_frames[1:] <= self.stage_frames[:-1])))):
            raise ValueError("Invalid performance stage markers.")
        self.duration = duration if duration is not None else float(self.time[-1]) + .55
        if not np.isfinite(self.duration) or self.duration <= self.time[-1]:
            raise ValueError("Invalid take duration.")
        self.head_quaternions = stabilize_head(self.time, self.head, self.tracked)

    def interval(self, elapsed):
        return curve_interval(self.time, elapsed % self.duration, self.source is None)


def curve_interval(times, t, loop=False):
    if t >= times[-1]:
        return (-1, 0, ease((t-times[-1])/.55)) if loop else (-1,-1,0.)
    j = times.searchsorted(t, side="right")
    i = j-1
    return i, j, (t-times[i])/(times[j]-times[i])


def interpolate(values, interval):
    i, j, weight = interval
    return values[i] + weight*(values[j]-values[i])


class CapturedPerformance:
    """Playback of an explicitly imported video or motion file."""
    def __init__(self, view, take):
        self.take = take
        self.update_identity(view)
        self.head = view.model.joint_names.index("head")
        self.base = Rotation.from_rotvec(view.rotations[self.head])
        self.start_expression = view.expression.copy()
        self.start_rotations = view.rotations.copy()
        self.intensity = .85

    def update_identity(self, view):
        self.joints = view.model.joint_positions_bind_pose(view.identity)

    def pose(self, view, face, rotation, directions, entry=1.):
        view.expression[:] = (1-entry)*self.start_expression + entry*np.clip(face*self.intensity,-3,3)
        view.translation.fill(0)
        view.rotations[self.head] = (self.base * rotation).as_rotvec()
        frames = view.model.joint_transforms_world(self.joints, view.rotations, view.translation)
        aim = view.eye_aim
        for joint, ray in zip(aim.eyes, directions):
            aim.reference.setdefault(joint, self.start_rotations[joint].copy())
            aim.targets[joint] = frames[joint,:3,3] + frames[self.head,:3,:3] @ ray * .55
        aim.parent_position = np.mean([aim.targets[j] for j in aim.eyes], axis=0)
        view.request_deform()

    def apply(self, view, time):
        take = self.take
        interval = take.interval(time)
        entry = ease(time/.35) if take.source is None else 1.
        face = interpolate(take.face, interval)
        i, j, blend = interval
        a, b = take.head_quaternions[[i,j]]
        if a @ b < 0:
            b = -b
        self.pose(view, face, Rotation.from_quat(a + blend*(b-a)), interpolate(take.gaze, interval), entry)
        if take.stage_frames.size:
            frame = len(take.time)-1 if i < 0 else i
            return str(take.stage_names[take.stage_frames.searchsorted(frame, side="right")-1])
        return "Video performance" if take.source is not None else "Recorded take"


def refine_reactions(model, lm, channels, shapes):
    """Fit small stage-specific offsets with the same basis as the surface rig."""
    heights = np.einsum('ijk,jk->ij',model.expression_basis[:,lm.indices,1],lm.weights)*1000
    def solver(ids,points):
        a = heights[ids][:,points].T
        return np.linalg.solve(a@a.T+.10*np.eye(len(points)),a).T
    upper = np.r_[channels["left"],channels["right"]]
    lower = channels["mouth"]
    eyes = solver(upper,[17,19,21,22,24,26,37,38,43,44,40,41,46,47])
    lips = solver(lower,[48,54,51,57,62,66,8,33])
    for beat,shape in zip(BEATS,shapes):
        if beat.name not in LANDMARK_OFFSETS:
            continue
        *brows,left,right,gap = LANDMARK_OFFSETS[beat.name]
        shape[upper] += eyes @ (brows+[gap*.65]*4+[-gap*.35]*4)
        shape[lower] += lips @ [left,right,0,0,0,0,0,0]


class FacePerformance:
    fixation_distance = .55

    def __init__(self, view, rng=None):
        self.rng = np.random.default_rng() if rng is None else rng
        model = view.model
        self.channels = view.rig.channels
        sampler = ExpressionSampler()
        labels = {label for beat in BEATS for label, _ in beat.expression + beat.eyes}
        labels.update(beat.accent[2] for beat in BEATS)
        labels.update((E.WINK_LEFT, E.WINK_RIGHT, E.LIPS_ROLL_IN, E.BLOW))
        self.poses = {label: sampler.sample_expression(label, 12, self.rng).mean(0) for label in sorted(labels)}
        if any(len(p) != model.expression_dim for p in self.poses.values()):
            raise ValueError("Semantic expressions do not match the loaded head")
        def blend(items):
            return sum(weight*self.poses[label] for label, weight in items)
        self.shapes = np.array([blend(beat.expression) for beat in BEATS])
        upper = np.r_[self.channels["left"], self.channels["right"]]
        for shape,beat in zip(self.shapes,BEATS):
            if beat.eyes:
                shape[upper] = blend(beat.eyes)[upper]

        self.neck = list(model.joint_names).index("neck")
        self.head = list(model.joint_names).index("head")
        self.neck_rest = view.rotations[self.neck].copy()
        self.start_expression = view.expression.copy()
        self.start_rotations = view.rotations.copy()
        # Pre-project the neutral gaps and the identity basis to the lid landmarks.
        # Slider changes then need just two dot products and the joint frames.
        lm = gnm_landmarks.load_landmarks(gnm_landmarks.GNMLandmarksType.HEAD_SPARSE_68)
        refine_reactions(model,lm,self.channels,self.shapes)
        self.lid_basis = []
        for region, wink, top, bottom in [("left", E.WINK_LEFT, [43,44], [47,46]),
                                          ("right", E.WINK_RIGHT, [37,38], [41,40])]:
            ids = self.channels[region]
            def aperture(vertices):
                def height(indices):
                    y = vertices[...,lm.indices[indices],1]
                    return (y*lm.weights[indices]).sum(axis=-1).mean(axis=-1)
                return height(top)-height(bottom)
            gap = aperture(model.template_vertex_positions)
            delta = aperture(model.vertex_identity_basis)
            response = aperture(model.expression_basis)[ids]
            blink = self.poses[wink][ids].copy()
            blink *= .98 / max(-float(response @ blink), .0005)
            self.lid_basis.append((ids,gap,delta,response,blink))
        self.update_identity(view)
        self.cycle = -1
        self.ends = np.cumsum([b.seconds for b in BEATS])
        self.duration = float(self.ends[-1])
        self.intensity = .85
        # Smooth, band-limited drift. Drive coordinated muscle groups rather
        # than adding independent noise to hundreds of expression weights.
        self.drift_phase = self.rng.uniform(0.,2*np.pi,(7,3))
        self.drift_rate = 2*np.pi*self.rng.uniform(.72,1.28,(7,3))*[.36,1.14,2.52]

    def micro_motion(self, time, face):
        left,right,lip,gx,gy,pitch,roll = np.sin(
            self.drift_phase + self.drift_rate*time) @ [.56,.30,.14]
        for side,signal in (("left",left),("right",right)):
            ids = self.channels[side]
            face[ids] += .027*signal*self.poses[E.SURPRISE][ids]
        mouth = self.channels["mouth"]
        face[mouth] += .013*lip*self.poses[E.LIPS_ROLL_IN][mouth]
        return np.array([.50*gx,.34*gy]),np.array([.095*pitch,.058*roll])

    def update_identity(self, view):
        """Recalibrate on the starting frame without re-rolling the performance."""
        self.lids = []
        for ids,base,delta,response,blink in self.lid_basis:
            gap = max(.0005,base + delta @ view.identity)
            self.lids.append((ids,gap,response,blink*gap))
        model = view.model
        joints = model.joint_positions_bind_pose(view.identity)
        frames = model.joint_transforms_world(joints,self.start_rotations,view.translation)
        self.eye_center = frames[view.eye_aim.eyes,:3,3].mean(0)
        self.frame = frames[self.head,:3,:3].copy()

    def stage_time(self, index):
        # Land on the fully formed pose, before the first scheduled blink.
        start = self.ends[index-1] if index else 0.
        return start + BEATS[index].attack + .22

    def schedule(self, cycle):
        self.cycle = cycle
        rng = self.rng
        self.accents = rng.uniform(.91, 1.06, len(BEATS))
        self.eye_lead = rng.uniform(.012, .055, len(BEATS))
        self.blinks = []
        self.glances = []
        for i, beat in enumerate(BEATS):
            start = 0 if i == 0 else self.ends[i-1]
            # Change fixation first, then make one small correction within the hold.
            self.glances.append((max(0., start-.10), rng.uniform(.075, .14), np.array(beat.gaze)))
            for phase in sorted(rng.uniform(.28,.83,rng.integers(0,3))):
                if start+beat.seconds*phase - self.glances[-1][0] < .19:
                    continue
                self.glances.append((start+beat.seconds*phase, rng.uniform(.07,.12),
                                     np.array(beat.gaze) + rng.uniform([-2.3,-1.2], [2.3,1.2])))
            if beat.gesture!="breathe" and beat.name not in ("Surprise","Alarm","Playfulness") and (i == 0 or rng.random() < .83):
                onset = start + rng.uniform(max(beat.seconds*.35,beat.attack+.34),beat.seconds*.76)
                self.blinks.append((onset, rng.uniform(.054,.084), rng.uniform(.106,.165)))
                if beat.name in ("Relief","Composure","Shyness","Restraint") and rng.random() < .3:
                    self.blinks.append((onset+.32, .058, .13))
        self.glance_times = [event[0] for event in self.glances]
        self.blink_times = [event[0] for event in self.blinks]
        self.last_gaze = self.glances[-1][2]

    def sample(self, time):
        cycle, t = divmod(max(time, 0.), self.duration)
        if cycle != self.cycle:
            # Carry the previous resting pose and gaze across the loop boundary.
            self.previous_rest = (self.shapes[-1]*self.accents[-1] if self.cycle >= 0
                                  else np.zeros_like(self.shapes[0]))
            self.previous_gaze = self.last_gaze if self.cycle >= 0 else np.zeros(2)
            self.schedule(cycle)
        i = min(int(np.searchsorted(self.ends, t, side="right")), len(BEATS)-1)
        self.index = i
        beat = BEATS[i]
        age = t - (self.ends[i-1] if i else 0)
        previous = self.shapes[i-1]*self.accents[i-1] if i else self.previous_rest
        current = self.shapes[i]*self.accents[i]
        face = previous.copy()
        # The eyes register a reaction first. The mouth arrives later and the
        # two sides of the upper face have slightly different attack times.
        for region, lag in (("left", 0), ("right", self.eye_lead[i]), ("mouth", .105),
                            ("tongue", .13), ("pupil", .18)):
            ids = self.channels[region]
            face[ids] += (current[ids]-previous[ids])*ease((age-lag)/beat.attack)

        pitch,roll,yaw = self.add_accent(beat,age,face)
        tilt = np.array(BEATS[i-1].tilt, float)
        tilt += (np.array(beat.tilt)-tilt)*ease((age-.15)/(beat.attack+.42))
        k = bisect_right(self.glance_times,t)-1
        start,attack,target = self.glances[k]
        origin = self.glances[k-1][2] if k else self.previous_gaze
        gaze = origin + (target-origin)*ease((t-start)/attack)
        k = bisect_right(self.blink_times,t)-1
        blink = self.blinks[k] if k >= 0 else None
        return self.finish_pose(beat.name, time, face, gaze, tilt+[pitch,roll], yaw, t, blink,
                                1. if cycle else ease(time/.85),
                                closure=thinking_lids(age) if beat.gesture=="breathe" else 0.)

    def add_accent(self, beat, age, face):
        """Overlay the authored micro-expression and gesture on a blended face."""
        # A brief localized accent has its own onset and release within each beat.
        onset,region,label,strength = beat.accent
        pulse = ease((age-onset)/.12)*(1-ease((age-onset-.14)/.32))
        ids = self.channels[region]
        face[ids] += strength*pulse*self.poses[label][ids]
        # Expression holds continue to settle. The smile releases first at the
        # mouth, while the squint lingers. Concern briefly compresses the lips.
        hold = ease((age-beat.attack)/.8) * (1-ease((age-beat.seconds+.85)/.85))
        mouth = self.channels["mouth"]
        if beat.name == "Amusement":
            ripple = ease((age-1.6)/.45) * (1-ease((age-2.6)/1.05))
            face[mouth] += (.14*ripple - .09*hold)*self.poses[E.SMILE_WIDE][mouth]
        elif beat.name in ("Concern", "Relief"):
            tension = .12 if beat.name == "Concern" else -.065
            face[mouth] += tension*hold*self.poses[E.LIPS_ROLL_IN][mouth]
        # Give each gesture a closed envelope, including its neck response.
        pitch = roll = yaw = 0.
        if beat.gesture=="brow":
            face[self.channels["left"]] += .44*hold*self.poses[E.SURPRISE][self.channels["left"]]
            roll = 1.4*hold
        elif beat.gesture=="nod":
            pitch = 3.2*ease((age-.72)/.29)*(1-ease((age-1.05)/.49))
        elif beat.gesture=="shake":
            yaw = 3.8*np.sin(7.5*(age-.7))*ease((age-.7)/.34)*(1-ease((age-1.6)/.75))
        elif beat.gesture=="laugh":
            for at,power in ((.73,1.),(1.13,.86),(1.6,.64),(2.28,.55)):
                burst = power*ease((age-at)/.16)*(1-ease((age-at-.17)/.24))
                face[mouth] += burst*(.26*self.poses[E.SURPRISE][mouth]+.09*self.poses[E.SMILE_WIDE][mouth])
                pitch += 2.45*burst
                roll -= .65*burst
        elif beat.gesture=="exhale":
            release = ease((age-1.36)/.72)*(1-ease((age-2.24)/1.31))
            face[mouth] += .23*release*self.poses[E.BLOW][mouth]
            pitch += 2.1*release
        elif beat.gesture=="breathe":
            # Lift the chin with the inhale, then part the lips and let
            # the neck settle more slowly. The second breath is lighter.
            for onset,duration,power in ((.22,4.32,1.),(4.62,3.72,.76)):
                phase = (age-onset)/duration
                if 0. < phase < 1.:
                    lift = ease(phase/.40)*(1-ease((phase-.45)/.55))
                    out = ease((phase-.38)/.21)*(1-ease((phase-.59)/.41))
                    pitch += power*(-4.2*lift + 1.65*out)
                    roll += power*.65*lift
                    face[mouth] += power*(.10*lift*self.poses[E.SURPRISE][mouth]
                                          + .22*out*self.poses[E.BLOW][mouth])
        return pitch, roll, yaw

    def finish_pose(self, name, time, face, gaze, tilt, yaw, t, blink, mix, gaze_gain=.35, closure=0.):
        """Shared breathing, procedural drift, vertical lid tracking and closure."""
        drift, sway = self.micro_motion(time,face)
        face *= self.intensity
        if mix < 1:
            face = (1-mix)*self.start_expression + mix*face
        gaze = gaze + gaze_gain*drift
        # Couple eyelid height to vertical fixation. Blink closure runs last
        # and still reaches its calibrated gap during a downward glance.
        for ids, _, _, closed in self.lids:
            face[ids] += np.clip(-gaze[1] / 65., -.1, .22) * closed

        for eye,(ids,gap,response,closed) in enumerate(self.lids):
            weight = closure
            if blink is not None:
                start,close,reopen = blink
                u = t-start-eye*.011
                if 0 < u < close+.018+reopen:
                    weight = max(weight, ease(u/close)*(1-ease((u-close-.018)/reopen)))
            if weight:
                # Solve once per eye so a blink cannot overdrive a closed lid.
                residual = .25*face[ids]
                scale = (gap*.98 + response @ residual) / max(-response @ closed, .0005)
                face[ids] += weight*(residual + scale*closed-face[ids])

        # Two slow frequencies avoid a metronomic head bob.
        breath = .29*np.sin(time*1.35) + .09*np.sin(time*1.83)
        tilt = tilt*self.intensity + [breath, .12*np.sin(time*.91)]
        tilt += sway
        return name, np.clip(face,-3,3), gaze, (*tilt,yaw*self.intensity)

    def apply(self, view, time):
        stage, face, gaze, tilt = self.sample(time)
        view.expression[:] = face
        neck_offset = Rotation.from_euler("xzy", tilt, degrees=True)
        view.rotations[self.neck] = (Rotation.from_rotvec(self.neck_rest)*neck_offset).as_rotvec()
        yaw, elevation = np.deg2rad(gaze)
        direction = [np.sin(yaw)*np.cos(elevation), np.sin(elevation), np.cos(yaw)*np.cos(elevation)]
        fixation = self.eye_center + self.frame @ direction * self.fixation_distance
        # Both eyes fixate the same point. The existing aim solver supplies
        # binocular convergence and the delayed head turn.
        aim = view.eye_aim
        aim.parent_position = fixation.copy()
        for j in aim.eyes:
            aim.reference.setdefault(j, self.start_rotations[j].copy())
            aim.targets[j] = fixation.copy()
        view.request_deform()
        return stage
