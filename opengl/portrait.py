"""HDR portrait passes and optional NVIDIA reconstruction. The Qt rig stays at display resolution."""
from pathlib import Path
import ctypes as ct
import os
import sys
import numpy as np
import moderngl as gl
from PySide6.QtCore import QTimer

MODES = ["Spatial AA", "NVIDIA DLAA", "DLSS Quality", "DLAA + Ray Reconstruction"]
HERE = Path(__file__).parent
WINDOWS = sys.platform == "win32"
DATA = Path(os.environ["LOCALAPPDATA"])/"Quill" if WINDOWS else Path.home()/".local/share/quill"
SDK = Path(os.environ.get("GNM_NGX_SDK", DATA/"ngx" if WINDOWS else Path.home()/".local/share/gnm-head/ngx"))
BRIDGE = Path(os.environ.get("GNM_NGX_BUILD", DATA/"bridge"))


def bridge_config(windows):
    suffix = "win32" if windows else "fd"
    extensions = {f"GL_EXT_{kind}_{suffix}" for kind in ("memory_object","semaphore")}
    runtime = "Windows_x86_64" if windows else "Linux_x86_64"
    return extensions, "gnm_ngx.dll" if windows else "gnm_ngx.so", SDK/"lib"/runtime/"rel"


def load_bridge(library):
    api = ct.CDLL(str(library))
    api.ngx_error.restype = ct.c_char_p
    api.ngx_close.restype = None
    api.ngx_init.argtypes = [ct.c_wchar_p,ct.c_wchar_p]
    api.ngx_resize.argtypes = [ct.c_uint]*4+[ct.c_int]*2
    api.ngx_apply.argtypes = [ct.POINTER(ct.c_uint),ct.c_float,ct.c_float,ct.c_int]+[ct.c_void_p]*3
    return api


FULL_SCREEN = """#version 430 core
out vec2 uv;
void main(){
    uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position=vec4(uv*2.-1.,0.,1.);
}"""


def radical(index, base):
    result, weight = 0, 1
    while index:
        index, digit = divmod(index, base)
        weight /= base
        result += weight * digit
    return result


class Portrait:
    def __init__(self, view):
        self.v = view
        self.ctx = ctx = view.ctx
        self.ngx = None
        self.caps = 0
        self.failure = ''
        self.pending = False
        self.key = self.last = self.prev_clip = None
        self.resources = []
        self.previous = ctx.buffer(reserve=view.positions.size)
        self.diffusion = self.pass_program('diffusion.frag', ['base', 'shine', 'zbuffer'])
        self.display = self.pass_program('display.frag', ['hdr', 'zbuffer'])
        required,library,runtime = bridge_config(WINDOWS)
        if view.quality and required.issubset(ctx.extensions):
            try:
                self.ngx = load_bridge(BRIDGE/library)
                self.caps = self.check(self.ngx.ngx_init(str(runtime),str(BRIDGE)))
            except (OSError, RuntimeError, AttributeError) as e:
                self.unavailable(e)
        view.context().aboutToBeDestroyed.connect(self.close)
        self.resize_delay = QTimer(view)
        self.resize_delay.setSingleShot(True)
        self.resize_delay.timeout.connect(view.update)
        self.viewport = None
        self.refine = QTimer(view)
        self.refine.setSingleShot(True)
        self.refine.timeout.connect(view.update)

    def close(self):
        if getattr(self,'closed',False):
            return
        self.closed = True
        self.resize_delay.stop()
        self.refine.stop()
        if self.ngx:
            self.v.makeCurrent()
            self.ngx.ngx_close()
            self.ngx = None
            self.v.doneCurrent()

    def pass_program(self, name, uniforms):
        program = self.ctx.program(vertex_shader=FULL_SCREEN, fragment_shader=(HERE/name).read_text(encoding="utf-8"))
        for unit, name in enumerate(uniforms):
            program[name] = unit
        return program, self.ctx.vertex_array(program, [])

    def check(self, code):
        if code < 0:
            raise RuntimeError(self.ngx.ngx_error().decode())
        return code

    def unavailable(self, error):
        self.failure = str(error)
        self.caps = 0
        print("Using spatial rendering:", error, file=sys.stderr, flush=True)

    def allocate(self, size, target, aa, fg):
        for obj in reversed(self.resources):
            obj.release()
        self.resources.clear()
        def texture(channels=4, dtype='f2', dimensions=size):
            t = self.ctx.texture(dimensions, channels, dtype=dtype)
            t.repeat_x = t.repeat_y = False
            self.resources.append(t)
            return t
        self.base, self.shine, self.motion = texture(), texture(), texture(2)
        self.diffuse, self.specular, self.normals = texture(), texture(), texture()
        self.z = self.ctx.depth_texture(size)
        self.z.compare_func = ''
        self.z.repeat_x = self.z.repeat_y = False
        self.resources.append(self.z)
        self.scene = self.ctx.framebuffer([self.base,self.shine,self.motion,self.diffuse,self.specular,self.normals], self.z)
        self.color, self.depth = texture(), texture(1, 'f4')
        self.composite = self.ctx.framebuffer([self.color,self.depth])
        self.hair = self.ctx.framebuffer([self.color,self.motion], self.z)
        self.scalp = self.ctx.framebuffer([self.color,self.motion,self.depth], self.z)
        self.resources.append(self.scalp)
        self.resources.extend([self.scene, self.composite, self.hair])
        self.output = texture(dimensions=target)
        self.intermediate = texture(dimensions=target) if fg else None
        self.ids = (ct.c_uint*8)(self.color.glo,self.depth.glo,self.motion.glo,self.output.glo,
                                self.diffuse.glo,self.specular.glo,self.normals.glo,
                                self.intermediate.glo if fg else 0)
        if aa:
            try:
                self.check(self.ngx.ngx_resize(*size,*target,int(aa==3),int(fg)))
            except RuntimeError as error:
                self.unavailable(error)
        self.prev_clip = self.last = None
        self.frame = 0

    def begin(self, viewport, matrix, projection, comparison_mode=None):
        v = self.v
        requested = v.quality if comparison_mode is None else comparison_mode
        aa = requested if self.caps&1 else 0
        if aa == 3 and (not v.ray_enabled or not self.caps&2):
            aa = 1
        factor = min(3840/viewport[2],2160/viewport[3]) if v.ultra else 1.
        target = tuple(max(1,round(n*factor)) for n in viewport[2:])
        if self.viewport and self.viewport != viewport:
            self.resize_delay.start(160)
        self.viewport = viewport
        if self.resize_delay.isActive():
            target = self.target
        scale = 2/3 if aa==2 else 1 if aa or v.ultra else 1.5
        size = tuple(max(1,round(n*scale)) for n in target)
        fg = bool(aa and v.frame_gen and self.caps&4 and v.playback.isActive() and not v.show_performance_rig)
        key = size,target,aa,fg
        if self.key != key:
            self.allocate(*key)
            self.key = key
        self.aa = aa if self.caps else 0
        self.fg = fg and self.aa
        self.size = size
        self.target = target
        self.pending = False
        self.view = matrix
        # Both APIs address row zero as the first row of the shared allocation.
        self.proj = np.array(projection.data(),dtype='f4').reshape(4,4)
        self.proj[:,2] = .5*(self.proj[:,2]+self.proj[:,3])
        self.proj[:,1] *= -1
        self.clip = matrix @ self.proj
        scene = (v.tongue_only, id(v.performance), v.ray_enabled, v.map_view, v.face_material.appearance,
                 v.light_angle, v.elevation, v.light_size, v.fill_level, v.rim_level,
                 v.warmth, v.wrinkle_gain, v.scatter_gain, v.environment, v.studio_angle,
                 v.hair_style, v.ray_preset)
        state = (scene, v.mvp.tobytes(), id(v.posed))
        self.reset = (not self.last or scene != self.last[0] or
                      np.max(np.abs(self.prev_mvp-v.mvp))>.35 or
                      abs(getattr(v.performance,'index',0)-self.last_index)>6)
        self.last_index = getattr(v.performance,'index',0)
        if state != self.last:
            self.remaining = 15 if aa==2 else 7
        self.last = state
        if self.reset:
            self.ctx.copy_buffer(self.previous,v.positions)
            self.prev_mvp = v.mvp
            self.prev_clip = self.clip
        self.previous.bind_to_storage_buffer(8)
        phase = self.frame%(16 if aa==2 else 8)+1
        # NGX takes the sample position. Raster geometry moves in the opposite direction.
        self.jitter = (radical(phase,2)-.5,radical(phase,3)-.5) if self.aa else (0.,0.)
        self.frame += 1
        v.program['previous_clip'].write(self.prev_mvp.T.tobytes())
        v.program['sample_offset'] = self.jitter
        v.program['resolution'] = size
        moving = v.playback.isActive() or v.drag is not None or v.last_mouse is not None
        self.accumulating = (v.ray_preset==2 and v.ray_enabled and not moving and
                             comparison_mode is None and not v.map_view)
        budget = (395000,630000,780000)[v.ray_preset] if moving else (980000,2050000,3100000)[v.ray_preset]
        return tuple(max(1,round(n*min(1.,(budget/(size[0]*size[1]))**.5))) for n in size)

    def reconstruct(self):
        camera = None
        if self.fg:
            inverse = np.linalg.inv(self.view)
            prev = np.linalg.inv(self.clip) @ self.prev_clip
            camera = np.concatenate([np.linalg.inv(self.proj).ravel(),prev.ravel(),np.linalg.inv(prev).ravel(),
                                     inverse[3,:3],inverse[0,:3],inverse[1,:3],-inverse[2,:3]]).astype('f4')
        try:
            self.check(self.ngx.ngx_apply(self.ids,*(ct.c_float(x) for x in self.jitter),int(self.reset),
                       ct.c_void_p(self.view.ctypes.data),ct.c_void_p(self.proj.ctypes.data),
                       ct.c_void_p(camera.ctypes.data) if camera is not None else None))
        except RuntimeError as error:
            self.unavailable(error)
            self.aa = 0
            self.fg = False
            self.v.update()

    def finish(self, fbo, viewport, focus):
        self.ctx.disable(gl.DEPTH_TEST)
        self.composite.use()
        for i,t in enumerate((self.base,self.shine,self.z)):
            t.use(i)
        self.diffusion[0]['inspect_map'] = self.v.map_view
        self.diffusion[1].render(vertices=3)
        if not self.v.tongue_only and not self.v.map_view:
            self.hair.use()
            self.hair.depth_mask = False
            self.v.groom.draw(self)
            self.hair.depth_mask = True
        if self.aa:
            self.reconstruct()
        self.ctx.copy_buffer(self.previous,self.v.positions)
        self.prev_mvp = self.v.mvp
        self.prev_clip = self.clip
        self.focus = focus
        self.pending = bool(self.fg and not self.reset and self.v.last_mouse is None)
        if fbo is None:
            return  # The comparison reads the final converged result at full resolution.
        self.present(fbo, viewport, self.pending)
        if self.pending:
            self.refine.start(7)
        elif self.accumulating and self.v.ray_enabled and self.v.ray_pass<24:
            self.refine.start(12)
        elif self.remaining>0 and self.aa and not self.v.playback.isActive():
            self.remaining -= 1
            self.refine.start(12)

    def present(self, fbo, viewport, generated=False):
        self.ctx.disable(gl.DEPTH_TEST)
        fbo.use()
        self.ctx.viewport = viewport
        (self.intermediate if generated else self.output if self.aa else self.color).use(0)
        self.z.use(1)
        p,vao = self.display
        p['inspect_map'] = self.v.map_view
        p['focus'] = self.focus
        p['aperture'] = self.v.aperture
        p['exposure'] = self.v.exposure
        p['screen'] = viewport[2:]
        vao.render(vertices=3)

    def status(self):
        label = MODES[self.aa]
        if self.fg:
            label += ' + FG'
        if self.accumulating and self.v.ray_enabled:
            label += f' · RTX pass {self.v.ray_pass}/24'
        return f'{label}\n{self.size[0]} × {self.size[1]} → {self.target[0]} × {self.target[1]}'
