"""Generate deterministic tapered strands rooted in animated skin triangles."""
from pathlib import Path
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from tearline import Tearline
import moderngl as gl

HERE = Path(__file__).parent


def roots(model, materials):
    rng = np.random.default_rng(202612)
    faces = model.triangles_group("skin_exterior")
    uv = materials[faces,:2].astype(float)
    uv[:, :, 0] *= 750
    uv[:, :, 1] *= 750
    tree = cKDTree(uv.mean(axis=1))
    layers = []

    def plant(points, direction, curl, radius, tint, opacity, stubble=False):
        # Choose a containing triangle. Near the open lid edge use the nearest point.
        choices = tree.query(points, k=18)[1]
        a,b,c = np.moveaxis(uv[choices],2,0)
        def det(x,y):
            return x[...,0]*y[...,1]-x[...,1]*y[...,0]
        area = det(b-a,c-a)
        d = points[:,None,:]-a
        area[np.abs(area)<1e-10] = np.nan
        x,y = det(d,c-a)/area,det(b-a,d)/area
        weights = np.stack((1-x-y,x,y),axis=2)
        score = np.nan_to_num(weights.min(2),nan=-100)
        idx = (np.arange(len(points)), score.argmax(1))
        triangles = faces[choices[idx]]
        bary = weights[idx].clip(0,1)
        bary /= bary.sum(1,keepdims=True)
        # Express strand shape in the triangle's rest frame to follow rotations.
        p,q,r = model.template_vertex_positions[triangles].transpose(1,0,2)
        def unit(v):
            return v / np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1.e-9)
        normal = unit(np.cross(q-p,r-p))
        side = unit(q-p)
        frame = np.stack((side,np.cross(normal,side),normal),axis=1)
        def local(v):
            return np.einsum('ijk,ik->ij',frame,v)*.001
        layers.append(np.column_stack((triangles,bary,local(direction),local(curl),
                                      radius,tint,np.broadcast_to(opacity,len(points)),
                                      np.broadcast_to(stubble,len(points)))))

    for sign in (-1,1):
        for upper in (True,False):
            n = 147 if upper else 75
            u = np.sort(rng.uniform(.09,.985,n))
            x = np.interp(u,[0,1],[341,293] if sign<0 else [406,450])
            arc = [222,216,216,224] if upper else [222,230,230,224]
            y = PchipInterpolator([0,.33,.68,1],arc)(u)
            y += rng.uniform(.25,1.05,n)*(-1 if upper else 1)
            length = (np.sin(u*2.9)**.65)*rng.uniform(.68,1.16,n)
            d = np.column_stack((sign*(u-.21)*3.3+rng.normal(0,.35,n),
                                 rng.normal(2.4 if upper else -2,.55,n),rng.uniform(4.4,6.8,n)))
            bend = np.tile([0,-1.7 if upper else .54,.67],(n,1))
            if not upper:
                length *= .59
            plant(np.c_[x,y], d*length[:,None],bend*length[:,None],rng.uniform(.027,.053,n),
                  rng.uniform(.009,.031,n),.82 if upper else .47)
        n = 490
        u = rng.uniform(0,1,n)
        x = np.interp(u,[0,1],[355,278] if sign<0 else [392,468])
        y = PchipInterpolator([0,.25,.5,.75,1],[198,193,190,196,209] if sign<0 else [198,192,190,194,205])(u)
        y += np.clip(rng.normal(0,4.2,n),-8,8)*(1.-.44*u)
        d = np.column_stack((sign*rng.uniform(2.2,5.5,n)*(.39+.83*u),
                             rng.normal(2.6-5.3*u,.93),rng.uniform(.52,1.32,n)))
        plant(np.c_[x,y],d,np.tile([0,1.,.51],(n,1)),rng.uniform(.023,.048,n),
              rng.uniform(.012,.065,n),.71)
    # Fine stubble over the jaw and vellus hair on the cheeks, excluding the vermilion.
    x,y = rng.uniform([255,248],[495,451],(39000,2)).T
    dist = np.abs(x-375)
    keep = ((dist/118)**2+((y-331)/119)**2<1)&((dist>53)|(y>321))
    keep &= ((dist/52)**2+((y-352)/19)**2>1)&((dist>18)|(y>329))
    x,y,dist=x[keep],y[keep],dist[keep]
    n=len(x)
    beard=(y>337+.32*dist)|((y>318)&(dist<48))
    direction=np.c_[rng.normal(0,.17,n)+.18*np.sign(x-375),rng.uniform(-.88,-.25,n),rng.uniform(.17,.61,n)]
    plant(np.c_[x,y],direction,np.tile([0,.03,.096],(n,1)),rng.uniform(.015,.035,n),
          np.where(beard,rng.uniform(.016,.09,n),.55),np.where(beard,.42,.14),beard)
    return np.vstack(layers).astype('f4')


def scalp_field(model):
    """Signed distance above a tapered hairline on the neutral GNM head, in mm."""
    p = model.template_vertex_positions*1000
    x,y,z = p.T
    az = np.degrees(np.arctan2(np.abs(x),z-19))
    line = PchipInterpolator([0,13,31,43,51,57,63,69,76,88,103,114,128,154,180],
                             [362,364,369,355,346,322,289,301,310,313,303,273,250,237,239])
    d = y-line(az)+1.4*np.sin(.137*x+.08*z)+.8*np.sin(.33*x-.201*z)
    d[model.vertex_group_indices('ears')] = -18
    return d.astype('f4')


def haircut(model, field):
    """Area-sampled follicle roots. Curves are expressed in the moving triangle frame."""
    rng = np.random.default_rng(3492)
    faces = model.triangles_group("skin_exterior")
    faces = faces[field[faces].max(axis=1)>-6]
    points = model.template_vertex_positions*1000
    a,b,c = np.moveaxis(points[faces],1,0)
    area = np.linalg.norm(np.cross(b-a,c-a),axis=1)
    count = 104000
    tri = faces[rng.choice(len(faces),size=count,p=area/area.sum())]
    bc = rng.dirichlet([1.,1.,1.],count)
    height = (field[tri]*bc).sum(1)
    keep = height > rng.normal(3.9,4.0,count)
    tri,bc,h = tri[keep],bc[keep],height[keep]
    a,b,c = np.moveaxis(points[tri],1,0)
    p = (points[tri]*bc[:,:,None]).sum(1)
    def unit(v):
        return v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1.e-8)
    x = unit(b-a)
    n = unit(np.cross(b-a,c-a))
    frame = np.stack([x,np.cross(n,x),n],axis=1)
    def local(v):
        return np.einsum('ijk,ik->ij',frame,v)*.001
    def smooth(f):
        f = f.clip(0,1)
        return f*f*(3-2*f)
    X,Y,Z = p.T
    top = smooth((Y-310)/56)*smooth((Z+42)/85)
    # A short side part and a swept crown, with coherent locks and loose tips.
    clump = np.sin(.38*X+.12*Z+.51*np.sin(.3*Y))*np.sin(.34*Z-.21*Y)
    wave = np.sin(.78*X+.33*Y-.35*Z)
    part = np.tanh((X+37+.11*(Z-52))/4)
    flow = np.stack([1.54*top*part+.29*clump,.76*top-.90*(1-top),
                     -.52-.74*top+.67*smooth((-Z-18)/30)],axis=1)
    flow += rng.normal(0,.115,flow.shape)
    along = unit(flow-(flow*n).sum(1)[:,None]*n)
    across = np.cross(n,along)
    length = (7+25*top+4.2*clump+wave)*rng.uniform(.78,1.21,len(p))
    length *= .38+.62*smooth((h+4)/12)
    loft = length*(.16+.19*top+.054*clump+rng.uniform(-.05,.06,len(p)))
    loft *= np.where(rng.random(len(p))<.019,1.28,1.)
    # Offset the chord for skull curvature. Bend controls lift at the midpoint.
    tip = along*length[:,None]+n*(loft-.0055*length**2)[:,None]
    bend = n*(loft*.69+.0018*length**2)[:,None]+across*(length*(.055*wave+.105*clump-.085*top))[:,None]
    tint = np.exp(rng.normal(0,.43,len(p))+.44*clump+.18*wave)*.036
    density = .18+.76*smooth((h+6)/17)
    return np.column_stack([tri,bc,local(tip),local(bend),rng.uniform(.032,.059,len(p)),
                            tint,density,np.full(len(p),2)]).astype('f4')


class Groom:
    def __init__(self, view, materials):
        self.ctx = view.ctx
        self.tearline = Tearline(view)
        self.program = p = self.ctx.program(vertex_shader=(HERE/'strand.vert').read_text(encoding="utf-8"),
                                            fragment_shader=(HERE/'strand.frag').read_text(encoding="utf-8"))
        self.field = scalp_field(view.model)
        face = roots(view.model,materials)
        scalp = haircut(view.model,self.field)
        self.face_count = len(face)
        self.count = len(face)+len(scalp)
        def strands(data):
            return self.ctx.vertex_array(p,[(self.ctx.buffer(data),'3f 3f 3f 3f 4f /i',
                                             'ids','weights','direction','bend','style')])
        self.vao,self.scalp = strands(face),strands(scalp)

    def draw(self, portrait):
        p = self.program
        p['clip'].write(portrait.v.mvp.T.tobytes())
        p['old_clip'].write(portrait.prev_mvp.T.tobytes())
        p['resolution'] = portrait.size
        p['sample_offset'] = portrait.jitter
        look = portrait.v.face_material.appearance
        p['stubble'] = look.stubble
        p['strand_tint'] = tuple(np.square(look.tone))
        p['hair_color'] = portrait.v.hair_color
        p['key'] = tuple(portrait.v.key_light)
        p['camera'].write(portrait.v.camera_rotation.T.copy().tobytes())
        self.ctx.enable(gl.BLEND | gl.DEPTH_TEST)
        self.ctx.blend_func = gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA
        self.tearline.draw(portrait)
        segments=4 if portrait.v.ray_preset==0 else 8
        p['segments']=float(segments)
        self.vao.render(mode=gl.TRIANGLE_STRIP,vertices=2*(segments+1),instances=self.face_count)
        if portrait.v.hair_style:
            # Resolve strand depth against the other fibers as well as skin.
            # Both the lens and reconstruction need the foreground hair depth.
            portrait.scalp.use()
            portrait.scalp.depth_mask = True
            self.scalp.render(mode=gl.TRIANGLE_STRIP,vertices=2*(segments+1),
                              instances=self.count-self.face_count)
        self.ctx.disable(gl.BLEND | gl.DEPTH_TEST)
