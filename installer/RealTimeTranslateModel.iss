; RealTimeTranslate 本地翻译模型安装包（可选组件）
; 需要 Inno Setup 6.7+（ISCC.exe）。
;
; 把 NLLB 模型安装到已安装的 RealTimeTranslate 的 plugins\local_translator\model。
; 与主安装包共用 AppId：Inno Setup 会自动沿用主程序上次的安装范围（当前用户/所有用户）
; 和安装目录（UsePreviousPrivileges / UsePreviousAppDir）；本安装包不创建自己的卸载项，
; 卸载主程序时会由其卸载脚本清理模型目录。

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define MainAppName "RealTimeTranslate"
#define ModelAppName "RealTimeTranslate 本地翻译模型"
#define AppId "{{6FEED2ED-53FF-4778-9EF5-DE026275A4A1}"
#define AppPublisher "RealTimeTranslate"
#define AppURL "https://github.com/xin2363905518/translate"

[Setup]
AppId={#AppId}
AppName={#ModelAppName}
AppVersion={#AppVersion}
AppVerName={#ModelAppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
DefaultDirName={autopf}\{#MainAppName}
DisableDirPage=yes
DirExistsWarning=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
UsePreviousAppDir=yes
UsePreviousPrivileges=yes
Uninstallable=no
CreateUninstallRegKey=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist_installer
OutputBaseFilename={#MainAppName}-Model-Setup-{#AppVersion}-x64
SetupIconFile=..\img\app.ico
Compression=lzma2/max
LZMANumBlockThreads=4
SolidCompression=no
WizardStyle=modern
CloseApplications=no
RestartApplications=no
SetupLogging=yes
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName={#MainAppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoDescription={#MainAppName} Local Model Setup

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Files]
Source: "..\plugins\local_translator\model\*"; DestDir: "{app}\plugins\local_translator\model"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "close_running_app.ps1"; DestDir: "{tmp}"; Flags: dontcopy noencryption

[Code]
#include "close_running_app.iss"

function MainAppInstalled(): Boolean;
var
  Dir: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM64, 'Software\RealTimeTranslate', 'InstallDir', Dir) then
    Result := FileExists(AddBackslash(Dir) + '{#MainAppName}.exe');
  if (not Result) and RegQueryStringValue(HKCU64, 'Software\RealTimeTranslate', 'InstallDir', Dir) then
    Result := FileExists(AddBackslash(Dir) + '{#MainAppName}.exe');
end;

function InitializeSetup(): Boolean;
begin
  Result := MainAppInstalled();
  if not Result then
  begin
    SuppressibleMsgBox('未检测到 RealTimeTranslate 主程序。' + #13#10 + #13#10 +
           '请先安装主程序安装包，再运行本地翻译模型安装包。', mbError, MB_OK, IDOK);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    if not FileExists(ExpandConstant('{app}\{#MainAppName}.exe')) then
    begin
      SuppressibleMsgBox('目标目录中未找到 RealTimeTranslate 主程序。' + #13#10 + #13#10 +
             '请先安装主程序，或重新运行主程序安装包修复安装。', mbError, MB_OK, IDOK);
      Abort;
    end;
    if not CloseRunningTranslateApp() then
      Abort;
  end;
end;
