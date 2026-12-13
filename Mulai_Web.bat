@echo off
title Slide Misa Generator (vMix PPTX)
cd /d "%~dp0"
echo ============================================
echo   Slide Misa Generator - St. Yusup Mertoyudan
echo   Membuka http://127.0.0.1:8000 ...
echo   Biarkan jendela ini tetap terbuka saat memakai web.
echo ============================================
start "" http://127.0.0.1:8000
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
pause
