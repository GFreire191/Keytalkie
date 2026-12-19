# Installs MicAI-Orchestrator into .micai-orchestrator in your user folder. Run it again to update.
# Downloads about 1.7 GB the first time, mostly the speech model.
param([switch]$NoShortcuts)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'MicAI-Orchestrator needs uv. Install it with "winget install astral-sh.uv", open a new PowerShell window, and run this again.'
}
$root = Join-Path $HOME '.micai-orchestrator'
$app = Join-Path $root 'app'
$py = Join-Path $root 'venv\Scripts\python.exe'
New-Item -ItemType Directory -Force $app | Out-Null
foreach ($f in 'app.py','audio.py','cleanup.py','early.py','keys.py','sessions.py','settings.py','win.py','worker.py','requirements.txt','icon.ico') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination $app -Force
}
if (-not (Test-Path $py)) {
    uv venv --python 3.12 (Join-Path $root 'venv')
    if ($LASTEXITCODE) { throw 'Setting up Python failed.' }
}
uv pip install --python $py -r (Join-Path $app 'requirements.txt')
if ($LASTEXITCODE) { throw 'Installing the Python packages failed. If MicAI-Orchestrator is running, quit it and try again.' }
$model = Join-Path $root 'whisper'
$files = @{
    'onnx/encoder_model_fp16.onnx' = 1274342603; 'onnx/decoder_model_merged_fp16.onnx' = 344227339
    'config.json' = 0; 'generation_config.json' = 0; 'preprocessor_config.json' = 0
    'vocab.json' = 0; 'added_tokens.json' = 0; 'merges.txt' = 0; 'tokenizer.json' = 0; 'tokenizer_config.json' = 0
}
New-Item -ItemType Directory -Force (Join-Path $model 'onnx') | Out-Null
$base = 'https://huggingface.co/onnx-community/whisper-large-v3-turbo/resolve/360ebcde2559d60bb474678be3c1de9ef347d01a'
foreach ($f in $files.Keys) {
    $to = Join-Path $model $f
    if ((Test-Path $to) -and ($files[$f] -eq 0 -or (Get-Item $to).Length -eq $files[$f])) { continue }
    Write-Output "Downloading $f"
    curl.exe -fL --retry 3 -o $to "$base/$f"
    if ($LASTEXITCODE) { throw "Download of $f failed." }
}
if ($NoShortcuts) { return }
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) {
    $link = $shell.CreateShortcut((Join-Path $folder 'MicAI-Orchestrator.lnk'))
    $link.TargetPath = Join-Path $root 'venv\Scripts\pythonw.exe'
    $link.Arguments = '"' + (Join-Path $app 'app.py') + '"'
    $link.WorkingDirectory = $app
    $link.IconLocation = (Join-Path $app 'icon.ico') + ',0'
    $link.Description = 'Dictate anywhere'
    $link.Save()
}
Write-Output 'Installed. Open "MicAI-Orchestrator" from your desktop or the Start menu.'
