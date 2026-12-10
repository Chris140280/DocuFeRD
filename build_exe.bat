@echo off
rem DocuFeRD.exe und Installationspaket neu bauen
rem CHFDev - Christian Franke
cd /d "%~dp0"
pip install pikepdf pillow pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --onefile --name DocuFeRD --icon assets\docuferd.ico --add-data "assets;assets" main.py
if errorlevel 1 goto :fehler

set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
  %ISCC% setup.iss
  echo.
  echo Fertig: dist\DocuFeRD.exe und installer\DocuFeRD-Setup-1.0.0.exe
) else (
  echo.
  echo Fertig: dist\DocuFeRD.exe
  echo Hinweis: Inno Setup 6 nicht gefunden - Setup nicht gebaut.
  echo Installieren mit: winget install JRSoftware.InnoSetup
)
pause
exit /b 0

:fehler
echo exe-Build fehlgeschlagen.
pause
exit /b 1
