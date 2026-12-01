; Instalador de Windows (Inno Setup 6). Se instala solo para tu usuario: no pide permisos de administrador.
;   iscc /DVer=1.1.0 instalador\paperdesk.iss      (antes: python instalador\construir.py)
#ifndef Ver
  #define Ver "0.0.0"
#endif

[Setup]
AppId={{7C0B6C53-5C0E-4B6B-9D0E-2F6C1B8E4A11}
AppName=Paper Desk
AppVersion={#Ver}
AppPublisher=Paper Desk (código abierto, licencia MIT)
AppPublisherURL=https://github.com/xnullxx/paper-desk
DefaultDirName={localappdata}\Programs\Paper Desk
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build
OutputBaseFilename=PaperDesk-Setup-{#Ver}
SetupIconFile=..\build\PaperDesk\paperdesk.ico
UninstallDisplayIcon={app}\paperdesk.ico
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
es.Stop=Cerrar Paper Desk
en.Stop=Close Paper Desk
es.Auto=Arrancar Paper Desk al encender el ordenador
en.Auto=Start Paper Desk when the computer starts
es.Open=Abrir Paper Desk
en.Open=Open Paper Desk
es.Busy=Paper Desk tiene operaciones abiertas: con el programa cerrado nadie vigila sus stops. Ciérralas antes y vuelve a probar.
en.Busy=Paper Desk has open trades: with the program closed nobody watches their stops. Close them first and try again.
es.Keep=¿Borrar también tus datos (operaciones, bots, ajustes y claves)?%n%nSi eliges No, se quedan en %1 por si lo vuelves a instalar.
en.Keep=Also delete your data (trades, bots, settings and keys)?%n%nIf you choose No, they stay in %1 in case you install it again.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:Auto}"; Flags: unchecked

[Files]
Source: "..\build\PaperDesk\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\build\PaperDesk\.env.example"; DestDir: "{app}"; DestName: ".env"; Flags: onlyifdoesntexist uninsneveruninstall

; al instalar encima de otra versión no quedan archivos viejos (tus datos y tu .env no se tocan)
[InstallDelete]
Type: filesandordirs; Name: "{app}\qqqbots"
Type: filesandordirs; Name: "{app}\comunidad"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\versiones"

[Icons]
Name: "{userprograms}\Paper Desk\Paper Desk"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m qqqbots app"; WorkingDir: "{app}"; IconFilename: "{app}\paperdesk.ico"
Name: "{userprograms}\Paper Desk\{cm:Stop}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m qqqbots stop"; WorkingDir: "{app}"; IconFilename: "{app}\paperdesk.ico"
Name: "{userdesktop}\Paper Desk"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m qqqbots app"; WorkingDir: "{app}"; IconFilename: "{app}\paperdesk.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-m qqqbots autostart on"; WorkingDir: "{app}"; Flags: runhidden; Tasks: autostart
Filename: "{app}\python\pythonw.exe"; Parameters: "-m qqqbots app"; WorkingDir: "{app}"; Description: "{cm:Open}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: "-m qqqbots autostart off"; WorkingDir: "{app}"; Flags: runhidden; RunOnceId: "autostart"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\qqqbots"
Type: filesandordirs; Name: "{app}\comunidad"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\versiones"

[Code]
// Cierra el programa si está en marcha. False si tiene operaciones abiertas (y no se toca nada).
function StopProgram(Dir: String): Boolean;
var Code: Integer;
begin
  Result := True;
  if FileExists(Dir + '\python\python.exe') then
    if Exec(Dir + '\python\python.exe', '-m qqqbots stop', Dir, SW_HIDE, ewWaitUntilTerminated, Code) then
    begin
      Result := Code <> 2;
      if Code = 0 then Sleep(6000);
    end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not StopProgram(ExpandConstant('{app}')) then Result := CustomMessage('Busy');
end;

function InitializeUninstall(): Boolean;
begin
  Result := StopProgram(ExpandConstant('{app}'));
  if not Result then MsgBox(CustomMessage('Busy'), mbError, MB_OK);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Dir: String;
begin
  Dir := ExpandConstant('{app}');
  if (Step = usPostUninstall) and (not UninstallSilent) and DirExists(Dir + '\qqqbots_data') then
    if MsgBox(FmtMessage(CustomMessage('Keep'), [Dir]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(Dir + '\qqqbots_data', True, True, True);
      DelTree(Dir + '\privado', True, True, True);
      DeleteFile(Dir + '\.env');
      RemoveDir(Dir);
    end;
end;