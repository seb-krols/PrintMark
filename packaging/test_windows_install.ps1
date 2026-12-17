# Exercise the installed app and upgrade/uninstall without using the runner's real config.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$originalAppData = $env:APPDATA
# RUNNER_TEMP exists on GitHub runners; a local run uses the user's temp folder.
$scratch = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [System.IO.Path]::GetTempPath() }
$trial = Join-Path $scratch ('BaseMark lab ' + [char]0x00E9 + ' ' + [guid]::NewGuid())
$install = Join-Path $trial 'Installed app'
$env:APPDATA = Join-Path $trial 'User data'
New-Item $trial -ItemType Directory -Force | Out-Null
try {
    $setup = (Get-ChildItem dist/basemark-*-windows-x64-setup.exe | Select-Object -Last 1).FullName
    # Use a disposable stand-in for the old install. The preview must stop
    # before InstallDelete or file copying when pointed at that directory.
    $pilot = Join-Path $trial 'Pilot stand-in'
    $pilotRuntime = Join-Path $pilot '_internal'
    New-Item $pilotRuntime -ItemType Directory -Force | Out-Null
    $pilotExe = Join-Path $pilot 'basemark.exe'
    $pilotMarker = Join-Path $pilotRuntime 'pilot-canary.txt'
    'existing executable' | Set-Content $pilotExe
    'existing runtime' | Set-Content $pilotMarker
    $pilotHashes = (Get-FileHash @($pilotExe, $pilotMarker)).Hash -join ','
    $pilotOptions = @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', "/DIR=`"$pilot`""
    )
    $blocked = Start-Process $setup -ArgumentList $pilotOptions -Wait -PassThru
    if ($blocked.ExitCode -eq 0 -or
        ((Get-FileHash @($pilotExe, $pilotMarker)).Hash -join ',') -ne $pilotHashes -or
        (Test-Path (Join-Path $pilot 'printmark-preview-install.ini'))) {
        throw 'Preview setup did not preserve an occupied pilot folder'
    }

    $options = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', "/DIR=`"$install`"")
    $p = Start-Process $setup -ArgumentList $options -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Installer failed: $($p.ExitCode)" }
    $binary = Join-Path $install 'basemark.exe'
    $config = Join-Path $env:APPDATA 'BaseMark/config.toml'
    New-Item (Split-Path $config -Parent) -ItemType Directory -Force | Out-Null
    'counter_prefix = "T"' | Set-Content $config -Encoding utf8
    $configHash = (Get-FileHash $config).Hash
    $job = Join-Path $trial 'Lab coupon.gcode'
    Copy-Item tests/fixtures/prusaslicer-2.8.1-petg-relative.gcode $job
    & $binary --mode auto $job
    if ($LASTEXITCODE -ne 0) { throw 'Installed executable failed' }
    if (!(Get-Content $job -First 1).StartsWith('; BASEMARK stamp')) { throw 'No stamp produced' }
    # Official MK3S "0.20mm QUALITY @MK3" output, including its M907 start/end G-code.
    $official = Join-Path $trial ('MK3S quality ' + [char]0x2013 + ' PLA.gcode')
    Copy-Item tests/fixtures/prusaslicer-2.8.1-mk3s-quality-pla.gcode $official
    $elapsed = Measure-Command { & $binary --mode auto $official | Out-Host }
    if ($LASTEXITCODE -ne 0) { throw 'Installed executable failed on MK3S output' }
    if (!(Get-Content $official -First 1).StartsWith('; BASEMARK stamp T002')) { throw 'MK3S output not stamped' }
    Write-Host ("Full export of the MK3S coupon took {0:N2} s (target: under 2 s)" -f $elapsed.TotalSeconds)
    $state = Join-Path $env:APPDATA 'BaseMark/counter.json'
    $log = Join-Path $env:APPDATA 'BaseMark/log.csv'
    if ((Get-Content $state -Raw | ConvertFrom-Json).next -ne 3) { throw 'Counter did not advance' }
    $stateHash = (Get-FileHash $state).Hash
    $logHash = (Get-FileHash $log).Hash
    $desktop = Start-Process (Join-Path $install 'basemark-desktop.exe') -PassThru
    Start-Sleep -Seconds 12
    $desktop.Refresh()
    if ($desktop.HasExited) { throw 'Desktop settings launcher exited unexpectedly' }
    $settingsWindow = Get-Process basemark-desktop | Where-Object { $_.MainWindowTitle -like 'BaseMark*Lab settings*' }
    if (!$settingsWindow) { throw 'Desktop did not open its settings window' }
    # End the UI smoke process before testing an upgrade.
    taskkill /PID $desktop.Id /T /F | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not close settings process' }
    $p = Start-Process $setup -ArgumentList $options -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw 'Upgrade failed' }
    $p = Start-Process (Join-Path $install 'unins000.exe') -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
    if ($p.ExitCode -ne 0 -or (Test-Path $binary)) { throw 'Uninstall failed' }
    if ((Get-FileHash $state).Hash -ne $stateHash -or (Get-FileHash $log).Hash -ne $logHash -or (Get-FileHash $config).Hash -ne $configHash) {
        throw 'Upgrade/uninstall altered settings or audit history'
    }
    Write-Host 'Installed executable, desktop launch, upgrade and uninstall verified.'
} finally {
    $env:APPDATA = $originalAppData
}
