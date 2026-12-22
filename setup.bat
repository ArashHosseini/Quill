@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "OPENBLAS_NUM_THREADS=2"
if not defined GNM_VENV set "GNM_VENV=%LOCALAPPDATA%\Quill\venv"
if not "%~1"=="" if /i not "%~1"=="--dlss" (
    echo Usage: setup.bat [--dlss]
    exit /b 2
)
if exist "%GNM_VENV%" if not exist "%GNM_VENV%\pyvenv.cfg" (
    echo GNM_VENV must be a virtual environment or a new directory.
    exit /b 1
)
set "PY=%GNM_VENV%\Scripts\python.exe"
where uv.exe >nul 2>nul
if errorlevel 1 goto python
if not exist "%PY%" uv venv --python 3.13 "%GNM_VENV%"
if not exist "%PY%" exit /b 1
uv pip install --python "%PY%" -r requirements-py313.txt
if errorlevel 1 exit /b 1
goto verify

:python
if exist "%PY%" goto packages
where py.exe >nul 2>nul
if errorlevel 1 (
    python -m venv "%GNM_VENV%"
) else (
    py -3.13 -m venv "%GNM_VENV%"
)
if errorlevel 1 (
    echo Install uv or 64-bit Python 3.13 first.
    exit /b 1
)
:packages
"%PY%" -m pip install -r requirements-py313.txt
if errorlevel 1 exit /b 1

:verify
"%PY%" -B opengl\check_release.py
if errorlevel 1 exit /b 1
if /i "%~1"=="--dlss" (
    call opengl\build-ngx.bat
    if errorlevel 1 exit /b 1
)
echo Ready. Run launch.bat --performance
