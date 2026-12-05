@echo off
rem RefBoard kurulumu. Kısası (cmd'de de PowerShell'de de):
rem   powershell -c "iex(irm raw.github.com/krstalacam/RefBoard/main/get-refboard.ps1)"
rem Ya da bu dosyayla:
rem   curl -sLO https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.cmd && get-refboard.cmd
rem Kurulum penceresini açan get-refboard.ps1'i çalıştırır, sonra kendini siler.
powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; & ([scriptblock]::Create((irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1)))"
(goto) 2>nul & del "%~f0"
