& {
# RefBoard kurulumu — cmd'de de PowerShell'de de aynı satır:
#   powershell -c "irm raw.github.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex"
#
# Küçük uygulama paketini (~0,5 MB) GitHub'daki "feed" sürümünden indirir, doğrular ve kurulum penceresini açar.
# Klasör seçimi, kalan indirme, kısayollar ve "Uygulamalar" kaydı o pencerede yapılır; bu konsol hemen serbest kalır.
# Tarayıcıdan indirilmediği için SmartScreen uyarısı çıkmaz. Sonraki güncellemeleri RefBoard kendisi yapar.
#
# İsteğe bağlı: REFBOARD_FEED=<url|yol> başka bir latest.json (test), REFBOARD_SETUP_SANDBOX=1 kısayol/kayıt yazma (test).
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

    $q = [char]34
    $a = @('--setup', '--cleanup', ($q + $dir + $q))
    if ($env:REFBOARD_FEED) { $a += @('--feed', ($q + $feed + $q)) }
    $proc = Start-Process -FilePath (Join-Path $dir 'shell\RefBoard.exe') -ArgumentList $a -WorkingDirectory (Join-Path $dir 'shell') -PassThru
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 100
        try {
            $proc.Refresh()
            if ($proc.HasExited -or $proc.MainWindowHandle -ne [IntPtr]::Zero) { break }
        } catch { break }
    }
    if ($env:REFBOARD_SETUP_SANDBOX -ne '1') {
        try {
            $me = Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -ErrorAction SilentlyContinue
            if ($me -and $me.ParentProcessId) {
                $parent = Get-Process -Id $me.ParentProcessId -ErrorAction SilentlyContinue
                if ($parent -and $parent.ProcessName -match '^(cmd|powershell|pwsh)$') {
                    Stop-Process -Id $parent.Id -Force -ErrorAction SilentlyContinue
                }
            }
        } catch { }
        try {
            Add-Type -Namespace RefBoardWin -Name ConsoleClose -MemberDefinition '[DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow(); [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);' -ErrorAction SilentlyContinue
            $cw = [RefBoardWin.ConsoleClose]::GetConsoleWindow()
            if ($cw -ne [IntPtr]::Zero) { [void][RefBoardWin.ConsoleClose]::PostMessage($cw, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) }
        } catch { }
        [Environment]::Exit(0)
    }
    Write-Host 'Kurulum penceresi açıldı. Bu pencereyi kapatabilirsin.' -ForegroundColor Green
} catch {
    Write-Host "Kurulum başlatılamadı: $($_.Exception.Message)" -ForegroundColor Red
}
}
