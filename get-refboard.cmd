@echo off
rem RefBoard kurulumu (cmd):
rem   curl -sLO https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.cmd && get-refboard.cmd
rem Kurulum penceresini açan get-refboard.ps1'i çalıştırır, sonra kendini siler.
powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; & ([scriptblock]::Create((irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1)))"
(goto) 2>nul & del "%~f0"
