; Per-user install by default: no administrator rights. Config and audit history live in
; each Windows user's %APPDATA%\BaseMark, never in the program folder.
#ifndef AppVersion
  #error AppVersion must be supplied by build_windows.ps1
#endif

[Setup]
AppId={{7CB64BB3-74F2-4F23-943B-3528B6595EE6}
AppName=BaseMark Preview
AppVersion={#AppVersion}
AppPublisher=Sebastians Krols
AppPublisherURL=https://github.com/seb-krols/PrintMark
; {autopf} is %LOCALAPPDATA%\Programs for a per-user install (default, no admin
; rights) and Program Files when IT installs for all users (/ALLUSERS or the dialog).
DefaultDirName={autopf}\BaseMark Preview
DefaultGroupName=BaseMark Preview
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
Name: "{group}\PrintMark 3D"; Filename: "{app}\printmark-3d.exe"
Name: "{group}\Preview Hook Settings"; Filename: "{app}\basemark-desktop.exe"
Name: "{group}\BaseMark Installation Guide"; Filename: "{app}\INSTALL.md"


; Deliberately no UninstallDelete for AppData: preserve IDs, settings and logs.


[INI]
Filename: "{app}\printmark-preview-install.ini"; Section: "PrintMark"; Key: "Preview"; String: "1"; Flags: uninsdeleteentry

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if (FileExists(ExpandConstant('{app}\basemark.exe')) or
      DirExists(ExpandConstant('{app}\_internal'))) and
     (GetIniString('PrintMark', 'Preview', '', ExpandConstant('{app}\printmark-preview-install.ini')) <> '1') then
    Result := 'This folder contains another BaseMark build. Choose a separate BaseMark Preview folder.';
end;
