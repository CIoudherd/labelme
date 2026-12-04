#ifndef AppVersion
  #error AppVersion must be supplied by build.py
#endif

[Setup]
AppId={{692607B6-0617-48EF-988F-52A688591A51}
AppName=Labelme Custom
AppVersion={#AppVersion}
AppPublisher=CIoudherd
AppPublisherURL=https://github.com/CIoudherd/labelme
AppSupportURL=https://github.com/CIoudherd/labelme/issues
DefaultDirName={code:DefaultInstallDir}
UsePreviousAppDir=yes
DefaultGroupName=Labelme Custom
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=LabelmeCustom-{#AppVersion}-Setup
SetupIconFile={#RepoDir}\labelme\icons\icon.ico
UninstallDisplayIcon={app}\Labelme.exe
LicenseFile={#RepoDir}\LICENSE
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
AppMutex=LabelmeCustom.Running

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[InstallDelete]
; This directory contains only bundled runtime files. Recreate it so removed
; dependencies and old *.dist-info metadata cannot shadow the new build.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\Labelme Custom"; Filename: "{app}\Labelme.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\Labelme Custom"; Filename: "{app}\Labelme.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Labelme.exe"; Description: "Launch Labelme Custom"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: not IsUpdate
Filename: "{app}\Labelme.exe"; Flags: nowait runasoriginaluser; Check: IsUpdate

[Code]
function OpenProcess(Access: Cardinal; Inherit: Boolean; ProcessId: Cardinal): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

function DefaultInstallDir(Param: String): String;
begin
  if DirExists('E:\Apps') then
    Result := 'E:\Apps\Labelme Custom'
  else
    Result := ExpandConstant('{localappdata}\Programs\Labelme Custom');
end;

function InitializeSetup: Boolean;
var
  ProcessId: Integer;
  Handle: THandle;
begin
  Result := True;
  ProcessId := StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0);
  if ProcessId <= 0 then Exit;
  Handle := OpenProcess($00100000, False, ProcessId);
  if Handle = 0 then Exit;
  try
    Result := WaitForSingleObject(Handle, 60000) = 0;
  finally
    CloseHandle(Handle);
  end;
  if not Result then
    MsgBox('Labelme Custom is still running. Close it and retry the update.', mbError, MB_OK);
end;
