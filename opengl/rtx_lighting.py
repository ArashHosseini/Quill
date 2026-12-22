"""Vulkan ray-query lighting for the animated OpenGL surface."""
from pathlib import Path

import numpy as np
import slangpy as sp


class MeshScene:
    def __init__(self, device, faces):
        usage = sp.BufferUsage.acceleration_structure_build_input | sp.BufferUsage.shader_resource
        first, end = int(faces.min()), int(faces.max())+1
        self.vertex_range = slice(first, end)
        self.positions = device.create_buffer(size=16*(end-first), usage=usage)
        self.indices = device.create_buffer(data=np.ascontiguousarray(faces-first, dtype=np.uint32), usage=usage)
        # Area-weighted vertex normals for smooth hemisphere sampling across triangle edges.
        corners = np.concatenate([np.roll(faces-first,-i,axis=1) for i in range(3)])
        corners = corners[np.argsort(corners[:,0])]
        offsets = np.r_[0,np.cumsum(np.bincount(corners[:,0],minlength=end-first))]
        self.offsets = device.create_buffer(data=offsets.astype('u4'),usage=sp.BufferUsage.shader_resource)
        self.neighbors = device.create_buffer(data=np.ascontiguousarray(corners[:,1:],dtype='u4'),
                                              usage=sp.BufferUsage.shader_resource)
        self.normals = device.create_buffer(size=16*(end-first),usage=sp.BufferUsage.unordered_access |
                                            sp.BufferUsage.shader_resource)
        triangles = sp.AccelerationStructureBuildInputTriangles({
            "vertex_buffers": [self.positions], "vertex_count": end-first, "vertex_stride": 16,
            "vertex_format": sp.Format.rgb32_float, "index_buffer": self.indices,
            "index_count": faces.size, "index_format": sp.IndexFormat.uint32,
            "flags": sp.AccelerationStructureGeometryFlags.opaque,
        })
        def allocate(geometry, kind):
            desc = sp.AccelerationStructureBuildDesc({
                "inputs": [geometry], "flags": sp.AccelerationStructureBuildFlags.allow_update,
            })
            sizes = device.get_acceleration_structure_sizes(desc)
            acceleration = device.create_acceleration_structure(kind=kind, size=sizes.acceleration_structure_size)
            scratch = device.create_buffer(size=max(sizes.scratch_size, sizes.update_scratch_size),
                                           usage=sp.BufferUsage.unordered_access)
            return desc, acceleration, scratch

        self.bottom = allocate(triangles, sp.AccelerationStructureKind.bottom_level)
        self.instances = device.create_acceleration_structure_instance_list(1)
        self.instances.write(0, {"transform": sp.float3x4.identity(), "instance_mask": 255,
                                 "acceleration_structure": self.bottom[1].handle})
        self.top = allocate(self.instances.build_input_instances(), sp.AccelerationStructureKind.top_level)
        self.built = False

    def refit(self, encoder):
        for desc, structure, scratch in (self.bottom, self.top):
            if self.built:
                desc.mode = sp.AccelerationStructureBuildMode.update
            encoder.build_acceleration_structure(desc, structure, structure if self.built else None, scratch)
            encoder.global_barrier()
        self.built = True


class RayLighting:
    def __init__(self, model, renderer):
        devices = [a for a in sp.Device.enumerate_adapters(sp.DeviceType.vulkan)
                   if a.vendor_id == 0x10de and "RTX" in a.name.upper()]
        if not devices:
            raise RuntimeError("No NVIDIA RTX Vulkan adapter found")
        adapter = next((a for a in devices if a.name.lower() in renderer.lower()), devices[0])
        self.device = sp.Device(type=sp.DeviceType.vulkan, adapter_luid=adapter.luid,
                                enable_cuda_launch_from_gfx=False, enable_hot_reload=False,
                                compiler_options={"include_paths": [Path(__file__).parent]})
        if not self.device.has_feature(sp.Feature.ray_query):
            raise RuntimeError("The Vulkan driver does not expose hardware ray queries")
        self.name = adapter.name
        self.kernel = self.device.create_compute_kernel(self.device.load_program("rtx_lighting.slang", ["traceLighting"]))
        self.smooth = self.device.create_compute_kernel(self.device.load_program("rtx_lighting.slang", ["smoothNormals"]))
        self.scenes = {isolated: MeshScene(self.device, model.triangles_group(group))
                       for isolated, group in [(False, "~eye_exteriors"), (True, "tongue")]}
        self.previous_pose = self.previous_scene = self.size = None

    def render(self, posed, isolated, size, camera_rotation, camera_translation, fov, key_light, softness,
               samples=10, iteration=0, progressive=False):
        scene = self.scenes[isolated]
        if self.size != size:
            self.output = self.device.create_texture(format=sp.Format.rgba8_unorm, width=size[0], height=size[1],
                                                     usage=sp.TextureUsage.unordered_access)
            self.history = self.device.create_texture(format=sp.Format.rgba32_float, width=size[0], height=size[1],
                                                      usage=sp.TextureUsage.unordered_access)
            self.size = size
        encoder = self.device.create_command_encoder()
        if self.previous_pose is not posed or self.previous_scene is not scene:
            vertices = np.require(posed[scene.vertex_range], requirements=["C", "W"])
            encoder.upload_buffer_data(scene.positions, 0, vertices)
            scene.refit(encoder)
            count = scene.vertex_range.stop-scene.vertex_range.start
            self.smooth.dispatch((count,1,1),vars={
                "positions": scene.positions, "neighbors": scene.neighbors, "offsets": scene.offsets,
                "outputNormals": scene.normals, "vertexCount": count},command_encoder=encoder)
            encoder.global_barrier()
        world = camera_rotation.T
        spread = np.tan(np.deg2rad(fov)*.5)
        def vector(value):
            return sp.float3(*value)
        key = world @ key_light
        self.kernel.dispatch((*size,1), vars={
            "scene": scene.top[1], "positions": scene.positions, "indices": scene.indices,
            "normals": scene.normals, "lighting": self.output, "size": sp.uint2(*size),
            "camera": vector(-world @ camera_translation), "forward": vector(-world[:,2]),
            "right": vector(world[:,0]*spread*size[0]/size[1]), "up": vector(world[:,1]*spread),
            "key": vector(key/np.linalg.norm(key)), "softness": softness,
            "samples": samples, "passIndex": iteration, "progressive": int(progressive),
            "history": self.history,
        }, command_encoder=encoder)
        self.device.submit_command_buffer(encoder.finish())
        result = self.output.to_numpy()
        self.previous_pose, self.previous_scene = posed, scene
        return result
