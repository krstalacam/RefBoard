@echo off
rem RefBoard kurulumu (cmd). Aynı işi tek satırla da yapabilirsin, cmd'de de PowerShell'de de:
rem   powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex"
exit /b %ERRORLEVEL%
