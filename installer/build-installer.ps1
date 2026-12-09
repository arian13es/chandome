[CmdletBinding()]
param(
    [string]$PythonExe,
    [string]$IsccPath,
    [string]$FarsiPath,
    [string]$ExePath,
    [switch]$SkipDependencyInstall
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $versionFile = Join-Path $root 'src\chandome\__init__.py'
    $versionText = Get-Content -LiteralPath $versionFile -Raw
    if ($versionText -notmatch '(?m)^__version__\s*=\s*"(\d+\.\d+\.\d+(?:\.\d+)?)"') {
        throw 'Cannot read a numeric application version from __init__.py.'
    }
    $version = $Matches[1]
    $projectText = Get-Content -LiteralPath (Join-Path $root 'pyproject.toml') -Raw
    if ($projectText -notmatch ('(?m)^version\s*=\s*"' + [regex]::Escape($version) + '"\s*$')) {
        throw 'Version in pyproject.toml does not match __init__.py.'
    }

    if (-not $IsccPath) {
        $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
        if ($compiler) { $IsccPath = $compiler.Source }
        if (-not $IsccPath) {
            $locations = @(
                "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
                "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
                "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
            )
            $IsccPath = $locations | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
        }
    }
    if (-not $IsccPath -or -not (Test-Path -LiteralPath $IsccPath -PathType Leaf)) {
        throw 'Install Inno Setup 6.5+ from https://jrsoftware.org/isdl.php or pass -IsccPath.'
    }
    $IsccPath = (Resolve-Path -LiteralPath $IsccPath).Path
    # Query the compiler engine, not PE version resources (which may be zero).
    # ISCC 6.x prints its engine version during compilation. /O- disables output.
    $probe = Join-Path ([System.IO.Path]::GetTempPath()) ("chandome-iscc-" + [guid]::NewGuid().ToString('N') + '.iss')
    try {
        @'
[Setup]
AppName=Chandome compiler probe
AppVersion=1.0
DefaultDirName={localappdata}\ChandomeCompilerProbe
PrivilegesRequired=lowest
Output=no
'@ | Set-Content -LiteralPath $probe -Encoding ASCII
        $previousErrorPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            $probeOutput = & $IsccPath '/O-' $probe 2>&1
            $probeExitCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previousErrorPreference
        }
        $probeText = $probeOutput | Out-String
        if ($probeExitCode -ne 0) {
            throw "Inno Setup compiler probe failed (exit $probeExitCode):`n$probeText"
        }
        if ($probeText -notmatch '(?im)^\s*Compiler engine version:\s*[^\r\n]*?\b(\d+\.\d+(?:\.\d+){0,2})\b') {
            throw "Cannot determine the Inno Setup compiler engine version:`n$probeText"
        }
        $compilerVersion = [version]$Matches[1]
        if ($compilerVersion -lt [version]'6.5') {
            throw "Inno Setup 6.5 or later is required (detected $compilerVersion)."
        }
        Write-Host "Inno Setup compiler engine: $compilerVersion"
    } finally {
        Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
    }

    $buildDir = Join-Path $root 'build\installer'
    $distDir = Join-Path $root 'dist'
    New-Item -ItemType Directory -Force -Path $buildDir, $distDir | Out-Null
    $language = Join-Path $buildDir 'Farsi.isl'
    if ($FarsiPath) {
        $sourceLanguage = (Resolve-Path -LiteralPath $FarsiPath).Path
        if ($sourceLanguage -ne $language) { Copy-Item -LiteralPath $sourceLanguage -Destination $language -Force }
    } elseif (-not (Test-Path -LiteralPath $language -PathType Leaf)) {
        # Upstream community translation, pinned to an Inno Setup release.
        $languageUrl = 'https://raw.githubusercontent.com/jrsoftware/issrc/is-6_5_4/Files/Languages/Unofficial/Farsi.isl'
        Write-Host 'Downloading the Persian language file from the Inno Setup repository...'
        $tempLanguage = "$language.download"
        $expectedFarsiSha256 = '6769525393ab8e7e19999ec5eeec961e70cc22bb160a14c049748676757d4acb'
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $languageUrl -OutFile $tempLanguage
            $dlHash = (Get-FileHash -LiteralPath $tempLanguage -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($dlHash -ne $expectedFarsiSha256) {
                throw "Farsi.isl SHA256 mismatch: expected $expectedFarsiSha256, got $dlHash"
            }
            Move-Item -LiteralPath $tempLanguage -Destination $language -Force
        } catch {
            Remove-Item -LiteralPath $tempLanguage -ErrorAction SilentlyContinue
            throw "Cannot download verified Farsi.isl ($($_.Exception.Message)). Download it manually and pass -FarsiPath."
        }
    }
    $languageText = Get-Content -LiteralPath $language -Raw
    if ($languageText -notmatch '(?im)^RightToLeft\s*=\s*yes\s*$' -or $languageText -notmatch '(?im)^LanguageID\s*=\s*\$0429\s*$') {
        throw 'Farsi.isl is not a valid right-to-left Persian translation.'
    }

    $payload = Join-Path $distDir 'Chandome.exe'
    if ($ExePath) {
        $existingExe = (Resolve-Path -LiteralPath $ExePath).Path
        if ($existingExe -ne $payload) { Copy-Item -LiteralPath $existingExe -Destination $payload -Force }
        Write-Warning "Using supplied EXE. Verify that it belongs to Chandome $version; its version cannot be inferred reliably."
    } else {
        if (-not $PythonExe) {
            $existingPython = Join-Path $root '.venv\Scripts\python.exe'
            if (Test-Path -LiteralPath $existingPython -PathType Leaf) {
                $PythonExe = $existingPython
            } else {
                $venv = Join-Path $buildDir 'venv'
                $PythonExe = Join-Path $venv 'Scripts\python.exe'
                if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
                    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
                    if (-not $launcher) { throw 'Install 64-bit Python 3.12+ or pass -PythonExe.' }
                    & $launcher.Source -3 -m venv $venv
                    if ($LASTEXITCODE -ne 0) { throw 'Could not create the build environment.' }
                }
            }
        }
        $PythonExe = (Resolve-Path -LiteralPath $PythonExe).Path
        & $PythonExe -c "import sys,platform; sys.exit(0 if sys.version_info >= (3,12) and platform.machine().lower() in ('amd64','x86_64') and sys.maxsize > 2**32 else 1)"
        if ($LASTEXITCODE -ne 0) { throw 'Use an x64 Python 3.12 or later interpreter.' }
        if (-not $SkipDependencyInstall) {
            # Install declared runtime dependencies without installing the project itself.
            # The existing PyInstaller spec already resolves imports through src/.
            # This also works independently of the packaging metadata PR.
            & $PythonExe -c "import sys,tomllib,subprocess; from pathlib import Path; p=tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']; d=[x for x in p['optional-dependencies']['dev'] if x.lower().startswith('pyinstaller')]; subprocess.check_call([sys.executable,'-m','pip','install',*p['dependencies'],*d])"
            if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
        }
        Write-Host 'Building Chandome.exe from the existing PyInstaller specification...'
        & $PythonExe -m PyInstaller --noconfirm --clean --distpath $distDir --workpath (Join-Path $buildDir 'pyinstaller') (Join-Path $root 'chandome.spec')
        if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
    }

    if (-not (Test-Path -LiteralPath $payload -PathType Leaf)) { throw 'dist\Chandome.exe was not created.' }
    # Check the PE machine field: do not label a 32-bit/ARM binary as x64.
    $stream = [System.IO.File]::OpenRead($payload)
    try {
        $reader = New-Object System.IO.BinaryReader($stream)
        if ($stream.Length -lt 64 -or $reader.ReadUInt16() -ne 0x5A4D) { throw 'Payload is not a Windows EXE.' }
        $stream.Position = 0x3c
        $offset = $reader.ReadInt32()
        if ($offset -lt 0 -or $offset -gt ($stream.Length - 6)) { throw 'Invalid PE header.' }
        $stream.Position = $offset
        if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) { throw 'Payload must be an x64 Windows EXE.' }
    } finally { $stream.Dispose() }

    $setup = Join-Path $distDir "installer\Chandome-Setup-$version-x64.exe"
    if (Test-Path -LiteralPath $setup) { Remove-Item -LiteralPath $setup -Force }
    Write-Host 'Compiling the installer...'
    & $IsccPath "/DAppVersion=$version" (Join-Path $PSScriptRoot 'chandome.iss')
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $setup -PathType Leaf)) { throw 'Inno Setup compilation failed.' }
    Write-Host "Installer: $setup" -ForegroundColor Green
    Get-FileHash -LiteralPath $setup -Algorithm SHA256
} finally {
    Pop-Location
}
