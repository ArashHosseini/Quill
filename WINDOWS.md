# Quill on Windows 11 x64

The same Python application, rig, materials, animation and Vulkan shaders run from this tree on both platforms. Windows support is experimental until a native Windows build and GPU run have been verified. See [Linux setup](README.md#linux-x86-64) for the other platform.

## First launch

Extract the complete source ZIP into a writable local folder. A short path such as `C:\src\GNM` helps with Windows path limits during setup. Use a current graphics driver with desktop OpenGL 4.3 or later and install [uv](https://docs.astral.sh/uv/getting-started/installation/) or 64-bit Python 3.13 with pip and venv. Run in PowerShell from the extracted project root.

```powershell
.\setup.bat
.\launch.bat --performance
```

Setup installs the dependencies in `%LOCALAPPDATA%\Quill\venv` and verifies the included assets. Set `GNM_VENV` to choose another location before setup and launch. The app attempts Vulkan ray lighting on an RTX adapter automatically. Without the optional reconstruction bridge it uses spatial antialiasing. Use `.\launch.bat --raster --performance` to explicitly disable Vulkan and NGX.

| PowerShell command | Result |
| --- | --- |
| `.\launch.bat` | All handles, identity and appearance |
| `.\launch.bat --performance` | Animated emotional sequence, controllers initially hidden |
| `.\launch.bat --video takes\GNM-sample-01.npz` | Included take and video import UI |
| `.\launch.bat --showcase` | Simulated project and interactive lighting choice |
| `.\launch.bat --companion` | Live AI Companion and chat picker |
| `.\launch.bat --compare` | NVIDIA mode comparison |
| `.\launch.bat --check` | Offline asset, motion and import checks |
| `.\launch.bat --diagnose` | Temporary GPU window, adapter names, features, playback and Maps |

## DLSS, DLAA, Ray Reconstruction and Frame Generation

Use an NVIDIA driver and GPU that support the desired features. The OpenGL and Vulkan devices for NGX must match. If Windows chooses an integrated GPU, use **Settings → System → Display → Graphics** to select high performance for the viewer's `venv\Scripts\python.exe` or the portable app's `runtime\python.exe`, then relaunch.

1. Install Visual Studio 2022 Build Tools with **Desktop development with C++**, the Windows SDK, [CMake](https://cmake.org/download/) 3.24 or newer and the [Vulkan SDK](https://vulkan.lunarg.com/sdk/home#windows). Use a new PowerShell window.
2. Review [third-party terms](THIRD_PARTY_NOTICES.md) and the [NVIDIA SDK license](https://github.com/NVIDIA/DLSS/blob/9981c6350dc58c0ce21f024fd65e31e851c31689/LICENSE.txt). If you accept them, install the SDK outside the source tree. With Git installed, the following commands obtain the Windows files from the pinned revision in a new directory.

```powershell
$sdk = "$env:LOCALAPPDATA\Quill\ngx"
git clone --filter=blob:none --no-checkout https://github.com/NVIDIA/DLSS.git "$sdk"
git -C "$sdk" sparse-checkout set include lib/Windows_x86_64/x64 lib/Windows_x86_64/rel
git -C "$sdk" checkout --detach 9981c6350dc58c0ce21f024fd65e31e851c31689
```

3. From the project root, build and test the bridge.

```powershell
.\setup.bat --dlss
.\launch.bat --diagnose --require-rtx --require-dlss
.\launch.bat --performance
```

CMake downloads two pinned Khronos headers, verifies their hashes and links `gnm_ngx.dll` with MSVC. It writes the bridge to `%LOCALAPPDATA%\Quill\bridge`. Keep the SDK installed for the three runtime DLLs in `lib\Windows_x86_64\rel`. You can override the SDK and output paths with `GNM_NGX_SDK` and `GNM_NGX_BUILD` at build and launch time.

The strict diagnostic requires all three NGX capabilities including Frame Generation and checks each reconstruction mode during playback. On hardware with partial support run just `--diagnose` and inspect the printed modes. Pausing, dragging or showing live controllers suspends Frame Generation. The diagnostic can also run with only `--require-rtx` before installing the SDK.

## Live AI Companion

Select a local chat in **Performance → Live AI Companion**. The reader uses `%USERPROFILE%\.codex\sessions` or the sessions directory under `CODEX_HOME`. Use a native Windows conversation with a locally accessible project for live edits. For file indexing, use a project inside a folder such as `C:\src`. The reader skips the home directory and top-level drive folders. WSL paths and remote filesystems have no automatic mapping. PowerShell file reads, edits and tests can drive the cards. Some commands return output only when they finish.

To mirror a command line by line, run the following in a paired Codex task with `CODEX_THREAD_ID` set by Codex. Use the same Python environment as the viewer.

```powershell
$python = "$env:LOCALAPPDATA\Quill\venv\Scripts\python.exe"
& $python opengl\companion_run.py --tests $python -m unittest discover -s opengl -p test_activity_details.py -v
```

The runner uses a per-user Qt named pipe. Web snapshots use Playwright with installed Microsoft Edge or, with `$env:GNM_BROWSER_CHANNEL = "chrome"`, Google Chrome. They use a temporary browser context without page JavaScript and can contact external servers. See [privacy and pairing](opengl/RENDERING.md#connection-details) before displaying a live chat.

The standalone speech utilities optionally use the x64 eSpeak NG library. For a custom installation set `GNM_ESPEAK_LIBRARY` to its DLL and `GNM_ESPEAK_DATA` to the parent of the voice data directory.

## Local app folder

After setup, with uv and the C++ and CMake tools installed, run the following.

```powershell
.\build-portable.bat
.\dist\Quill\Quill.exe --performance
```

The local builder installs a private Python runtime and copies the files in [RELEASE_FILES.txt](RELEASE_FILES.txt). Keep the entire folder together. Move any existing build before rebuilding. Drivers, the optional DLSS SDK and bridge, browser and optional speech library remain external. Use `launch.bat` for terminal diagnostics. The executable starts Python without a console. The source ZIP contains no prebuilt executable. Review the licenses of all bundled components before distributing a binary build.

## Native validation

Run the offline suite before testing the GPU. Use a fresh PowerShell session for the viewer.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
$env:PYTHONUTF8 = "1"
& "$env:LOCALAPPDATA\Quill\venv\Scripts\python.exe" -m unittest discover -s opengl -p "test_*.py"
```

On an RTX desktop, run the strict diagnostic, then exercise the chat picker, file edits, terminal output, and a local video. The [desktop workflow](.github/workflows/desktop.yml) covers setup, offline tests and launcher compilation. Its optional Windows build steps require manual selection. Hosted tests do not establish GPU compatibility.
