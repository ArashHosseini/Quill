# Skin material

The environment uses [Studio Small 08](https://polyhaven.com/a/studio_small_08) by Sergej Majboroda, supplied by Poly Haven under [CC0](https://polyhaven.com/license). The viewer uses the 2K Radiance HDR file for lighting and reflections.

Infinite, 3D Head Scan by Lee Perry-Smith. The 4K diffuse texture comes from the [InfiniteScan distribution](https://github.com/keijiro/InfiniteScan). The tangent-space normal map and original license notice come from the [Three.js sample](https://github.com/mrdoob/three.js/tree/r170/examples/models/gltf/LeePerrySmith). These textures are used under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).

The viewer registers the scan textures to GNM landmarks and combines them with OpenGL lighting and separate procedural eye materials. The underlying GNM mesh and performance are independently driven by the GNM rig.

## Additional skin materials

The Tojek images are licensed under [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/). The files in [scans](scans) are the original embedded PNGs from the linked Objaverse GLBs. Retain the source credits and license links with shared work.

* **Tojek** uses [Photogrammetry Headscan – Jon Tojek – 2022](https://sketchfab.com/3d-models/photogrammetry-headscan-jon-tojek-2022-90fead28cf694f85800a351ed26f4b03) by [tojek_vfx](https://sketchfab.com/tojek_vfx). [GLB](https://huggingface.co/datasets/allenai/objaverse/resolve/main/glbs/000-096/90fead28cf694f85800a351ed26f4b03.glb) images 0 and 2 provide the 1024² base color and tangent normal textures for the forehead, cheeks, nose and jaw.

The viewer aligns the Tojek capture using facial landmarks, adjusts its color and blends it into Infinite. The Tojek normal contributes local slopes. The base material supplies fine relief, eyelids, lips, ears, scalp, neck, ORM, scattering and animated folds.

**Freckled** is a procedural variation of Infinite. It uses two scales of skin noise and a cheek mask to vary the distribution of freckles, pigment and pore slopes. It uses no third scan.

## Base scan sources

The Infinite scan by Lee Perry-Smith supplies the specular intensity map (`Map-SPEC.jpg`) and height map (`Infinite-Level_02_Disp_NoSmoothUV-4096.jpg`). The shader uses specular intensity to estimate local roughness and samples height differences for fine surface relief. Both maps come from the [Three.js Lee Perry-Smith asset](https://github.com/mrdoob/three.js/tree/r170/examples/models/gltf/LeePerrySmith).

## Portrait textures

Keep the original [Infinite notice](LeePerrySmith_License.txt) and these credits with redistributed materials and renders. The viewer uses the PNG files under [portrait](portrait) alongside the original displacement map. Rebuild them with `python opengl/bake_materials.py` from the GNM environment. The bake uses the GNM v4 head, its registered UVs, the ambient visibility bake and the Lee Perry-Smith source textures identified above. The scan derivatives retain the [CC BY 3.0 attribution](LeePerrySmith_License.txt).

| File | Dimensions | Contents |
| --- | --- | --- |
| [albedo.png](portrait/albedo.png) | 4096² | Estimated sRGB reflectance with broad illumination partially removed and regional pigment adjustments |
| [tangent-normal.png](portrait/tangent-normal.png) | 4096² | Linear tangent-space XYZ with positive green up, using the original 1K normal, displacement gradients and procedural pore detail |
| [orm.png](portrait/orm.png) | 2048² | Linear RGB. Red holds mesh ambient visibility and fine cavity occlusion. Green estimates roughness from specular intensity and tissue regions. Blue is zero because skin is dielectric |
| [sss.png](portrait/sss.png) | 2048² | Linear RGB. Red sets diffusion strength, green scales diffusion radius and blue weights transmission through thin tissue. Authored regional estimates work alongside ray-based thickness estimates |
| [raise](portrait/wrinkle-raise.png), [frown](portrait/wrinkle-frown.png), [squint](portrait/wrinkle-squint.png), [smile](portrait/wrinkle-smile.png) | 2048² each | Tangent slope deltas in red and green around a neutral value of 128, crease depth in blue. The central chart spans U 0.25–0.75 and V 0.10–0.60 |
| [iris.png](portrait/iris.png) | 1024² | Procedural iris pigment, fibers, inner ring and limbal falloff |
| [variation.png](portrait/variation.png) | 1024² | Seamless procedural data. Red holds pigment noise, green holds freckle coverage, and blue and alpha encode signed tangent slopes centered at 0.5. The shader varies scale, offset and strength in the registered UV chart |

The wrinkle textures are authored static layers. The shader blends them separately for the two sides of the face using distances between posed landmarks, neutral distances for the selected identity and local mesh compression. The SSS and roughness values are estimates for this rig. No measured scattering or roughness scan was available.
