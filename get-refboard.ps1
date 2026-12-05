# RefBoard kurulumu:
#   PowerShell:  irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex
#   cmd:         curl -sLO https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.cmd && get-refboard.cmd
#
# Küçük uygulama paketini (~0,5 MB) GitHub'daki "feed" sürümünden indirir, doğrular ve kurulum penceresini açar.
# Klasör seçimi, kalan indirme, kısayollar ve "Uygulamalar" kaydı o pencerede yapılır; bu konsol hemen serbest kalır.
# Tarayıcıdan indirilmediği için SmartScreen uyarısı çıkmaz. Sonraki güncellemeleri RefBoard kendisi yapar.
#
# İsteğe bağlı: REFBOARD_FEED=<url|yol> başka bir latest.json (test), REFBOARD_SETUP_SANDBOX=1 kısayol/kayıt yazma (test).
& {
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
try {
    if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) { throw 'RefBoard 64 bit Windows 10/11 ister.' }
    $feed = if ($env:REFBOARD_FEED) { $env:REFBOARD_FEED } else { 'https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json' }
    $remote = $feed -match '://'
    Write-Host 'RefBoard kurulumu indiriliyor...' -ForegroundColor Cyan
    $wc = New-Object Net.WebClient
    $wc.Headers['User-Agent'] = 'RefBoard-Setup'
    $latest = if ($remote) { $wc.DownloadString($feed) | ConvertFrom-Json } else { [IO.File]::ReadAllText($feed) | ConvertFrom-Json }
    $src = if ($remote) { $feed.Substring(0, $feed.LastIndexOf('/') + 1) + $latest.app.file } else { Join-Path (Split-Path $feed) $latest.app.file }

    $dir = Join-Path ([IO.Path]::GetTempPath()) ('refboard-setup-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    $zip = "$dir.zip"
    if ($remote) { $wc.DownloadFile($src, $zip) } else { Copy-Item -LiteralPath $src -Destination $zip }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $latest.app.sha256.ToUpperInvariant()) {
        Remove-Item -LiteralPath $zip -Force
        throw 'İndirilen dosya bozuk; komutu tekrar çalıştır.'
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $dir)
    Remove-Item -LiteralPath $zip -Force

    $a = @('--setup', '--cleanup', "`"$dir`"")
    if ($env:REFBOARD_FEED) { $a += @('--feed', "`"$feed`"") }
    Start-Process -FilePath (Join-Path $dir 'shell\RefBoard.exe') -ArgumentList $a -WorkingDirectory (Join-Path $dir 'shell')
    Write-Host 'Kurulum penceresi açıldı. Bu pencereyi kapatabilirsin.' -ForegroundColor Green
} catch {
    Write-Host "Kurulum başlatılamadı: $($_.Exception.Message)" -ForegroundColor Red
}
}
