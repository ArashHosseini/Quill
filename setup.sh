#!/usr/bin/env bash
# Keep environments and any linked NVIDIA components out of the source tree.
set -euo pipefail
cd -- "$(dirname -- "$0")"
unset PYTHONPATH
export PYTHONNOUSERSITE=1
venv="${GNM_VENV:-$HOME/.local/share/quill/venv}"
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --dlss ) ]]; then
    echo "Usage: bash setup.sh [--dlss]" >&2
    exit 2
fi
if [[ -e "$venv" && ! -f "$venv/pyvenv.cfg" ]]; then
    echo "Expected a new path or Python virtual environment at $venv" >&2
    exit 1
fi
if command -v uv >/dev/null 2>&1; then
    if [[ ! -x "$venv/bin/python" ]]; then
        uv venv --python 3.13 "$venv"
    fi
    uv pip install --python "$venv/bin/python" -r requirements-py313.txt
else
    if [[ ! -x "$venv/bin/python" ]]; then
        python3.13 -m venv "$venv"
    fi
    "$venv/bin/python" -m pip install -r requirements-py313.txt
fi
if [[ ${1:-} == --dlss ]]; then
    bash opengl/build-ngx.sh
fi
"$venv/bin/python" -B opengl/check_release.py
echo "Ready. Run bash launch-opengl.sh --performance"
