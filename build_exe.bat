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
pip install pikepdf pillow pypdfium2 pyinstaller

rem KoSIT- und Mustangproject-Validator bündeln: falls vendor/ fehlt,
rem erst herunterladen (validator.jar + XRechnung-Regelwerk + schlanke JRE
rem + mustang-cli.jar, siehe tools/get_validator.py)
if not exist "vendor\kosit\validator.jar" goto :need_validator
if not exist "vendor\mustang\mustang-cli.jar" goto :need_validator
goto :pyinstaller
:need_validator
  echo Validator werden heruntergeladen ...
  python tools\get_validator.py
  if errorlevel 1 (
    echo Validator konnten nicht geladen werden - Build ohne Validierung fortsetzen.
    set "KOSIT_DATA="
    goto :pyinstaller
  )
rem Absolute Pfade noetig: PyInstaller loest --add-data relativ zum --specpath auf
set "KOSIT_DATA=--add-data %~dp0vendor\kosit\validator.jar;validator --add-data %~dp0vendor\kosit\rules;validator\rules --add-data %~dp0vendor\kosit\jre;validator\jre --add-data %~dp0vendor\mustang\mustang-cli.jar;validator"

:pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --onefile --name DocuFeRD --icon assets\docuferd.ico --add-data "assets;assets" %KOSIT_DATA% main.py
if errorlevel 1 goto :fehler

python -m PyInstaller --noconfirm --clean --windowed --onedir --name DocuFeRD --distpath dist-setup --workpath build-setup --specpath build-setup --icon "%~dp0assets\docuferd.ico" --add-data "%~dp0assets;assets" %KOSIT_DATA% main.py
if errorlevel 1 goto :fehler

set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
  %ISCC% setup.iss
  echo.
  echo Fertig: dist\DocuFeRD.exe ^(portabel^) und installer\DocuFeRD-Setup-1.6.0.exe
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
