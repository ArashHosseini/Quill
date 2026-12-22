# Third-party notices

[Apache License 2.0](LICENSE) covers the original viewer implementation and shaders. Keep [NOTICE](NOTICE), the upstream copyright headers, the license files and the material credits with redistributions. Identify modified files if you change the Apache-licensed sources. Third-party assets retain their own terms.

## Included code and data

| Location | Origin and terms |
| --- | --- |
| [opengl/gnm](opengl/gnm) | Unmodified subset of the [Google GNM runtime](https://github.com/google/GNM/tree/90ba15b0d4ab97c32414a363463f66e8e9215b18/gnm), including NumPy shape evaluation, landmarks, semantic samplers and OpenXR conversion. Apache 2.0. [Upstream license](opengl/gnm/LICENSE) includes the MIT notice for tongue geometry by Salvador Medina. |
| [models/v4_0](models/v4_0) | [Google GNM v4 head](https://huggingface.co/google/gnm-v4), unmodified. Apache 2.0. The ambient visibility array is computed for this geometry. |
| [models/face_landmarker.task](models/face_landmarker.task) | [Google MediaPipe Face Landmarker, float16 version 1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task), unmodified. [Google model licensing clarification](https://github.com/google-ai-edge/mediapipe-samples/issues/407), Apache 2.0. |
| [Motion mapping and test take](opengl/motion/ATTRIBUTION.md) | Derived from Google GNM v4 and Google LLC synthetic sample media. Apache 2.0. |
| [Infinite](https://github.com/keijiro/InfiniteScan) and [Three.js sample textures](https://github.com/mrdoob/three.js/tree/r170/examples/models/gltf/LeePerrySmith) | Infinite, 3D Head Scan by Lee Perry-Smith. [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Includes source JPEGs, adapted material maps, the freckled variation and [example renders](examples). Keep the [original credit](opengl/materials/LeePerrySmith_License.txt). |
| [Tojek](https://sketchfab.com/3d-models/photogrammetry-headscan-jon-tojek-2022-90fead28cf694f85800a351ed26f4b03) | Photogrammetry Headscan - Jon Tojek - 2022 by [tojek_vfx](https://sketchfab.com/tojek_vfx). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Embedded color and normal images extracted from the Objaverse GLB and blended at runtime. |
| [Studio Small 08](https://polyhaven.com/a/studio_small_08) | 2K HDR environment by Sergej Majboroda via [Poly Haven](https://polyhaven.com/license), CC0. |

[Material credits](opengl/materials/ATTRIBUTION.md) identify sources, UV registration, color changes, baked maps and shader modifications. Preserve attribution when sharing affected textures or renders. No likeness releases or endorsement rights are included. [ASSETS.sha256](ASSETS.sha256) identifies the files in this release.

## External dependencies

The setup script installs Python packages into a separate environment. This source distribution includes no wheels, linked SDK libraries, Qt binaries, system speech library or GPU drivers. The dependency list is in [requirements-py313.txt](requirements-py313.txt). Review the exact libraries and codecs in any binary package you build.

* [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) offers commercial and open-source options. Check [Qt's LGPL obligations](https://www.qt.io/development/open-source-lgpl-obligations) for the modules and linking configuration you distribute.
* The standalone speech adapter can load a separately installed [eSpeak NG](https://github.com/espeak-ng/espeak-ng) library under GPL terms. The viewer does not load it at startup. Review the applicable GPL obligations before distributing a combined product.
* [NVIDIA RTX SDK license and supplement](https://github.com/NVIDIA/DLSS/blob/9981c6350dc58c0ce21f024fd65e31e851c31689/LICENSE.txt) govern the optional DLSS SDK. Only project bridge source and a local build script are included. Obtain the SDK separately if you accept those terms. Do not treat SDK files or the resulting linked library as Apache-licensed. Review the distribution restrictions, attribution, trademark approval, cloud restrictions and pre-commercial-release notification requirements for any SDK-based product. See [NVIDIA notification](https://developer.nvidia.com/sw-notification).
* Codex, NVIDIA, Google and other product names identify interoperability. This independent project does not ship those services or imply endorsement.

* The optional Windows bridge build downloads [Khronos OpenGL extension declarations](https://github.com/KhronosGroup/OpenGL-Registry/blob/6af574a14089ccfee87efe230ebcdd8742859813/api/GL/glext.h) and [platform declarations](https://github.com/KhronosGroup/EGL-Registry/blob/aa39a34729e6d20b0b982e279c351976a5c91075/api/KHR/khrplatform.h) outside this tree. Retain the license notices in the respective headers.
* On Windows, [Playwright](https://github.com/microsoft/playwright-python) uses a separately installed browser. The optional local app builder downloads a Python runtime and third-party packages, including Qt libraries. Those components retain their own licenses. Review their notices and any applicable redistribution requirements before sharing a packaged app. The source archive includes only the build instructions, scripts and launcher source for this option.

## Demo recording

The repository owner supplied the Live AI Companion viewport recording in `examples/companion/quill-demo.mp4`. The distribution copy uses H.264 at 30 fps. It shows the bundled portrait and captures a visit to the [W3C CSS home page](https://www.w3.org/Style/CSS/). The page content and marks belong to their respective owners.

The repository owner also supplied the emotion-sequence recording in `examples/companion/all-reactions.mp4` and the facial rig recording in `examples/companion/facial-rig.mp4`.
