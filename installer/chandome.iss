; Build with installer/build-installer.ps1 (Inno Setup 6.5+).
#ifndef AppVersion
  #error AppVersion must be supplied by build-installer.ps1
#endif
#define AppName "چندمه؟"
#define AppExe "Chandome.exe"
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
#define RunValue "Chandome"

[Setup]
AppId={{1B2A7295-C6A1-4EE6-A2DE-92B12AD4A5C3}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Arian13es
AppPublisherURL=https://github.com/arian13es/chandome
AppSupportURL=https://github.com/arian13es/chandome/issues
AppUpdatesURL=https://github.com/arian13es/chandome/releases/latest
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Chandome Windows Installer
VersionInfoProductName=Chandome
VersionInfoCompany=Arian13es
DefaultDirName={localappdata}\Programs\Chandome
DefaultGroupName=Chandome
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
MinVersion=10.0.22000
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#AppName} (Chandome)
UninstallDisplayIcon={app}\{#AppExe}
AppMutex=Local\Chandome.SingleInstance.Mutex,Local\Chandome.SmokeTest.Mutex
SetupMutex=Local\Chandome.Setup.Mutex
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes
UsePreviousTasks=no
WizardStyle=modern dynamic
SetupIconFile=..\resources\icons\chandome.ico
WizardImageFile=assets\wizard.bmp
WizardSmallImageFile=assets\wizard-small.bmp
WizardSmallImageFileDynamicDark=assets\wizard-small-dark.bmp
WizardImageStretch=yes
LicenseFile=..\LICENSE
OutputDir=..\dist\installer
OutputBaseFilename=Chandome-Setup-{#AppVersion}-x64
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "fa"; MessagesFile: "..\build\installer\Farsi.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
fa.ShortcutGroup=میانبرها:
en.ShortcutGroup=Additional shortcuts:
fa.StartupGroup=اجرای خودکار:
en.StartupGroup=Startup:
fa.DesktopTask=ایجاد میانبر در دسکتاپ
fa.StartupTask=فعال کردن اجرای خودکار همراه ویندوز (وضعیت فعال قبلی حفظ می‌شود)
fa.LaunchApp=اجرای چندمه؟ پس از نصب
fa.CloseApp=برای ادامه، چندمه؟ را از منوی کنار ساعت ویندوز ببندید و سپس دوباره تلاش کنید.
fa.StartupPreserve=اگر اجرای خودکار از قبل فعال باشد، در ارتقا حفظ می‌شود. برای غیرفعال کردن آن از تنظیمات خود برنامه استفاده کنید.
en.DesktopTask=Create a desktop shortcut
en.StartupTask=Enable launch at Windows sign-in (keeps existing enabled state)
en.LaunchApp=Launch Chandome after installation
en.CloseApp=Exit Chandome from its system tray menu before continuing.
en.StartupPreserve=Existing enabled startup is preserved on upgrade. To disable it, use the app settings.

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopTask}"; GroupDescription: "{cm:ShortcutGroup}"; Flags: unchecked
Name: "autostart"; Description: "{cm:StartupTask}"; GroupDescription: "{cm:StartupGroup}"; Flags: unchecked

[Files]
Source: "..\dist\Chandome.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\resources\fonts\OFL.txt"; DestDir: "{app}"; DestName: "OFL-Vazirmatn.txt"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Chandome"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{userdesktop}\Chandome"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
; Use the same command and registry value as win_startup.py. Preserve an existing
; enabled startup preference and migrate its path to the installed executable.
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "{#RunValue}"; ValueData: """{app}\{#AppExe}"" --autostart"; Check: ShouldEnableStartup

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchApp}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
function ShouldEnableStartup: Boolean;
var
  Existing: String;
begin
  Result := WizardIsTaskSelected('autostart') or
    (RegQueryStringValue(HKCU, '{#RunKey}', '{#RunValue}', Existing) and
      (Trim(Existing) <> ''));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if CheckForMutexes('Local\Chandome.SingleInstance.Mutex,Local\Chandome.SmokeTest.Mutex') then
    Result := CustomMessage('CloseApp');
end;

procedure InitializeWizard;
begin
  { Keep the existing app's startup preference; do not silently disable it. }
  WizardForm.TasksList.Hint := CustomMessage('StartupPreserve');
  WizardForm.TasksList.ShowHint := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Existing, InstalledCommand: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    InstalledCommand := '"' + ExpandConstant('{app}\{#AppExe}') + '" --autostart';
    if RegQueryStringValue(HKCU, '{#RunKey}', '{#RunValue}', Existing) then
      if CompareText(Trim(Existing), InstalledCommand) = 0 then
        RegDeleteValue(HKCU, '{#RunKey}', '{#RunValue}');
  end;
end;
