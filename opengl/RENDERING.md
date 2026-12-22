# Quill viewer guide

On Windows, use `.\launch.bat` in place of `bash launch-opengl.sh` throughout this guide. See [Windows installation](../WINDOWS.md) for requirements and PowerShell commands.

Run `bash launch-opengl.sh` for direct manipulation or `bash launch-opengl.sh --compare` to open the NVIDIA comparison. The viewer starts with **DLSS Quality**, **DLSS Frame Generation** enabled, RTX lighting and the **Window light** preset. Frame generation runs during supported playback with live controllers hidden. Drag the small rings, the pose controls or the gaze targets. Drag empty space to orbit and scroll to zoom. Controller opacity affects only the overlay. At zero opacity the hidden handles stop intercepting clicks.

Run `bash launch-opengl.sh --performance` to open **Performance → Emotional sequence**. The 37 reactions loop in about 2 minutes 44 seconds. The caption below the portrait names the current authored reaction, including during its transition in. Use the arrows beside it or the numbered menu in the sidebar to jump to a formed expression. Pause first to compare faces on the same reaction. The caption stays visible when you hide the controllers. Blinks, small glances and timing vary with each loop.

Performance starts with **Show live controllers** off so DLSS Frame Generation can start immediately on supported hardware. Turn the controllers on to inspect the rig. Frame Generation resumes when you hide them during playback.

**Show emotion in viewport** displays the current expression above the bottom edge of the portrait in Emotional sequence and Live AI Companion. This overlay is independent of the controllers and activity cards.

**Randomize identity** and **Shuffle appearance** stay at the top of the sidebar in all rig modes. In the showcase they sit beside the playback controls. Randomize changes the face shape, skin and eyes together. Shuffle keeps the shape. Both actions choose a different skin material while playback continues.

**Identity** offers 170 head, 3 eye and 80 teeth weights. It is visible in **All handles** and all performance sources, including imported takes. In the other manual modes, enable **Show all parameters** to reveal it. **Previous face** swaps the last two complete faces, including manual edits. **Reset identity** restores the template and its original materials.

Use **Skin scan** to compare Infinite, Tojek and Freckled on the current face. Freckled combines the Infinite material with procedural pigment and pore variation. [Scan credits and coverage](materials/ATTRIBUTION.md) describe the two captures and the generated layers.

The randomizer samples the v4 shape basis, with smaller changes to fine detail, eyes and teeth. It screens neutral landmark changes to limit shifts in lip and eyelid spacing. Some face shapes can affect lip and tooth contact.

Each look varies tone, undertone, cheek flush, freckles, pore detail, roughness, stubble and iris pigment. The scans share the eyelids, lips, groom, procedural iris pattern and fine surface detail. Surface features follow the mesh during playback and stay fixed when you edit a shape slider. Appearance and history last for the current session.

Drag the sliders, or choose a channel and enter its value directly. Start with `head_000` for a visible change. **Show all 253 sliders** opens a scrollable bank. Selecting a channel in the menu jumps to its row. The values stay with the face when you switch modes in this session.

The two built-in performance sources are **Emotional sequence** and **Live AI Companion**. **Import video or take…** adds your own recording. Scrub its timeline and choose **Edit current pose** to copy that pose into **All handles**. Edits leave the recording unchanged.

## Interactive expression showcase

Run `bash launch-opengl.sh --showcase` for **The portrait shoot**. A separate RTX window stages a fictional shoot with all 37 expressions. The counter tracks the performance. **Pause** holds the current pose. Orbit and zoom as in the main viewer.

After Thinking, the character turns toward you. Choose **Soft studio**, **Window light** or **Warm side light** in the window to relight the rest of the performance. **Replay** starts a fresh shoot and asks for a new choice.

The showcase uses the companion's actual gaze, code reader and preview cards. The edits, terminal traces, test results and story are scripted. The file card displays an excerpt from the local rig. The web card requests the public GNM page using the viewer's page preview process. Supply `--page /path/to/snapshot.png` after `--showcase` to use a local capture instead. The showcase runs independently of your selected chat.

## Live AI Companion

Run `bash launch-opengl.sh --companion` or choose **Performance → Live AI Companion**.

1. Click **Select Codex chat…** in the right sidebar. The picker shows user conversations with local event feeds, most recent first. Search by title, project folder or thread ID. Click **Refresh** after opening a new chat in Codex.
2. Select a row and click **Connect**, or double-click it. The sidebar shows the chosen chat. A green **Live chat** indicator means the viewer can read its feed. Send a request in that Codex conversation to drive the face.
3. Reopen the picker to switch chats or **Disconnect**. Switching stops the old feed and command pipe, closes enlarged previews and clears pins and working memory. It keeps the character, camera and playback settings. **Cancel** leaves the connection alone. Disconnecting also removes the saved pairing for this project.

### Chat history

Choose **Chat history** to show the floating stack at the lower left of the portrait. Scroll over the cards to browse turns. Click any visible card to expand it in place. The card lists recorded file changes by filename and action above the request, updates and reply. Quill reads completed file-change events and recognizes successful single-file shell heredoc writes. A turn can have edits outside this coverage. Search by filename or message text, choose **Back to cards** to collapse the turn, or choose **Latest** to resume following the conversation. Use `--chat-history` to open the stack at launch.

Enable **Privacy mode** in the sidebar (or launch with `--privacy`) to anonymize the viewport before recording. Switching it on immediately refreshes chat history and gaze cards and closes expanded target readers. The code reader uses the same anonymized lines for display and gaze. Web and image targets use text placeholders. Terminal cards show status, and chat history retains its turn structure and changed-file counts. The setting persists across launches. Earlier frames in a recording are already encoded. The desktop, file dialogs and control panels outside the viewport are outside this recording boundary.

Choose **Record viewport…** in the sidebar and select an MP4 destination. Move the camera, play a performance, or work with Live AI Companion while recording. **Stop recording** saves the silent video. Closing the viewer also finishes an active recording. The video includes the portrait and visible in-viewport overlays at the starting viewport resolution. Resizing during a take preserves the aspect ratio with black bars when needed. Capture targets 30 frames per second. The encoder uses H.264 when available and otherwise MPEG-4 Part 2.

### Attention and input

The eyes move toward the most recent activity and the head follows sustained glances. When a question or approval request arrives, the eyes leave the cards and aim at the virtual camera. The head follows with a short delay, including as you orbit within the rig's range. This uses the camera transform in the viewer. It needs no webcam.

The amber **Your turn** panel shows the chat name and question. The small timer beside **Your turn** counts minutes and seconds since the viewer saw the question in this feed. It measures elapsed time and has no deadline. Reply or review the permission **in Codex**. A delivery receipt leaves the question open. A matching answer, cancellation or new turn releases attention. **Dismiss** hides an alert locally for this viewer session and sends nothing. Other work can continue while a question is open. The primary chat takes priority when several chats need input.

The reader recognizes structured input and approval events in the local feed and common direct requests in English assistant messages. Ordinary tool output and automatic requests for elevated permissions do not trigger eye contact. Prompts missing from the feed, outside the startup history or phrased differently may be missed. Text matching can also mistake a suggestion for a request.

### Reading the status panel

The viewport shows the chat connection beside the emotion. Click it to open the activity window. Its heading describes the latest observed action. The text below shows a user-visible chat update, a reported goal or a reply. **Why** highlights an update with an apparent purpose or a plan explanation. **Inferred** marks a general purpose based on the action type. Neither the face nor the panel exposes private model reasoning. The expression names describe simulated reactions.

**Activity & plan** opens recent activity, reported plan steps and check results. The bar counts completed steps in an explicit plan. Without a plan the panel counts actions for this request. A step count does not estimate remaining time. Check outcomes come from available tool results.

### Watching additional chats

**Watch other chats…** lets you select up to three more local chats for status and input alerts. This is off by default. Click a watched chat in the sidebar to swap it with the primary chat. Only the primary chat supplies preview cards, project files and live terminal output. Its status and results remain visible during a secondary alert. Disconnecting or leaving Live AI Companion clears the watch list.

The picker reads the local Codex thread index in read-only mode. On older installations it uses the name index and session headers. Chats without a local feed, archived conversations and background workers are excluded. The file reader follows the primary chat’s local project folder. When switching to another project, the viewer stops the old file watcher and indexes the new folder in the background. The viewer never runs the selected chat’s commands. Anyone looking at the viewer can see the displayed chat names, updates, questions and visible previews.

### Spatial memory

Activity cards float around the portrait in a frameless, camera-facing layout. The active website or image expands beside the face. Each activity has a remembered side and height in the viewport. Cards shift vertically to make room for neighbors. The eyes can glance back at the previous activity and return to the current one. Code edits and file reads use dark editor panels. Runs and tests use read-only terminal panels with monospaced, horizontally scrollable output and exit status. Website and image reviews use the chat stack’s glass styling with a translucent rim. Hovering over a card or opening its reader brings it to full opacity. Chat history has a separate card for each public message. Above it, the action graph traces tool starts and returns for the selected turn. Scroll either surface independently. In narrow viewports the activity cards sit above it. Click a preview image or a card title to recall that object. Drag empty space to orbit the portrait.

The eyes converge on the displayed card as it moves. On an image, Quill samples areas of high local contrast. On a website, it follows a reading pattern across the visible page snapshot. These are estimated fixations for the visualization. Code uses the highlighted line, and a request for user input takes gaze back to the camera. In Privacy mode the enlarged card shows its placeholder and the gaze settles at its center.

* Ask about an earlier object by name, or try “show that previous image again.” After both portraits have been reviewed, try “Compare Portrait-Smile.png and Portrait-Studio.png again.” The two cards return and the gaze alternates between them. The viewer can also match words from public progress updates associated with the objects. Matching uses local keywords and recency, so ambiguous references can select the wrong object.
* Use **Recall an object** to bring an item back manually. Click **◇** to pin it through a request change and **◆** to unpin it. **Lifetime** sets the normal fade time from 5 to 120 seconds of playback. The default is 22 seconds. Successful jobs and completed requests fade sooner. A faded object remains available for recall until forgotten.
* The viewport shows up to 3–8 objects depending on the available monitor width. The local memory holds up to 48 objects, including at most 12 page or image entries. Pins get priority. Unpinned entries expire after 30 minutes of playback without activity and can be evicted sooner when space runs out. **Forget all** clears the current working set. It leaves the original chat intact.
* Only the paired thread supplies events. The viewer uses local public activity, including recognized tool destinations, output and progress messages. A compound command may produce one preview. Timing depends on when the chat writes events. No screen or eye tracking is involved.

### Reactions and chat targets

Live mode draws on all 37 authored emotions. Each event selects a short sequence of expressions, gestures and glances. New activity can interrupt a reaction. Strong reactions are reserved for specific cues such as crashes or persistent failures. Temporary targets such as **Question**, **Finding**, **Retry** and **Recovered** appear alongside the relevant objects. The face glances at a new target and returns to the activity or the viewer. **Chat targets** lists the five most recent cues for this request.

**Thinking** plays two slow breaths over 8.6 seconds with calibrated eyelid closure, neck motion and lip movement. Select reaction 37 in Emotional sequence to preview it. During live work the viewer infers a pause after 4.5 seconds of quiet following a request or update, or 6 seconds after other activity and focused reading. Visible updates such as “I’m thinking through the options” shorten the delay to half a second. A question takes priority and brings the gaze back to the camera. The label describes an animated pose. The viewer has no access to the chat's text styling or private reasoning.

For example, the first failed check brings Surprise and Concern. A public update reporting a cause triggers Realization and Hope. A successful rerun of the same recognized check brings Relief and Delight. An unrelated passing test leaves earlier failures unresolved. Matching uses the tool category and recognized file names or command label within the current request. Commands without distinct names can be ambiguous. The viewer uses reported exit codes and common test summaries. It distinguishes a missing result and a run with no tests from a pass.

Chat cues use English phrase matching on visible messages. A reported finding is a conversational cue and requires no successful test. The reaction rules do not measure anyone's feelings. See [the reaction rules](reactions.py) and [the expression library](emotion_score.py).

**Show activity targets** and **Show live controllers** are independent. **Pause performance** freezes the feed and pose. Resume to catch up. Changing the motion source or closing the viewer stops the reader.

### Activity previews

The face looks at the active preview. Select **↗** to enlarge a card. Drag **Card width** to adjust the preferred width of the active card. The layout also accounts for the portrait and available glass area. Compact text cards wrap long lines. Turn off **Show activity targets** to clear them, stop loading pages and disconnect live command output.

* **Web** renders a fresh snapshot of a recognized public HTTPS page in an isolated WebKit process. This makes a separate request from this computer. The renderer uses an ephemeral profile with JavaScript disabled. Signed-in pages, redirects to other hosts, dynamic apps and visits without a resolvable URL may be unavailable. A search alone opens no pages. A remembered page uses the cached snapshot if available. Startup and recall never request a page again.
* **Code** shows additions in green and removals in red. **Saved**, **New** and **Deleted** come from observing local files named in recognized edit events. The viewer checks for saves about every 180 ms. Multiple saves between checks can appear together. The initial comparison uses a bounded in-memory snapshot. Hidden paths, symlinks, binary files and source files above 256 KiB are skipped.
* **Submitted** marks an edit from a public tool call, such as a patch, source text written by a shell command or an editing script. A submitted diff compares successive complete writes. Submitted previews can appear before the command finishes or when the destination is unavailable locally. They do not confirm that an edit succeeded. A verified local diff replaces the submitted preview when available. **Current copy** shows the file as it exists now if a prior version is unavailable. Some commands expose too little source text to reconstruct a change.
* **Files** shows numbered excerpts for recognized project file reads, including common head, tail and sed ranges. For searches and directory listings the card can display the returned text.
* **Review** shows raster images returned by a matched image inspection call. Large images are downscaled and oversized or unsupported responses may be skipped.
* **Run** and **Tests** show separate logs with the last 32,000 characters, including the exit code when supplied. Scroll up to hold your place or return to the bottom to follow new lines. A command may return its output in one batch, in chunks or through later session polls. The reader pairs chat-specific command helpers by call ID and follows delayed results by cell or session ID. Mixed results can create both a command card and image previews. When you join ongoing work, a recent result can appear immediately.

For line-by-line output while a job is still running, launch it from the paired Codex thread with the local runner. For example, run `python3 opengl/companion_run.py --tests python3 -m unittest discover -s opengl -p 'test_activity_details.py' -v`. Omit `--tests` for the Run card. The runner uses the thread ID from the Codex environment and a private FIFO under `/tmp` on Linux. On Windows it opens a per-user Qt named pipe and keeps only endpoint markers under `%LOCALAPPDATA%\Quill\listeners`. See the [PowerShell example](../WINDOWS.md#live-ai-companion). It merges standard output and error, enables unbuffered Python output and forwards complete lines. Programs with their own buffering can delay updates. If there is no listener the command runs normally. A slow or paused viewer can miss lines.

### Following code edits

When a patch arrives, watch the gold highlight on the edit card.
The eyes aim at that word and the card scrolls as the highlight moves.
The compact and expanded views follow the same text, even when lines wrap differently.
The movement simulates reading from patches and saves. The chat feed supplies no live editor cursor.

| Control | Action |
| --- | --- |
| **↻** | Replay this edit from the beginning. |
| **↗** | Open the expanded code view. |
| **Previous** or **Alt+Up** | Go to the previous group of changed lines. |
| **Next** or **Alt+Down** | Go to the next group of changed lines. |
| **Replay edit** | Leave the selected group and rescan the entire edit. |
| **◇** | Pin the card to keep it visible between requests. |

Use the arrow shortcuts while the expanded view has focus.
The counter shows the current group and the total number of groups.
Adjacent additions and removals form a single group.
Unchanged lines separate groups.

For a long edit, the automatic scan samples up to 18 gaze positions.
Use **Previous** and **Next** to inspect a group the quick scan skipped.
The gaze moves to that group and stays within it during the scan.

Scroll or select text to pause following on that card.
Click **Resume** on the card or **Follow edits** in the expanded view to continue.
A new save updates the text and resets the list of groups.
If the card has faded, open **Recall an object** and select its **Edit** entry.

**+L42** identifies an added line in the new file.
**−L42** identifies a removed line in the previous file.
**Row** gives the preview row when the file line is unknown.

Run `python opengl/check_code_reading.py` in the viewer environment for a synthetic editing demonstration.

### Connection details

The Windows renderer uses Playwright with Microsoft Edge in a temporary context. The Linux page renderer uses the system Python with GTK 3 and WebKit2 4.1 via PyGObject. The portrait and code previews work independently of the page renderer.

The viewer remembers the paired thread ID in local Qt settings for this project. To pair a different local chat, run `bash launch-opengl.sh --companion --link-chat THREAD_ID` with that chat's UUID. The live event reader follows only the matching rollout under `$CODEX_HOME/sessions` (normally `~/.codex/sessions`). It opens no network port. It extracts a cue and temporary search words from user messages locally. It discards the search words after matching and skips private reasoning. File excerpts, images and command output can contain private information even with common credentials filtered. Hide activity targets before sharing sensitive work. Startup rebuilds a limited recall list from the last 2 MiB of the local log without animating earlier events. Memory and pins live in the active companion session. Leaving the mode or hiding targets clears them. Reopening the mode may restore recent items from the original chat. An unavailable file shows **Offline** and the viewer retries. This integration depends on the local Codex event format.

## Portrait rendering

Scroll down the right panel. The readout shows the active reconstruction mode, input and output sizes, and the rendered frame rate during playback. A still pose stops rendering after the temporal samples settle.

Choose an RTX sampling preset independently of NVIDIA reconstruction. **Interactive** uses five disk and hemisphere samples per lighting pixel with four segments per hair. **Cinematic** defaults to ten samples and eight segments. **Progressive** uses twelve samples during motion. Once the pose and camera stop moving, it traces an extra diffuse bounce and averages 24 lighting passes on the GPU. This gives 288 samples per lighting pixel. Dragging, playback or moving the camera interrupts accumulation. The counter shows the current pass. The NVIDIA comparison uses fixed lighting for reproducibility.

The renderer combines Vulkan ray queries with OpenGL surfaces and hair. The progressively sampled component is visibility and diffuse bounce lighting. Eye and skin reflections use studio radiance, and the transparent hair and tear strips render in a separate raster pass. These surfaces do not cast individual ray-traced shadows.

* **Compare NVIDIA modes** pauses playback and runs each path for 16 frames on the same pose. The three crops show the target output before it is scaled to the window. Drag one to pan all three or zoom up to 8×. **Differences ×12** shows the absolute per-channel differences from DLAA with a 12× gain. Black pixels match. Closing the comparison restores your selection and resumes playback if it was running.
* **Uncap playback rendering** reduces the playback timer interval from 16 ms to 1 ms. The default 16 ms timer limits playback to about 62.5 rendering updates per second. The counter excludes generated frames, controller repaints and still-frame refinement. It measures renderer throughput during playback, which can differ from the display refresh and the number of unique source poses per second.

* **4K render target** fits the viewport inside 3840 × 2160 without stretching the face. The viewer downsamples that target into the window. A 16∶9 viewport uses the full target.
* **NVIDIA DLAA** runs temporal antialiasing at the target resolution. **DLSS Quality** renders at two thirds of each output dimension. **DLAA + Ray Reconstruction** supplies additional albedo, normal and roughness buffers to NVIDIA. Switching off RTX lighting makes that selection use DLAA.
* **DLSS Frame Generation** inserts one intermediate frame during playback when Show live controllers is off and NVIDIA reconstruction is on. The viewer presents the generated frame and then the rendered frame through Qt. Display refresh and the compositor can limit the visible cadence. The editor, overlay, timeline and saved motions always use the source animation.
* **Depth of field** follows the eyes. Move the slider to zero for a sharp inspection view.
* **Spatial AA** uses the non-temporal path. For a startup without NGX or Vulkan, run `bash launch-opengl.sh --raster`.

The lighting buffer uses separate resolution budgets from the HDR color pass and NVIDIA reconstruction. In megapixels, the moving and still budgets are 0.395 and 0.98 for Interactive, 0.63 and 2.05 for Cinematic, and 0.78 and 3.10 for Progressive. Scalp strands write depth and motion vectors for lens blur and reconstruction.

## Local build

For the [Windows bridge](../WINDOWS.md#dlss-dlaa-ray-reconstruction-and-frame-generation), use `.\setup.bat --dlss`. The bridge shares GPU images and semaphores via Win32 handles.

The optional Linux integration uses the [NVIDIA DLSS SDK](https://github.com/NVIDIA/DLSS/tree/9981c6350dc58c0ce21f024fd65e31e851c31689) installed outside the project. Its license is in `$HOME/.local/share/gnm-head/ngx/LICENSE.txt`. The bridge requires a matching NVIDIA Vulkan and OpenGL device with external memory and semaphore file descriptor support.

Set `GNM_NGX_SDK` to an alternative SDK directory if needed. The default is `$HOME/.local/share/gnm-head/ngx`. It must contain the SDK include directory, `lib/Linux_x86_64/libnvsdk_ngx.a`, and the Linux release libraries for dlss, dlssd and dlssg under `lib/Linux_x86_64/rel`. The build uses Vulkan headers 1.4.321 under `$GNM_NGX_SDK/vulkan/include` or the directory given by `VULKAN_HEADERS`. The native library is built in `$HOME/.local/share/quill/bridge`. Override the output path by exporting `GNM_NGX_BUILD` before building and running. Keep this directory outside the source tree. Read the [distribution notes](../THIRD_PARTY_NOTICES.md) before packaging any binaries.

With the viewer closed, rebuild and run the desktop integration test from the project root.

```bash
bash opengl/build-ngx.sh
env QT_QPA_PLATFORM=xcb __NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia OPENBLAS_NUM_THREADS=2 \
  "$HOME/.local/share/quill/venv/bin/python" opengl/check_portrait.py
```

The check uses the local model and `takes/GNM-sample-01.npz`. It opens a window, exercises the rig, tests reconstruction and frame generation, and reports rendered frames per second excluding generated frames and Qt overlay repaints.

## Skin and lighting

Click **Maps** beneath **Shuffle appearance** to open six live previews below the portrait. The strip shows albedo, tangent-space normal, packed ORM (occlusion, roughness and metallic), subsurface scattering, active wrinkles and height. One additional GPU pass draws all six from the same posed mesh on each rendered frame. Frame Generation stays available for the portrait. With the strip closed, the viewer skips the preview pass.

Click a preview to inspect it in the main viewport. Click it again or close the strip to return to the shaded face. The **Skin and lighting** menu mirrors the selection. In the isolated tongue editor the strip keeps the last full-head camera and full-size skin inspection is disabled.

Map views omit the strands, depth of field and filmic display transform. The wrinkle view shows active crease depth in red and slope magnitude in green, with brighter detail in the thumbnail. At rest the wrinkle view is black. Raise a brow or pull a mouth corner to see the response.

The lighting menu offers **Soft studio**, **Window light** and **Warm side light**. Adjust key angle, elevation, apparent size, fill, rim and warmth independently. The key drives both the shaded material and RTX visibility rays. **Studio HDRI** and **Studio rotation** control an additional captured environment for diffuse fill and glossy reflections. **Exposure** adjusts the signal before the filmic shoulder. **Reset skin and lighting** restores Window light and the default material settings.

**Scalp hair** offers four colors for one short swept cut, plus Off. The roots use barycentric coordinates on the deformed triangles. The eyelid boundaries drive curved strips for the tear film. The eye shader fits a corneal cap to the posed eye exterior and refracts the camera ray to the recessed iris plane. The pupil radius is measured after deformation. The inner eye mesh preserves the eyelid opening during blinks.

The skin pass combines surface, shallow and deeper diffusion profiles in screen space and uses RTX thickness estimates for backlighting. Four expression maps drive vertex relief, normal changes and crease shading. The **Skin scattering** and **Expression wrinkles** sliders allow direct inspection. The oral pass approximates enamel translucency, wet gums and tongue highlights.

### Additional material packs

The bundled materials use the existing 4K Infinite atlas with optional 1K capture layers. For your own complete sets place one folder per skin in `opengl/materials/sets/` or point `GNM_SKIN_PACKS` to a parent directory. Restart the viewer to register the folders in **Skin scan** and the randomizer. Each folder needs five square PNGs in the same UV chart and orientation as the Infinite maps. Inputs can be 512 through 8192 pixels on each side. All sets are preloaded with mipmaps, so startup time and VRAM use grow with the number of packs.

* `albedo.png` contains sRGB color without illumination.
* `tangent-normal.png` contains linear RGB tangent normals with green up.
* `orm.png` contains linear ambient occlusion, roughness and metallic.
* `sss.png` contains diffusion strength, radius and transmission.
* `height.png` contains single-channel height, centered at midgray.

The loader uses 8-bit channels. Different atlas layouts need UV registration before import. Additional packs share the eye, groom and expression layers.

See [map channel definitions and sources](materials/ATTRIBUTION.md). Run `opengl/check_materials.py` using the same desktop environment as the portrait check to verify textures, neutral and moving wrinkle response, pupil dilation, lighting presets and inspection modes. Run `opengl/check_maps.py` to verify Performance startup, thumbnail rendering, inspection, resizing and Frame Generation with the strip open.
