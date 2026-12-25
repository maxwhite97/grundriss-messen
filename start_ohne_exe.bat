@echo off
rem Startet Grundriss-Messen direkt mit Python (ohne .exe)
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
%PY% -c "import pymupdf, PIL" >nul 2>nul
if errorlevel 1 (
  echo Installiere benoetigte Pakete ...
  %PY% -m pip install pymupdf pillow
  if errorlevel 1 (
    echo Installation fehlgeschlagen.
    pause
    exit /b 1
  )
)
%PY% grundriss_messen.py %*
if errorlevel 1 pause
