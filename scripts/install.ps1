# Windows bootstrap. Keep the PowerShell terminal attached for clash setup prompts.
$ErrorActionPreference = 'Stop'

function Show-Usage {
    @'
Usage: .\install.ps1 [--dry-run] [--no-start] [-i|-I] [--url-env NAME]
                     [--proxy-auth-env NAME] [--subconverter-url-env NAME]
                     [--home PATH|--home-env NAME]

Installs uv, managed Python, and chatclash==0.1.11 in a dedicated ChatArch venv,
then runs that venv's clash setup. Windows only. Download, then execute this
script in a PowerShell terminal to preserve interactive secret input.
'@ | Write-Output
}

$setupArgs = [System.Collections.Generic.List[string]]::new()
$dryRun = $false
for ($i = 0; $i -lt $args.Count; $i++) {
    $arg = [string]$args[$i]
    if ($arg -eq '--help' -or $arg -eq '-h') { Show-Usage; exit 0 }
    if ($arg -eq '--dry-run') { $dryRun = $true; continue }
    if ($arg -in @('--no-start', '-i', '-I')) {
        $setupArgs.Add($arg)
        continue
    }
    if ($arg -notin @('--url-env', '--proxy-auth-env', '--subconverter-url-env', '--home', '--home-env')) {
        [Console]::Error.WriteLine("unknown option: $arg")
        exit 2
    }
    if ($i + 1 -ge $args.Count -or [string]$args[$i + 1] -like '-*') {
        [Console]::Error.WriteLine("missing value for $arg"); exit 2
    }
    $setupArgs.Add($arg)
    $i++
    $setupArgs.Add([string]$args[$i])
}

if (-not $IsWindows -and $PSVersionTable.PSEdition -eq 'Core') {
    [Console]::Error.WriteLine('ChatClash PowerShell bootstrap supports Windows only.')
    exit 1
}
$archHome = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }
if (-not [IO.Path]::IsPathRooted($archHome)) {
    [Console]::Error.WriteLine('CHATARCH_HOME must be an absolute path.')
    exit 2
}
$uv = Join-Path $archHome 'bin\uv.exe'
$venv = Join-Path $archHome 'venvs\chatclash'
$python = Join-Path $venv 'Scripts\python.exe'
$cli = Join-Path $venv 'Scripts\clash.exe'

if ($dryRun) {
    Write-Output "ChatArch home: $archHome"
    Write-Output "Plan: install uv in $archHome\bin if missing; install managed Python 3.12 in $archHome\python."
    Write-Output "Plan: create $venv if missing; install chatclash==0.1.11; run $cli setup."
    $runtimeAction = if ($setupArgs.Contains('--no-start')) { 'leave runtime stopped' } else { 'start runtime' }
    Write-Output "Setup plan: show effective ChatEnv values; initialize only missing local config; install missing Mihomo; refresh and validate subscription; $runtimeAction."
    Write-Output 'Dry run only: no downloads, writes, or runtime processes.'
    exit 0
}

foreach ($dir in @((Join-Path $archHome 'bin'), (Join-Path $archHome 'cache'), (Join-Path $archHome 'cache\tmp'), (Join-Path $archHome 'venvs'), (Join-Path $archHome 'python'))) {
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
}
$env:TEMP = Join-Path $archHome 'cache\tmp'
$env:TMP = $env:TEMP
if (-not (Test-Path -LiteralPath $uv -PathType Leaf)) {
    if (Test-Path -LiteralPath $uv) {
        [Console]::Error.WriteLine("Existing uv path was not changed: $uv")
        exit 1
    }
    $installer = Join-Path $archHome ("cache\uv-installer-" + [guid]::NewGuid().ToString('N') + '.ps1')
    try {
        Invoke-WebRequest -Uri 'https://astral.sh/uv/install.ps1' -OutFile $installer -UseBasicParsing
        $env:UV_UNMANAGED_INSTALL = Join-Path $archHome 'bin'
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installer
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    finally {
        Remove-Item -LiteralPath $installer -ErrorAction SilentlyContinue
    }
}

$env:UV_PYTHON_INSTALL_DIR = Join-Path $archHome 'python'
$env:UV_CACHE_DIR = Join-Path $archHome 'cache\uv'
& $uv python install 3.12
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    if (Test-Path -LiteralPath $venv) {
        [Console]::Error.WriteLine("Existing incomplete venv was not changed: $venv")
        exit 1
    }
    & $uv venv --python 3.12 $venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $uv pip install --python $python 'chatclash==0.1.11'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $uv pip check --python $python
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (-not (Test-Path -LiteralPath $cli -PathType Leaf)) {
    [Console]::Error.WriteLine("Installed clash launcher is missing: $cli")
    exit 1
}
Write-Output "Launcher: $cli"
Write-Output "PATH is unchanged. Run later: & `"$cli`" status -I"
$env:CHATARCH_HOME = $archHome
& $cli setup @setupArgs
exit $LASTEXITCODE
