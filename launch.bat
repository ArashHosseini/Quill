@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "OPENBLAS_NUM_THREADS=2"
set "QT_QPA_PLATFORM=windows"
set "QT_OPENGL=desktop"
if not defined GNM_VENV set "GNM_VENV=%LOCALAPPDATA%\Quill\venv"
set "PY=%GNM_VENV%\Scripts\python.exe"
if not exist "%PY%" (
    echo Run setup.bat first.
    exit /b 1
)
set "VIEWER=viewer"
if /i "%~1"=="--showcase" set "VIEWER=companion_showcase"
if /i "%~1"=="--check" set "VIEWER=check_release"
if /i "%~1"=="--diagnose" set "VIEWER=check_gpu"
"%PY%" -B "opengl\%VIEWER%.py" %*
exit /b %errorlevel%
