; The installer. It is small, because Python and PyTorch come at the first start: the build for
; NVIDIA cards alone is larger than what GitHub lets one file be.
; Build it with build.ps1, which passes Version and Files. With Offline it also passes Offline=1:
; that package holds Python and every wheel, for computers without internet. It is cut into slices,
; because one file on GitHub may have 2 GB at most.
; Options for a silent installation stand in docs/WINDOWS.md.
[Setup]
AppId={{6E0A3F0B-5B0C-4C57-9C0E-1D5F2B7A8C34}
AppName=Stepclock
AppVersion={#Version}
AppPublisher=Rameshwor Poudel
AppPublisherURL=https://rameshwor34.github.io/stepclock/
AppSupportURL=https://github.com/Rameshwor34/stepclock/issues
LicenseFile=..\..\LICENSE.md
; For this user only, so no administrator is needed.
PrivilegesRequired=lowest
DefaultDirName={autopf}\Stepclock
DisableProgramGroupPage=yes
DisableDirPage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
#ifdef Offline
OutputBaseFilename=Stepclock-{#Version}-offline-setup
DiskSpanning=yes
DiskSliceSize=1900000000
#else
OutputBaseFilename=Stepclock-{#Version}-setup
#endif
SetupIconFile=..\..\stepclock\app\static\stepclock.ico
UninstallDisplayIcon={app}\stepclock.ico
UninstallDisplayName=Stepclock
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[InstallDelete]
; An update must not leave the old program next to the new one.
Type: files; Name: "{app}\stepclock-*.whl"
Type: files; Name: "{app}\first_start.ps1"
Type: filesandordirs; Name: "{app}\wheels"

[Files]
Source: "{#Files}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; A zip of ffmpeg that somebody put next to the installer, for computers without internet.
Source: "{src}\ffmpeg*.zip"; DestDir: "{app}"; Flags: external skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\Stepclock"; Filename: "{app}\start.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\stepclock.ico"
Name: "{autodesktop}\Stepclock"; Filename: "{app}\start.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\stepclock.ico"; Tasks: desktop

[Tasks]
Name: desktop; Description: "Put Stepclock on the desktop"

[Run]
#ifdef Offline
Filename: "{app}\start.cmd"; Description: "Start Stepclock now. The first start takes some minutes"; Flags: postinstall nowait skipifsilent shellexec
#else
Filename: "{app}\start.cmd"; Description: "Start Stepclock now. The first start gets about 3 GB"; Flags: postinstall nowait skipifsilent shellexec
#endif
; /PREPARE: get everything ready during a silent installation, so that nobody has to wait later.
Filename: "{app}\start.cmd"; Parameters: "--quiet --prepare"; Flags: runhidden waituntilterminated; Check: Asked('PREPARE')

[UninstallDelete]
; The private Python can be made again. Videos, labels and weights are yours, so they stay.
Type: filesandordirs; Name: "{code:Home}\env"
Type: filesandordirs; Name: "{code:Home}\python"
Type: filesandordirs; Name: "{code:Home}\cache"
Type: filesandordirs; Name: "{code:Home}\ffmpeg"
Type: files; Name: "{app}\home.txt"

[Messages]
FinishedLabel=Stepclock is installed. If you uninstall it later, you are asked whether your videos and labels should be deleted too.

[Code]
// The folder for the private Python, the packages and the studies. start.cmd reads home.txt.
var
  Page: TInputDirWizardPage;
  Kept: String;

function Asked(Option: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/' + Option) = 0 then Result := True;
end;

function Usual: String;
begin
  Result := ExpandConstant('{localappdata}\Stepclock');
end;

function Written: String;
begin
  if not RegQueryStringValue(HKCU, 'Software\Stepclock', 'Home', Result) or (Result = '') then
    Result := Usual;
end;

// While installing: what the page or /HOME says. Later, and in an update: what was written down.
function Home(Param: String): String;
begin
  if Kept = '' then Kept := Written;
  Result := Kept;
  if Page <> nil then
    if Page.Values[0] <> '' then Result := Page.Values[0];
end;

procedure InitializeWizard;
begin
  Page := CreateInputDirPage(wpSelectDir, 'Where should the studies go?',
    'Videos, labels and the packages need much space.',
    'About 15 GB are needed to start, and 100 GB to work comfortably. Choose a disk that is encrypted, because a study shows people at work.',
    False, 'Stepclock');
  Page.Add('');
  Page.Values[0] := ExpandConstant('{param:HOME|}');
end;

// The first start and the uninstaller delete the folders env, python, cache and ffmpeg in there. So
// it has to be a folder that is new or empty, or one that Stepclock had before.
const
  Mark = '\stepclock-folder.txt';

function Ours(Folder: String): Boolean;
var
  Found: TFindRec;
begin
  Result := (CompareText(Folder, Written) = 0) or FileExists(Folder + Mark);
  if Result or not DirExists(Folder) then begin
    Result := True;
    Exit;
  end;
  Result := True;
  if FindFirst(Folder + '\*', Found) then
    try
      repeat
        if (Found.Name <> '.') and (Found.Name <> '..') then Result := False;
      until not Result or not FindNext(Found);
    finally
      FindClose(Found);
    end;
end;

// A silent installation asks this too, and stops when the answer is no.
function NextButtonClick(Id: Integer): Boolean;
begin
  Result := True;
  if Id <> Page.ID then Exit;
  Page.Values[0] := RemoveBackslashUnlessRoot(Trim(Page.Values[0]));
  if Page.Values[0] = '' then Page.Values[0] := Written;
  if Ours(Page.Values[0]) then Exit;
  Result := False;
  SuppressibleMsgBox('There are other files in this folder:' + #13#10#13#10 + Page.Values[0] + #13#10#13#10 +
    'Choose an empty folder, or write a new name behind it, such as ' + AddBackslash(Page.Values[0]) + 'Stepclock',
    mbError, MB_OK, IDOK);
end;

procedure CurPageChanged(Id: Integer);
begin
  if (Id = Page.ID) and (Page.Values[0] = '') then Page.Values[0] := Written;
end;

procedure CurStepChanged(Step: TSetupStep);
var
  Lines: TArrayOfString;
begin
  if Step <> ssInstall then Exit;
  ForceDirectories(ExpandConstant('{app}'));
  ForceDirectories(Home(''));
  if not SaveStringToFile(Home('') + Mark, 'Stepclock keeps its packages and studies in this folder.' + #13#10, False) then
    RaiseException('Nothing can be written into the chosen folder');
  RegWriteStringValue(HKCU, 'Software\Stepclock', 'Home', Home(''));
  if CompareText(Home(''), Usual) = 0 then
    DeleteFile(ExpandConstant('{app}\home.txt'))
  else begin
    SetArrayLength(Lines, 1);
    Lines[0] := Home('');
    if not SaveStringsToUTF8FileWithoutBOM(ExpandConstant('{app}\home.txt'), Lines, False) then
      RaiseException('The chosen folder could not be written down');
  end;
end;

// Ask about the studies. No is the default, and a silent uninstallation deletes them only with
// /DELETESTUDIES.
var
  Studies: Boolean;

function InitializeUninstall: Boolean;
begin
  Result := True;
  Studies := False;
  if not DirExists(Home('')) then Exit;
  if UninstallSilent then
    Studies := Asked('DELETESTUDIES')
  else
    Studies := MsgBox('Delete the studies as well?' + #13#10#13#10 + Home('') + #13#10#13#10 +
      'It holds videos of people at work, labels and times. Yes deletes them for good. With No they stay on this computer. A study that you moved to another folder stays in both cases.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure Gone(Name: String);
begin
  DelTree(Home('') + '\' + Name, True, True, True);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step <> usPostUninstall then Exit;
  Home('');
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Stepclock');
  if not Studies then Exit;
  // Only what Stepclock makes itself. Somebody may have put other files into this folder.
  Gone('data'); Gone('data-demo'); Gone('data-scout'); Gone('weights'); Gone('model-code');
  // What place.py remembers for this person.
  DeleteFile(Usual + '\last.txt');
  DeleteFile(Usual + '\study.txt');
  DeleteFile(Home('') + '\stepclock.log');
  DeleteFile(Home('') + Mark);
  RemoveDir(Home(''));
  RemoveDir(Usual);
end;
