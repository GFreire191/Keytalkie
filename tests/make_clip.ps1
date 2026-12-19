# Makes the spoken clip that e2e.py uses, with Windows' built-in voice.
Add-Type -AssemblyName System.Speech
$folder = New-Item -ItemType Directory -Force (Join-Path $PSScriptRoot 'audio')
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice.SetOutputToWaveFile((Join-Path $folder 'en.wav'), $format)
$voice.Speak('Please open the settings page, and um, add a button that lets me change the keyboard shortcut. Then run the tests and tell me what failed.')
$voice.Dispose()
