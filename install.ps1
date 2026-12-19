# Installs Keytalkie into .keytalkie in your user folder. Run it again to update.
# Downloads about 1.7 GB the first time, mostly the speech model.
param([switch]$NoShortcuts)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'Keytalkie needs uv. Install it with "winget install astral-sh.uv", open a new PowerShell window, and run this again.'
}
$root = Join-Path $HOME '.keytalkie'
$old = Join-Path $HOME '.micai-orchestrator'  # the name in version 1.0.0
if ((Test-Path $old) -and -not (Test-Path $root)) { Move-Item -LiteralPath $old -Destination $root }
$app = Join-Path $root 'app'
$py = Join-Path $root 'venv\Scripts\python.exe'
New-Item -ItemType Directory -Force $app | Out-Null
foreach ($f in 'app.py','audio.py','cleanup.py','early.py','home.py','keys.py','languages.py','model.py','sessions.py','settings.py','welcome.py','win.py','worker.py','requirements.txt','icon.ico') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination $app -Force
}
if (-not (Test-Path $py)) {
    uv venv --python 3.12 (Join-Path $root 'venv')
    if ($LASTEXITCODE) { throw 'Setting up Python failed.' }
}
uv pip install --python $py -r (Join-Path $app 'requirements.txt')
if ($LASTEXITCODE) { throw 'Installing the Python packages failed. If Keytalkie is running, quit it and try again.' }
& $py (Join-Path $app 'model.py')
if ($LASTEXITCODE) { throw 'Getting the speech model failed. Run this again to continue.' }
if ($NoShortcuts) { return }
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) {
    $link = $shell.CreateShortcut((Join-Path $folder 'Keytalkie.lnk'))
    $link.TargetPath = Join-Path $root 'venv\Scripts\pythonw.exe'
    $link.Arguments = '"' + (Join-Path $app 'app.py') + '"'
    $link.WorkingDirectory = $app
    $link.IconLocation = (Join-Path $app 'icon.ico') + ',0'
    $link.Description = 'Dictate anywhere'
    $link.Save()
}
Write-Output 'Installed. Open "Keytalkie" from your desktop or the Start menu.'
