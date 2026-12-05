@echo off
rem Geliştirme: RefBoard'u bu kaynak klasörden açar (server.py + static\ doğrudan buradan çalışır).
rem Python / JS / CSS değişiklikleri için derleme gerekmez: pencereyi kapatıp yeniden aç, ya da sayfada Ctrl+R.
rem RefBoard.exe yalnızca launcher_*.cs değiştiyse (ya da hiç yoksa) yeniden derlenir.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$exe = 'RefBoard.exe'; $src = 'launcher_src.cs','launcher_install.cs','launcher_setup.cs';" ^
  "if ((Test-Path $exe) -and -not ($src | Where-Object { (Get-Item $_).LastWriteTime -gt (Get-Item $exe).LastWriteTime })) { exit 0 }" ^
  "Write-Host 'RefBoard.exe derleniyor...';" ^
  "& \"$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe\" -nologo -target:winexe -optimize -out:$exe -win32icon:RefBoard.ico -r:Microsoft.Web.WebView2.Core.dll -r:Microsoft.Web.WebView2.WinForms.dll -r:System.Windows.Forms.dll -r:System.Drawing.dll -r:System.Core.dll -r:System.Web.Extensions.dll -r:System.IO.Compression.dll -r:System.IO.Compression.FileSystem.dll $src;" ^
  "exit $LASTEXITCODE"
if errorlevel 1 (
  echo Derleme basarisiz.
  pause
  exit /b 1
)
start "" "%~dp0RefBoard.exe"
