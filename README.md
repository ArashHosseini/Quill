<p align="center">
  <img src="assets/brand/quill-black.png" width="112" height="112" alt="Quill face and feather logo">
</p>

<h1 align="center">Quill</h1>
<p align="center"><strong>Making AI behavior human-readable through expressive, real-time digital humans.</strong></p>

<p align="center">
  <a href="https://github.com/ArashHosseini/Quill/actions/workflows/desktop.yml?query=branch%3Amain"><img src="https://github.com/ArashHosseini/Quill/actions/workflows/desktop.yml/badge.svg?branch=main" alt="Windows and Linux build status on main"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code_license-Apache_2.0-426889" alt="Code license: Apache 2.0"></a>
  <a href="#windows-11-x64"><img src="https://img.shields.io/badge/Windows-11_x64-426889" alt="Windows 11 x64 setup"></a>
  <a href="#linux-x86-64"><img src="https://img.shields.io/badge/Linux-x86__64-426889" alt="Linux x86_64 setup"></a>
  <a href="requirements-py313.txt"><img src="https://img.shields.io/badge/Python-3.13-426889" alt="Python 3.13 dependencies"></a>
  <a href="#rendering"><img src="https://img.shields.io/badge/OpenGL-4.3%2B-426889" alt="OpenGL 4.3 or later"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#live-ai-companion">Live AI Companion</a> ·
  <a href="#chat-history">Chat history</a> ·
  <a href="#record-the-viewport">Recording</a> ·
  <a href="#facial-rig">Facial rig</a> ·
  <a href="#material-maps">Material maps</a> ·
  <a href="#rendering">Rendering</a> ·
  <a href="#roadmap">Roadmap</a> ·
  <a href="opengl/RENDERING.md">Viewer guide</a>
</p>

https://github.com/user-attachments/assets/4f992fba-3d59-49c2-b2d4-f974b5419374

Quill explores a more intuitive form of human–AI interaction through expressive, real-time digital humans. By translating an AI agent’s operational states, attention, and task progress into facial expressions, gaze, and natural movement, the project aims to make agent behavior more understandable, transparent, and accessible to humans.

In this one-minute recording, Astra fixes a missed landing in *Cloudline Courier*. Quill follows the code edit, looks over gameplay frames, and watches the winning run play in a native video review card.

<p align="center">
  <a href="examples/companion/surprise.png"><img src="examples/companion/surprise.png" width="32%" alt="Surprise, with raised eyebrows and parted lips"></a>
  <a href="examples/companion/thinking.png"><img src="examples/companion/thinking.png" width="32%" alt="Thinking, with eyes closed during a slow breath"></a>
  <a href="examples/companion/delight.png"><img src="examples/companion/delight.png" width="32%" alt="Delight, with a broad smile"></a>
</p>
<p align="center"><em>Three of 37 authored reactions. The viewer can show surprise at a failed check, pause to breathe during a quiet interval, and smile when a rerun succeeds.</em></p>

### All 37 reactions

https://github.com/user-attachments/assets/551b0d39-32fb-4ef3-aefc-29bee3344d57

Watch the 2-minute 45-second performance. The label beneath the face identifies each reaction as the expression changes.

## Quick start

**Try the interactive showcase first.** A scripted portrait shoot takes you through all 37 reactions. When the character turns to you, choose a lighting setup and watch it change the rest of the performance. No Codex account is required. The demo loads the public GNM page unless you use the offline option below.

Use a 64-bit desktop with OpenGL 4.3 or later and a current GPU driver. Install [uv](https://docs.astral.sh/uv/) or CPython 3.13 with pip and venv. Extract the source ZIP or clone the repository. Run the setup commands from the project root.

```bash
git clone https://github.com/ArashHosseini/Quill.git
cd Quill
```

### Windows 11 x64

```powershell
.\setup.bat
.\launch.bat --showcase
```

Windows support is **experimental**. Native Windows GPU validation is pending. See the [Windows guide](WINDOWS.md) for PowerShell instructions, the optional DLSS bridge and the local EXE builder.

### Linux x86-64

```bash
bash setup.sh
bash launch-opengl.sh --showcase
```

Use X11 or XWayland with the Qt xcb libraries.

<details>
<summary><strong>Installation paths and offline demo</strong></summary>

Setup downloads [pinned Python dependencies](requirements-py313.txt) and verifies the bundled head, tracker, materials and sample animation. The default environments are `%LOCALAPPDATA%\Quill\venv` on Windows and `~/.local/share/quill/venv` on Linux. Set `GNM_VENV` before setup and launch to use another directory.

After installation, use a local portrait in place of the website to keep the demo offline.

**Windows**

```powershell
.\launch.bat --showcase --page examples\Portrait-Window.png
```

**Linux**

```bash
bash launch-opengl.sh --showcase --page examples/Portrait-Window.png
```

</details>

## Live AI Companion

**Connect a local Codex conversation** to see a task unfold as it happens.

1. Run `.\launch.bat --companion` on Windows or `bash launch-opengl.sh --companion` on Linux.
2. Choose **Select Codex chat…**, pick a conversation and click **Connect**. A green **Live chat** indicator confirms that the viewer can read its event feed.
3. Give Codex a task in that conversation. Try asking it to run a test, explain a failure and suggest a fix. Watch the character look between the result and the relevant file.

### Chat history

In Live AI Companion, **Chat history** opens a floating message stack at the lower left of the portrait. Each request, public progress update and reply has its own card. Scroll the stack to browse, or click a card to read it. Above the stack, a transparent action graph grows as tools start and return. Parallel calls follow separate tracks. Completed edits add filename nodes labeled Added, Modified, Deleted or Renamed. Privacy mode uses file aliases. Scroll the graph to revisit earlier actions, or click a node to open its chat context.

[![An exposure update in the message stack, with the branching action graph above it and Live chat beside the emotion.](examples/companion/chat-history.png)](examples/companion/chat-history.png)

An expanded card lists recorded file changes above the request, progress updates and reply. Search by **filename or message text**. Choose **Back to cards** to collapse the reader or **Latest** to follow new messages. The file list comes from completed change events and recognized single-file shell writes. Other edits may be absent.

To open the stack at launch, run `.\launch.bat --chat-history` on Windows or `bash launch-opengl.sh --chat-history` on Linux.

### Chat goal and subagents

Open **Chat history** in Live AI Companion. The action graph shows the selected chat’s explicit Codex goal and its reported status whenever one is set. Above the action history, each subagent has a row for its assignment and last reported status. Scroll the list for more agents or hover a row to read its full label.

When the parent starts a targeted wait, the graph names its recipients. A mailbox wait appears as **Main waiting for any subagent update**. A wait ending or timing out clears that wait; a subagent is marked completed only after a completion report. Privacy mode hides goal and assignment text and replaces names with numbered aliases.

### When the agent needs you

[![Wide view of Quill looking toward the viewer, with the action graph above the stacked chat cards on the left and the Your turn question and timer beneath the face.](examples/companion/your-turn.png)](examples/companion/your-turn.png)

The **Live chat** badge beside the emotion shows the connection state. Click it for activity and plan details. When a question arrives, the eyes move to the virtual camera and the head follows. **Your turn** shows the question and elapsed time. Reply in Codex to let the character return to the task. Eye contact works as you orbit the head and requires no webcam.

This portrait was captured in the live viewer while it waited for a reply in Codex. Expressions illustrate observable activity. They do not reveal private reasoning or establish what an AI feels.

### Playing a project video from chat

Ask “Play the winning-run video in Quill.” The agent can run the following command from its project, using the Python environment that runs Quill. Keep **Show activity targets** enabled. Privacy mode suppresses video and audio. Quill accepts MP4, M4V, MOV and WebM files inside the paired project. Playback depends on the codecs available to Qt Multimedia.

```sh
python "<Quill>/opengl/companion_run.py" --play-video "outputs/Lantern Relay run.mp4"
```

### What the character is following

| During a task | What you can see |
| --- | --- |
| Reading and editing | A file card shows an excerpt or a diff. The eyes follow the highlighted text as the card scrolls. Expand the card to pause, replay or jump between edits. |
| Running commands | Separate **Run** and **Tests** cards show available output and exit codes. A successful rerun of a failed check can trigger relief. |
| Playing a video | Ask the paired agent to play a project clip. Its native **Video review** card supports pause, resume and replay. The eyes scan the displayed frames, and the viewport recorder captures the card. |
| Reviewing results | The active image or website expands beside the portrait in a frameless, camera-facing layout. The eyes scan the preview while other activities appear around the face at their remembered positions. An eye marks the active fixation. Code edits highlight added lines in green and removed lines in red. Runs and tests show a read-only terminal with live output and exit status. Hover over a card or open its reader for full opacity. Click a thumbnail to revisit it. Chat history has its own stack. |
| Explaining progress | **Activity & plan** shows recent actions, reported steps and check results. **Inferred** marks a purpose the viewer estimated from the activity. |
| Monitoring other work | **Watch other chats…** adds status and input alerts for up to three more chats. Select one to make it the primary conversation. |

[How attention works](opengl/RENDERING.md#attention-and-input) · [Follow code edits](opengl/RENDERING.md#following-code-edits) · [Stream terminal output](opengl/RENDERING.md#activity-previews) · [Spatial memory](opengl/RENDERING.md#spatial-memory)

### Local data and privacy

The viewer reads local session events and project files associated with the selected chat. It does not execute the chat’s commands. Code tracking uses submitted patches and saved changes. Event timing and available previews depend on the local Codex feed.

> **Before sharing your screen**, check the visible chat titles, questions, file excerpts, images and terminal output. Hide sensitive cards or disconnect the chat. Web previews may contact external sites.

Windows web previews use Playwright with Microsoft Edge. Linux uses system Python, PyGObject, GTK 3 and WebKit2 4.1. See [connection details](opengl/RENDERING.md#connection-details) for local storage and pairing.

## Facial rig

Pose the face by hand, watch the controllers move during a performance, or retarget your own recording.

https://github.com/user-attachments/assets/9e46518d-a5b6-44fa-b759-8ed5630a5623

- **383 expression weights.** Drag handles around the eyes, mouth and tongue. Move the shared gaze target or aim each eye separately.
- **253 identity weights.** Adjust 170 head, 3 eye and 80 teeth weights. **Shuffle appearance** preserves the current shape.
- **6 live material views.** Inspect the skin layers on the current pose. [Material maps](#material-maps)

### Choose a mode

Append an option to `.\launch.bat` on Windows or `bash launch-opengl.sh` on Linux.

| Launch option | Try this |
| --- | --- |
| No arguments | Start in **All handles**. Drag a handle, orbit on empty space or zoom with the wheel. |
| `--performance` | Play the emotional sequence. Use **Randomize identity** during playback or turn on **Show live controllers** to study the motion. |
| `--video takes/GNM-sample-01.npz` | Scrub the bundled synthetic take. Choose **Edit current pose** to copy a frame into the rig. |
| `--compare` | Compare the available NVIDIA reconstruction modes on a single pose. |
| `--raster --performance` | Run the performance with OpenGL and spatial antialiasing. |

Use **Import video or take…** to fit your own clip. Imported takes go in `takes/`. Use recordings and identities you have permission to process and share.

## Record the viewport

For a shareable take, turn on **Privacy mode** beside the recording button before you start. The eyes still follow edits as the cards scroll. The setting also applies while you browse the scene and is remembered for the next launch. Use `--privacy` to enable it at startup.

| In the viewport | With Privacy mode on |
| --- | --- |
| Code and file cards | Files receive numbered aliases. Anonymized code retains indentation, diff markers and language syntax. Names, literal values and comments are replaced. |
| Commands and tests | Cards show a result such as **Running**, **Passed** or **Failed**. Raw commands and terminal output are hidden. |
| Web, images and chat history | Gaze targets stay in place with neutral labels. Image pixels, page content, URLs, chat text and original filenames are hidden. |

1. In the main viewer’s sidebar, choose **Record viewport…** and select an MP4 destination.
2. Orbit the portrait, move handles or let a connected conversation drive the scene. The recording includes visible controllers, chat cards and gaze targets. The sidebar and other desktop windows stay outside the frame.
3. Choose **Stop recording** to save. Closing the viewer also finishes the active take.

The silent video targets **30 fps** at the viewport’s starting resolution. If you resize the window during a take, Quill preserves the portrait’s proportions and pads the frame as needed. Qt Multimedia uses H.264 when available and falls back to MPEG-4 Part 2. The recorder captures the visible viewport. Turning Privacy mode on during a take affects subsequent frames. Existing recordings, source files and Codex logs retain their original contents. Desktop screen capture can also include the sidebar, chat picker and other windows outside the protected viewport.

## Material maps

Click **Maps** beneath **Shuffle appearance** to see six views of the same animated face. Select a thumbnail to inspect it in the main viewport. Select it again to return to the shaded portrait.

<p align="center">
  <a href="examples/companion/maps.png"><img src="examples/companion/maps.png" width="640" alt="A smiling Quill portrait above six previews of the same pose, showing albedo, normal, ORM, SSS, wrinkles and height."></a>
</p>

| Map | What it contributes |
| --- | --- |
| Albedo | The skin’s base color, including pigmentation and lip color, before scene lighting. |
| Tangent-space normal | Changes the local shading direction so highlights pick up pores and fine surface detail. |
| Packed ORM | Red stores ambient occlusion in cavities. Green controls roughness and the spread of highlights. Blue stores metallic and is zero for skin. |
| Subsurface scattering (SSS) | Red sets scattering strength, green scales how far light spreads, and blue weights transmission through thin tissue. |
| Active wrinkles | Four layers respond to brow raises, frowns, squints and smiles, independently on each side of the face. In the preview, red shows crease depth and green shows slope strength. |
| Height | A grayscale displacement map adds subtle relief to the mesh. Midgray represents zero displacement. |

To see the wrinkle map respond, raise one brow in **All handles** or play **Delight** and watch the creases around the eyes. **Skin scan** selects the Infinite base, the Tojek capture blended into that base, or the procedural Freckled variation. Separate textures supply iris fibers, skin variation and studio environment lighting. [Texture sources and channel definitions](opengl/materials/ATTRIBUTION.md) · [Load your own skin maps](opengl/RENDERING.md#additional-material-packs)

## Rendering

<p align="center">
  <a href="examples/Portrait-Studio.png"><img src="examples/Portrait-Studio.png" width="32%" alt="Portrait under soft studio lighting"></a>
  <a href="examples/Portrait-Window.png"><img src="examples/Portrait-Window.png" width="32%" alt="Portrait under cool window lighting"></a>
  <a href="examples/Portrait-Warm.png"><img src="examples/Portrait-Warm.png" width="32%" alt="Portrait with warm light from the side"></a>
</p>
<p align="center"><em>Soft studio · Window light (default) · Warm side light</em></p>

**OpenGL** draws the portrait. On compatible NVIDIA hardware, **Vulkan ray queries** add visibility and bounce lighting. The optional NVIDIA bridge enables DLAA, DLSS Quality, Ray Reconstruction and Frame Generation according to device support.

<details>
<summary><strong>Enable DLSS and check your GPU</strong></summary>

Review the [NVIDIA SDK terms](THIRD_PARTY_NOTICES.md#external-dependencies) and install the SDK separately. Follow the [Windows build guide](WINDOWS.md#dlss-dlaa-ray-reconstruction-and-frame-generation) or [Linux build guide](opengl/RENDERING.md#local-build) for the compiler, Vulkan headers and SDK paths. Then build and check the active adapter.

**Windows**

```powershell
.\setup.bat --dlss
.\launch.bat --diagnose
```

**Linux**

```bash
bash setup.sh --dlss
bash launch-opengl.sh --diagnose
```

The diagnostic opens a temporary window and checks playback and Maps. Add `--require-rtx --require-dlss` to require ray tracing and all three NGX capabilities.

Supported playback starts with **DLSS Quality** and **Frame Generation** enabled. Pausing, dragging or showing live controllers suspends Frame Generation. The on-screen FPS counter reports rendered frames and excludes generated frames.

</details>

## Verification

<details>
<summary><strong>Run the offline suite and desktop checks</strong></summary>

For Windows, follow [native validation](WINDOWS.md#native-validation). On Linux, run these commands from the project root after setup.

```bash
source "${GNM_VENV:-$HOME/.local/share/quill/venv}/bin/activate"
python opengl/check_release.py
QT_QPA_PLATFORM=offscreen python -m unittest discover -s opengl -p 'test_*.py'
```

The standalone speech utilities use overlapping phoneme gestures and contact constraints. Install eSpeak NG for the optional speech test.

Desktop checks open temporary viewer windows. Run one at a time without interacting with them. Start with the SDK-free showcase.

```bash
python opengl/check_showcase.py
```

For a closer look, run any of the following scripts with the same Python environment.

- [Code reading](opengl/check_code_reading.py) checks gaze alignment, scrolling, pause and replay.
- [Attention](opengl/check_intelligent_attention.py) checks questions, eye contact and the return to work.
- [Portrait](opengl/check_portrait.py) checks NVIDIA reconstruction and rendering.
- [Maps](opengl/check_maps.py) checks material previews and Frame Generation.
- [Emotions](opengl/check_emotions.py) checks the sequence and live identity changes.

</details>

[Contributing](CONTRIBUTING.md) · [Desktop workflow](.github/workflows/desktop.yml) · [Direct dependencies](requirements.txt) · [Release files](RELEASE_FILES.txt)

## Roadmap

- [x] **Subagents** — Show which tasks Codex delegates, what each subagent is working on, and when its result returns to the main conversation.
- [ ] **Embodied subagents** — Give each subagent its own 3D character so you can follow where each one is looking as they work in parallel.

## License and credits

The original viewer code is available under [Apache 2.0](LICENSE). Keep the [NOTICE](NOTICE), [third-party notices](THIRD_PARTY_NOTICES.md), [upstream GNM terms](opengl/gnm/LICENSE) and [material credits](opengl/materials/ATTRIBUTION.md) with the project. Third-party assets, dependencies and optional SDKs retain their own terms.

The screenshots were rendered with Google’s [GNM v4 head](https://huggingface.co/google/gnm-v4). The viewer uses adapted **Infinite** textures by Lee Perry-Smith ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)), the **Jon Tojek** scan by tojek_vfx ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) and **Studio Small 08** by Sergej Majboroda via Poly Haven. See the [motion credits](opengl/motion/ATTRIBUTION.md) for the synthetic sample. Quill is an independent project.
