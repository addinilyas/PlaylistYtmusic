@echo off
setlocal

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment belum ada. Membuat .venv dan memasang dependency...
  python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
)

if not exist ".venv\Lib\site-packages\click" (
  echo Dependency belum lengkap. Memasang ulang requirements...
  ".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
)

echo Membuka Playlist Curator...
echo Buka http://127.0.0.1:5000 setelah server berjalan.
echo Tekan CTRL+C untuk menghentikan server.
echo.

".venv\Scripts\python.exe" run.py

pause
