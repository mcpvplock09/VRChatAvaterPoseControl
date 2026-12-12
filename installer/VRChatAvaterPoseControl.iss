#ifndef MyAppVersion
  #define MyAppVersion "4.4.1"
#endif

#define MyAppName "VRChatAvaterPoseControl"
#define MyAppPublisher "mcpvplock09"
#define MyAppURL "https://github.com/mcpvplock09/VRChatAvaterPoseControl"
#define MyAppExeName "VRChatAvaterPoseControl.exe"

[Setup]
AppId={{A9C6E63E-13F1-4C63-914B-33BC96BD5D64}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}
DefaultDirName={localappdata}\Programs\VRChatAvaterPoseControl
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist\installer
OutputBaseFilename=VRChatAvaterPoseControl-{#MyAppVersion}-Setup
SetupIconFile=..\apc_logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes

[Languages]
Name: "chinesetraditional"; MessagesFile: "languages\ChineseTraditional.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "chinesesimplified"; MessagesFile: "languages\ChineseSimplified.isl"

[CustomMessages]
chinesetraditional.RemoveUserDataPrompt=是否同時刪除姿勢庫、VRM 資料夾與設定？%n%n選「否」會保留這些檔案。請先備份，再考慮選「是」。
english.RemoveUserDataPrompt=Remove the pose library, VRM folder, and settings as well?%n%nChoose No to keep them. Choose Yes only after backing up your files.
japanese.RemoveUserDataPrompt=ポーズライブラリ、VRM フォルダー、設定も削除しますか？%n%n「いいえ」を選ぶと保持されます。バックアップ後にのみ「はい」を選択してください。
chinesesimplified.RemoveUserDataPrompt=是否同时删除姿势库、VRM 文件夹与设置？%n%n选择“否”会保留这些文件。请先备份，再考虑选择“是”。

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\VRChatAvaterPoseControl\*"; DestDir: "{app}"; Excludes: "settings.json,AvaterPose\*,VRM\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\VRM\8590256991748008892.vrm"; DestDir: "{app}\VRM"; Flags: onlyifdoesntexist uninsneveruninstall

[InstallDelete]
Type: files; Name: "{app}\_internal\lang\en_US.json"
Type: files; Name: "{app}\_internal\lang\zh_TW.json"
Type: files; Name: "{app}\_internal\VRM\8590256991748008892.vrm"

[Dirs]
Name: "{app}\AvaterPose"
Name: "{app}\VRM"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  RemoveUserData: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    if UninstallSilent then
      Exit;
    RemoveUserData := MsgBox(
      ExpandConstant('{cm:RemoveUserDataPrompt}'),
      mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2
    );
    if RemoveUserData = IDYES then
    begin
      DeleteFile(ExpandConstant('{app}\settings.json'));
      DelTree(ExpandConstant('{app}\AvaterPose'), True, True, True);
      DelTree(ExpandConstant('{app}\VRM'), True, True, True);
    end;
  end;
end;
