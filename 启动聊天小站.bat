@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Chat Journal - local chat report
pushd "%~dp0" || exit /b 1
set "PYTHONPATH=%CD%\src"
set "PYTHONUTF8=1"
set "CHAT_PYTHON="

call :probe "%WECHAT_INSIGHT_PYTHON%"
call :probe "%CD%\.venv\Scripts\python.exe"
if defined CONDA_PREFIX call :probe "%CONDA_PREFIX%\python.exe"
call :probe "%USERPROFILE%\.conda\envs\analysis\python.exe"
call :probe "%USERPROFILE%\qq-work\py313\Scripts\python.exe"
for /d %%I in ("%USERPROFILE%\.workbuddy\binaries\python\versions\*") do call :probe "%%~fI\python.exe"

if not defined CHAT_PYTHON (
  echo No compatible Python with the project dependencies was found.
  echo Set WECHAT_INSIGHT_PYTHON to the full path of a compatible python.exe.
  echo See README.md for the required packages.
  pause
  popd
  exit /b 1
)

echo Python: %CHAT_PYTHON%
echo Keep this window open while using Chat Journal. Close it to stop the local server.
set "QQMODE="
echo %* | findstr /I /C:"--qq" >nul && set "QQMODE=1"
if defined QQMODE if not exist "%USERPROFILE%\.qq-insight\key.txt" if not exist "%USERPROFILE%\qq-work\qq_key.txt" (
  echo First QQ run: extracting the database key from the running QQ process...
  "%CHAT_PYTHON%" -B -m wechat_insight qq-key
)
"%CHAT_PYTHON%" -B -m wechat_insight serve --port 0 --open %*
set "CHAT_EXIT=%ERRORLEVEL%"
if not "%CHAT_EXIT%"=="0" pause
popd
exit /b %CHAT_EXIT%

:probe
if defined CHAT_PYTHON exit /b 0
if "%~1"=="" exit /b 0
if not exist "%~1" exit /b 0
"%~1" -B -c "import sys; from importlib.util import find_spec; sys.exit(sys.version_info < (3, 10) or not all(find_spec(name) for name in ('pandas','numpy','scipy','sklearn','jieba','wordcloud','Cryptodome','zstandard','tzdata')))" >nul 2>&1
if not errorlevel 1 set "CHAT_PYTHON=%~1"
exit /b 0
