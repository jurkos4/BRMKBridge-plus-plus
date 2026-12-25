@echo off
title BRMKBridge++ install
where python >nul 2>nul || (echo Python is missing. Get Python 3.10 or newer from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again. & pause & exit /b 1)
python "%~dp0install.py" %*
pause
