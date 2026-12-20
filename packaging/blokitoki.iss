; BlokiToki Windows installer (Inno Setup 6.6+ / 7)
; Build:  iscc /DAppVersion=1.2.0 packaging\blokitoki.iss   (after PyInstaller made dist\BlokiToki)
; Per-user install, no administrator rights, Hungarian wizard that follows the Windows dark/light mode.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "BlokiToki"
#define AppExe "BlokiToki.exe"
#define AppUserModel "BlokiToki.BlokiToki"

[Setup]
AppId={{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=BlokiToki
AppCopyright=Copyright (C) 2026 Akosmarozsan, MIT-licenc
AppPublisherURL=https://github.com/Akosmarozsan/BlokiToki
AppSupportURL=https://github.com/Akosmarozsan/BlokiToki/issues
DefaultDirName={autopf}\{#AppName}
; same AppId as the old MediaGrab installer: an update replaces it, but into the new folder
UsePreviousAppDir=no
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=yes
WizardStyle=modern dynamic
WizardImageFile=wizard-large.bmp
WizardSmallImageFile=wizard-small.bmp
SetupIconFile=setup-icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=BlokiToki-Setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "hu"; MessagesFile: "compiler:Languages\Hungarian.isl"

[Tasks]
Name: "desktopicon"; Description: "Ikon létrehozása az asztalon"; GroupDescription: "Parancsikonok:"

[Files]
Source: "..\dist\BlokiToki\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; leftovers of the program's old name (MediaGrab, before v1.3.0)
Type: filesandordirs; Name: "{autopf}\MediaGrab"
Type: files; Name: "{autoprograms}\MediaGrab.lnk"
Type: files; Name: "{autodesktop}\MediaGrab.lnk"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "BlokiToki indítása"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; the FFmpeg the setup wizard downloaded; settings and history stay
Type: filesandordirs; Name: "{userappdata}\BlokiToki\ffmpeg"
