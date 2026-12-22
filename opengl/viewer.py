"""Native OpenGL viewer for the full GNM Head v4 model."""
import sys
from dataclasses import replace
from time import monotonic
from pathlib import Path

from expression_rig import ExpressionRig
from identity_sampler import IdentitySampler
from eye_aim import EyeAim
from head_follow import HeadFollow
from performance import CapturedPerformance, FacePerformance
from companion import LiveCompanion
from companion_panel import CompanionPanel, pair_chat, pairing
from emotion_score import BEATS
from video_import import VideoImportButton
from viewport_recording import ViewportRecording
from skin_material import material_coordinates, scan_coordinates
from portrait import Portrait, MODES
from map_strip import MapStrip, MapTargets
from groom import Groom
from studio import load_studio
from face_material import Appearance, FaceMaterial, MAPS, PACK_FILES, SCANS, VIEWS
from PIL import Image
from rig_overlay import RigOverlay
from pose_rig import PoseRig, PoseHandle

import moderngl as gl
import numpy as np
from gnm.shape import gnm_common, gnm_numpy
from PySide6.QtCore import QEvent, QSize, Qt, QSignalBlocker, Signal, QTimer
from PySide6.QtGui import QIcon, QMatrix4x4, QSurfaceFormat, QVector3D
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

HERE = Path(__file__).resolve().parent
LIGHTS = {
    # Key angle, elevation, softness, fill, rim and warmth in slider units.
    "Soft studio": (-43,29,32,100,100,40),
    "Window light": (55,19,55,71,55,8),
    "Warm side light": (-68,24,21,36,128,85),
}
DEFAULT_LIGHT = "Window light"
HAIR = {"Off": (0.,0.,0.), "Espresso": (.6,.39,.29), "Chestnut": (1.7,.76,.39),
        "Ash blond": (4.8,3.35,1.9), "Silver": (6.,5.8,5.6)}


def colors_for(model):
    rgb = np.full((model.num_vertices, 3), (0.69, 0.49, 0.40), np.float32)
    interior = np.setdiff1d(model.vertex_group_indices("skin"), model.vertex_group_indices("skin_exterior"))
    # GNM v4's nose_region ends at the nostril rim. The remaining interior
    # vertices belong to the nasal passages, eye sockets and mouth.
    nasal = np.setdiff1d(interior, np.union1d(model.vertex_group_indices("eye_sockets"),
                                             model.vertex_group_indices("mouth_sock")))
    rgb[nasal] = (.43, .24, .21)
    for name, color in {
        "scleras": (0.94, 0.91, 0.86), "irises": (0.27, 0.38, 0.34),
        "pupils": (0.04, 0.045, 0.05), "teeth": (0.95, 0.90, 0.82),
        "gums": (0.71, 0.37, 0.37), "tongue": (0.72, 0.39, 0.39),
        "mouth_sock": (0.26, 0.12, 0.12),
    }.items():
        rgb[model.vertex_group_indices(name)] = color
    # Keep the scalp pole and back seam tinted even where the UV scan fades out.
    tint = np.zeros(model.num_vertices, np.float32)
    tint[model.vertex_group_indices("skin")] = 1.
    tint[model.vertex_group_indices("mouth_sock")] = 0.
    return np.column_stack((rgb, tint))


class EmotionBadge(QLabel):
    """Keep the live pose name in the portrait, independent of rig and preview overlays."""
    def __init__(self, view):
        super().__init__(view)
        self.setAccessibleName("Viewport emotion")
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet("""
            QLabel { color:#f1f8ff; background:rgba(11,23,36,220);
                     border:1px solid rgba(146,199,226,145); border-radius:17px;
                     padding:6px 19px; font-size:17px; font-weight:600; }
        """)
        self.connection = QPushButton(view)
        self.connection.setAccessibleName("Chat connection and activity")
        self.connection.setToolTip("Show chat activity and plan")
        self.connection.hide()
        self.question = QLabel(view)
        self.question.setTextFormat(Qt.PlainText)
        self.question.setAlignment(Qt.AlignCenter)
        self.question.setWordWrap(True)
        self.question.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.question.setStyleSheet("background:rgba(38,32,27,232);color:#ffdcac;padding:6px;border-radius:7px")
        self.question.hide()
        self.hide()
        view.installEventFilter(self)

    def set_connection(self,text,connected,question):
        if (text,connected,question)==getattr(self,"last_connection",None):
            return
        self.last_connection = text,connected,question
        self.connection.setText(text)
        color = "#8ee4b6" if connected else "#c5cdd2"
        self.connection.setStyleSheet(f"QPushButton {{color:{color};background:rgba(16,30,38,224);"
                                     "border:1px solid #536775;border-radius:12px;padding:4px 10px}")
        self.connection.setVisible(bool(text))
        self.question.setText(question)
        self.question.setVisible(bool(question))
        self.place()

    def place(self):
        view = self.parentWidget()
        self.adjustSize()
        self.connection.adjustSize()
        emotion_width = 0 if self.isHidden() else self.width()
        link_width = 0 if self.connection.isHidden() else self.connection.width()
        gap = 6 if emotion_width and link_width else 0
        left = max(0,(view.width()-emotion_width-link_width-gap)//2)
        y = max(0,view.height()-self.height()-18)
        self.move(left,y)
        self.connection.move(left+emotion_width+gap,y+(self.height()-self.connection.height())//2)
        if not self.question.isHidden():
            self.question.setFixedWidth(min(480,max(1,view.width()-24)))
            self.question.adjustSize()
            self.question.move((view.width()-self.question.width())//2,max(0,y-self.question.height()-6))
        self.connection.raise_()
        self.question.raise_()

    def eventFilter(self, obj, event):
        if event.type()==QEvent.Resize:
            self.place()
        return False

    def show_stage(self, name):
        self.setText(name)
        self.place()
        self.raise_()


class HeadView(QOpenGLWidget):
    weights_changed = Signal()
    pose_changed = Signal()
    stage_changed = Signal(str)
    ray_failed = Signal(str)

    def __init__(self, model, status):
        super().__init__()
        self.model = model
        self.status = status
        self.ray_enabled = "--raster" not in sys.argv
        self.quality = 0 if "--raster" in sys.argv else MODES.index("DLSS Quality")
        self.ultra = "--raster" not in sys.argv
        self.aperture = .32
        self.exposure = 0.
        self.environment = 1.
        self.studio_angle = 0
        self.hair_style = 1
        self.hair_color = HAIR["Espresso"]
        self.ray_preset = 1
        self.ray_pass = 0
        self.face_material = FaceMaterial(model)
        self.map_view = 0
        self.map_targets = None
        self.map_strip = None
        self.wrinkle_gain = 1.
        self.scatter_gain = 1.
        self.light_angle, self.elevation, size, fill, rim, warmth = LIGHTS[DEFAULT_LIGHT]
        self.light_size, self.fill_level = size/100, fill/100
        self.rim_level, self.warmth = rim/100, warmth/100
        self.frame_gen = True
        self.ray_backend = None
        self.ray_frame_key = None
        self.identity = np.zeros(model.identity_dim, "f4")
        self.expression = np.zeros(model.expression_dim, "f4")
        self.rotations = np.zeros((model.num_joints, 3), "f4")
        self.translation = np.zeros(3, "f4")
        self.dirty = True
        self.pitch = self.yaw = 0
        self.distance = 0.58
        self.focus = (0, 0.272, 0.055)
        self.rig = ExpressionRig(model)
        self.eye_aim = EyeAim(model)
        self.follow = HeadFollow(model)
        self.projected_pose = None
        self.projection_key = None
        self.show_performance_rig = False
        self.performance = None
        self.playback = QTimer(self)
        self.playback.setTimerType(Qt.PreciseTimer)
        self.playback.setInterval(16)
        self.rate_key = None
        self.render_info = QLabel()
        self.render_info.setWordWrap(True)
        self.playback.timeout.connect(self.animate)
        self.follow_timer = QTimer(self)
        self.follow_timer.setSingleShot(True)
        self.follow_timer.setTimerType(Qt.PreciseTimer)
        self.follow_timer.timeout.connect(self.request_deform)
        self.pose_rig = PoseRig(model.joint_names, model.joint_parent_indices)
        self.mode = "All handles"
        self.channel = 0
        self.tongue_only = False
        self.full_camera = None
        self.drag = None
        self.overlay = RigOverlay(self)
        self.setMouseTracking(True)
        self.last_mouse = None
        self.setMinimumSize(360, 380)

    @property
    def key_light(self):
        az,el = np.radians([self.light_angle,self.elevation])
        return np.array([np.sin(az)*np.cos(el),np.sin(el),np.cos(az)*np.cos(el)],dtype='f4')

    def initializeGL(self):
        self.ctx = gl.create_context(require=430)
        m = self.model
        self.compute = self.ctx.compute_shader((HERE / "deform.glsl").read_text(encoding="utf-8"))
        self.program = self.ctx.program(vertex_shader=(HERE / "head.vert").read_text(encoding="utf-8"),
                                        fragment_shader=(HERE / "head.frag").read_text(encoding="utf-8"))
        self.compute["vertex_count"] = m.num_vertices
        rest = np.column_stack((m.template_vertex_positions, np.ones(m.num_vertices), m.skinning_weights.T))
        basis = np.concatenate((m.expression_basis, m.pose_correctives_regressor.reshape(-1, m.num_vertices, 3)))
        faces = m.triangles_group("~eye_exteriors").astype("i4")
        # Store each incident face as its two other vertices in winding order.
        corners = np.concatenate([np.roll(faces, -i, axis=1) for i in range(3)])
        corners = corners[np.argsort(corners[:, 0], kind="stable")]
        offsets = np.r_[0, np.cumsum(np.bincount(corners[:, 0], minlength=m.num_vertices))]
        self.positions = self.ctx.buffer(reserve=16 * m.num_vertices)
        self.coefficients = self.ctx.buffer(reserve=4 * (m.identity_dim + len(basis)))
        self.storage = [
            self.ctx.buffer(rest.astype("f4")), self.ctx.buffer(m.vertex_identity_basis.tobytes()),
            self.ctx.buffer(basis), self.positions, self.ctx.buffer(offsets.astype("i4")),
            self.ctx.buffer(corners[:, 1:].tobytes()), self.coefficients,
            self.ctx.buffer(reserve=16 * m.num_vertices),
        ]
        materials = material_coordinates(m)
        self.groom = Groom(self, materials)
        regions = np.zeros((m.num_vertices,3),'f4')
        regions[:,0] = self.groom.field
        for i,name in enumerate(('teeth','gums','tongue','mouth_sock'),1):
            regions[m.vertex_group_indices(name),1] = i
        regions[m.vertex_group_indices('lower_lip'),2] = 1
        regions[m.vertex_group_indices('upper_lip'),2] = 1
        color_binding = [(self.ctx.buffer(colors_for(m)), "4f", "color"),
                         (self.ctx.buffer(regions), "3f", "regions"),
                         (self.ctx.buffer(materials), "4f", "material"),
                         (self.ctx.buffer(scan_coordinates(materials)), "2f", "scan_uvs"),
                         (self.ctx.buffer(np.load(HERE / "materials/ambient-visibility.npy",
                                                  allow_pickle=False)), "1f", "ambient_visibility")]
        def upload(path, mode, tile=False):
            with Image.open(path) as source:
                image = source if source.mode==mode else source.convert(mode)
                texture = self.ctx.texture(image.size, len(image.getbands()), image.tobytes(), alignment=1)
            texture.build_mipmaps()
            texture.filter = (gl.LINEAR_MIPMAP_LINEAR, gl.LINEAR)
            texture.repeat_x = texture.repeat_y = tile
            return texture

        self.skin_textures = []
        for unit, (uniform, name, mode) in enumerate(MAPS):
            self.skin_textures.append(upload(HERE/"materials"/name,mode,uniform=='skin_variation'))
            self.program[uniform] = unit
        studio,sh = load_studio(self.ctx)
        self.program['studio'] = len(self.skin_textures)
        self.program['sh'].write(sh)
        self.skin_textures.append(studio)
        # Share the studio, iris and expression layers across all sets. Switching
        # identity only rebinds textures, including at the native 8K resolution.
        self.material_sets = [self.skin_textures]*len(SCANS)
        for folder in self.face_material.packs:
            textures = self.skin_textures.copy()
            for unit,(uniform,_,mode) in enumerate(MAPS):
                if uniform in PACK_FILES:
                    textures[unit] = upload(folder/PACK_FILES[uniform],mode)
            self.material_sets.append(textures)
        self.shadow_program = self.ctx.program(vertex_shader="""#version 430 core
            layout(std430,binding=3) readonly buffer Positions { vec4 posed[]; };
            uniform mat4 light_clip;
            void main() { gl_Position = light_clip * posed[gl_VertexID]; }
            """, fragment_shader="#version 430 core\nvoid main() {}")
        self.shadow_depth = self.ctx.depth_texture((1536, 1536))
        self.shadow_depth.repeat_x = self.shadow_depth.repeat_y = False
        self.shadow_depth.filter = (gl.LINEAR, gl.LINEAR)
        self.shadow_fbo = self.ctx.framebuffer(depth_attachment=self.shadow_depth)
        self.program["shadow_map"] = len(self.skin_textures)
        self.ray_texture = self.ctx.texture((1,1), 4, bytes([255,255,0,0]))
        self.program["ray_lighting"] = len(self.skin_textures)+1
        self.vao = self.ctx.vertex_array(self.program, color_binding, self.ctx.buffer(faces))
        tongue_faces = m.triangles_group("tongue").astype("i4")
        self.shadow_vao = self.ctx.vertex_array(self.shadow_program, [], self.ctx.buffer(faces))
        self.tongue_shadow_vao = self.ctx.vertex_array(self.shadow_program, [], self.ctx.buffer(tongue_faces))
        self.tongue_vao = self.ctx.vertex_array(self.program, color_binding, self.ctx.buffer(tongue_faces))
        info = self.ctx.info
        self.renderer = info['GL_RENDERER']
        self.raster_status = f"{self.renderer}\nOpenGL {info['GL_VERSION'].split()[0]}"
        self.portrait = Portrait(self)
        self.status.setText(self.raster_status)
        self.dirty = True

    def start_performance(self, intensity, *, take=None, live=False):
        # The manual widgets retain their own arrays. Playback owns a separate
        # pose and constraint state, so leaving the mode restores the edited rig.
        if live:
            performance = LiveCompanion(self)
        elif take is not None:
            performance = CapturedPerformance(self, take)
        else:
            performance = FacePerformance(self)
        self.manual_state = (self.expression, self.rotations, self.eye_aim, self.follow, self.translation)
        self.expression = self.expression.copy()
        self.rotations = self.rotations.copy()
        self.translation = self.translation.copy()
        self.eye_aim = EyeAim(self.model)
        self.follow = HeadFollow(self.model)
        self.follow.enabled = self.manual_state[3].enabled and take is None
        self.follow.delay = self.manual_state[3].delay
        self.performance = performance
        self.performance.intensity = intensity
        self.elapsed = 0.
        self.stage = ""
        self.last_frame = monotonic()
        self.follow_timer.stop()
        self.playback.start()
        self.animate()

    def animate(self):
        now = monotonic()
        elapsed = self.elapsed + now-self.last_frame
        self.last_frame = now
        self.elapsed = elapsed
        self.apply_performance_frame()

    def apply_performance_frame(self):
        stage = self.performance.apply(self, self.elapsed)
        if stage != self.stage:
            self.stage = stage
            self.stage_changed.emit(stage)

    def toggle_playback(self):
        if self.playback.isActive():
            self.playback.stop()
            self.update()
            self.follow_timer.stop()
        else:
            self.last_frame = monotonic()
            self.playback.start()

    def stop_performance(self):
        self.playback.stop()
        self.follow_timer.stop()
        self.expression, self.rotations, self.eye_aim, self.follow, self.translation = self.manual_state
        self.performance = self.manual_state = None
        self.request_deform()

    def request_deform(self):
        self.dirty = True
        self.update()

    def set_ray_lighting(self, enabled):
        self.ray_enabled = enabled
        self.update()

    def update_ray_lighting(self, size, matrix, fov):
        if self.ray_enabled:
            try:
                if self.ray_backend is None:
                    from rtx_lighting import RayLighting
                    self.ray_backend = RayLighting(self.model, self.renderer)
                accumulating = self.portrait.accumulating
                samples = (5,10,12)[self.ray_preset]
                key = (id(self.posed), self.tongue_only, size, matrix.tobytes(), fov,
                       self.light_angle, self.elevation, self.light_size, samples, accumulating)
                if key != self.ray_frame_key or self.portrait.reset:
                    self.ray_pass = 0
                if self.ray_pass < (24 if accumulating else 1):
                    light = self.ray_backend.render(self.posed, self.tongue_only, size,
                                                    self.camera_rotation, matrix[3,:3], fov,
                                                    self.key_light, self.light_size, samples,
                                                    self.ray_pass, accumulating)
                    if self.ray_texture.size != size:
                        self.ray_texture.release()
                        self.ray_texture = self.ctx.texture(size, 4)
                        self.ray_texture.repeat_x = self.ray_texture.repeat_y = False
                    self.ray_texture.write(light, alignment=1)
                    self.ray_frame_key = key
                    self.ray_pass += 1
            except (ImportError, OSError, RuntimeError) as error:
                self.ray_enabled = False
                self.ray_failed.emit(str(error))
                print(f"RTX lighting unavailable: {error}", file=sys.stderr, flush=True)
        self.program["use_ray_lighting"] = self.ray_enabled
    def report_render(self):
        p = self.portrait
        key = (p.key, p.aa, self.ray_enabled, self.playback.isActive(), self.playback.interval())
        now = monotonic()
        if self.rate_key != key:
            self.rate_key = key
            self.rate_start = now
            self.rate_count = 0
            self.rate_text = 'Measuring…' if self.playback.isActive() else 'Still frame'
        else:
            self.rate_count += 1
            if self.playback.isActive() and now-self.rate_start >= .65:
                self.rate_text = f'{self.rate_count/(now-self.rate_start):.1f} rendered FPS'
                self.rate_start, self.rate_count = now, 0
        info = p.status() + '\n' + self.rate_text
        if p.aa != self.quality:
            info += '\n' + ('Enable RTX lighting for Ray Reconstruction.'
                            if self.quality == 3 and not self.ray_enabled else 'Requested NVIDIA mode unavailable.')
        if self.render_info.text() != info:
            self.render_info.setText(info)
            self.render_info.setToolTip(p.failure)
        status = f"{self.ray_backend.name}\nVulkan RTX + OpenGL" if self.ray_enabled else self.raster_status
        if self.status.text() != status:
            self.status.setText(status)

    def deform(self):
        m = self.model
        joints = m.joint_positions_bind_pose(self.identity)
        head_before = self.rotations[self.follow.joint].copy()
        handle = self.drag["handle"] if self.drag else None
        manual_head = isinstance(handle, PoseHandle) and handle.joint == self.follow.joint and handle.action in ("turn", "roll")
        paused = self.performance is not None and not self.playback.isActive()
        if not paused and not manual_head and self.follow.step(self, joints, monotonic()):
            if self.performance is None and not self.follow_timer.isActive():
                self.follow_timer.start(16)
        else:
            self.follow_timer.stop()
        transforms = m.joint_transforms_world(joints, self.rotations, self.translation)
        eyes_changed = self.eye_aim.solve(self, joints, transforms)
        if eyes_changed:
            transforms = m.joint_transforms_world(joints, self.rotations, self.translation)
        if self.performance is None and (eyes_changed or not np.array_equal(head_before, self.rotations[self.follow.joint])):
            self.pose_changed.emit()
        self.joint_frames = transforms.copy()
        transforms[:, :3, 3] -= (transforms[:, :3, :3] @ joints[:, :, None])[:, :, 0]
        rotations = self.rotations
        if m.rotation_frame.value == "bone_aligned":
            rotations = m.bone_aligned_to_world_aligned_rotations(rotations)
        residual = gnm_common.axis_angle_to_rotation_matrix(rotations) - np.eye(3, dtype="f4")
        self.coefficients.write(np.r_[self.identity, self.expression, residual.ravel()])
        self.compute["joints"].write(transforms.transpose(0, 2, 1).astype("f4").tobytes())
        self.compute.run((m.num_vertices + 127) // 128)
        self.ctx.memory_barrier()
        # One read per changed pose keeps attachments on the exact drawn surface.
        self.posed = np.frombuffer(self.positions.read(), np.float32).reshape(-1, 4)
        self.face_material.update(self)
        self.skin_rotations = (m.skinning_weights.T @ transforms[:, :3, :3].reshape(4, 9)).reshape(-1, 3, 3)
        self.dirty = False
        if self.performance is not None and self.show_performance_rig:
            self.weights_changed.emit()
            self.pose_changed.emit()

    def paintGL(self):
        fbo = self.ctx.detect_framebuffer(self.defaultFramebufferObject())
        fbo.use()
        scale = self.devicePixelRatioF()
        viewport = (0, 0, round(self.width()*scale), round(self.height()*scale))
        portrait = self.portrait
        if portrait.pending and self.playback.isActive() and not self.show_performance_rig and self.last_mouse is None:
            portrait.pending = False
            portrait.present(fbo, viewport)
            if self.dirty:
                self.update()
            return
        self.draw_scene(fbo, viewport)
        self.report_render()
        self.project_rig()

    @staticmethod
    def camera_matrix(focus, distance, pitch, yaw):
        view = QMatrix4x4()
        view.translate(0, 0, -distance)
        view.rotate(pitch, 1, 0, 0)
        view.rotate(yaw, 0, 1, 0)
        view.translate(-QVector3D(*focus))
        return view

    def draw_scene(self, fbo, viewport, comparison_mode=None):
        portrait = self.portrait
        self.ctx.enable_only(gl.DEPTH_TEST)
        if fbo is not None:
            self.ctx.clear(0.12, 0.15, 0.16, 1.0)
        for binding, buffer in enumerate(self.storage):
            buffer.bind_to_storage_buffer(binding)
        if self.dirty:
            self.deform()
        view = self.camera_matrix(self.focus, self.distance, self.pitch, self.yaw)
        projection = QMatrix4x4()
        fov = 33.
        projection.perspective(fov, viewport[2] / max(1, viewport[3]), 0.02, 4)
        matrix = np.array(view.data(), dtype="f4").reshape(4, 4)
        self.camera_rotation = matrix[:3, :3].T
        self.program["model_view"].write(matrix.tobytes())
        self.face_material.bind(self)
        self.program['environment'] = self.environment
        self.program['studio_angle'] = np.deg2rad(self.studio_angle)
        self.program['hair_color'] = self.hair_color
        eye_origins = self.joint_frames[self.eye_aim.eyes, :3, 3]
        self.program["eye_centers"].write((eye_origins @ self.camera_rotation.T + matrix[3,:3]).astype("f4"))
        self.mvp = np.array((projection * view).data(), dtype="f4").reshape(4, 4).T
        ray_size = portrait.begin(viewport, matrix, projection, comparison_mode)
        self.update_ray_lighting(ray_size, matrix, fov)
        if not self.ray_enabled:
            center = (self.posed[:,:3].max(0) + self.posed[:,:3].min(0))*.5
            toward_key = self.camera_rotation.T @ self.key_light
            light = QMatrix4x4()
            light.ortho(-.23,.23,-.23,.23,.1,.9)
            light.lookAt(QVector3D(*(center+.5*toward_key)), QVector3D(*center),
                         QVector3D(*self.camera_rotation[1]))
            light_bytes = np.asarray(light.data(), dtype="f4").tobytes()
            self.program["light_clip"].write(light_bytes)
            self.shadow_program["light_clip"].write(light_bytes)
            self.shadow_fbo.use()
            self.shadow_fbo.clear(depth=1)
            (self.tongue_shadow_vao if self.tongue_only else self.shadow_vao).render()
        portrait.scene.use()
        portrait.scene.clear(0,0,0,0,depth=1)
        self.ctx.viewport = (0,0,*portrait.size)
        for unit, texture in enumerate(self.material_sets[self.face_material.appearance.scan]):
            texture.use(unit)
        self.shadow_depth.use(len(self.skin_textures))
        self.ray_texture.use(len(self.skin_textures)+1)
        self.program["projection_view"].write(self.mvp.T.tobytes())
        (self.tongue_vao if self.tongue_only else self.vao).render()
        if comparison_mode is None and self.map_strip is not None and self.map_strip.isVisible():
            if self.map_targets is None:
                self.map_targets = MapTargets(self)
            self.map_targets.render(self, self.camera_matrix(*self.full_camera) if self.tongue_only else view)
            self.map_strip.update()
        eye_depth = -(eye_origins @ self.camera_rotation.T + matrix[3,:3])[:,2].mean()-.012
        portrait.finish(fbo, viewport, self.distance if self.tongue_only else float(eye_depth))

    def project_rig(self):
        if self.mode == "Performance" and not self.show_performance_rig:
            return
        key = (self.mvp.tobytes(), self.width(), self.height(), self.mode, self.channel,
               self.overlay.isVisible(), id(self.drag))
        if self.projected_pose is self.posed and self.projection_key == key:
            return
        self.projected_pose, self.projection_key = self.posed, key
        self.overlay.setGeometry(self.rect())
        if self.shows_pose:
            pivots = self.joint_frames[:, :3, 3]
            targets = self.eye_aim.targets
            parent = self.eye_aim.parent_position
            if self.performance is not None:
                # The performance fixates beyond the close-up camera. Display
                # a short segment of each real aim ray so its motion is visible.
                targets = {j: pivots[j] + .24*(p - pivots[j]) for j, p in targets.items()}
                parent = np.mean(list(targets.values()), axis=0)
            self.pose_rig.project(self.mvp, pivots, np.array([self.width(), self.height()]),
                                  targets, parent)
        self.overlay.project(self.handles(), self.posed, self.mvp)

    @property
    def shows_pose(self):
        return self.combined_handles or self.mode == "Pose / position"

    @property
    def combined_handles(self):
        return self.mode == "All handles" or (self.mode == "Performance" and self.show_performance_rig)

    def handles(self):
        if self.combined_handles:
            return self.rig.face + self.rig.tongue
        if self.mode == "Face handles":
            return self.rig.face
        if self.mode == "Tongue handles":
            return self.rig.tongue
        if self.mode == "Single channel":
            return [self.rig.direct[self.channel]]
        return []

    def configure_rig(self, mode, channel):
        self.drag = self.last_mouse = self.overlay.hover = None
        self.mode, self.channel = mode, channel
        self.overlay.setVisible(mode != "Performance" or self.show_performance_rig)
        isolate = mode == "Tongue handles" or (mode == "Single channel" and
                                               self.rig.direct[channel].region == "tongue")
        if isolate and not self.tongue_only:
            self.full_camera = (self.focus, self.distance, self.pitch, self.yaw)
            self.focus, self.distance, self.pitch, self.yaw = (0, .23, .084), .16, 55, 0
        elif self.tongue_only and not isolate:
            self.focus, self.distance, self.pitch, self.yaw = self.full_camera
        self.tongue_only = isolate
        self.update()

    def start_drag(self, handle, point, depth):
        if isinstance(handle, PoseHandle):
            if handle.joint == self.follow.joint and handle.action in ("turn", "roll"):
                self.follow.reset()
            self.drag = self.pose_rig.begin(self, handle, point, depth)
            return
        position = self.posed[handle.vertex]
        clip = self.mvp @ position
        inverse = np.linalg.inv(self.mvp)
        def world_step(axis, extent):
            shifted = clip.copy()
            shifted[axis] += extent * clip[3]
            world = inverse @ shifted
            return world[:3] / world[3] - position[:3]
        right = world_step(0, 2 / self.width())
        down = world_step(1, -2 / self.height())
        if depth:
            toward_camera = np.cross(down, right)
            down = -toward_camera / np.linalg.norm(toward_camera) * np.linalg.norm(down)
            right = np.zeros(3)
        self.drag = {"handle": handle, "point": point, "initial": self.expression.copy()}
        if self.combined_handles:
            index = self.overlay.handles.index(handle)
            self.drag["marker_offset"] = self.overlay.points[index] - self.overlay.anchors[index]
        if handle.channel is None:
            channels, jacobian_inverse = self.rig.drag_map(handle, self.skin_rotations, self.handles())
            self.drag.update(channels=channels, mapping=jacobian_inverse @ np.stack([right, down], axis=1))

    def drag_to(self, point):
        drag = self.drag
        if isinstance(drag["handle"], PoseHandle):
            self.pose_rig.apply(self, drag, point)
            self.dirty = True
            self.pose_changed.emit()
            self.update()
            return
        delta = point - drag["point"]
        channel = drag["handle"].channel
        if channel is None:
            channels = drag["channels"]
            change = drag["mapping"] @ [delta.x(), delta.y()]
            self.expression[channels] = np.clip(drag["initial"][channels] + change, -3, 3)
        else:
            self.expression[channel] = np.clip(drag["initial"][channel] + delta.x() / 55, -3, 3)
        self.dirty = True
        self.weights_changed.emit()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            handle = self.overlay.pick(event.position()) if self.performance is None else None
            if handle is not None:
                self.start_drag(handle, event.position(), bool(event.modifiers() & Qt.ShiftModifier))
            else:
                self.last_mouse = event.position()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.drag is not None:
                self.drag_to(event.position())
            self.drag = self.last_mouse = None
            self.update()
            self.overlay.update()

    def leaveEvent(self, event):
        self.overlay.hover = None
        self.overlay.update()

    def mouseMoveEvent(self, event):
        if self.drag is not None and event.buttons() & Qt.LeftButton:
            self.drag_to(event.position())
        elif self.last_mouse is not None and event.buttons() & Qt.LeftButton:
            delta = event.position() - self.last_mouse
            self.last_mouse = event.position()
            self.yaw += delta.x() * 0.45
            self.pitch = np.clip(self.pitch + delta.y() * 0.45, -89, 89)
            self.update()
        else:
            self.overlay.hover = self.overlay.pick(event.position()) if self.overlay.isVisible() else None
            self.setCursor(Qt.OpenHandCursor if self.overlay.hover and self.performance is None else Qt.ArrowCursor)
            self.overlay.update()

    def wheelEvent(self, event):
        self.distance = np.clip(self.distance * 0.9 ** (event.angleDelta().y()/120), 0.06 if self.tongue_only else 0.19, 1.8)
        self.update()


class ParameterGroup(QWidget):
    def __init__(self, title, names, values, limit, changed):
        super().__init__()
        self.values = values.reshape(-1)
        self.changed = changed
        self.selector = QComboBox()
        self.selector.addItems(names)
        self.number = QDoubleSpinBox()
        self.number.setDecimals(3)
        self.number.setRange(-limit, limit)
        self.number.setSingleStep(limit / 100)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(-round(1000*limit), round(1000*limit))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 8)
        layout.addWidget(QLabel(title))
        layout.addWidget(self.selector)
        row = QHBoxLayout()
        row.addWidget(self.slider)
        row.addWidget(self.number)
        layout.addLayout(row)
        self.selector.currentIndexChanged.connect(self.refresh)
        self.number.valueChanged.connect(self.set_value)
        self.slider.valueChanged.connect(lambda value: self.number.setValue(value / 1000))

    def set_limit(self, limit):
        with QSignalBlocker(self.number), QSignalBlocker(self.slider):
            self.number.setRange(-limit, limit)
            self.slider.setRange(-round(1000 * limit), round(1000 * limit))
        self.refresh()

    def refresh(self):
        value = float(self.values[self.selector.currentIndex()])
        with QSignalBlocker(self.number), QSignalBlocker(self.slider):
            self.number.setValue(value)
            self.slider.setValue(round(1000 * value))

    def set_value(self, value):
        self.values[self.selector.currentIndex()] = value
        self.refresh()
        self.changed()


class IdentitySlider(QSlider):
    def wheelEvent(self, event):
        # Scroll through the long list without editing the value under the cursor.
        event.ignore()


class IdentityGroup(ParameterGroup):
    """Keep the precise single-channel editor and offer a bank for mixing shapes."""
    def __init__(self, view, changed):
        names = view.model.identity_names
        super().__init__("Identity", names, view.identity, 3, changed)
        self.view = view
        self.sampler = IdentitySampler(view.model)
        self.previous = None
        self.selector.setAccessibleName("Identity channel")
        self.slider.setAccessibleName("Identity weight")
        self.number.setAccessibleName("Identity value")
        self.rows = []
        self.scan = QComboBox()
        self.scan.setAccessibleName("Skin scan")
        self.scan.addItems(view.face_material.scan_names)
        self.scan.setToolTip("Change the skin material while keeping shape, tone and eye color.")
        self.scan.currentIndexChanged.connect(self.choose_scan)
        sources = QHBoxLayout()
        sources.addWidget(QLabel("Skin scan"))
        sources.addWidget(self.scan, 1)
        self.layout().addLayout(sources)
        self.restore = QPushButton("Previous face")
        self.restore.setEnabled(False)
        self.restore.clicked.connect(self.swap_previous)
        reset = QPushButton("Reset identity")
        reset.clicked.connect(self.clear)
        actions = QHBoxLayout()
        actions.addWidget(self.restore)
        actions.addWidget(reset)
        self.layout().addLayout(actions)
        self.expand = QCheckBox(f"Show all {len(names)} sliders")
        self.expand.toggled.connect(self.show_sliders)
        self.layout().addWidget(self.expand)
        self.bank = QScrollArea()
        self.bank.setWidgetResizable(True)
        self.bank.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bank.setFixedHeight(205)
        self.bank.hide()
        self.layout().addWidget(self.bank)
        self.selector.activated.connect(self.reveal_row)

    def show_sliders(self, visible):
        if visible and not self.rows:
            panel = QWidget()
            layout = QVBoxLayout(panel)
            layout.setContentsMargins(5, 5, 5, 5)
            for i in range(self.selector.count()):
                name = self.selector.itemText(i)
                slider = IdentitySlider(Qt.Horizontal)
                slider.setAccessibleName(name)
                slider.setRange(self.slider.minimum(), self.slider.maximum())
                slider.valueChanged.connect(lambda value, index=i: self.edit_row(index, value))
                row = QHBoxLayout()
                row.addWidget(QLabel(name))
                row.addWidget(slider, 1)
                layout.addLayout(row)
                self.rows.append(slider)
            self.bank.setWidget(panel)
        self.bank.setVisible(visible)
        if visible:
            self.sync_rows()
            self.reveal_row(self.selector.currentIndex())

    def reveal_row(self, index):
        if self.rows and self.expand.isChecked():
            self.bank.ensureWidgetVisible(self.rows[index])

    def edit_row(self, index, value):
        with QSignalBlocker(self.selector):
            self.selector.setCurrentIndex(index)
        self.set_value(value / 1000)

    def refresh(self):
        super().refresh()
        if self.rows:
            slider = self.rows[self.selector.currentIndex()]
            with QSignalBlocker(slider):
                slider.setValue(self.slider.value())

    def sync_rows(self):
        with QSignalBlocker(self.scan):
            self.scan.setCurrentIndex(self.view.face_material.appearance.scan)
        for row, value in zip(self.rows, self.values):
            with QSignalBlocker(row):
                row.setValue(round(1000 * float(value)))

    def replace_identity(self, values, appearance):
        # Commit all channels together so the GPU and gaze solver get one pose.
        self.previous = (self.values.copy(), self.view.face_material.appearance)
        self.restore.setEnabled(True)
        shape_changed = not np.array_equal(self.values, values)
        self.values[:] = values
        self.view.face_material.appearance = appearance
        self.sync_rows()
        self.refresh()
        if shape_changed:
            self.changed()
        else:
            self.view.update()
        if hasattr(self.view, 'portrait'):
            # Do not blend the last person's features into the new one.
            self.view.portrait.last = None
            self.view.portrait.pending = False

    def choose_scan(self, index):
        self.replace_identity(self.values, replace(self.view.face_material.appearance, scan=index))

    def randomize(self):
        self.replace_identity(self.sampler.sample(self.values),
                              self.view.face_material.appearance.shuffled(self.sampler.rng,self.scan.count()))

    def shuffle_appearance(self):
        self.replace_identity(self.values, self.view.face_material.appearance.shuffled(self.sampler.rng,self.scan.count()))

    def swap_previous(self):
        if self.previous is not None:
            self.replace_identity(*self.previous)

    def clear(self):
        self.replace_identity(0., Appearance())


class Window(QWidget):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,"map_strip"):
            self.map_strip.setFixedHeight(max(100,min(205,self.height()//5,self.view.width()//6+30)))

    def closeEvent(self, event):
        if self.recording.session is not None:
            event.ignore()
            if not self.close_after_recording:
                self.close_after_recording = True
                self.recording.finished.connect(self.close)
                self.recording.stop()
            return
        self.companion.stop()
        self.companion.outline.executor.shutdown(wait=False,cancel_futures=True)
        self.view.playback.stop()
        if self.view.map_targets is not None:
            self.view.makeCurrent()
            self.view.map_targets.release()
            self.view.map_targets = None
            self.view.doneCurrent()
        if hasattr(self.view, "portrait"):
            self.view.portrait.close()
        super().closeEvent(event)

    def __init__(self, model):
        super().__init__()
        self.setWindowTitle("Quill · Portrait viewer")
        area = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1480,round(area.width()*.88)), min(1080,round(area.height()*.86)))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        status = QLabel()
        status.setWordWrap(True)
        self.view = HeadView(model, status)
        portrait = QVBoxLayout()
        portrait.setSpacing(0)
        portrait.addWidget(self.view, 1)
        self.map_strip = self.view.map_strip = MapStrip(self.view)
        portrait.addWidget(self.map_strip)
        layout.addLayout(portrait, 1)
        # A separate caption row stays clear of the rig, even on a tight camera crop.
        caption = QFrame()
        caption.setObjectName("emotionCaption")
        caption.setStyleSheet("""
            QFrame#emotionCaption { background: #161d24; border-top: 1px solid #36424d; }
            QLabel { color: #f5f7fa; font-size: 21px; font-weight: 600; }
            QPushButton { color: #c9d5df; background: #26313c; font-size: 22px;
                          border: 0; border-radius: 15px; padding-bottom: 3px; }
            QPushButton:hover { background: #425364; }
            QPushButton:pressed { background: #5c7389; }
        """)
        strip = QHBoxLayout(caption)
        strip.setContentsMargins(14,10,14,10)
        previous = QPushButton("‹")
        following = QPushButton("›")
        for button, label in ((previous,"Previous emotion"), (following,"Next emotion")):
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setFixedSize(30,30)
        self.emotion_caption = QLabel()
        self.emotion_caption.setAccessibleName("Current emotion")
        self.emotion_caption.setAlignment(Qt.AlignCenter)
        strip.addStretch()
        strip.addWidget(previous)
        strip.addWidget(self.emotion_caption)
        self.emotion_caption.setMinimumWidth(222)
        strip.addWidget(following)
        strip.addStretch()
        portrait.addWidget(caption)
        caption.hide()
        self.companion = CompanionPanel(self.view)
        self.emotion_badge = EmotionBadge(self.view)
        brand = QLabel(self.view)
        brand.setAccessibleName("Quill logo")
        brand.setAttribute(Qt.WA_TransparentForMouseEvents)
        brand.setFixedSize(56, 56)
        icon = QIcon(str(HERE.parent / "assets" / "brand" / "quill-white.png"))
        brand.setPixmap(icon.pixmap(QSize(56, 56), self.view.devicePixelRatioF()))
        brand.move(12, 12)
        self.companion.viewport_status.connect(self.emotion_badge.set_connection)
        self.emotion_badge.connection.clicked.connect(self.companion.show_activity)
        sidebar = QWidget()
        sidebar.setFixedWidth(295)
        layout.addWidget(sidebar)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0,0,0,0)
        header = QVBoxLayout()
        header.setContentsMargins(22,18,22,6)
        side.addLayout(header)
        panel = QFrame()
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        side.addWidget(scroll,1)
        controls = QVBoxLayout(panel)
        controls.setContentsMargins(22, 0, 22, 18)
        title = QLabel("Quill")
        title.setStyleSheet("font-size: 25px; font-weight: 600")
        header.addWidget(title)
        self.randomize_identity = QPushButton("Randomize identity")
        self.randomize_identity.setToolTip("Change the face shape, skin texture, tone and iris color.")
        self.shuffle_appearance = QPushButton("Shuffle appearance")
        self.shuffle_appearance.setToolTip("Try different skin and eyes on the same face shape.")
        header.addWidget(self.randomize_identity)
        header.addWidget(self.shuffle_appearance)
        self.maps_button = QPushButton("Maps")
        self.maps_button.setCheckable(True)
        self.maps_button.setToolTip("Show live material previews below the portrait.")
        header.addWidget(self.maps_button)
        self.close_after_recording = False
        self.recording = ViewportRecording(self.view)
        self.privacy_mode = QCheckBox("Privacy mode")
        self.privacy_mode.setToolTip("Anonymize viewport cards and hide raw previews before recording.")
        def set_privacy(enabled):
            self.companion.set_privacy(enabled)
            pairing().setValue("viewportPrivacy",enabled)
        self.privacy_mode.toggled.connect(set_privacy)
        self.privacy_mode.setChecked("--privacy" in sys.argv or pairing().value("viewportPrivacy",False,bool))
        header.addWidget(self.privacy_mode)
        header.addWidget(self.recording)
        header.addWidget(self.companion.outline.toggle)
        mode = QComboBox()
        self.mode_selector = mode
        mode.addItems(["All handles", "Performance", "Face handles", "Tongue handles", "Single channel", "Pose / position", "Hide handles"])
        header.addWidget(QLabel("Rig controls"))
        header.addWidget(mode)
        opacity_label = QLabel("Controller opacity  100%")
        opacity_slider = QSlider(Qt.Horizontal)
        opacity_slider.setAccessibleName("Controller opacity")
        opacity_slider.setRange(0, 100)
        opacity_slider.setValue(100)
        opacity_label.setBuddy(opacity_slider)
        controls.addWidget(opacity_label)
        controls.addWidget(opacity_slider)
        def set_opacity(percent):
            opacity_label.setText(f"Controller opacity  {percent}%")
            self.view.overlay.opacity = percent / 100
            self.view.overlay.update()
        opacity_slider.valueChanged.connect(set_opacity)
        opacity_slider.setValue(62)
        help_text = QLabel()
        help_text.setWordWrap(True)
        controls.addWidget(help_text)
        stage_label = QLabel()
        stage_label.setTextFormat(Qt.PlainText)
        stage_label.setWordWrap(True)
        stage_label.setStyleSheet("font-size: 19px; font-weight: 600")
        controls.addWidget(stage_label)
        motion_source = QComboBox()
        motion_source.addItem("Emotional sequence","emotions")
        motion_source.addItem("Live AI Companion","companion")
        motion_source.setAccessibleName("Motion source")
        controls.addWidget(motion_source)
        show_emotion = QCheckBox("Show emotion in viewport")
        show_emotion.setChecked(True)
        show_emotion.toggled.connect(self.emotion_badge.setVisible)
        show_emotion.toggled.connect(self.emotion_badge.place)
        controls.addWidget(show_emotion)
        controls.addWidget(self.companion.chat_controls)
        self.companion.chat_controls.hide()
        targets = QCheckBox("Show activity targets")
        targets.setChecked(True)
        targets.toggled.connect(self.companion.set_targets)
        controls.addWidget(targets)
        controls.addWidget(self.companion.memory_controls)
        self.companion.memory_controls.hide()
        self.emotions = QComboBox()
        self.emotions.setAccessibleName("Jump to emotion")
        self.emotions.setToolTip("Jump to a reaction without changing the current identity or playback state.")
        self.emotions.addItems([f"{i:02} / {len(BEATS)}   {beat.name}" for i,beat in enumerate(BEATS,1)])
        self.emotions.setMaxVisibleItems(12)
        controls.addWidget(self.emotions)

        def display_stage(name):
            performance = self.view.performance
            if isinstance(performance,FacePerformance):
                self.emotion_badge.show_stage(name)
            if isinstance(performance, LiveCompanion):
                self.companion.show_expression(name)
            elif isinstance(performance, FacePerformance):
                self.emotion_caption.setText(name)
                with QSignalBlocker(self.emotions):
                    self.emotions.setCurrentIndex(performance.index)
            else:
                stage_label.setText(name)
        self.view.stage_changed.connect(display_stage)

        def jump_to_emotion(index):
            v = self.view
            sequence = v.performance
            if not isinstance(sequence,FacePerformance) or isinstance(sequence,LiveCompanion):
                return
            index %= len(BEATS)
            v.elapsed = sequence.cycle*sequence.duration + sequence.stage_time(index)
            v.last_frame = monotonic()
            v.follow.reset()
            v.rotations[sequence.head] = sequence.start_rotations[sequence.head]
            v.apply_performance_frame()
            if hasattr(v,'portrait'):
                v.portrait.last = None
                v.portrait.pending = False
        self.emotions.currentIndexChanged.connect(jump_to_emotion)
        previous.clicked.connect(lambda: jump_to_emotion(self.emotions.currentIndex()-1))
        following.clicked.connect(lambda: jump_to_emotion(self.emotions.currentIndex()+1))
        self.video_import = VideoImportButton()
        controls.addWidget(self.video_import)
        imported_take = None
        video_time = QLabel()
        controls.addWidget(video_time)
        timeline = QSlider(Qt.Horizontal)
        timeline.setAccessibleName("Video timeline")
        controls.addWidget(timeline)
        edit_frame = QPushButton("Edit current pose")
        controls.addWidget(edit_frame)
        play = QPushButton("Pause performance")
        controls.addWidget(play)
        def pause_or_resume():
            self.view.toggle_playback()
            self.companion.refresh()
            play.setText("Pause performance" if self.view.playback.isActive() else "Resume performance")
        play.clicked.connect(pause_or_resume)
        intensity = QSpinBox()
        intensity.setRange(15, 120)
        intensity.setValue(85)
        intensity.setPrefix("Expression intensity  ")
        intensity.setSuffix("%")
        controls.addWidget(intensity)
        rig_visible = QCheckBox("Show live controllers")
        rig_visible.setChecked(self.view.show_performance_rig)
        controls.addWidget(rig_visible)
        def show_performance_rig(enabled):
            v = self.view
            v.show_performance_rig = enabled
            if v.mode == "Performance":
                v.overlay.setVisible(enabled)
                v.update()
        rig_visible.toggled.connect(show_performance_rig)
        def set_intensity(value):
            if self.view.performance is not None:
                self.view.performance.intensity = value / 100
                self.view.performance.apply(self.view, self.view.elapsed)
        intensity.valueChanged.connect(set_intensity)
        controls.addSpacing(15)
        def changed():
            self.view.dirty = True
            self.view.update()
        axes = ("X", "Y", "Z")
        v = self.view
        def change_identity():
            if v.performance is not None:
                v.performance.update_identity(v)
                v.apply_performance_frame()
            else:
                v.request_deform()
        identity = IdentityGroup(v, change_identity)
        self.randomize_identity.clicked.connect(identity.randomize)
        self.shuffle_appearance.clicked.connect(identity.shuffle_appearance)
        controls.addWidget(identity)
        self.groups = [
            identity,
            ParameterGroup("Expression", model.expression_names, v.expression, 3, changed),
            ParameterGroup("Joint rotation", [f"{j} · {a} (rad)" for j in model.joint_names for a in axes], v.rotations, 1.57, changed),
            ParameterGroup("Translation", [f"{a} (m)" for a in axes], v.translation, 0.2, changed),
        ]
        rotation_group = self.groups[2]
        def rotation_limit():
            joint = rotation_group.selector.currentIndex() // 3
            rotation_group.set_limit(3.142 if joint in v.eye_aim.eyes else 1.57)
        rotation_group.selector.currentIndexChanged.connect(rotation_limit)
        def edit_rotation():
            joint = rotation_group.selector.currentIndex() // 3
            if joint == v.follow.joint:
                v.follow.reset()
            v.eye_aim.release(joint)
            changed()
        rotation_group.changed = edit_rotation
        expr = self.groups[1]
        controls.addWidget(expr)
        reset_expression = QPushButton("Reset expression")
        def clear_expression():
            v.expression.fill(0)
            expr.refresh()
            changed()
        reset_expression.clicked.connect(clear_expression)
        controls.addWidget(reset_expression)
        reset_pose = QPushButton("Reset pose and position")
        def clear_pose():
            v.follow.reset()
            v.eye_aim.reset()
            v.rotations.fill(0)
            v.translation.fill(0)
            v.pose_changed.emit()
            changed()
        reset_pose.clicked.connect(clear_pose)
        follow_enabled = QCheckBox("Head follows gaze")
        follow_enabled.setChecked(v.follow.enabled)
        follow_enabled.setToolTip("Let a sustained sideways or vertical gaze turn the head after a delay.")
        controls.addWidget(follow_enabled)
        def enable_follow(enabled):
            v.follow.enabled = enabled
            changed()
        follow_enabled.toggled.connect(enable_follow)
        delay = QSpinBox()
        delay.setRange(0, 1000)
        delay.setSingleStep(20)
        delay.setPrefix("Head delay  ")
        delay.setSuffix(" ms")
        delay.setValue(round(1000 * v.follow.delay))
        def set_delay(ms):
            v.follow.delay = ms / 1000
            changed()
        delay.valueChanged.connect(set_delay)
        controls.addWidget(delay)
        extra = QCheckBox("Show all parameters")
        controls.addSpacing(12)
        controls.addWidget(extra)
        for group in self.groups[2:]:
            controls.addWidget(group)
            group.hide()
        controls.addWidget(reset_pose)
        reset = QPushButton("Reset parameters")
        def panel_visibility():
            performing = mode.currentText() == "Performance"
            show_opacity = mode.currentText() != "Hide handles" and (not performing or rig_visible.isChecked())
            opacity_label.setVisible(show_opacity)
            opacity_slider.setVisible(show_opacity)
            live = performing and isinstance(v.performance, LiveCompanion)
            emotional = performing and isinstance(v.performance, FacePerformance) and not live
            self.companion.outline.toggle.setVisible(live)
            targets.setVisible(live)
            if live and self.companion.feed is None:
                self.companion.start()
            elif not live and self.companion.feed is not None:
                self.companion.stop()
            caption.setVisible(emotional)
            show_emotion.setVisible(emotional or live)
            self.emotion_badge.setVisible((emotional or live) and show_emotion.isChecked())
            self.emotions.setVisible(emotional)
            stage_label.setVisible(performing and not (emotional or live))
            for widget in (motion_source, play, intensity, rig_visible):
                widget.setVisible(performing)
            for widget in (timeline, video_time, edit_frame):
                widget.setVisible(performing and motion_source.currentData()=="video")
            help_text.setVisible(not performing)
            extra.setVisible(not performing)
            reset.setVisible(extra.isChecked() and not performing)
            identity.setVisible(performing or mode.currentText()=="All handles" or extra.isChecked())
            if performing:
                for widget in (reset_expression, reset_pose, follow_enabled, delay):
                    widget.hide()
                for group in self.groups[1:]:
                    group.setVisible(v.show_performance_rig)
                    group.refresh()
                return
            pose = mode.currentText() == "Pose / position"
            expr.setVisible(not pose or extra.isChecked())
            reset_expression.setVisible(not pose or extra.isChecked())
            for group in self.groups[2:]:
                group.setVisible(v.shows_pose or extra.isChecked())
            reset_pose.setVisible(v.shows_pose or extra.isChecked())
            follow_enabled.setVisible(v.shows_pose or extra.isChecked())
            delay.setVisible(extra.isChecked())
        rig_visible.toggled.connect(panel_visibility)
        extra.toggled.connect(panel_visibility)
        for group in self.groups[2:]:
            v.pose_changed.connect(group.refresh)
        def configure():
            v.configure_rig(mode.currentText(), expr.selector.currentIndex())
            # Skin maps only cover the head. Preserve the isolated tongue editor.
            if v.tongue_only:
                self.material_selector.setCurrentIndex(0)
            self.material_selector.setEnabled(not v.tongue_only)
            self.map_strip.setEnabled(not v.tongue_only)
            if v.mode == "Performance" and v.performance is None:
                video = motion_source.currentData() == "video"
                v.start_performance(intensity.value()/100, take=imported_take if video else None,
                                    live=motion_source.currentData()=="companion")
                with QSignalBlocker(timeline):
                    if video:
                        timeline.setRange(0, int(np.ceil(imported_take.duration*1000))-1)
                    timeline.setValue(0)
                play.setText("Pause performance")
            elif v.mode != "Performance" and v.performance is not None:
                v.stop_performance()
            for group, values in zip(self.groups, (v.identity, v.expression, v.rotations, v.translation)):
                group.values = values.reshape(-1)
                editable = v.performance is None or group is identity
                group.slider.setEnabled(editable)
                group.number.setReadOnly(not editable)
                group.refresh()
            panel_visibility()
            tips = {
                "Performance": "",
                "All handles": "Drag small rings for the face and tongue (pink). Drag inside a large ring to turn, or around its rim to roll. Move the gold square for position. Drag Gaze for both eyes, or L/R for one. Shift-drag for depth.",
                "Pose / position": "Drag inside a ring to turn. Drag its rim to roll. Drag Gaze for both eyes, or L/R for one. Drag the square to move, or Shift-drag it vertically for depth.",
                "Face handles": "Drag a ring to pose. Shift-drag vertically for depth. Drag the pupil diamond sideways.",
                "Tongue handles": "Drag a ring to shape the isolated tongue. Shift-drag vertically for depth.",
                "Single channel": "Choose an expression below. Drag its diamond sideways to change its weight.",
                "Hide handles": "Drag the head to orbit. Scroll to zoom.",
            }
            help_text.setText(tips[v.mode] + (" Drag empty space to orbit. Scroll to zoom."
                                              if v.mode != "Hide handles" else ""))
        def select_expression():
            if mode.currentText() in ("All handles", "Performance"):
                v.channel = expr.selector.currentIndex()
                return
            if mode.currentText() == "Single channel":
                configure()
            else:
                mode.setCurrentText("Single channel")
        def change_source():
            if v.performance is None:
                return
            paused = not v.playback.isActive()
            v.stop_performance()
            configure()
            if paused:
                pause_or_resume()
        motion_source.currentIndexChanged.connect(change_source)
        def display_time():
            if v.performance is None or motion_source.currentData() != "video" or imported_take is None:
                return
            t = v.elapsed % imported_take.duration
            frame = max(0, imported_take.time.searchsorted(t, side="right")-1)
            held = imported_take.tracked is not None and not imported_take.tracked[frame]
            video_time.setText(f"{t:.2f} / {imported_take.duration:.2f} s   ·   Frame {frame+1}" +
                               ("   ·   Face lost" if held else ""))
            with QSignalBlocker(timeline):
                timeline.setValue(round(1000*t))
        def seek(value):
            if motion_source.currentData() != "video" or v.performance is None:
                return
            if v.playback.isActive():
                pause_or_resume()
            v.elapsed = value/1000
            v.apply_performance_frame()
            display_time()
        def edit_video_pose():
            # Evaluate the constraints before handing their current values to the artist.
            if v.playback.isActive():
                pause_or_resume()
            v.makeCurrent()
            try:
                if v.dirty:
                    for binding, buffer in enumerate(v.storage):
                        buffer.bind_to_storage_buffer(binding)
                    v.deform()
            finally:
                v.doneCurrent()
            pose = (v.expression.copy(), v.rotations.copy(), v.translation.copy(), v.eye_aim)
            mode.setCurrentText("All handles")
            v.expression[:], v.rotations[:], v.translation[:], v.eye_aim = pose
            v.follow.reset()
            v.request_deform()
            v.weights_changed.emit()
            v.pose_changed.emit()
        def video_ready(take, saved):
            nonlocal imported_take
            imported_take = take
            if v.performance is not None:
                v.stop_performance()
            intensity.setValue(100)
            name = Path(take.source or saved).name
            with QSignalBlocker(motion_source):
                index = motion_source.findData("video")
                if index == -1:
                    motion_source.addItem(name, "video")
                    index = motion_source.count()-1
                motion_source.setItemText(index, name)
                motion_source.setItemData(index, saved, Qt.ToolTipRole)
                motion_source.setCurrentIndex(index)
            with QSignalBlocker(timeline):
                timeline.setRange(0, int(np.ceil(take.duration*1000))-1)
                timeline.setValue(0)
            if mode.currentText() != "Performance":
                mode.setCurrentText("Performance")
            else:
                configure()
            display_time()
        timeline.valueChanged.connect(seek)
        v.playback.timeout.connect(display_time)
        self.video_import.loaded.connect(video_ready)
        def launch_companion():
            motion_source.setCurrentIndex(motion_source.findData("companion"))
            rig_visible.setChecked(False)
            mode.setCurrentText("Performance")
        self.launch_companion = launch_companion
        edit_frame.clicked.connect(edit_video_pose)
        mode.currentIndexChanged.connect(configure)
        expr.selector.currentIndexChanged.connect(select_expression)
        v.weights_changed.connect(expr.refresh)
        def reset_all():
            v.face_material.appearance = Appearance()
            v.follow.reset()
            v.eye_aim.reset()
            for group in self.groups:
                group.values.fill(0)
                group.refresh()
            identity.sync_rows()
            changed()
        reset.clicked.connect(reset_all)
        controls.addWidget(reset)

        controls.addStretch()
        ray_toggle = QCheckBox("RTX lighting")
        ray_toggle.setChecked(v.ray_enabled)
        ray_toggle.setToolTip("Trace area shadows, ambient occlusion, local bounce light and thin-surface transmission.")
        ray_toggle.toggled.connect(v.set_ray_lighting)
        def ray_unavailable(reason):
            ray_toggle.setChecked(False)
            ray_toggle.setEnabled(False)
            ray_toggle.setToolTip(reason)
        v.ray_failed.connect(ray_unavailable)
        controls.addWidget(QLabel("Portrait rendering"))
        controls.addWidget(ray_toggle)
        quality = QComboBox()
        quality.setAccessibleName("Reconstruction")
        quality.addItems(MODES)
        quality.setCurrentIndex(v.quality)
        self.quality_selector = quality
        def setting(name, value):
            setattr(v, name, value)
            v.update()
        quality.currentIndexChanged.connect(lambda i: setting('quality',i))
        self.ray_selector = QComboBox()
        self.ray_selector.setAccessibleName("RTX sampling")
        self.ray_selector.addItems(["Interactive · 5 samples","Cinematic · 10 samples","Progressive · stills"])
        self.ray_selector.setCurrentIndex(v.ray_preset)
        self.ray_selector.setToolTip("Progressive accumulates 24 passes when the head and camera stop moving.")
        self.ray_selector.currentIndexChanged.connect(lambda i: setting("ray_preset",i))
        controls.addWidget(self.ray_selector)
        controls.addWidget(quality)
        controls.addWidget(v.render_info)
        compare = QPushButton("Compare NVIDIA modes")
        compare.setToolTip("Freeze one pose and inspect matching crops at the render target resolution.")
        def compare_modes():
            from mode_compare import ModeComparison
            playing = v.playback.isActive()
            if playing:
                pause_or_resume()
            try:
                dialog = ModeComparison(self)
                dialog.exec()
                dialog.deleteLater()
            finally:
                if playing and not v.playback.isActive() and v.performance is not None:
                    pause_or_resume()
        self.compare_modes = compare_modes
        compare.clicked.connect(compare_modes)
        controls.addWidget(compare)
        uncapped = QCheckBox("Uncap playback rendering")
        uncapped.setToolTip("Remove the 16 ms timer limit. Animation keeps its original speed.")
        uncapped.toggled.connect(lambda enabled: v.playback.setInterval(1 if enabled else 16))
        controls.addWidget(uncapped)
        for label, attr, tip in [
            ("4K render target", "ultra", "Fit the camera in 3840 × 2160 and downsample to the viewport."),
            ("DLSS Frame Generation", "frame_gen", "For playback with the rig hidden and NVIDIA reconstruction on. Editing always uses real frames.")]:
            box = QCheckBox(label)
            box.setChecked(getattr(v,attr))
            box.setToolTip(tip)
            box.toggled.connect(lambda enabled, name=attr: setting(name, enabled))
            controls.addWidget(box)
        controls.addWidget(QLabel("Scalp hair"))
        self.hair_selector = QComboBox()
        self.hair_selector.setAccessibleName("Scalp hair")
        self.hair_selector.addItems(list(HAIR))
        self.hair_selector.setCurrentIndex(v.hair_style)
        def style(index):
            v.hair_color = tuple(HAIR.values())[index]
            setting("hair_style",index)
        self.hair_selector.currentIndexChanged.connect(style)
        controls.addWidget(self.hair_selector)
        controls.addWidget(QLabel("Depth of field · focus on eyes"))
        aperture = QSlider(Qt.Horizontal)
        aperture.setAccessibleName("Depth of field")
        aperture.setRange(0,100)
        aperture.setValue(round(v.aperture*100))
        aperture.valueChanged.connect(lambda n: setting("aperture", n/100))
        controls.addWidget(aperture)
        controls.addWidget(QLabel("Skin and lighting"))
        self.material_selector = QComboBox()
        self.material_selector.setAccessibleName("Material view")
        self.material_selector.addItems(VIEWS)
        self.material_selector.currentIndexChanged.connect(lambda i: setting('map_view',i))
        self.material_selector.currentIndexChanged.connect(self.map_strip.selection)
        self.map_strip.selected.connect(self.material_selector.setCurrentIndex)
        def toggle_maps(visible):
            self.map_strip.setVisible(visible)
            if not visible:
                self.material_selector.setCurrentIndex(0)
            if hasattr(v,"portrait"):
                v.portrait.pending = False
            v.update()
        self.maps_button.toggled.connect(toggle_maps)
        controls.addWidget(self.material_selector)
        configure()
        presets = QComboBox()
        presets.setAccessibleName("Lighting preset")
        presets.addItems([*LIGHTS,"Custom lighting"])
        controls.addWidget(presets)
        def slider(title,attr,low,high,scale=100):
            row=QHBoxLayout()
            row.addWidget(QLabel(title))
            number=QLabel()
            row.addStretch()
            row.addWidget(number)
            controls.addLayout(row)
            field=QSlider(Qt.Horizontal)
            field.setAccessibleName(title)
            field.setRange(low,high)
            def apply(value):
                number.setText(f"{value/scale:+.1f} EV" if attr=="exposure" else
                               f"{value}°" if scale==1 else f"{value}%")
                if attr not in ("scatter_gain","wrinkle_gain"):
                    presets.setCurrentIndex(len(LIGHTS))
                setting(attr,value/scale)
            field.valueChanged.connect(apply)
            field.setValue(round(getattr(v,attr)*scale))
            controls.addWidget(field)
            return field,field.value()
        fields=[slider("Key angle","light_angle",-100,100,1),
                slider("Key elevation","elevation",0,75,1),
                slider("Light softness","light_size",5,65),
                slider("Fill light","fill_level",0,200),
                slider("Rim light","rim_level",0,200),
                slider("Key warmth","warmth",0,100),
                slider("Skin scattering","scatter_gain",0,150),
                slider("Expression wrinkles","wrinkle_gain",0,180),
                slider("Studio HDRI","environment",0,220),
                slider("Studio rotation","studio_angle",-180,180,1),
                slider("Exposure","exposure",-25,25,10)]
        def set_light(index):
            if index==len(LIGHTS):
                return
            values = LIGHTS[presets.itemText(index)]
            with QSignalBlocker(presets):
                for (field,_),value in zip(fields,values):
                    field.setValue(value)
                presets.setCurrentIndex(index)
        presets.activated.connect(set_light)
        presets.setCurrentText(DEFAULT_LIGHT)
        restore=QPushButton("Reset skin and lighting")
        def defaults():
            self.material_selector.setCurrentIndex(0)
            for field, initial in fields:
                field.setValue(initial)
            presets.setCurrentText(DEFAULT_LIGHT)
        restore.clicked.connect(defaults)
        controls.addWidget(restore)
        controls.addWidget(status)

def create_app():
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.OpenGL)
    fmt.setVersion(4, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(0)
    QSurfaceFormat.setDefaultFormat(fmt)
    return QApplication(sys.argv)


if __name__ == "__main__":
    app = create_app()
    if "--link-chat" in sys.argv:
        index = sys.argv.index("--link-chat")
        if index+1 == len(sys.argv):
            sys.exit("--link-chat requires a local Codex thread ID")
        pair_chat(sys.argv[index+1])
    model = gnm_numpy.GNM.from_custom_file(HERE.parent / "models/v4_0/gnm_head.npz")
    window = Window(model)
    if "--companion" in sys.argv or "--chat-history" in sys.argv:
        window.launch_companion()
    elif "--performance" in sys.argv:
        window.mode_selector.setCurrentText("Performance")
    elif "--pose" in sys.argv:
        window.mode_selector.setCurrentText("Pose / position")
    window.show()
    if "--chat-history" in sys.argv:
        QTimer.singleShot(0, lambda: window.companion.outline.toggle.setChecked(True))
    if "--video" in sys.argv:
        index = sys.argv.index("--video")
        if index+1 == len(sys.argv):
            sys.exit("--video requires a local video or .npz take path")
        QTimer.singleShot(0, lambda: window.video_import.open_path(Path(sys.argv[index+1]).resolve()))
    if "--compare" in sys.argv:
        QTimer.singleShot(350, window.compare_modes)
    print(window.view.status.text(), window.view.render_info.text(), flush=True)
    sys.exit(app.exec())
