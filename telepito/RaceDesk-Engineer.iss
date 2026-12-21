; RaceDesk Engineer – Windows telepítő (Inno Setup 6)
; Fordítás: ISCC /DVerzio=1.0.0 /DForras=..\pc\dist\RaceDesk-Engineer RaceDesk-Engineer.iss
; A program a felhasználó saját mappájába települ (nem kell rendszergazdai jog), így a foltfrissítések is
; rendszergazda nélkül futnak. A felhasználó adatai (kulcsok, archívum, pályarajzok) a %APPDATA%\RaceDesk-Engineer
; mappában vannak: az eltávolítás és az újratelepítés nem törli őket.

#ifndef Verzio
  #define Verzio "1.0.0"
#endif
#ifndef Forras
  #define Forras "..\pc\dist\RaceDesk-Engineer"
#endif

[Setup]
AppId={{7B6F2C2E-4A0E-4D7B-9C61-2E5A3F0D9A41}
SetupIconFile=..\pc\web\rd.ico
UninstallDisplayIcon={app}\RaceDesk-Engineer.exe
AppName=RaceDesk Engineer
AppVersion={#Verzio}
#ifndef FileVerzio
  #define FileVerzio Verzio
#endif
VersionInfoVersion={#FileVerzio}.0
AppVerName=RaceDesk Engineer {#Verzio}
AppPublisher=RaceDesk Engineer
AppSupportURL=https://github.com/snorbertsipos83-ux/RaceDesk-Engineer
DefaultDirName={localappdata}\Programs\RaceDesk-Engineer
DefaultGroupName=RaceDesk Engineer
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=RaceDesk-Engineer-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=RaceDesk Engineer
CloseApplications=yes

[Languages]
#if FileExists(AddBackslash(CompilerPath) + "Languages\Hungarian.isl")
Name: "hu"; MessagesFile: "compiler:Languages\Hungarian.isl"
#endif
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "asztal"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Forras}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\RaceDesk Engineer"; Filename: "{app}\RaceDesk-Engineer.exe"; WorkingDir: "{app}"; IconFilename: "{app}\app\web\rd.ico"
Name: "{group}\RaceDesk Engineer eltávolítása"; Filename: "{uninstallexe}"
Name: "{autodesktop}\RaceDesk Engineer"; Filename: "{app}\RaceDesk-Engineer.exe"; WorkingDir: "{app}"; IconFilename: "{app}\app\web\rd.ico"; Tasks: asztal

[Run]
Filename: "{app}\RaceDesk-Engineer.exe"; Description: "{cm:LaunchProgram,RaceDesk Engineer}"; Flags: nowait postinstall skipifsilent

[InstallDelete]
; újratelepítéskor a program fájljai tisztán kerüljenek fel (az adatokat ez nem érinti)
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\frissites_var"
Type: filesandordirs; Name: "{app}\frissites_regi"

[UninstallDelete]
; a frissítések által hozott fájlok is menjenek (a telepítő ezeket nem ismeri)
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\frissites_var"
Type: filesandordirs; Name: "{app}\frissites_regi"
