@echo off
setlocal
if /i not "%~d0"=="Q:" (echo Run from Q: only & exit /b 2)
cd /d "%~dp0" || exit /b 2
set "TEMP=Q:\AI\cache\temp"
set "TMP=%TEMP%"
if not exist "%TEMP%" mkdir "%TEMP%" || exit /b 2
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if "%~1"=="" goto verify
"%PS%" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0tools\art_env.ps1" %*
exit /b %errorlevel%
:verify
"%PS%" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0tools\art_env.ps1" verify sample
set "result=%errorlevel%"
if "%result%"=="0" (echo SHARED COMFY READY) else (echo CHECK FAILED - see the message above)
pause
exit /b %result%
