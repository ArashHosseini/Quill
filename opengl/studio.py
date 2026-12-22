"""Linear radiance map and cosine-convolved SH coefficients for the portrait studio."""
from pathlib import Path
import cv2
import moderngl as gl
import numpy as np


def load_studio(ctx):
    path = Path(__file__).parent / "materials/studio_small_08_2k.hdr"
    data = cv2.imdecode(np.fromfile(path,dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if data is None or data.dtype != np.float32 or not np.isfinite(data).all():
        raise ValueError(f"Invalid Radiance map: {path}")
    rgb = np.ascontiguousarray(data[:,:,::-1])
    h,w,_ = rgb.shape
    texture = ctx.texture((w,h), 3, rgb.astype('f2').tobytes(), dtype='f2')
    texture.repeat_y = False
    texture.build_mipmaps()
    texture.filter = (gl.LINEAR_MIPMAP_LINEAR, gl.LINEAR)
    # Integrate solid angle on the sphere and apply the Lambert kernel by band.
    radiance = cv2.resize(rgb,(256,128),interpolation=cv2.INTER_AREA)
    u,v = np.meshgrid((np.arange(256)+.5)/256,(np.arange(128)+.5)/128)
    phi,theta = 2*np.pi*(u-.5),np.pi*v
    x,y,z = np.sin(phi)*np.sin(theta), np.cos(theta), np.cos(phi)*np.sin(theta)
    basis = np.stack([np.ones_like(x),x,y,z,x*y,y*z,z*x,x*x-y*y,3*z*z-1],axis=0)
    weights = np.sin(theta)
    sh = (basis*weights).reshape(9,-1) @ radiance.reshape(-1,3) / weights.sum()
    sh *= np.array([1.,2.,2.,2.,15/4,15/4,15/4,15/16,5/16])[:,None]
    return texture,sh.astype('f4')
