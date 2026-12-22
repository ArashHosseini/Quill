"""Measure optical and facial landmarks from the same GNM poses as the controls."""
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from PIL import Image
import numpy as np
from gnm.shape import gnm_landmarks

MAPS = [
    ('skin_color','portrait/albedo.png','RGB'),
    ('skin_normal','portrait/tangent-normal.png','RGB'),
    ('skin_orm','portrait/orm.png','RGB'),
    ('skin_sss','portrait/sss.png','RGB'),
    ('skin_height','Infinite-Level_02_Disp_NoSmoothUV-4096.jpg','L'),
    ('wr_raise','portrait/wrinkle-raise.png','RGB'),
    ('wr_frown','portrait/wrinkle-frown.png','RGB'),
    ('wr_squint','portrait/wrinkle-squint.png','RGB'),
    ('wr_smile','portrait/wrinkle-smile.png','RGB'),
    ('iris_map','portrait/iris.png','RGB'),
    ('skin_variation','portrait/variation.png','RGBA'),
    ('tojek_color','scans/tojek-color.png','RGB'),
    ('tojek_normal','scans/tojek-normal.png','RGB'),
]

SCANS = ('Infinite', 'Tojek', 'Freckled · procedural')
PACK_FILES = {'skin_color':'albedo.png','skin_normal':'tangent-normal.png',
              'skin_orm':'orm.png','skin_sss':'sss.png','skin_height':'height.png'}


def material_packs():
    """Only add complete sets in the registered head UV layout."""
    root = Path(os.environ.get('GNM_SKIN_PACKS',Path(__file__).parent/'materials'/'sets'))
    for folder in sorted(root.glob('*/')):
        try:
            for name in PACK_FILES.values():
                with Image.open(folder/name) as image:
                    if image.width != image.height or not 512 <= image.width <= 8192:
                        raise ValueError(f'{name} must be square, 512 to 8192 pixels')
                    image.verify()
        except (OSError,ValueError,SyntaxError) as error:
            print(f'Skipping skin set {folder.name}: {error}',file=sys.stderr)
            continue
        yield folder

VIEWS = ['Shaded portrait','Albedo','Tangent normal','Packed ORM','Subsurface scattering','Active wrinkles','Height']


@dataclass(frozen=True)
class Appearance:
    scan: int = 0
    # Multipliers for the registered sRGB scan and target iris reflectance.
    tone: tuple = (1., 1., 1.)
    iris: tuple = (0., 0., 0.)
    angle: float = 0.
    offset: tuple = (0., 0.)
    scale: float = 0.  # zero disables procedural overlays and iris recoloring
    freckles: float = 0.
    pores: float = 1.
    roughness: float = 0.
    blush: float = 0.
    stubble: float = 1.

    def shuffled(self, rng, count=len(SCANS)):
        # Exclude close matches so successive clicks are visibly different.
        tones = np.array([(1.055,1.10,1.13), (.98,.94,.88), (.89,.81,.72),
                          (.78,.70,.60), (.66,.58,.49), (.54,.47,.40), (.43,.38,.34)])
        eyes = np.array([(.195,.126,.092), (.31,.19,.11), (.44,.295,.15),
                         (.36,.355,.19), (.27,.365,.255), (.32,.395,.435), (.225,.30,.355)])
        tone = rng.choice(tones[abs(tones[:,0]-self.tone[0]) > .12])
        tone = tone + rng.uniform(-.032,.032) + rng.uniform(-.034,.034)*np.array([.25,-.28,-1.])
        iris = rng.choice(eyes[np.linalg.norm(eyes-self.iris,axis=1) > .14])
        return Appearance(
            tone=tuple(tone), iris=tuple(iris*rng.uniform(.91,1.09)), angle=rng.uniform(0,6.28),
            offset=tuple(rng.random(2)), scale=rng.uniform(1.65,2.4),
            freckles=rng.uniform(.12,1.)**2, pores=rng.uniform(.52,1.28),
            roughness=rng.uniform(-.072,.095), blush=rng.uniform(-.08,.055),
            stubble=rng.uniform(.05,1.12),
            scan=int((self.scan + rng.integers(1,count)) % count))


class FaceMaterial:
    def __init__(self, model):
        self.appearance = Appearance()
        self.packs = tuple(material_packs())
        self.scan_names = SCANS+tuple(p.name for p in self.packs)
        lm = gnm_landmarks.load_landmarks(gnm_landmarks.GNMLandmarksType.HEAD_SPARSE_68)
        self.indices = lm.indices
        self.weights = lm.weights[:,:,None]
        self.model = model
        self.identity = None
        self.eyes = []
        # The pupil perimeter comes from the actual dilating mesh. The transparent
        # cornea is evaluated analytically to retain the lid opening at every blink.
        for name in ('left_eye','right_eye'):
            ids = model.vertex_group_indices(name)
            def group(label):
                return np.intersect1d(ids,model.vertex_group_indices(label))
            self.eyes.append((model.joint_names.index(name),group('pupils'),
                              group('irises'),group('eye_exteriors')))

    def distances(self, positions):
        p = (positions*self.weights).sum(1)
        # One row per side, ordered by atlas x. Distances are invariant to rigid pose.
        pairs = np.array([[(19,36),(21,27),(37,41),(38,40),(48,36),(48,33),(19,27)],
                          [(24,45),(22,27),(44,46),(43,47),(54,45),(54,33),(24,27)]])
        a,b = pairs.transpose(2,0,1)
        return np.linalg.norm(p[a]-p[b],axis=2)*1000

    def strain(self, identity, posed):
        if self.identity is None or not np.array_equal(identity,self.identity):
            self.identity = identity.copy()
            neutral = self.model.template_vertex_positions[self.indices].copy()
            active = np.flatnonzero(identity)
            if len(active):
                neutral += np.einsum('i,ijkd->jkd',identity[active],
                    self.model.vertex_identity_basis[active[:,None,None],self.indices])
            self.rest = self.distances(neutral)
        delta = self.distances(posed[self.indices,:3])-self.rest
        brow,inner,lid1,lid2,corner,width,arch = delta.T
        raise_brow = (.62*brow+.38*arch-.24)/4.3
        frown = (-inner-.25*arch-.18)/2.9
        smile = (-.78*corner+.22*width-.28)/5.
        # A closing lid by itself is usually a blink. Weight the lateral creases
        # more when a cheek lift or sustained brow depression accompanies it.
        closure = np.clip((-(lid1+lid2)*.5-.2)/4.3,0.,1.)
        squint = (.27*closure + .56*smile.clip(0,1) +
                  .48*closure*np.maximum(frown,-brow/2.5).clip(0,1))
        w = np.stack((raise_brow,frown,squint,smile),axis=1).clip(0,1)
        return (w*w*(3-2*w)).astype('f4')

    def update(self, view):
        p = view.posed[:,:3]
        self.activity = self.strain(view.identity,p)
        optical,bases = [],[]
        for joint,pupils,iris,outer in self.eyes:
            origin = view.joint_frames[joint,:3,3]
            axis = p[pupils].mean(0)-origin
            z = axis/max(1e-8,np.linalg.norm(axis))
            y = np.cross(z,view.joint_frames[joint,:3,0])
            y /= max(1e-8,np.linalg.norm(y))
            x = np.cross(y,z)
            basis = np.stack((x,y,z),axis=1)
            bases.append(basis)
            def radius(ids):
                return np.linalg.norm((p[ids]-origin)@basis[:,:2],axis=1).max()
            apex = ((p[outer]-origin)@z).max()
            plane = ((p[iris]-origin)@z).mean()
            optical.append((radius(pupils),radius(iris),apex,plane))
        self.bases = np.array(bases,dtype='f4')
        self.optical = np.array(optical,dtype='f4')

    def bind(self, view):
        program=view.program
        look = self.appearance
        program['scan_index'] = look.scan if look.scan < len(SCANS) else 0
        program['skin_tone'] = look.tone
        program['iris_tint'] = (*look.iris, look.angle)
        program['pattern'] = (*look.offset, look.scale, look.freckles)
        program['complexion'] = (look.pores, look.roughness, look.blush, look.stubble)
        program['eye_basis'].write((view.camera_rotation @ self.bases).transpose(0,2,1).astype('f4').tobytes())
        program['optical'].write(self.optical)
        program['activation'].write(self.activity)
        program['wrinkle_gain']=view.wrinkle_gain
        program['scatter_gain']=view.scatter_gain
        program['key']=tuple(view.key_light)
        program['softness']=view.light_size
        program['fill_level']=view.fill_level
        program['rim_level']=view.rim_level
        program['warmth']=view.warmth
        program['inspect_map']=view.map_view
