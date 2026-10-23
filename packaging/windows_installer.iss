; Per-user install by default: no administrator rights. Config and audit history live in
; each Windows user's %APPDATA%\BaseMark, never in the program folder.
#ifndef AppVersion
  #error AppVersion must be supplied by build_windows.ps1
#endif

[Setup]
AppId={{7DA5BD62-00DD-4859-8BDF-C64A0A4FBC70}
AppName=BaseMark
AppVersion={#AppVersion}
AppPublisher=Sebastians Krols
AppPublisherURL=https://github.com/seb-krols/PrintMark
; {autopf} is %LOCALAPPDATA%\Programs for a per-user install (default, no admin
; rights) and Program Files when IT installs for all users (/ALLUSERS or the dialog).
DefaultDirName={autopf}\BaseMark
DefaultGroupName=BaseMark
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=basemark-{#AppVersion}-windows-x64-setup
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\basemark-desktop.exe
CloseApplications=yes
SetupLogging=yes

[InstallDelete]
; Remove the previous runtime so an upgrade never mixes old and new libraries.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\build\windows-payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\BaseMark Settings"; Filename: "{app}\basemark-desktop.exe"
Name: "{group}\BaseMark Installation Guide"; Filename: "{app}\INSTALL.md"

[Run]
Filename: "{app}\basemark-desktop.exe"; Description: "Open BaseMark settings"; Flags: nowait postinstall skipifsilent

; Deliberately no UninstallDelete for AppData: preserve IDs, settings and logs.
