"""Retarget continuous speech trajectories to the GNM mouth and tongue."""
import base64
from pathlib import Path

import numpy as np
from gnm.shape import gnm_landmarks
from coarticulation import RATE, trajectory


class SpeechTrack:
    def __init__(self, manifest):
        self.duration = manifest["duration"]
        if "frames" in manifest:
            self.frames = np.frombuffer(base64.b64decode(manifest["frames"],validate=True),"<f4").reshape(-1,16)
        else:
            self.frames = trajectory(manifest)
        if len(self.frames) != int(np.ceil(self.duration*RATE))+1 or not np.isfinite(self.frames).all():
            raise ValueError("Invalid speech trajectory")

    def sample(self,time):
        index = np.clip(time*RATE,0,len(self.frames)-1)
        lo = int(index)
        frame = self.frames[lo] + (index-lo)*(self.frames[min(lo+1,len(self.frames)-1)]-self.frames[lo])
        return frame[:12],frame[12:]


def inverse(rows,damping):
    return rows.T @ np.linalg.inv(rows@rows.T + np.eye(len(rows))*damping**2)


class SpeechRig:
    def __init__(self, view):
        model = view.model
        self.channels = np.r_[view.rig.channels["mouth"],view.rig.channels["tongue"]]
        self.tongue = np.flatnonzero(np.isin(self.channels,view.rig.channels["tongue"]))
        basis = model.expression_basis[self.channels]
        neutral = model.vertex_positions_bind_pose(view.identity,np.zeros(model.expression_dim,"f4"))
        lm = gnm_landmarks.load_landmarks(gnm_landmarks.GNMLandmarksType.HEAD_SPARSE_68)

        def incisor(group):
            ids = np.intersect1d(model.vertex_group_indices("teeth"),model.vertex_group_indices(group))
            central = ids[np.argsort(np.abs(neutral[ids,0]))[:min(48,len(ids))]]
            front = central[neutral[central,2]>neutral[central,2].max()-.003]
            y = neutral[front,1]
            return front[y.argmin() if group.startswith("upper") else y.argmax()]

        upper,lower = incisor("upper_teeth_and_gums"),incisor("lower_teeth_and_gums")
        def landmarks(vertices):
            p = (vertices[...,lm.indices,:]*lm.weights[...,None]).sum(-2)
            gap = p[...,[61,62,63],1]-p[...,[67,66,65],1]
            lips = np.stack((p[...,62,2],p[...,62,1],p[...,66,2],vertices[...,lower,1]),axis=-1)
            return np.concatenate((gap,lips),axis=-1)*1000

        self.rest = landmarks(neutral)
        self.rows = landmarks(basis).T
        self.gap,self.rest_gap = self.rows[:3],self.rest[:3]
        self.face_inverse = inverse(self.rows,.32)
        self.gap_inverse = inverse(self.gap,.13)
        def bite_geometry(vertices):
            lip = (vertices[...,lm.indices[66],:]*lm.weights[66,:,None]).sum(-2)
            return (lip-vertices[...,upper,:])[...,1:]*1000
        self.bite_rows = np.vstack((self.gap,bite_geometry(basis).T))
        self.bite_inverse = inverse(self.bite_rows,.20)
        self.bite_target = np.r_[np.array([2.35,3.,2.35])-self.rest_gap,[-.3,.5]-bite_geometry(neutral)]

        tips = [view.rig.tongue[i].vertex for i in (0,3,4)]
        self.tongue_rows = basis[:,tips][:,:,[2,1]].reshape(len(basis),6).T*1000
        self.tongue_inverse = inverse(self.tongue_rows[:,self.tongue],.55)
        self.dental = (neutral[upper]-neutral[tips[0]])[[2,1]]*1000+[4.,-.6]
        with np.load(Path(__file__).parent/"motion/video-mapping.npz") as data:
            actions = dict(zip(data["names"],data["poses"][:,self.channels]))
        self.jaw = actions["jawOpen"]
        self.pucker = actions["mouthPucker"]
        self.spread = actions["mouthStretchLeft"]+actions["mouthStretchRight"]
        axes = np.stack((self.jaw,self.pucker,actions["mouthFunnel"],actions["mouthRollLower"],actions["mouthClose"])).T
        self.speech_axes = np.linalg.qr(axes)[0]

    def apply(self, expression, track, time):
        sensors,(activity,seal,bite,dental) = track.sample(time)
        if activity == 0:
            return
        delta = sensors
        gap = np.clip(delta[1]-delta[3],0,23)
        protrusion = np.clip(.45*delta[0]+.30*delta[2],-1,1)
        opening = np.clip((gap-2*delta[5])/46.,0,.65)
        base = expression[self.channels]
        shape = base-self.speech_axes@(self.speech_axes.T@base)
        shape += self.jaw*opening + self.pucker*max(0,protrusion) + self.spread*max(0,-protrusion)*.55
        target = np.r_[gap*np.array([.78,1,.78])-self.rest_gap,delta[0],delta[1],delta[2],delta[5]-3.]
        shape += self.face_inverse @ (target-self.rows@shape)
        shape += bite*(self.bite_inverse @ (self.bite_target-self.bite_rows@shape))
        shape -= seal*(self.gap_inverse @ (self.rest_gap+self.gap@shape))
        tongue_target = delta[6:].copy()
        tongue_target[:2] += dental*(self.dental-tongue_target[:2])
        shape[self.tongue] += self.tongue_inverse @ (tongue_target-self.tongue_rows@shape)
        expression[self.channels] = np.clip(base+activity*(shape-base),-3,3)
