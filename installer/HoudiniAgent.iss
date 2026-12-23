; ============================================================
; Houdini Agent — Inno Setup installer script
; 用 build_installer.ps1 构建（先 PyInstaller，再 ISCC 编译本脚本）
; 需要 Inno Setup 6：https://jrsoftware.org/isdl.php
; 产物：dist_installer\HoudiniAgent-Setup-<版本>.exe（单个安装程序）
; ============================================================

#define AppName "Houdini Agent"
#define AppPublisher "Houdini Agent"
#define AppURL "https://houdini-agent.com"
#define AppExe "Houdini Agent.exe"
; PyInstaller one-folder 输出（相对本 .iss，在 installer\ 下）
#define SrcDir "..\dist\Houdini Agent"
; 从仓库根的 VERSION 读取版本号
#define AppVersion Trim(FileRead(FileOpen("..\VERSION")))

[Setup]
AppId={{B7E4B9C2-3A6D-4F18-9C2E-1D5A7F0E9C44}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
; 写入安装包 exe 的 Windows 版本信息（资源管理器「文件版本/产品版本」列）
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppName} Setup
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
; 默认安装到当前用户目录（%LOCALAPPDATA%\Programs\Houdini Agent）：免管理员权限、免 UAC，
; 支持 Claude 桌面版式后台静默更新；已有旧版装在 Program Files 的用户仍会沿用原目录平滑覆盖。
PrivilegesRequired=lowest
; 勾选「加入 PATH」时通知系统环境变量已变，新开的终端立刻能用 hagent
ChangesEnvironment=yes
; 装完通知资源管理器刷新图标缓存：同一路径的 exe 换了图标（覆盖安装 / 应用内更新）时，任务栏和快捷方式才会显示新图标
ChangesAssociations=yes
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousAppDir=yes
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=no
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=..\dist_installer
OutputBaseFilename=HoudiniAgent-Setup-{#AppVersion}
SetupIconFile=..\assets\houdini-agent.ico
Compression=lzma2/max
SolidCompression=yes
; 多线程 LZMA2（压缩在独立进程里按块并行），体积几乎不变、编译快数倍
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=8
WizardStyle=modern
ShowLanguageDialog=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 应用内更新：若旧进程仍占用文件则请求关闭；装完按需重启
CloseApplications=yes
RestartApplications=no

[Languages]
; 向导语言跟随 Windows 界面语言（中文系统显示中文），不弹选择框。
; ChineseSimplified.isl 来自 Inno Setup 官方仓库（jrsoftware/issrc，is-6_5_4 的 Files/Languages/Unofficial），随仓库提交，构建机不用另装
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinese"; MessagesFile: "Languages\ChineseSimplified.isl"

[CustomMessages]
english.AddToPath=Add the hagent command-line tool to PATH
chinese.AddToPath=把命令行工具 hagent 加入 PATH
english.CommandLine=Command line:
chinese.CommandLine=命令行：

[Tasks]
; 桌面快捷方式：向导里显示复选框，默认勾选；用户可取消
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
; 命令行版 hagent.exe 与主程序同目录：加入当前用户的 PATH 后，任意终端里直接输入 hagent
Name: "addtopath"; Description: "{cm:AddToPath}"; GroupDescription: "{cm:CommandLine}"

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}";   Tasks: addtopath; Check: NeedsAddPath(ExpandConstant('{app}'))

[Files]
; 应用代码放在最后压缩：固实压缩里，前面的依赖没变，压出来的数据就逐字节相同，上传时只传后面变了的一段
#define OwnCode "\_internal\houdini_agent,\_internal\bridge_payload,\_internal\shared,\_internal\docs,\_internal\VERSION,\_internal\RUNTIME_HASH"
Source: "{#SrcDir}\*"; DestDir: "{app}"; Excludes: "{#OwnCode}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#SrcDir}\_internal\houdini_agent\*"; DestDir: "{app}\_internal\houdini_agent"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#SrcDir}\_internal\bridge_payload\*"; DestDir: "{app}\_internal\bridge_payload"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#SrcDir}\_internal\shared\*"; DestDir: "{app}\_internal\shared"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#SrcDir}\_internal\docs\*"; DestDir: "{app}\_internal\docs"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#SrcDir}\_internal\VERSION"; DestDir: "{app}\_internal"; Flags: ignoreversion
Source: "{#SrcDir}\_internal\RUNTIME_HASH"; DestDir: "{app}\_internal"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; 安装结束后启动：交互安装显示复选框（默认勾选）；静默安装（立即重启更新）也会执行；
; 若由“退出时静默更新”传入 /NORELAUNCH=1，则装完不重开窗口，等用户下次打开即是新版。
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall; Check: ShouldRelaunch

[UninstallDelete]
; 自动更新留在安装目录里的暂存 / 备份，以及运行时生成的文件（__pycache__ 等）。用户数据在 %LOCALAPPDATA%\HoudiniAgent，不受影响。
Type: filesandordirs; Name: "{app}\_update_staged"
Type: filesandordirs; Name: "{app}\_update_bak"
Type: filesandordirs; Name: "{app}\_update_new"
Type: filesandordirs; Name: "{app}\_internal"

[Code]
function ShouldRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:NORELAUNCH|0}') <> '1';
end;

function OpenProcess(Access: DWORD; Inherit: BOOL; Pid: DWORD): THandle; external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(H: THandle; Ms: DWORD): DWORD; external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(H: THandle): BOOL; external 'CloseHandle@kernel32.dll stdcall';
function CreateFile(Name: string; Access, Share: DWORD; Sec: Cardinal; Disposition, Flags: DWORD; Template: THandle): THandle;
  external 'CreateFileW@kernel32.dll stdcall';

{ 目录里第一个不能写的文件，格式「错误码: 路径」（32 被占用，5 没权限）；没有返回空串。 }
function FirstLocked(Dir: string): string;
var
  R: TFindRec;
  H: THandle;
begin
  Result := '';
  if not FindFirst(AddBackslash(Dir) + '*', R) then
    exit;
  try
    repeat
      if (R.Name = '.') or (R.Name = '..') then
        continue;
      if R.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
        Result := FirstLocked(AddBackslash(Dir) + R.Name)
      else if R.Attributes and FILE_ATTRIBUTE_READONLY = 0 then
      begin
        H := CreateFile(AddBackslash(Dir) + R.Name, $C0000000, 7, 0, 3, 0, 0);
        if H = THandle(-1) then
          Result := IntToStr(DLLGetLastError) + ': ' + AddBackslash(Dir) + R.Name
        else
          CloseHandle(H);
      end;
    until (Result <> '') or not FindNext(R);
  finally
    FindClose(R);
  end;
end;

{ 应用内更新（带 /WAITPID）：等应用退出，再确认每个文件都能写。有不能写的就一个文件都不动直接退出，
  把错误码和文件名写进日志（HA_BLOCKED），更新脚本据此告诉用户是哪个文件、为什么。 }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Pid: Integer;
  H: THandle;
  I: Integer;
  Busy: string;
begin
  Result := '';
  Pid := StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0);
  if Pid = 0 then
    exit;
  H := OpenProcess($00100000, False, Pid);
  if H <> 0 then
  begin
    WaitForSingleObject(H, 120000);
    CloseHandle(H);
  end;
  for I := 1 to 20 do
  begin
    Busy := FirstLocked(ExpandConstant('{app}'));
    if Busy = '' then
      exit;
    Sleep(500);
  end;
  Log('HA_BLOCKED ' + Busy);
  Result := Busy;
end;

function NeedsAddPath(Dir: string): Boolean;
var
  Paths: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Paths) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';') = 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Paths, Dir: string;
  P: Integer;
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Paths) then
    exit;
  Dir := ExpandConstant('{app}');
  P := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';');
  if P = 0 then
    exit;
  { P 是目录在原串里的起点：前面有分号就连分号一起删，排在最前就连后面的分号一起删 }
  if P > 1 then
    Delete(Paths, P - 1, Length(Dir) + 1)
  else
    Delete(Paths, 1, Length(Dir) + 1);
  RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Paths);
end;
