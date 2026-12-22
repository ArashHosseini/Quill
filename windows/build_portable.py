"""Build a local x64 Windows app directory with a private Python runtime."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([str(x) for x in args],check=True,cwd=ROOT)


def main():
    if sys.platform!="win32":
        raise SystemExit("Run this builder on Windows x64.")
    if not shutil.which("uv") or not shutil.which("cmake"):
        raise SystemExit("Install uv, CMake and Visual Studio C++ Build Tools.")
    target = ROOT/"dist"/"Quill"
    if target.exists():
        raise SystemExit(f"Move the previous build before continuing: {target}")
    run(sys.executable,"-B","opengl/check_release.py")
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)/"app"
        stage.mkdir()
        build = Path(tmp)/"build"
        run("cmake","-S","windows","-B",build,"-A","x64")
        run("cmake","--build",build,"--config","Release")
        shutil.copy2(build/"Release/Quill.exe",stage)
        depot = Path(tmp)/"python"
        run("uv","python","install","--install-dir",depot,"--no-bin","--no-registry","3.13")
        python = next(path for path in depot.rglob("python.exe") if (path.parent/"python313.dll").is_file())
        runtime = stage/"runtime"
        python.parent.rename(runtime)
        run("uv","pip","install","--python",runtime/"python.exe","--target",runtime/"Lib/site-packages",
            "--link-mode","copy","--only-binary",":all:","-r","requirements-py313.txt")
        # Use the release file list, never a user's local takes, SDK or screenshots.
        for filename in (ROOT/"RELEASE_FILES.txt").read_text(encoding="utf-8").splitlines():
            src = ROOT/filename
            if not src.resolve().is_relative_to(ROOT) or ".." in Path(filename).parts or Path(filename).anchor:
                raise ValueError(filename)
            dest = stage/filename
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dest)
        run(runtime/"python.exe","-E","-s","-B","-X","utf8",stage/"opengl/check_release.py")
        stage.rename(target)
    run(target/"Quill.exe","--check")
    print("Local build ready at",target)


if __name__=="__main__":
    main()
