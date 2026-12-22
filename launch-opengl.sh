#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export OPENBLAS_NUM_THREADS=2
export QT_QPA_PLATFORM=xcb
if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
    export __NV_PRIME_RENDER_OFFLOAD=1
    export __GLX_VENDOR_LIBRARY_NAME=nvidia
fi
viewer=opengl/viewer.py
if [[ ${1:-} == --diagnose ]]; then viewer=opengl/check_gpu.py; fi
if [[ ${1:-} == --showcase ]]; then
    viewer=opengl/companion_showcase.py
    shift
fi
export PYTHONNOUSERSITE=1
unset PYTHONPATH
python="${GNM_VENV:-$HOME/.local/share/quill/venv}/bin/python"
if [[ ! -x "$python" ]]; then
    echo "Missing Python environment. Run bash setup.sh first." >&2
    exit 1
fi
exec "$python" "$viewer" "$@"
