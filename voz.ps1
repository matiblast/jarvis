param([string]$Ruta, [string]$Cultura = "es")
Add-Type -AssemblyName System.Speech
$texto = [IO.File]::ReadAllText($Ruta, [Text.Encoding]::UTF8)
Remove-Item $Ruta -ErrorAction SilentlyContinue
$sintetizador = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voz = $sintetizador.GetInstalledVoices() |
    Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name.StartsWith($Cultura) } |
    Select-Object -First 1
if ($voz) { $sintetizador.SelectVoice($voz.VoiceInfo.Name) }
$sintetizador.Rate = 1
$sintetizador.Speak($texto)
