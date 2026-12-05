@echo off
rem RefBoard kurulumu (cmd). Aynı işi tek satırla da yapabilirsin, cmd'de de PowerShell'de de:
rem   powershell -NoProfile -c "& ([scriptblock]::Create((irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1)))"
powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; & ([scriptblock]::Create((irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1)))"
exit /b %ERRORLEVEL%
