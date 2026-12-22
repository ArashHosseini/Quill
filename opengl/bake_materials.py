"""Reproducible GPU data textures for the registered Lee Perry-Smith scan."""
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter as blur, map_coordinates
from scipy.spatial import cKDTree
from gnm.shape import gnm_numpy
from skin_material import material_coordinates

ROOT = Path(__file__).parent
SOURCE = ROOT/'materials'
OUT = SOURCE/'portrait'
HEIGHT = 'Infinite-Level_02_Disp_NoSmoothUV-4096.jpg'
NORMAL = 'Infinite-Level_02_Tangent_SmoothUV.jpg'


def read(name, n, mode):
    with Image.open(SOURCE/name) as image:
        return np.asarray(image.convert(mode).resize((n,n),Image.Resampling.BICUBIC), np.float32)/255


def store(name,*channels):
    data = np.stack(np.broadcast_arrays(*channels),axis=-1)
    Image.fromarray(np.rint(np.clip(data,0,1)*255).astype('u1')).save(OUT/(name+'.png'),compress_level=2)
    print(name,data.shape,flush=True)


def coords(n):
    return (np.arange(n,dtype='f4')+.5)/n


def anatomy(n):
    x = abs(coords(n)[None,:]*750-375)
    y = coords(n)[:,None]*750
    def mask(u,v,a,b):
        return np.exp(-((x-u)/a)**2-((y-v)/b)**2)
    lips = mask(0,352,39,12)
    nose = mask(0,284,32,49)
    cheek = mask(83,278,52,48)
    lid = mask(58,222,34,19)
    ears = mask(188,272,35,65)
    forehead = mask(0,157,92,55)
    return lips,nose,cheek,lid,ears,forehead


def dermis():
    n=2048
    lips,nose,cheek,lid,ears,forehead=anatomy(n)
    # Interpolate the GNM bake in the same UV chart as the skin and fill gaps conservatively.
    m=gnm_numpy.GNM.from_custom_file(ROOT.parent/'models/v4_0/gnm_head.npz')
    ids=m.vertex_group_indices('skin_exterior')
    uv=material_coordinates(m)[ids,:2]
    tree=cKDTree(uv)
    vis=np.load(SOURCE/'ambient-visibility.npy')[ids].reshape(-1)
    grid=coords(768)
    d,idx=tree.query(np.stack(np.meshgrid(grid,grid),-1),k=6)
    w=1/(.000002+d*d)
    ao=np.average(vis[idx],weights=w,axis=2)
    ao=1-(1-ao)*np.exp(-(d[:,:,0]/.035)**2)
    ao=np.asarray(Image.fromarray(ao.astype('f4')).resize((n,n),Image.Resampling.BICUBIC))
    h=read(HEIGHT,n,'L')
    cavity=np.maximum(0,blur(h,3)-h)
    ao=(.12+.88*ao)*np.exp(-3.3*cavity)
    gloss=read('Map-SPEC.jpg',n,'L')
    roughness=np.clip(.615-.30*gloss-.047*nose-.041*forehead-.105*lips+.021*cheek+.38*cavity,.247,.69)
    store('orm',ao,roughness,0.)  # skin is dielectric
    # Red = diffusion strength, green = radius, blue = thin-tissue transmission.
    strength=.51+.20*cheek+.25*ears+.19*lips+.10*nose-.16*forehead-.10*lid
    radius=.43+.22*cheek+.21*ears+.13*nose-.14*lid-.08*forehead
    transmission=.11+.77*ears+.54*lid+.42*lips+.32*nose+.09*cheek
    store('sss',strength,radius,transmission)


def albedo():
    # Estimate diffuse reflectance. Remove some low-frequency illumination while
    # preserving pigment, eyebrow hair, stubble and the vermilion border.
    n=4096
    lips,nose,cheek,lid,ear,forehead=anatomy(n)
    scan=read('skin-color.jpg',n,'RGB')
    low=read('skin-color.jpg',256,'RGB')
    lum=blur(low@np.array([.213,.715,.072],dtype='f4'),5)
    field=np.asarray(Image.fromarray(lum).resize((n,n),Image.Resampling.BICUBIC))
    gain=np.clip((.695/np.maximum(.35,field))**.35,.93,1.08)
    gain=1+(gain-1)*(1-.81*np.maximum(lips,lid))
    flush=np.clip(.55*cheek+.38*nose+.58*ear+.12*lid,0,1)
    scan*=gain[:,:,None]
    scan[:,:,0]*=.946+.045*flush
    scan[:,:,1]*=.948-.054*flush
    scan[:,:,2]*=.941-.028*flush
    store('albedo',*np.moveaxis(scan,-1,0))


def normal():
    n=4096
    height=read(HEIGHT,n,'L')
    base=read(NORMAL,n,'RGB')*2-1
    # Restrict the added detail to scales finer than the original 1K normal.
    relief=height-blur(height,2.4)
    seed=np.random.default_rng(763)
    pores=seed.standard_normal((n,n),dtype='f4')
    pores=blur(pores,.63)-blur(pores,1.37)
    relief+=.0075*pores
    dy,dx=np.gradient(relief)
    x=base[:,:,0]-6.4*dx
    y=base[:,:,1]+6.4*dy
    z=np.maximum(.3,base[:,:,2])
    gain=.5/np.sqrt(x*x+y*y+z*z)
    store('tangent-normal',.5+gain*x,.5+gain*y,.5+gain*z)


def wrinkles():
    # 2K chart covers the central half of the 4K atlas. Curves are drawn in the
    # same 750-unit space as the GNM landmark registration, y positive down.
    n=2048
    rng=np.random.default_rng(53)
    x=(coords(n)[None,:]-.5)*375
    y=coords(n)[:,None]*375+75
    noise=blur(rng.standard_normal((n,n),dtype='f4'),1.8)*.72
    mask=1+blur(rng.standard_normal((n,n),dtype='f4'),6)*2.1
    h=np.zeros((n,n),np.float32)

    def furrow(begin,end,path,width,depth,vertical=False):
        a,b=(y,x) if vertical else (x,y)
        lo,hi=sorted([begin,end])
        t=np.clip((a-lo)/(hi-lo),0.,1.)
        fade=np.sin(np.pi*t).clip(0,1)**.68
        d=(b-path+noise)/(width*(.69+.31*fade))
        h[:]+=depth*fade*mask*(np.exp(-d*d)-.21*np.exp(-((abs(d)-1.75)/.98)**2))

    def bake(name):
        dy,dx=np.gradient(h)
        store('wrinkle-'+name,.5+dx*.53,.5-dy*.53,h)
        h.fill(0)

    for i,(level,span) in enumerate([(130,54),(144,73),(157,84),(170,65)]):
        arc=level+.0015*x*x+2.55*np.cos(.069*x+.31*i)+.57*np.sin(.22*x+i)
        furrow(-span+i,span,arc,.57+i*.055,[.35,.61,.8,.54][i])
        furrow(-span*.7,span*.57,arc+2.2,.36,.25)
    bake('raise')
    for s in (-1,1):
        for i in range(2):
            furrow(169+i*12,217-i*7,s*(4.7+10*i+.006*(y-205)**2+.75*np.sin(y*.19+s)),.84,.85-.34*i,True)
        furrow(204,231,s*(9.6+.024*(y-209)**2),.42,.43,True)
    furrow(-19,18,215+.014*x*x,.77,.67)
    bake('frown')
    for s in (-1,1):
        for i,slope in enumerate([-.51,-.22,.08,.32,.54]):
            t=s*x-81
            arc=223+1.9*(i-2)+slope*t+.78*np.sin(t*.21+i+s)+.003*t*t
            furrow(s*78,s*(116+7*np.sin(i*3+s)),arc,.53,.73 if i in (1,2,3) else .46)
        for i in range(2):
            furrow(s*34,s*(99+i*7),235+5*i-.004*(s*x-61)**2+.62*np.sin(x*.17),.61,.59-.13*i)
    bake('squint')
    for s in (-1,1):
        path=s*(27+.66*(y-301)-.0034*(y-301)**2+.55*np.sin(.15*y+s))
        furrow(295,370,path,1.33,.85,True)
        furrow(313,350,path+4*s,.49,.33,True)
        furrow(338,379,s*(46+.21*(y-338)-.01*(y-351)**2),.89,.59,True)
        furrow(s*4,s*37,306-.027*(s*x-21)**2,.66,.42)
    bake('smile')


def variation():
    """Seamless material data shared by all identities, sampled in rest UVs."""
    n = 1024
    rng = np.random.default_rng(8143)

    def field(radius):
        x = blur(rng.standard_normal((n,n), dtype='f4'), radius, mode='wrap')
        return (x - x.mean()) / x.std()

    pigment = .5 + .11*field(22) + .09*field(5) + .06*field(1.3)
    freckles = np.zeros_like(pigment)
    for radius, count in ((1.15, 2350), (1.95, 780), (3.4, 115)):
        dots = np.zeros_like(pigment)
        dots.flat[rng.integers(n*n, size=count)] = rng.uniform(.25, 1., count)
        freckles += blur(dots, radius, mode='wrap') * (2*np.pi*radius**2)
    freckles *= np.clip(.82 + .43*field(35) + .18*field(.9), .1, 1.4)
    height = field(.84) + .65*field(1.9)
    height -= .65*np.maximum(-height-.65, 0.)**2
    dx,dy = (np.roll(height,1,axis)-np.roll(height,-1,axis) for axis in (1,0))
    store('variation', pigment, freckles, .5+.073*dx, .5-.073*dy)


def iris():
    # Spatially irregular radial trabeculae, inner ring, crypts and contraction furrows.
    n=1024
    x=coords(n)[None,:]*2-1
    y=coords(n)[:,None]*2-1
    rng=np.random.default_rng(812)
    r=np.sqrt(x*x+y*y)
    a=np.arctan2(y,x)/(2*np.pi)+.5
    def field(radial,angular):
        values=rng.standard_normal((radial,angular),dtype='f4')
        return map_coordinates(values,[r*(radial-1),a*angular],order=1,mode='grid-wrap')
    a+=field(9,39)*.0023+field(7,8)*.0042
    fibers=field(8,366)*.5+field(21,636)*.27+field(5,135)*.48
    ring=.56+.035*field(2,31)+.009*field(3,154)
    warm=np.clip(.65+(ring-r)*6+fibers*.16,0,1)
    structure=.88+.22*fibers+.09*field(47,57)+.08*field(70,993)
    structure+=.21*np.exp(-((r-ring)/.032)**2)
    structure-=np.clip(field(15,77)-.81,0,1)*.52
    structure-=.11*np.exp(-((r-.83-.018*field(3,13))/.013)**2)
    structure*=1-.56*np.clip((r-.82)/.15,0,1)
    store('iris',structure*(.36+.19*warm),structure*(.47-.07*warm),structure*(.43-.22*warm))


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    dermis()
    albedo()
    normal()
    wrinkles()
    variation()
    iris()
