"""Generate narrow curved wet strips on the two open eyelid boundary loops."""
from pathlib import Path
import numpy as np
import moderngl as gl

HERE = Path(__file__).parent


def lid_strips(model):
    triangles = model.triangles_group('skin_exterior')
    edges = np.concatenate([triangles[:,[i,(i+1)%3]] for i in range(3)])
    pairs, counts = np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
    boundary = pairs[counts==1]
    rest = model.template_vertex_positions
    strips = []
    for side,name in enumerate(('left_eye','right_eye')):
        pivot = model.template_joint_positions[model.joint_names.index(name)]
        around = np.linalg.norm(rest[boundary]-pivot,axis=2).max(axis=1)<.021
        loop = boundary[around]
        ids = np.unique(loop)
        if len(ids)<12 or len(ids)!=len(loop):
            raise ValueError(f'Cannot resolve GNM lid loop for {name}')
        p = rest[ids]
        angle = np.arctan2(p[:,1]-p[:,1].mean(),p[:,0]-p[:,0].mean())
        ids = ids[np.argsort(angle)]
        order = np.sort(np.column_stack([ids,np.roll(ids,-1)]),axis=1)
        if set(map(tuple,order)) != set(map(tuple,loop)):
            raise ValueError(f'Broken eyelid loop for {name}')
        for i,v in enumerate(ids):
            prev,nxt,after = ids[[(i-1)%len(ids),(i+1)%len(ids),(i+2)%len(ids)]]
            width = .00026 if rest[v,1]<p[:,1].mean() else .000145
            corner = np.clip((.025-abs(rest[v,0]))/.005,0.,1.)
            strips.append((prev,v,nxt,after,side,width,corner))
    return np.array(strips,'f4')


class Tearline:
    def __init__(self, view):
        self.program = p = view.ctx.program(vertex_shader=(HERE/'tear.vert').read_text(encoding="utf-8"),
                                            fragment_shader=(HERE/'tear.frag').read_text(encoding="utf-8"))
        data = lid_strips(view.model)
        self.count = len(data)
        self.vao = view.ctx.vertex_array(p,[(view.ctx.buffer(data),'4f 3f /i','ids','style')])

    def draw(self, portrait):
        v,p = portrait.v,self.program
        p['centers'].write(np.ascontiguousarray(v.joint_frames[v.eye_aim.eyes,:3,3],dtype='f4'))
        p['camera'].write(v.camera_rotation.T.copy().tobytes())
        p['key'] = tuple(v.key_light)
        p['clip'].write(v.mvp.T.tobytes())
        p['old_clip'].write(portrait.prev_mvp.T.tobytes())
        p['resolution'] = portrait.size
        p['sample_offset'] = portrait.jitter
        self.vao.render(mode=gl.TRIANGLE_STRIP,vertices=12,instances=self.count)
