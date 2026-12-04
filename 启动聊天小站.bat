@echo off
chcp 65001 >nul
title Chat Journal - local chat report
cd /d "C:\Users\Totheinfinity\WorkBuddy\2026-12-03-21-32-07\wechat-chat-insight"
echo Starting local report tool...
echo Keep this window open while you use the page. Close it to stop.
echo.
"C:\Users\Totheinfinity\.workbuddy\binaries\python\versions\3.13.12\python.exe" -m wechat_insight serve --open
echo.
echo Server stopped. Press any key to close.
pause >nul
