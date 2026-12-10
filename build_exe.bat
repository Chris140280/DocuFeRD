@echo off
rem DocuFeRD.exe (portabel) und Installationspaket neu bauen
rem CHFDev - Christian Franke
rem
rem Zwei Builds:
rem   1. --onefile  -> dist\DocuFeRD.exe            (portable Einzeldatei)
rem   2. --onedir   -> dist-setup\DocuFeRD\DocuFeRD.exe (fuer das Setup,
rem      eigener Ausgabepfad, damit der Name DocuFeRD.exe erhalten bleibt -
rem      setup.iss und die Startmenue-Links erwarten genau diesen Namen)
rem Das Setup nutzt die --onedir-Variante, weil Onefile-EXEs ihre DLLs
rem beim Start nach %TEMP% entpacken - Virenscanner koennen dort genau
rem waehrend des Entpackens eingreifen ("Failed to load Python DLL").
rem Die --onedir-Variante entpackt nichts und ist dagegen unanfaellig.
cd /d "%~dp0"
pip install pikepdf pillow pyinstaller

python -m PyInstaller --noconfirm --clean --windowed --onefile --name DocuFeRD --icon assets\docuferd.ico --add-data "assets;assets" main.py
if errorlevel 1 goto :fehler

python -m PyInstaller --noconfirm --clean --windowed --onedir --name DocuFeRD --distpath dist-setup --workpath build-setup --specpath build-setup --icon "%~dp0assets\docuferd.ico" --add-data "%~dp0assets;assets" main.py
if errorlevel 1 goto :fehler

set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
  %ISCC% setup.iss
  echo.
  echo Fertig: dist\DocuFeRD.exe (portabel) und installer\DocuFeRD-Setup-1.2.2.exe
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
