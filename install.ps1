# HEPmate installer for Windows (PowerShell).
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.ps1 | iex"
#
# On Windows HEPmate runs inside WSL (the Linux of Windows): the physics programs it drives need Linux compilers.
# This installer checks that WSL has a Linux distribution (Ubuntu), explains how to add it if not, and then runs the
# Linux installer (install.sh) inside it: uv, HEPmate with its own Python, and `hepmate install`, which asks three
# questions, prepares your work folder and puts HEPmate in the Start menu. Run it again to update.
# See docs/windows.md.
#
# Options for experts (environment variables):
#   HEPMATE_VERSION     which version: a release (e.g. 1.0.0), "latest" (the default: the latest release on GitHub)
#                       or "main" (the development version)
#   HEPMATE_SOURCE      where to get HEPmate instead: an archive URL, a git+https URL, or a local folder (a Windows
#                       folder is passed to WSL as /mnt/c/...)
#   HEPMATE_PYTHON      Python version for HEPmate (default 3.12)
#   HEPMATE_ARGS        options for `hepmate install`, e.g. "--yes --for claude"
#   HEPMATE_WSL_DISTRO  the WSL distribution to install into (default: the default one of `wsl`)
#   HEPMATE_NATIVE      1: install HEPmate on Windows itself, without WSL (not supported: the compiled programs
#                       SPheno, micrOMEGAs, MadGraph, Z'-explorer and HiggsTools cannot be built there)
#
# Written on Linux; the CI on Windows runs it on a machine without a Linux distribution (the help shown); the
# installation inside WSL itself has not been run yet. No double quotes inside the command given to bash: Windows
# PowerShell 5.1 does not pass them to native programs correctly.

$script:HEPmateExit = 0
$script:InstallSh = 'https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.sh'
$script:DocsUrl = 'https://github.com/hepmate-lab/hepmate/blob/main/docs/windows.md'

function Show-WslHelp([string]$why) {
    Write-Host ''
    Write-Host $why -ForegroundColor Yellow
    Write-Host ''
    Write-Host 'On Windows HEPmate runs inside WSL (Windows Subsystem for Linux), with Ubuntu. To add it:'
    Write-Host '  1. Open PowerShell as administrator (right click on the Start button -> Terminal (Admin)) and run:'
    Write-Host '         wsl --install' -ForegroundColor Cyan
    Write-Host '  2. Restart the computer. Ubuntu opens by itself and asks for a user name and a password for Linux'
    Write-Host '     (they can be different from those of Windows; remember the password: Linux asks for it to install'
    Write-Host '     packages).'
    Write-Host '  3. Run this installer again (the same line).'
    Write-Host "More: $script:DocsUrl"
    $script:HEPmateExit = 3
}

function ConvertTo-ShQuoted([string]$s) {
    # a single-quoted word for sh: 'it'\''s'
    return "'" + ($s -replace "'", "'\''") + "'"
}

function Install-HEPmateWsl {
    $ErrorActionPreference = 'Stop'
    Write-Host ''
    Write-Host 'HEPmate installer for Windows'
    Write-Host 'HEPmate runs inside WSL (Linux on Windows); this window installs it there.'

    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
        Show-WslHelp 'WSL is not installed on this computer.'
        return
    }
    $env:WSL_UTF8 = '1'                                   # wsl.exe writes UTF-16 otherwise
    $list = @()
    try { $list = @(& wsl.exe --list --quiet 2>$null) } catch { $list = @() }
    $distros = @($list | ForEach-Object { ($_ -replace "`0", '').Trim() } | Where-Object { $_ })
    if ($LASTEXITCODE -ne 0 -or $distros.Count -eq 0) {
        Show-WslHelp 'WSL has no Linux distribution yet.'
        return
    }
    $dargs = @()
    if ($env:HEPMATE_WSL_DISTRO) {
        if ($distros -notcontains $env:HEPMATE_WSL_DISTRO) {
            Show-WslHelp ("WSL has no distribution called '{0}' (it has: {1})." -f $env:HEPMATE_WSL_DISTRO, ($distros -join ', '))
            return
        }
        $dargs = @('-d', $env:HEPMATE_WSL_DISTRO)
        Write-Host ("Linux distribution: {0}" -f $env:HEPMATE_WSL_DISTRO)
    } else {
        Write-Host ("Linux distributions in WSL: {0} (the default one is used)" -f ($distros -join ', '))
    }

    # what to install, as seen from Linux
    $source = $env:HEPMATE_SOURCE
    $script = $null
    if ($source -and (Test-Path -LiteralPath $source)) {
        $win = (Resolve-Path -LiteralPath $source).Path
        $lin = (& wsl.exe @dargs -e wslpath -a -u $win | Select-Object -Last 1)
        if ($LASTEXITCODE -ne 0 -or -not $lin) {
            Write-Host "HEPmate: WSL could not translate the folder $win" -ForegroundColor Red
            $script:HEPmateExit = 1
            return
        }
        $source = $lin.Trim()
        if (Test-Path -LiteralPath (Join-Path $win 'install.sh')) { $script = "$source/install.sh" }
    }
    $envs = @()
    if ($source) { $envs += 'HEPMATE_SOURCE=' + (ConvertTo-ShQuoted $source) }
    if ($env:HEPMATE_VERSION) { $envs += 'HEPMATE_VERSION=' + (ConvertTo-ShQuoted $env:HEPMATE_VERSION) }
    if ($env:HEPMATE_PYTHON) { $envs += 'HEPMATE_PYTHON=' + (ConvertTo-ShQuoted $env:HEPMATE_PYTHON) }
    $args2 = @()
    if ($env:HEPMATE_ARGS) { $args2 = @($env:HEPMATE_ARGS -split '\s+' | Where-Object { $_ } | ForEach-Object { ConvertTo-ShQuoted $_ }) }
    $prefix = if ($envs.Count) { 'export ' + ($envs -join ' ') + '; ' } else { '' }
    if ($script) {
        $cmd = $prefix + 'sh ' + (ConvertTo-ShQuoted $script) + ' ' + ($args2 -join ' ')
    } else {
        $cmd = $prefix + 'command -v curl >/dev/null || { echo HEPmate: curl is missing in Linux, install it with: sudo apt install curl >&2; exit 1; }; ' +
               'curl -LsSf ' + $script:InstallSh + ' | sh -s -- ' + ($args2 -join ' ')
    }

    Write-Host ''
    & wsl.exe @dargs --cd '~' -e bash -lc $cmd
    if ($LASTEXITCODE -ne 0) {
        Write-Host ''
        Write-Host 'HEPmate: the installation inside WSL failed (see the messages above).' -ForegroundColor Red
        $script:HEPmateExit = 1
        return
    }
    Write-Host ''
    Write-Host 'HEPmate is installed inside WSL.' -ForegroundColor Green
    Write-Host '  - If you chose the app: open "HEPmate" from the Start menu or the desktop (it opens in your browser).'
    Write-Host '  - Commands (hepmate ..., Claude Code, Codex): open "Ubuntu" from the Start menu and type them there.'
    Write-Host '  - The physics programs: in Ubuntu, install the compilers once (sudo apt install ...) and run hepmate get.'
    Write-Host "    Details: $script:DocsUrl"
}

# The native installation (no WSL): kept for experts and for the tests; the compiled programs cannot run there.
function Install-HEPmateNative {
    $ErrorActionPreference = 'Stop'

    $Archives = 'https://github.com/hepmate-lab/hepmate/archive/refs'
    $MainSource = "$Archives/heads/main.zip"
    $Version = if ($env:HEPMATE_VERSION) { $env:HEPMATE_VERSION } else { 'latest' }
    $PyVer = if ($env:HEPMATE_PYTHON) { $env:HEPMATE_PYTHON } else { '3.12' }

    Write-Host ''
    Write-Host 'HEPmate installer (native Windows, without WSL: SPheno, micrOMEGAs, MadGraph, Z''-explorer and HiggsTools will not work)'
    Write-Host ''

    # which HEPmate: HEPMATE_SOURCE if given; else a release (the latest one by default) or main (as install.sh)
    if ($env:HEPMATE_SOURCE) {
        $Source = $env:HEPMATE_SOURCE
    } elseif ($Version -eq 'main') {
        $Source = $MainSource
        Write-Host 'Version: main (the development version)'
    } elseif ($Version -eq 'latest') {
        $tag = $null
        try { $tag = (Invoke-RestMethod -UseBasicParsing 'https://api.github.com/repos/hepmate-lab/hepmate/releases/latest').tag_name } catch { }
        if ($tag) {
            $Source = "$Archives/tags/$tag.zip"
            Write-Host "Version: $tag (the latest release)"
        } else {
            $Source = $MainSource
            Write-Host 'Version: main (no release was found on GitHub)'
        }
    } else {
        $tag = 'v' + ($Version -replace '^v', '')
        $Source = "$Archives/tags/$tag.zip"
        Write-Host "Version: $tag"
    }

    if (Test-Path -LiteralPath $Source) {
        $Source = ([System.Uri](Resolve-Path -LiteralPath $Source).Path).AbsoluteUri    # a local folder -> file:///
    }

    # 1. uv
    $uv = $null
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { $uv = $cmd.Source }
    foreach ($c in @((Join-Path $env:USERPROFILE '.local\bin\uv.exe'), (Join-Path $env:USERPROFILE '.cargo\bin\uv.exe'))) {
        if (-not $uv -and (Test-Path -LiteralPath $c)) { $uv = $c }
    }
    if (-not $uv) {
        Write-Host 'Step 1 of 3: installing uv (it installs and updates HEPmate and its Python) ...'
        powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
        foreach ($c in @((Join-Path $env:USERPROFILE '.local\bin\uv.exe'), (Join-Path $env:USERPROFILE '.cargo\bin\uv.exe'))) {
            if (-not $uv -and (Test-Path -LiteralPath $c)) { $uv = $c }
        }
        if (-not $uv) { Write-Host 'HEPmate: uv was installed but not found; open a new PowerShell and run this again' -ForegroundColor Red; $script:HEPmateExit = 1; return }
    } else {
        Write-Host "Step 1 of 3: uv is already installed ($uv)"
    }

    # 2. HEPmate in its own environment (the app's packages, Gradio, are added by 'hepmate install' if the app is chosen)
    Write-Host 'Step 2 of 3: installing HEPmate (this can take a few minutes the first time) ...'
    & $uv tool install --force --reinstall-package hepmate --refresh-package hepmate --python $PyVer "hepmate @ $Source"
    if ($LASTEXITCODE -ne 0) { Write-Host 'HEPmate: the installation of HEPmate failed (see the messages above)' -ForegroundColor Red; $script:HEPmateExit = 1; return }
    & $uv tool update-shell *> $null
    $binDir = (& $uv tool dir --bin).Trim()
    $bin = Join-Path $binDir 'hepmate.exe'
    if (-not (Test-Path -LiteralPath $bin)) { Write-Host "HEPmate: HEPmate was installed but $bin is missing" -ForegroundColor Red; $script:HEPmateExit = 1; return }
    $env:PATH = "$binDir;$env:PATH"                     # this window; new windows get it from update-shell

    # 3. the questions
    Write-Host 'Step 3 of 3: preparing your work folder'
    $extra = @()
    if ($env:HEPMATE_ARGS) { $extra = $env:HEPMATE_ARGS -split '\s+' | Where-Object { $_ } }
    & $bin install @extra
    if ($LASTEXITCODE -ne 0) { $script:HEPmateExit = $LASTEXITCODE }
}

# Everything is inside functions, so that a failure ends the installer and not the PowerShell window
# (when the script is pasted with `irm ... | iex` instead of the recommended line).
if ($env:HEPMATE_NATIVE -eq '1') { Install-HEPmateNative } else { Install-HEPmateWsl }
if ($PSCommandPath -and $script:HEPmateExit) { exit $script:HEPmateExit }     # run as a file (-File): a return code
