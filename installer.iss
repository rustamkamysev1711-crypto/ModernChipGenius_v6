[Setup]
AppName=Modern ChipGenius + FlashFix Suite
AppVersion=6.0.0
AppPublisher=ModernChipGenius Project
DefaultDirName={autopf}\ModernChipGenius
DefaultGroupName=Modern ChipGenius
AllowNoIcons=yes
OutputDir=Output
OutputBaseFilename=ModernChipGenius_Suite_v6.0
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\ModernChipGenius.exe"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
Name: "{app}"; Permissions: users-modify

[Icons]
Name: "{group}\Modern ChipGenius Suite"; Filename: "{app}\ModernChipGenius.exe"
Name: "{group}\{cm:UninstallProgram,Modern ChipGenius Suite}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Modern ChipGenius Suite"; Filename: "{app}\ModernChipGenius.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ModernChipGenius.exe"; Description: "{cm:LaunchProgram,Modern ChipGenius Suite}"; Flags: nowait postinstall skipifsilent
