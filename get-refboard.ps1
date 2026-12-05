# RefBoard kurulumu (SmartScreen uyarısı olmadan):
#   irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex
# Kurulum programını indirip açar. Tarayıcıdan indirilen dosyalara Windows "internetten geldi" işareti
# koyar ve SmartScreen uyarısı çıkar; PowerShell ile indirilen dosyada bu işaret olmaz.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Windows PowerShell 5'te ilerleme çubuğu indirmeyi çok yavaşlatıyor
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$url  = 'https://github.com/krstalacam/RefBoard/releases/download/feed/RefBoard-Setup.exe'
$file = Join-Path $env:TEMP 'RefBoard-Setup.exe'

Write-Host 'RefBoard kurulumu indiriliyor...' -ForegroundColor Cyan
Invoke-WebRequest -Uri $url -OutFile $file -UseBasicParsing
Write-Host 'Kurulum penceresi açılıyor.' -ForegroundColor Green
Start-Process -FilePath $file
