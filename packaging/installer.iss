; Inno Setup – instalátor Kalkulace skla
; Sestavení: ISCC /DAppVersion=2.0.0 packaging\installer.iss  (po PyInstalleru)
#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif

[Setup]
AppId={{8F3C2B1A-5D2E-4C77-9B1E-6A2F0D9C4E11}
AppName=Kalkulace skla
AppVersion={#AppVersion}
AppVerName=Kalkulace skla {#AppVersion}
AppPublisher=SKLOVA
DefaultDirName={autopf}\KalkulaceSkla
DefaultGroupName=Kalkulace skla
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=KalkulaceSkla-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\KalkulaceSkla.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; aktualizace: běžící aplikace se před instalací zavře
CloseApplications=force
; instalace i bez práv správce (jen pro aktuálního uživatele)
PrivilegesRequired=lowest
; soubory .sklova (export dat) se otevírají v aplikaci
ChangesAssociations=yes
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "czech"; MessagesFile: "compiler:Languages\Czech.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

; Při aktualizaci nejdřív smazat soubory staré verze programu, aby po ní nezůstaly
; knihovny, které nová verze už nepoužívá. Ceníky, nastavení a zakázkové listy jsou
; v %APPDATA% a Dokumentech, takže se nemažou.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\KalkulaceSkla.exe"

[Files]
Source: "..\dist\KalkulaceSkla\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
Root: HKA; Subkey: "Software\Classes\.sklova"; ValueType: string; ValueName: ""; ValueData: "KalkulaceSkla.data"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\KalkulaceSkla.data"; ValueType: string; ValueName: ""; ValueData: "Data Kalkulace skla"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\KalkulaceSkla.data\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\KalkulaceSkla.exe,0"
Root: HKA; Subkey: "Software\Classes\KalkulaceSkla.data\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\KalkulaceSkla.exe"" ""%1"""

[Icons]
Name: "{autoprograms}\Kalkulace skla"; Filename: "{app}\KalkulaceSkla.exe"
Name: "{autodesktop}\Kalkulace skla"; Filename: "{app}\KalkulaceSkla.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\KalkulaceSkla.exe"; Description: "{cm:LaunchProgram,Kalkulace skla}"; Flags: nowait postinstall skipifsilent
