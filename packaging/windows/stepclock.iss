; The installer. It is small, because Python and PyTorch come at the first start: the build for
; NVIDIA cards alone is larger than what GitHub lets one file be.
; Build it with build.ps1, which passes Version and Files.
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
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=Stepclock-{#Version}-setup
SetupIconFile=..\..\stepclock\app\static\stepclock.ico
UninstallDisplayIcon={app}\stepclock.ico
UninstallDisplayName=Stepclock
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[InstallDelete]
; An update must not leave the old program next to the new one.
Type: files; Name: "{app}\stepclock-*.whl"

[Files]
Source: "{#Files}\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Stepclock"; Filename: "{app}\start.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\stepclock.ico"
Name: "{autodesktop}\Stepclock"; Filename: "{app}\start.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\stepclock.ico"; Tasks: desktop

[Tasks]
Name: desktop; Description: "Put Stepclock on the desktop"

[Run]
Filename: "{app}\start.cmd"; Description: "Start Stepclock now. The first start gets about 3 GB"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; The private Python can be made again. Videos, labels and weights are yours, so they stay.
Type: filesandordirs; Name: "{localappdata}\Stepclock\env"
Type: filesandordirs; Name: "{localappdata}\Stepclock\python"
Type: filesandordirs; Name: "{localappdata}\Stepclock\cache"

[Messages]
FinishedLabel=Stepclock is installed. Your videos and labels will be in the folder Stepclock under your local app data, and they stay there if you uninstall.
