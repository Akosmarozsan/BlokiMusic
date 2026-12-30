; BlokiMusic Windows installer (Inno Setup 6.6+ / 7)
; Build:  iscc /DAppVersion=2.9.0 packaging\blokimusic.iss   (after PyInstaller made dist\BlokiMusic)
; Per-user install, no administrator rights, a wizard in the language of Windows (Hungarian, or else English) that
; follows its dark/light mode.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "BlokiMusic"
#define AppExe "BlokiMusic.exe"
#define AppUserModel "BlokiMusic.BlokiMusic"

[Setup]
AppId={{7B3C2E51-9A4D-4E8B-B6F1-3D2C9E7A5F10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=BlokiMusic
AppCopyright=Copyright (C) 2026 Akosmarozsan, MIT
AppPublisherURL=https://github.com/Akosmarozsan/BlokiMusic
AppSupportURL=https://github.com/Akosmarozsan/BlokiMusic/issues
; file properties of BlokiMusic-Setup.exe; SignPath checks the product name and version
; (.signpath/artifact-configuration.xml), BlokiMusic.exe gets the same (packaging/version_info.py)
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoProductTextVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
; same AppId as the old MediaGrab installer: an update replaces it, but into the new folder
UsePreviousAppDir=no
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=yes
WizardStyle=modern dynamic
; US-60: no question about the language; an update keeps the one of the installation before it
ShowLanguageDialog=no
; the logo pictures, one per DPI step (100-250 %): Setup picks the closest, nothing is stretched
WizardImageFile=wizard-large-202x386.png,wizard-large-269x515.png,wizard-large-336x643.png,wizard-large-403x772.png,wizard-large-430x824.png,wizard-large-498x953.png,wizard-large-551x1055.png
WizardSmallImageFile=wizard-small-58.png,wizard-small-77.png,wizard-small-97.png,wizard-small-116.png,wizard-small-124.png,wizard-small-143.png,wizard-small-159.png
SetupIconFile=setup-icon.ico
; an update may bring a new logo: Explorer is told to drop its cached icons at the end
ChangesAssociations=yes
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=BlokiMusic-Setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
; the first one is for every Windows that is not Hungarian
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "hu"; MessagesFile: "compiler:Languages\Hungarian.isl"

[CustomMessages]
en.Shortcuts=Shortcuts:
hu.Shortcuts=Parancsikonok:
en.DesktopIcon=Create a desktop icon
hu.DesktopIcon=Ikon létrehozása az asztalon
en.StartProgram=Start BlokiMusic
hu.StartProgram=BlokiMusic indítása

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:Shortcuts}"

[Files]
Source: "..\dist\BlokiMusic\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; leftovers of the program's old names (MediaGrab up to v1.2.1, BlokiToki test builds)
Type: filesandordirs; Name: "{autopf}\MediaGrab"
Type: files; Name: "{autoprograms}\MediaGrab.lnk"
Type: files; Name: "{autodesktop}\MediaGrab.lnk"
Type: filesandordirs; Name: "{autopf}\BlokiToki"
Type: files; Name: "{autoprograms}\BlokiToki.lnk"
Type: files; Name: "{autodesktop}\BlokiToki.lnk"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:StartProgram}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; the FFmpeg the setup wizard downloaded; settings and history stay
Type: filesandordirs; Name: "{userappdata}\BlokiMusic\ffmpeg"
; where downloads for a slow drive are made (US-63): nobody would find a half-finished one there
Type: filesandordirs; Name: "{localappdata}\BlokiMusic\munka"
Type: dirifempty; Name: "{localappdata}\BlokiMusic"
