; DocuFeRD - Installationspaket (Inno Setup)
; Copyright (c) 2025 CHFDev - Christian Franke
; Lizenz: MIT (siehe LICENSE)

#define MyAppName "DocuFeRD"
#define MyAppVersion "1.5.0"
#define MyAppPublisher "CHFDev - Christian Franke"
#define MyAppExeName "DocuFeRD.exe"

[Setup]
AppId={{8E4C2A57-9B31-4F6E-A0D2-DOCUFERD2025}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/CHFDev
AppSupportURL=https://github.com/CHFDev
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=LICENSE
SetupIconFile=assets\docuferd.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=installer
OutputBaseFilename=DocuFeRD-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardResizable=yes
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; --onedir-Build: kompletter Programmordner ohne Temp-Entpackung (siehe build_exe.bat);
; die EXE heisst hier DocuFeRD.exe, wie von Icons/[Run]/Uninstall erwartet
Source: "dist-setup\DocuFeRD\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "assets\docuferd.ico"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "assets\docuferd_512.png"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "Verfahrensdokumentation.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\docuferd.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\assets\docuferd.ico"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Archivierte Rechnungen unter %APPDATA%\DocuFeRD bleiben bei der Deinstallation erhalten.
Type: filesandordirs; Name: "{app}"
