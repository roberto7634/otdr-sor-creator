@echo off
cd /d "%~dp0"
py -m pip install --upgrade pyinstaller
if errorlevel 1 (
    echo Gagal memasang PyInstaller.
    pause
    exit /b 1
)
py -m PyInstaller --onefile --windowed --name OTDR-SOR-Creator app.py
if errorlevel 1 (
    echo Gagal membuat file aplikasi.
    pause
    exit /b 1
)
echo Aplikasi selesai dibuat di folder dist.
pause
