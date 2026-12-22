@echo off
setlocal
if not defined GNM_NGX_SDK set "GNM_NGX_SDK=%LOCALAPPDATA%\Quill\ngx"
if not defined GNM_NGX_BUILD set "GNM_NGX_BUILD=%LOCALAPPDATA%\Quill\bridge"
cmake -S "%~dp0." -B "%GNM_NGX_BUILD%\build" -A x64 "-DNGX_ROOT:PATH=%GNM_NGX_SDK%" "-DOUTPUT_DIR:PATH=%GNM_NGX_BUILD%"
if errorlevel 1 exit /b 1
cmake --build "%GNM_NGX_BUILD%\build" --config Release
exit /b %errorlevel%
