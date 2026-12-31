#define MyAppName "Crane Vehicle Engineering Tool"
#define MyAppVersion "53.8.92"
#define MyAppPublisher "Mechatronics Engineering Project"
#define MyAppExeName "CraneEngineeringTool.exe"
#define MyWebExeName "CraneVehicleWebServer.exe"

#define MyDistDir GetEnv("CVET_DIST_DIR")
#define MyOutputDir GetEnv("CVET_OUTPUT_DIR")

[Setup]
AppId={{30EA4D0A-92B3-4B4D-B6CD-CFA8E6427AF4}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Crane Vehicle Engineering Tool
DefaultGroupName={#MyAppName}
PrivilegesRequired=admin
OutputDir={#MyOutputDir}
OutputBaseFilename=CraneVehicleEngineeringTool_Setup
SetupIconFile=..\assets\CraneEngineeringTool.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
RestartIfNeededByRun=no

; One-click behavior
DisableStartupPrompt=yes
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
AllowNoIcons=no

VersionInfoVersion=53.8.92.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#MyDistDir}\CraneEngineeringTool\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#MyDistDir}\{#MyWebExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autoprograms}\Crane Vehicle Web Server"; Filename: "{app}\{#MyWebExeName}"; WorkingDir: "{app}"; Comment: "Open CVET Web Calculator"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\Crane Vehicle Web Server"; Filename: "{app}\{#MyWebExeName}"; WorkingDir: "{app}"; Comment: "Open CVET Web Calculator"

[Run]
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser
























































































































