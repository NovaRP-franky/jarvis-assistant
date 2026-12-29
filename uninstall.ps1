param([switch]$Yes, [switch]$Relaunched)

$ErrorActionPreference = 'Continue'
$dest = Join-Path $env:USERPROFILE 'Jarvis'

# Re-run from a temp copy so this script can delete its own folder.
if (-not $Relaunched) {
    $tmp = Join-Path $env:TEMP 'jarvis_uninstall.ps1'
    Copy-Item $PSCommandPath $tmp -Force
    $args2 = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $tmp, '-Relaunched')
    if ($Yes) { $args2 += '-Yes' }
    & powershell @args2
    exit $LASTEXITCODE
}

function Ask($q) {
    if ($Yes) { return $false }
    return (Read-Host "$q (y/n)") -match '^[yY]'
}

Write-Host "`nThis will remove Jarvis from this PC." -ForegroundColor Cyan
if (-not $Yes -and -not (Ask 'Continue?')) { Write-Host 'Cancelled.'; exit 0 }

Write-Host 'Stopping Jarvis...'
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'jarvis(_ui)?\.py' } |
    ForEach-Object { Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }
Start-Sleep 1

Write-Host 'Removing shortcuts...'
$places = @(
    [Environment]::GetFolderPath('Desktop'),
    [Environment]::GetFolderPath('Startup'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) ''),
    (Join-Path $env:USERPROFILE 'Desktop'),
    (Join-Path $env:USERPROFILE 'OneDrive\Desktop')
) | Select-Object -Unique
foreach ($p in $places) {
    foreach ($n in 'Jarvis.lnk', 'Uninstall Jarvis.lnk') {
        $f = Join-Path $p $n
        if (Test-Path $f) { Remove-Item $f -Force; Write-Host "  removed $f" }
    }
}

Write-Host 'Deleting Jarvis files...'
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force -ErrorAction SilentlyContinue }
Remove-Item (Join-Path $env:TEMP 'jarvis_tts.mp3') -Force -ErrorAction SilentlyContinue

$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) {
    $c = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path $c) { $ollama = $c }
}
if ($ollama -and (Ask 'Also delete the downloaded AI model (llama3.2, about 2 GB)?')) {
    & $ollama rm llama3.2 2>&1 | Out-Null
    Write-Host '  model removed.'
}
if ($ollama -and (Ask 'Also uninstall Ollama itself? (only if nothing else uses it)')) {
    winget uninstall -e --id Ollama.Ollama 2>&1 | Out-Null
    Write-Host '  Ollama removed.'
}

Write-Host "`nJarvis has been uninstalled." -ForegroundColor Green
Write-Host '(Python was left installed because other programs may use it.)'
