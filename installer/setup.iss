; Inno Setup script. Installs for the current user, so it needs no administrator rights.
#ifndef Version
  #define Version "0.0.0"
#endif
#define Name "Keytalkie"

[Setup]
AppId={{7C0B4B7E-5D0C-4C53-9C6B-2B1B3F6E9A41}
AppName={#Name}
AppVersion={#Version}
AppPublisher=GFreire191
AppPublisherURL=https://github.com/GFreire191/Keytalkie
DefaultDirName={localappdata}\Programs\{#Name}
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex=KeytalkieRunning,MicAIOrchestratorRunning
UsePreviousAppDir=no
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename={#Name}-Setup
SetupIconFile=..\app\icon.ico
UninstallDisplayIcon={app}\app\icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktop; Description: "Add an icon to the desktop"
Name: startup; Description: "Start when I sign in to Windows"

[InstallDelete]
; Version 1.0.0 was called MicAI-Orchestrator.
Type: filesandordirs; Name: "{localappdata}\Programs\MicAI-Orchestrator"
Type: files; Name: "{autoprograms}\MicAI-Orchestrator.lnk"
Type: files; Name: "{autodesktop}\MicAI-Orchestrator.lnk"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "..\dist\{#Name}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app\app.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\app\icon.ico"; AppUserModelID: "GFreire191.Keytalkie"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app\app.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\app\icon.ico"; AppUserModelID: "GFreire191.Keytalkie"; Tasks: desktop

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Name}"; ValueData: """{app}\runtime\pythonw.exe"" ""{app}\app\app.py"" --quiet"; Tasks: startup

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app\app.py"""; Description: "Open {#Name}"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

{ Version 1.0.0 was called MicAI-Orchestrator: if it started with Windows, so does this. }
procedure CurStepChanged(Step: TSetupStep);
begin
  if (Step = ssPostInstall) and RegValueExists(HKCU, RunKey, 'MicAI-Orchestrator') then
  begin
    RegWriteStringValue(HKCU, RunKey, '{#Name}',
      ExpandConstant('"{app}\runtime\pythonw.exe" "{app}\app\app.py" --quiet'));
    RegDeleteValue(HKCU, RunKey, 'MicAI-Orchestrator');
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  if Step = usPostUninstall then
  begin
    RegDeleteValue(HKCU, RunKey, '{#Name}');
    Data := ExpandConstant('{%USERPROFILE}\.keytalkie');
    if DirExists(Data) and not UninstallSilent then
      if MsgBox('Also delete your settings and the speech model (1.6 GB)?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Data, True, True, True);
  end;
end;
