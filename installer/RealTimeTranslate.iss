; RealTimeTranslate 主安装包（不含本地翻译模型）
; 需要 Inno Setup 6.7+（ISCC.exe）。
; 版本号由 build_installer.bat 通过 /DAppVersion="x.y.z" 传入。
;
; 安装范围：默认为所有用户安装（C:\Program Files\RealTimeTranslate），
; 启动时由 Inno Setup 询问，可改选“仅为我安装”。
; 主安装包只安装程序本体，本地翻译模型由 RealTimeTranslateModel.iss 单独打包。

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define AppName "RealTimeTranslate"
#define AppExeName "RealTimeTranslate.exe"
#define AppId "{{6FEED2ED-53FF-4778-9EF5-DE026275A4A1}"
#define AppPublisher "RealTimeTranslate"
#define AppURL "https://github.com/xin2363905518/translate"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist_installer
OutputBaseFilename={#AppName}-Setup-{#AppVersion}-x64
SetupIconFile=..\img\app.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
LZMANumBlockThreads=4
SolidCompression=no
WizardStyle=modern
CloseApplications=no
RestartApplications=no
SetupLogging=yes
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "..\dist_pkg\RealTimeTranslate\RealTimeTranslate.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist_pkg\RealTimeTranslate\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist_pkg\RealTimeTranslate\tesseract\*"; DestDir: "{app}\tesseract"; Flags: ignoreversion recursesubdirs createallsubdirs
; 本地模型较大且作为独立安装包提供，主安装包中排除它（但保留插件代码）。
Source: "..\dist_pkg\RealTimeTranslate\plugins\*"; DestDir: "{app}\plugins"; Excludes: "\local_translator\model\*"; Flags: ignoreversion recursesubdirs createallsubdirs
; [Code] 用来检测/关闭运行中的旧实例（按需提取到临时目录，不安装到程序目录）。
Source: "close_running_app.ps1"; DestDir: "{tmp}"; Flags: dontcopy noencryption

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,RealTimeTranslate}"; Flags: nowait postinstall skipifsilent

[Registry]
; 记录主程序位置供模型安装包/检查使用（HKA 会自动按安装范围写入 HKLM 或 HKCU）。
Root: HKA; Subkey: "Software\RealTimeTranslate"; ValueType: string; ValueName: "InstallDir"; ValueData: "{app}"; Flags: uninsdeletekey

[Code]
#include "close_running_app.iss"

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    if not CloseRunningTranslateApp() then
      Abort;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { 模型由独立安装包安装在同一目录，主程序卸载时一并清理。 }
  if CurUninstallStep = usUninstall then
    DelTree(ExpandConstant('{app}\plugins\local_translator\model'), True, True, True);
end;
