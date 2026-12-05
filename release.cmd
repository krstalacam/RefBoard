@echo off
REM Yeni surum yayinla: surumu artirir, derler, GitHub "feed" surumune yukler, commit + push.
REM Ornek: release.cmd --notes "Ne degisti"
python "%~dp0release\release.py" publish %*
