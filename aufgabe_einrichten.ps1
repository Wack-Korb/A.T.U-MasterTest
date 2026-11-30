# Richtet in der Windows-Aufgabenplanung die woechentliche Ordnerpruefung ein
# (Standard: montags 10:00 Uhr) - nur fuer das eigene Benutzerkonto, ohne Admin-Rechte.
#
# Ausfuehren im Projektordner:
#   powershell -ExecutionPolicy Bypass -File .\aufgabe_einrichten.ps1
#
# Entfernen:
#   Unregister-ScheduledTask -TaskName "ATU Abverkauf - Ordnerpruefung" -Confirm:$false

param(
    [string]$Wochentag = "Monday",
    [string]$Uhrzeit = "10:00"
)

$projekt = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projekt ".venv\Scripts\python.exe"
$skript = Join-Path $projekt "import_job.py"

if (-not (Test-Path $python)) {
    Write-Error "Python-Umgebung nicht gefunden: $python. Bitte zuerst die Installation laut README ausfuehren."
    exit 1
}

$aktion = New-ScheduledTaskAction -Execute $python -Argument "`"$skript`"" -WorkingDirectory $projekt
$ausloeser = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $Wochentag -At $Uhrzeit
# StartWhenAvailable: verpasste Termine (PC aus) werden nachgeholt, sobald moeglich
$einstellungen = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1)

Register-ScheduledTask -TaskName "ATU Abverkauf - Ordnerpruefung" `
    -Description "Importiert neue ATU-Wochendateien aus dem Importordner (siehe config.toml)." `
    -Action $aktion -Trigger $ausloeser -Settings $einstellungen -Force | Out-Null

Write-Host "Aufgabe eingerichtet: jeden $Wochentag um $Uhrzeit Uhr."
