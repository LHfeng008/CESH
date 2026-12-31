$ErrorActionPreference='Stop'
powercfg.exe /getactivescheme
powercfg.exe /a
powercfg.exe /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE
powercfg.exe /query SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE
powercfg.exe /query SCHEME_CURRENT SUB_VIDEO VIDEOIDLE
& "$PSScriptRoot/AutoStart.ps1" -Action Check
