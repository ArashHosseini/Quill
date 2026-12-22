"""Event-driven performance. Gaze follows the active 3D object."""
import numpy as np

from emotion_score import BEATS
from performance import FacePerformance, ease, thinking_lids
from reactions import BASE
from attention import Attention


class LiveCompanion(FacePerformance):
    """Reuse the calibrated face and eye rig without playing the timed sequence."""
    def __init__(self, view, rng=None):
        super().__init__(view, rng)
        self.view = view
        self.attention = Attention()
        self.fixation_distance = .55
        self.look = None
        self.reading = None
        self.saccade = .17
        self.look_since = 0.
        self.look_start = self.look_value = np.array([0.,0.,.55])
        self.pose = {b.name: shape for b, shape in zip(BEATS, self.shapes)}
        self.beats = {b.name: b for b in BEATS}
        self.action = "Ready"
        self.cue = BASE["Ready"]
        self.emotion = "Serenity"
        self.since = self.started = 0.
        self.step = 0
        self.origin = (np.zeros_like(self.start_expression), np.zeros(2), np.zeros(2), 0.)
        self.blink = (self.rng.uniform(1.3, 3.2), .071, .14)
        self.previous_offset = self.offset = np.zeros(2)
        self.fixation = 0.
        self.next_fixation = 1.4
        self.release_lids = 0.

    def lid_closure(self, time):
        age = time-self.since
        if self.beats[self.emotion].gesture=="breathe":
            return thinking_lids(age)
        return self.release_lids*(1-ease(age/.24))

    def react(self, action, time, cue=None):
        cue = cue or BASE[action]
        self.attention.contact = action=="Input"
        if self.action == action and self.cue == cue:
            return
        if self.cue == cue and action in ("Done", "Reply"):
            self.action = action
            return
        # A question or fresh activity can interrupt either breath.
        self.release_lids = self.lid_closure(time)
        if self.emotion=="Thinking":
            self.blink = (time+self.rng.uniform(1.6,3.8), .071, .14)
        self.origin = self.base_pose(time)
        self.since = self.started = time
        self.action, self.cue = action, cue
        self.step = 0
        self.emotion = cue.emotions[0]

    def look_at(self, time):
        """Use the same world point as the renderer, including convergence depth."""
        obj = None if self.emotion=="Thinking" else self.attention.fixation(time)
        key = obj.key if obj else None
        reading = self.attention.reading
        if not obj or not reading or reading[:2]!=(key,obj.version):
            reading = None
        step = reading[:3] if reading else None
        if key != self.look or step!=self.reading:
            within_card = key==self.look and step and self.reading
            self.saccade = (.073 if step[2].block==self.reading[2].block else .105) if within_card else .17
            self.look_start = self.look_value.copy()
            self.look_since = time
            self.look = key
            self.reading = step
        if obj:
            point = reading[3] if reading else obj.point(self, obj.strength(time))
            offset = self.frame.T @ (point-self.eye_center)
        else:
            view = self.view
            camera = getattr(view,"camera_rotation",np.eye(3))
            position = np.array(view.focus)+camera.T @ [0.,0.,view.distance]
            offset = self.frame.T @ (position-self.eye_center)
        x,y,z = offset
        angles = np.rad2deg([np.arctan2(x,z), np.arctan2(y,np.hypot(x,z))])
        limits = ([-68.,-40.], [68.,40.]) if self.attention.contact else ([-41.,-26.], [41.,24.])
        goal = np.r_[np.clip(angles,*limits), max(.16,np.linalg.norm(offset))]
        # Saccades precede convergence and the separate delayed head-follow rig.
        age = time-self.look_since
        blend = ease((age-.025)/self.saccade)
        self.look_value = self.look_start+(goal-self.look_start)*blend
        self.fixation_distance = self.look_start[2]+(goal[2]-self.look_start[2])*ease(age/.29)
        return self.look_value[:2].copy()

    def base_pose(self, time):
        age = max(0., time-self.since)
        beat = self.beats[self.emotion]
        previous, _, tilt, last_yaw = self.origin
        # The eyes register a change slightly ahead of the lips and jaw.
        attack = np.clip(beat.attack*.63, .24, .83)
        gain = .78
        if self.emotion in ("Anger","Fear","Aversion","Irritation"):
            gain = .47
        elif self.emotion in ("Surprise","Relief","Realization","Delight","Laughter"):
            gain = .94
        target = self.pose[self.emotion]*gain
        face = previous.copy()
        for region, lag in (("left",0.), ("right",.027), ("mouth",.09), ("tongue",.11), ("pupil",.125)):
            ids = self.channels[region]
            face[ids] += (target[ids]-previous[ids])*ease((age-lag)/attack)
        pitch,roll,yaw = self.add_accent(beat,age,face)
        lean = tilt + (np.array(beat.tilt)*.67-tilt)*ease((age-.11)/(attack+.36))
        lean += np.array([pitch,roll])*.76
        yaw = .7*yaw + last_yaw*(1-ease(age/.45))
        release = ease((age-1.6)/2.8)
        face += release*.50*(self.pose["Listening"]-face)

        return face, self.look_at(time), lean, yaw

    def sample(self, time):
        if self.step+1 < len(self.cue.emotions):
            # Leave room for a wink, chuckle or exhale before changing pose.
            beat = self.beats[self.emotion]
            hold = {"laugh":2.9, "exhale":3.55, "shake":2.4, "brow":1.95,
                    "breathe":beat.seconds}.get(beat.gesture,1.64)
            if self.emotion in ("Alarm","Surprise","Realization"):
                hold = 1.04
            if time-self.since >= hold:
                self.origin = self.base_pose(time)
                self.release_lids = 0.
                self.step += 1
                self.emotion = self.cue.emotions[self.step]
                self.since = time
        elif self.action in ("Done","Reply","Stopped") and time-self.since > 2.7:
            self.react("Ready", time)
        breathing = self.beats[self.emotion].gesture=="breathe"
        if time > self.blink[0]+.32:
            self.blink = (time+self.rng.uniform(2.1,5.4), self.rng.uniform(.064,.091), .146)
        if time > self.next_fixation:
            self.previous_offset = self.offset
            self.offset = self.rng.uniform([-1.6, -.9], [1.6, .9])
            self.fixation = time
            self.next_fixation = time+self.rng.uniform(.7, 2.3)
        face, gaze, tilt, yaw = self.base_pose(time)
        precise = self.reading or self.attention.contact or breathing
        jitter = .035 if precise else .26 if self.look else 1.
        gaze += jitter*(self.previous_offset + (self.offset-self.previous_offset)*ease((time-self.fixation)/.1))
        return self.finish_pose(self.emotion, time, face, gaze, tilt, yaw,
                                time, None if breathing else self.blink, ease(time/.7),
                                gaze_gain=.025 if precise else .35, closure=self.lid_closure(time))
