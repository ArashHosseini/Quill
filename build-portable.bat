@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "OPENBLAS_NUM_THREADS=2"
if not defined GNM_VENV set "GNM_VENV=%LOCALAPPDATA%\Quill\venv"
if not exist "%GNM_VENV%\Scripts\python.exe" (
    echo Run setup.bat first.
    exit /b 1
)
"%GNM_VENV%\Scripts\python.exe" -B windows\build_portable.py
exit /b %errorlevel%
