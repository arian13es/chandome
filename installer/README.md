# Chandome Windows installer

A per-user installer for the existing standalone Windows x64 executable. It uses the official application icon, branded wizard artwork, modern light/dark styling and a Persian RTL or English interface. The portable executable remains available separately.

## Build from source (Windows 11 x64)

Install [Inno Setup 6.5 or later](https://jrsoftware.org/isdl.php) and x64 Python 3.12+. From the repository root in PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\installer\build-installer.ps1
```

The script uses `.venv` if available, otherwise creates an isolated build environment in `build/installer/venv`. It installs the runtime dependencies and PyInstaller declared in `pyproject.toml`, then builds with the existing `chandome.spec`. It does not install the package in editable mode, so it is independent of the license-classifier fix.

To reuse a working environment without reinstalling its dependencies:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\installer\build-installer.ps1 -PythonExe .\.venv\Scripts\python.exe -SkipDependencyInstall
```

To package an already built **matching-version** x64 executable instead (no Python needed):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\installer\build-installer.ps1 -ExePath "C:\path\to\Chandome.exe"
```

If Inno Setup is installed in a nonstandard folder, pass `-IsccPath "C:\path\to\ISCC.exe"`. The Persian community translation (Peyman Mohammadi) is fetched once from the [Inno Setup 6.5.4 source tree](https://github.com/jrsoftware/issrc/blob/is-6_5_4/Files/Languages/Unofficial/Farsi.isl). For a build without access to GitHub, download that file separately and pass `-FarsiPath "C:\path\to\Farsi.isl"`. The translation is used only at build time; installation requires no internet or Python.

Output: `dist/installer/Chandome-Setup-<version>-x64.exe`. The script reads the version from the application and checks it against `pyproject.toml`. A SHA-256 hash is printed after compilation.

## Installation behavior

- Windows 11, x64-compatible systems; no administrator privileges required.
- Default destination: `%LOCALAPPDATA%\Programs\Chandome` (customizable).
- Start Menu shortcut, optional desktop shortcut, optional launch at sign-in and launch after setup.
- Startup uses the same HKCU Run value and `--autostart` argument as the application. An already-enabled preference is preserved and its command updated on upgrade. Disable startup in the application's settings if desired.
- The stable AppId lets Inno Setup recognize earlier installer-based installations. Keep the AppId unchanged in future versions. A standalone portable executable is not automatically removed.
- Close any running Chandome instance via the tray menu before install/upgrade/uninstall. The installer uses the existing application mutex rather than force-killing the app.
- Standard Windows Apps uninstall entry. Uninstall removes installed files and shortcuts and removes the startup entry only if it points to this installation. It deliberately preserves cache and user preferences in `%LOCALAPPDATA%\Chandome`.
- The installer is unsigned unless the maintainer signs it separately. SmartScreen may show a warning. No changes are made to Windows security settings.

## Windows acceptance checklist (required before publishing)

1. Compile from a fresh clone and confirm the output EXE exists. Test in a clean Windows 11 x64 VM without Python installed.
2. Install as a standard user, choosing Persian; verify RTL layout, license page, destination selector, tasks, progress and finish. Repeat in English and in light/dark Windows modes.
3. Install to the default path and a path with spaces. Verify Start Menu, optional desktop shortcut, program launch, fonts, tray icon, calendar and converter.
4. Check startup in the app and registry; restart/sign out and confirm silent startup. Repeat with startup disabled and enabled. Upgrade with startup already enabled and verify it remains enabled with the installed path.
5. Try upgrade/uninstall while Chandome is running: confirm the installer asks the user to close it and does not kill it. Then close it and continue.
6. Reinstall over the same AppId and test upgrade with a higher app version. Confirm settings/cache are unchanged and only one installed-app entry appears.
7. Uninstall via Windows Settings. Verify installed executable, shortcuts and matching startup entry are removed. Check that the cache/settings remain and an unrelated portable executable is untouched.
8. Check the actual installer in a clean VM before attaching it to a release. This source package has not been compiled or run under Windows in the authoring environment.

## Scope

The installer is independent of other bug-fix branches. No application Python sources, version numbers or existing build specification are changed. This contribution does not publish releases or add a CI workflow; after local validation, maintainers can integrate the build command into their release process.
