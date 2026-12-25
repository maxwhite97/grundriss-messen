@echo off
rem Baut dist\Grundriss-Messen.exe (laeuft danach auch ohne Python)
setlocal
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python wurde nicht gefunden. Bitte von python.org installieren
  echo und dabei "Add Python to PATH" anhaken.
  pause
  exit /b 1
)
rem Eigene Umgebung, damit nur die noetigen Pakete in der .exe landen
if not exist "build_env\Scripts\python.exe" %PY% -m venv build_env
if errorlevel 1 goto fehler
"build_env\Scripts\python.exe" -m pip install --upgrade pymupdf pillow pyinstaller
if errorlevel 1 goto fehler
"build_env\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name Grundriss-Messen grundriss_messen.py
if errorlevel 1 goto fehler
echo.
echo Fertig: dist\Grundriss-Messen.exe
pause
exit /b 0

:fehler
echo.
echo Der Bau ist fehlgeschlagen. Laeuft Grundriss-Messen.exe noch? Dann bitte schliessen.
pause
exit /b 1
