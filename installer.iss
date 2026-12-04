#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif

#define MyAppName "LingoTap"
#define MyAppExeName "LingoTap.exe"

[Setup]
AppId={{8E1D5D53-4425-4B80-B80B-5B49B3F68C5A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=LingoTap
DefaultDirName={localappdata}\Programs\LingoTap
DefaultGroupName=LingoTap
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=dist
OutputBaseFilename=LingoTap-Setup-Windows-x64
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\LingoTap"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\LingoTap"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch LingoTap"; Flags: postinstall nowait skipifsilent
