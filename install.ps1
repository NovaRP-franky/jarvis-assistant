param([switch]$NoPrompt)

$ErrorActionPreference = 'Continue'
$src = $PSScriptRoot
$dest = Join-Path $env:USERPROFILE 'Jarvis'
$model = 'llama3.2'

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }

function Ensure-Winget {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Error "winget was not found. Install 'App Installer' from the Microsoft Store, or install Python and Ollama manually (see README.txt), then run this again."
        exit 1
    }
}

Refresh-Path

Step 'Starting the AI model download in the background (runs while Python setup continues)'
$ollamaJob = Start-Job -ArgumentList $model -ScriptBlock {
    param($model)
    $ErrorActionPreference = 'Continue'
    function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') }
    Refresh-Path
    $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollama) {
        $c = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
        if (Test-Path $c) { $ollama = $c }
    }
    if (-not $ollama) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { return 'NOWINGET' }
        winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements | Out-Null
        Refresh-Path
        $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
        if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe' }
    }
    & $ollama pull $model 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden
        Start-Sleep 6
        & $ollama pull $model 2>&1 | Out-Null
    }
    if ($LASTEXITCODE -eq 0) { 'OK' } else { 'FAIL' }
}
Step 'Checking Python'
$hasPython = $false
try { $hasPython = ((& python --version 2>&1) -match 'Python 3\.\d+') } catch {}
if (-not $hasPython) {
    Ensure-Winget
    Write-Host 'Installing Python...'
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    Refresh-Path
}
Write-Host (& python --version)

Step 'Copying Jarvis to your user folder'
if ($src.TrimEnd('\') -ine $dest.TrimEnd('\')) {
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item (Join-Path $src '*.py'), (Join-Path $src 'requirements.txt'), (Join-Path $src 'uninstall.ps1'), (Join-Path $src 'Uninstall-Jarvis.bat'), (Join-Path $src 'version.json') $dest -Force
}

Step 'Installing Python packages'
& python -m pip install -q --prefer-binary --disable-pip-version-check --no-warn-script-location -r (Join-Path $dest 'requirements.txt') 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Error 'pip install failed.'; exit 1 }

Step 'Waiting for the AI model download to finish'
$res = Receive-Job $ollamaJob -Wait -AutoRemoveJob
if ($res -contains 'NOWINGET') { Write-Warning "Ollama is missing and winget isn't available. Install Ollama from ollama.com, then run: ollama pull $model" }
elseif ($res -notcontains 'OK') { Write-Warning "Could not download the model. Run 'ollama pull $model' later." }
Step 'Creating shortcuts'
$pythonw = & python -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"
$shell = New-Object -ComObject WScript.Shell
function New-JarvisShortcut($folder, $extraArgs) {
    $lnk = $shell.CreateShortcut((Join-Path $folder 'Jarvis.lnk'))
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = ('"' + (Join-Path $dest 'jarvis_ui.py') + '"' + $extraArgs)
    $lnk.WorkingDirectory = $dest
    $lnk.Description = 'Start Jarvis'
    return $lnk
}
$desktop = New-JarvisShortcut ([Environment]::GetFolderPath('Desktop')) ''
$desktop.Hotkey = 'CTRL+ALT+J'
$desktop.Save()
Write-Host 'Desktop shortcut created (hotkey: Ctrl+Alt+J).'
$un = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'Uninstall Jarvis.lnk'))
$un.TargetPath = Join-Path $dest 'Uninstall-Jarvis.bat'
$un.WorkingDirectory = $dest
$un.Description = 'Remove Jarvis from this PC'
$un.Save()
Write-Host 'Added "Uninstall Jarvis" to the Start menu.'

$startup = $false
if (-not $NoPrompt) {
    $startup = (Read-Host 'Start Jarvis automatically when Windows starts? (y/n)') -match '^[yY]'
}
if ($startup) {
    (New-JarvisShortcut ([Environment]::GetFolderPath('Startup')) ' --minimized').Save()
    Write-Host 'Added to Startup.'
}

Step 'Done'
Write-Host 'Launching Jarvis. Say "Jarvis, what time is it" (allow microphone access if Windows asks).' -ForegroundColor Green
Start-Process $pythonw -ArgumentList ('"' + (Join-Path $dest 'jarvis_ui.py') + '"') -WorkingDirectory $dest


