@echo off
rem DocuFeRD starten (Quellcode)
rem CHFDev - Christian Franke
cd /d "%~dp0"
python main.py
if errorlevel 1 pause
