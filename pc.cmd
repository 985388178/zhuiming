@echo off
setlocal
if /i not "%~d0"=="Q:" (echo Run this from Q: only. & exit /b 2)
cd /d "%~dp0" || exit /b 2
for %%D in ("%~dp0..\pc-kit") do set "KIT=%%~fD"
set "PY=Q:\DSH-Data\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=Q:\DeepSeek Harness\resources\runtime\primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" (echo No Q: DSH Python. & exit /b 2)
set "HOME=%KIT%\home"
set "USERPROFILE=%HOME%"
set "APPDATA=%HOME%\AppData\Roaming"
set "LOCALAPPDATA=%HOME%\AppData\Local"
set "TMP=%KIT%\tmp"
set "TEMP=%TMP%"
set "GIT_CONFIG_GLOBAL=%HOME%\.gitconfig"
set "GIT_CONFIG_NOSYSTEM=1"
set "GIT_TERMINAL_PROMPT=0"
set "GIT=%KIT%\git\cmd\git.exe"
set "GODOT=%KIT%\godot\Godot_v4.7.2-stable_win64.exe"
for %%D in ("%APPDATA%" "%LOCALAPPDATA%" "%TMP%") do if not exist "%%~D" mkdir "%%~D" || exit /b 2
if /i "%~1"=="setup" goto setup
if /i "%~1"=="comfy" goto comfy
if /i "%~1"=="remote" goto remote
if /i "%~1"=="editor" goto editor
if /i "%~1"=="check" goto check
if "%~1"=="" goto check
echo Usage: pc.cmd [setup^|check^|comfy^|remote^|editor]
exit /b 2
:setup
"%PY%" -I -B tools\setup_pc.py --git
exit /b %errorlevel%
:comfy
"%PY%" -I -B tools\check_comfy.py
exit /b %errorlevel%
:remote
"%GIT%" -c http.sslBackend=openssl ls-remote origin || exit /b 1
echo Remote readable. An empty repository has no refs.
exit /b 0
:editor
start "Godot" "%GODOT%" --project-manager
exit /b %errorlevel%
:check
"%GIT%" --version || exit /b 1
"%PY%" -I -B tools\check_pc.py
exit /b %errorlevel%
