// Shared setup helper: confirm with the user, then close running RealTimeTranslate
// instances (matched by executable path) before installing files.

function CloseRunningTranslateApp(): Boolean;
var
  PowerShell, ScriptPath, Params, MsgText: String;
  ResultCode: Integer;
begin
  Result := True;

  try
    ExtractTemporaryFile('close_running_app.ps1');
  except
    SuppressibleMsgBox('无法准备安装辅助脚本，安装已中止。请手动退出 RealTimeTranslate 后重试。', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;

  PowerShell := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
  ScriptPath := ExpandConstant('{tmp}\close_running_app.ps1');

  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ScriptPath +
            '" -Target "' + ExpandConstant('{app}\RealTimeTranslate.exe') + '" -Mode check';
  if not Exec(PowerShell, Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    SuppressibleMsgBox('无法启动进程检查脚本，安装已中止。请手动退出 RealTimeTranslate 后重试。', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;

  if ResultCode = 0 then
    Exit;

  if ResultCode <> 1 then
  begin
    SuppressibleMsgBox('检查正在运行的程序时出错（错误码 ' + IntToStr(ResultCode) + '）。请手动退出 RealTimeTranslate 后重试安装。', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;

  MsgText := '检测到 RealTimeTranslate 正在运行。' + #13#10 +
             '覆盖安装需要先关闭它，当前未保存的翻译内容会丢失。' + #13#10 + #13#10 +
             '是否关闭并继续安装？';
  if SuppressibleMsgBox(MsgText, mbConfirmation, MB_YESNO, IDYES) <> IDYES then
  begin
    SuppressibleMsgBox('安装已取消。请先退出 RealTimeTranslate，然后重新运行安装程序。', mbInformation, MB_OK, IDOK);
    Result := False;
    Exit;
  end;

  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ScriptPath +
            '" -Target "' + ExpandConstant('{app}\RealTimeTranslate.exe') + '" -Mode kill';
  if not Exec(PowerShell, Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    SuppressibleMsgBox('无法启动关闭程序脚本，安装已中止。请手动退出 RealTimeTranslate 后重试。', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;

  if ResultCode <> 0 then
  begin
    SuppressibleMsgBox('无法关闭正在运行的 RealTimeTranslate（错误码 ' + IntToStr(ResultCode) + '）。请手动退出程序后重试安装。', mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;
end;
