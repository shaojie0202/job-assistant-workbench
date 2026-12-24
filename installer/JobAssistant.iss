; 智能求职工作台 Windows 安装脚本（Inno Setup）
; 编译：ISCC.exe installer\JobAssistant.iss
; 前置：先运行 python build_client.py，并生成 发布\stage\JobAssistant（只含 exe 与 _internal，不含任何数据）

#define MyAppName "智能求职工作台"
#define MyAppVersion "1.0.0"
#define MyAppExeName "JobAssistant.exe"
#define MyStage "..\发布\stage\JobAssistant"

[Setup]
AppId={{A7C4F0E2-3B6D-4C1E-9E5A-2F7B8D9C1A34}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppName}
DefaultDirName={localappdata}\Programs\JobAssistant
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\发布
OutputBaseFilename=智能求职工作台-Setup-{#MyAppVersion}
SetupIconFile=..\client_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ShowLanguageDialog=no
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
Source: "{#MyStage}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#MyStage}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "打开智能求职工作台"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
function InitializeUninstall(): Boolean;
var
  DataDir: String;
begin
  Result := True;
  DataDir := ExpandConstant('{app}\data');
  if DirExists(DataDir) then
  begin
    if MsgBox('是否同时删除本机的全部用户数据？' + #13#10 +
              DataDir + #13#10#13#10 +
              '包含案卷、导入的简历与 JD、导出 PDF、模型配置。' + #13#10 +
              '选择“否”将保留这些数据，仅卸载程序。' + #13#10 +
              '（若曾在「模型设置 → 文件存储位置」改过目录，请再到该目录手动清理）',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(DataDir, True, True, True);
  end;
end;
