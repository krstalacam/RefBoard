# RefBoard kurulumu — tek komut (cmd'de de PowerShell'de de aynı satır):
#   powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex"
#
# GitHub'daki "feed" sürümünden en yeni RefBoard'u indirir (gömülü Python dahil), sha256 ile doğrular,
# seçilen klasöre kurar (yönetici izni gerekmez), kısayolları ve "Uygulamalar" kaydını oluşturur, RefBoard'u açar.
# Sonraki güncellemeleri RefBoard kendisi yapar. Tekrar çalıştırmak = onarım / yeniden kurulum (veriler kalır).
#
# İsteğe bağlı ortam değişkenleri:
#   REFBOARD_DIR=D:\RefBoard   klasörü sormadan buraya kur
#   REFBOARD_NO_DESKTOP=1      masaüstü kısayolu oluşturma
#   REFBOARD_NO_START=1        kurulumdan sonra açma
#   REFBOARD_FEED=<url|yol>    başka bir latest.json (test)
#   REFBOARD_SETUP_SANDBOX=1   kısayol / kayıt / install.json yazma (test)
& {
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$feed = if ($env:REFBOARD_FEED) { $env:REFBOARD_FEED } else { 'https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json' }
$sandbox = $env:REFBOARD_SETUP_SANDBOX -eq '1'
$localApp = [Environment]::GetFolderPath('LocalApplicationData')
$utf8 = New-Object Text.UTF8Encoding $false

function Say([string]$text, [string]$color = 'Gray') { Write-Host $text -ForegroundColor $color }

function Join-Feed([string]$name) {
    if ($feed -match '://') { return $feed.Substring(0, $feed.LastIndexOf('/') + 1) + $name }
    return Join-Path (Split-Path $feed) $name
}

function Pick-Folder([string]$initial) {
    # Windows' modern folder picker (the one Explorer uses), not the old tree dialog.
    if (-not ('RefBoardSetup.Picker' -as [type])) {
        Add-Type -TypeDefinition @'
using System; using System.IO; using System.Runtime.InteropServices;
namespace RefBoardSetup {
[ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IShellItem { void BindToHandler(); void GetParent();
  void GetDisplayName(uint sigdn, [MarshalAs(UnmanagedType.LPWStr)] out string name); void GetAttributes(); void Compare(); }
[ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")] class FileOpenDialogRCW { }
[ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileDialog { [PreserveSig] int Show(IntPtr parent); void SetFileTypes(); void SetFileTypeIndex(); void GetFileTypeIndex();
  void Advise(); void Unadvise(); void SetOptions(uint fos); void GetOptions(out uint fos); void SetDefaultFolder(IShellItem si);
  void SetFolder(IShellItem si); void GetFolder(out IShellItem si); void GetCurrentSelection(out IShellItem si);
  void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string n); void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string n);
  void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string t); void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string t);
  void SetFileNameLabel(); void GetResult(out IShellItem si); }
public static class Picker {
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHCreateItemFromParsingName([MarshalAs(UnmanagedType.LPWStr)] string path, IntPtr pbc,
    [MarshalAs(UnmanagedType.LPStruct)] Guid riid, [MarshalAs(UnmanagedType.Interface)] out IShellItem item);
  [DllImport("kernel32.dll")] static extern IntPtr GetConsoleWindow();
  public static string Pick(string initial, string title) {
    var dlg = (IFileDialog)new FileOpenDialogRCW();
    try {
      uint o; dlg.GetOptions(out o); dlg.SetOptions(o | 0x20 | 0x40);
      dlg.SetTitle(title); dlg.SetOkButtonLabel("Bu klas\u00f6re kur");
      while (!string.IsNullOrEmpty(initial) && !Directory.Exists(initial)) initial = Path.GetDirectoryName(initial);
      if (!string.IsNullOrEmpty(initial)) { try { IShellItem f; SHCreateItemFromParsingName(initial, IntPtr.Zero, typeof(IShellItem).GUID, out f); dlg.SetFolder(f); } catch { } }
      if (dlg.Show(GetConsoleWindow()) == 0) { IShellItem r; dlg.GetResult(out r); string p; r.GetDisplayName(0x80058000, out p); return p ?? ""; }
    } catch { } finally { Marshal.ReleaseComObject(dlg); }
    return "";
  }
}
}
'@
    }
    $p = [RefBoardSetup.Picker]::Pick($initial, "RefBoard'un kurulacağı yeri seç")
    if (-not $p) { return '' }
    # "D:\" ya da "D:\Programlar" seçilirse içine "RefBoard" klasörü açılır.
    if ((Split-Path $p.TrimEnd('\') -Leaf) -ieq 'RefBoard') { return $p }
    return Join-Path $p 'RefBoard'
}

function Get-File([string]$url, [string]$dest, [string]$sha, [long]$size, [string]$label) {
    $tmp = "$dest.part"
    if ($url -match '://') {
        $req = [Net.HttpWebRequest]::Create($url)
        $req.UserAgent = 'RefBoard-Setup'
        $req.Timeout = 60000
        $src = $req.GetResponse().GetResponseStream()
    } else {
        $src = [IO.File]::OpenRead($url)
    }
    $out = [IO.File]::Create($tmp)
    try {
        $buf = New-Object byte[] 262144
        $n = 0L; $last = [DateTime]::MinValue
        while (($r = $src.Read($buf, 0, $buf.Length)) -gt 0) {
            $out.Write($buf, 0, $r); $n += $r
            if (([DateTime]::Now - $last).TotalMilliseconds -gt 150) { Show-Bar $label $n $size; $last = [DateTime]::Now }
        }
        Show-Bar $label $n $size
        Write-Host ''
    } finally { $out.Dispose(); $src.Dispose() }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $tmp).Hash -ne $sha.ToUpperInvariant()) {
        Remove-Item -LiteralPath $tmp -Force
        throw "$(Split-Path $dest -Leaf) bozuk indi; komutu tekrar çalıştır."
    }
    Move-Item -LiteralPath $tmp -Destination $dest -Force
}

function Show-Bar([string]$label, [long]$n, [long]$total) {
    $f = if ($total -gt 0) { [Math]::Min(1.0, $n / $total) } else { 0 }
    $w = 28; $k = [int]($f * $w)
    $bar = ('#' * $k) + ('-' * ($w - $k))
    Write-Host -NoNewline ("`r  {0,-22} [{1}] {2,3}%  {3:N1} / {4:N1} MB " -f $label, $bar, [int]($f * 100), ($n / 1MB), ($total / 1MB))
}

function Expand-To([string]$zip, [string]$dest) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $tmp = "$dest.tmp"
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $tmp)
    [IO.File]::WriteAllText((Join-Path $tmp '.complete'), 'ok', $utf8)
    if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
    Move-Item -LiteralPath $tmp -Destination $dest
}

function New-Shortcut([string]$lnk, [string]$target, [string]$dir) {
    $sh = New-Object -ComObject WScript.Shell
    $sc = $sh.CreateShortcut($lnk)
    $sc.TargetPath = $target; $sc.WorkingDirectory = $dir; $sc.IconLocation = "$target,0"; $sc.Description = 'RefBoard'
    $sc.Save()
}

try {
    if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) { throw 'RefBoard 64 bit Windows 10/11 ister.' }
    Write-Host ''
    Say '  RefBoard kurulumu' 'Cyan'
    Say '  -----------------' 'DarkCyan'

    # ---- where ----
    $root = Join-Path $localApp 'Programs\RefBoard'
    $existing = $false
    try {
        $info = Get-Content -Raw -LiteralPath (Join-Path $localApp 'RefBoard\install.json') | ConvertFrom-Json
        if ($info.root -and (Test-Path -LiteralPath (Join-Path $info.root 'current.txt'))) { $root = $info.root; $existing = $true }
    } catch { }
    if ($env:REFBOARD_DIR) {
        $root = $env:REFBOARD_DIR
    } elseif (-not [Console]::IsInputRedirected) {
        while ($true) {
            Write-Host ''
            Write-Host '  Kurulacak yer: ' -NoNewline; Say $root 'White'
            if ($existing) { Say '  (RefBoard zaten burada kurulu: yeniden kurulur, panoların ve görsellerin kalır.)' 'DarkGray' }
            Write-Host '  [Enter] kur   [S] klasör seç   ya da başka bir yol yaz (ör. D:\RefBoard)' -ForegroundColor DarkGray
            $ans = (Read-Host '  >').Trim().Trim('"')
            if ($ans -eq '') { break }
            if ($ans -ieq 's') {
                $p = Pick-Folder $root
                if ($p) { $root = $p }
                continue
            }
            if ([IO.Path]::IsPathRooted($ans)) { $root = $ans; continue }
            Say '  Tam bir yol yaz (ör. D:\RefBoard) ya da S ile klasör seç.' 'Yellow'
        }
    }
    $root = [IO.Path]::GetFullPath($root).TrimEnd('\')
    if ($root.Length -lt 4) { throw 'Bir sürücünün köküne kurulmaz; bir klasör seç (ör. D:\RefBoard).' }

    # ---- RefBoard running from this folder? close it (its data is kept) ----
    $running = @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
        try { $_.Path -and $_.Path.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase) } catch { $false } })
    if ($running.Count) {
        Say '  Açık olan RefBoard kapatılıyor…' 'DarkGray'
        $running | ForEach-Object { try { $_.CloseMainWindow() | Out-Null } catch { } }
        Start-Sleep -Seconds 2
        $running | ForEach-Object { try { if (-not $_.HasExited) { $_.Kill() } } catch { } }
        Start-Sleep -Milliseconds 500
    }

    # ---- download ----
    Write-Host ''
    Say '  Sürüm bilgisi alınıyor…' 'DarkGray'
    $latest = if ($feed -match '://') {
        $wc = New-Object Net.WebClient; $wc.Headers['User-Agent'] = 'RefBoard-Setup'; $wc.Encoding = $utf8
        $wc.DownloadString($feed) | ConvertFrom-Json
    } else { [IO.File]::ReadAllText($feed, $utf8) | ConvertFrom-Json }
    $ver = $latest.version
    Say "  RefBoard $ver" 'White'

    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $dl = Join-Path $root 'updates\dl'
    New-Item -ItemType Directory -Force -Path $dl | Out-Null
    $appDir = Join-Path $root "app\$ver"
    $rtDir = Join-Path $root "runtime\$($latest.runtime.id)"
    foreach ($part in @(@($latest.app, $appDir, "RefBoard $ver"), @($latest.runtime, $rtDir, 'Python + paketler'))) {
        $meta, $dir, $label = $part
        if (Test-Path -LiteralPath (Join-Path $dir '.complete')) { Say "  $label zaten var" 'DarkGray'; continue }
        $zip = Join-Path $dl $meta.file
        Get-File (Join-Feed $meta.file) $zip $meta.sha256 ([long]$meta.size) $label
        Expand-To $zip $dir
        Remove-Item -LiteralPath $zip -Force
    }

    # ---- switch to it ----
    Get-ChildItem -LiteralPath (Join-Path $appDir 'shell') -File | ForEach-Object {
        $to = Join-Path $root $_.Name
        try { Copy-Item -LiteralPath $_.FullName -Destination $to -Force }
        catch {  # still locked: move it aside, the launcher cleans *.old up later
            Move-Item -LiteralPath $to -Destination "$to.$([guid]::NewGuid().ToString('N').Substring(0,6)).old" -Force
            Copy-Item -LiteralPath $_.FullName -Destination $to -Force
        }
    }
    $cur = "version=$ver`nsequence=$($latest.sequence)`napp=app\$ver`nruntime=runtime\$($latest.runtime.id)`n"
    [IO.File]::WriteAllText((Join-Path $root 'current.txt'), $cur, $utf8)
    Remove-Item -LiteralPath (Join-Path $root 'updates\pending.txt') -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path (Join-Path $root 'data') | Out-Null
    $exe = Join-Path $root 'RefBoard.exe'

    if ($sandbox) {
        Say "  Kuruldu (deneme): RefBoard $ver -> $root" 'Green'
        return
    }

    # ---- shortcuts, Apps & features entry, where-is-it file ----
    New-Shortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'RefBoard.lnk') $exe $root
    if ($env:REFBOARD_NO_DESKTOP -ne '1') { New-Shortcut (Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'RefBoard.lnk') $exe $root }
    $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\RefBoard'
    New-Item -Path $key -Force | Out-Null
    $vals = @{ DisplayName = 'RefBoard'; DisplayVersion = $ver; Publisher = 'RefBoard'; DisplayIcon = "$exe,0";
               InstallLocation = $root; UninstallString = "`"$exe`" --uninstall" }
    foreach ($k in $vals.Keys) { Set-ItemProperty -Path $key -Name $k -Value $vals[$k] }
    New-ItemProperty -Path $key -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $key -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $localApp 'RefBoard') | Out-Null
    [IO.File]::WriteAllText((Join-Path $localApp 'RefBoard\install.json'), (@{ root = $root } | ConvertTo-Json -Compress), $utf8)

    Write-Host ''
    Say "  RefBoard $ver kuruldu: $root" 'Green'
    if ($env:REFBOARD_NO_START -ne '1') {
        Say '  RefBoard açılıyor…' 'DarkGray'
        Start-Process -FilePath $exe -WorkingDirectory $root
    }
    Say '  Kaldırmak için: Ayarlar > Uygulamalar > RefBoard > Kaldır' 'DarkGray'
    Write-Host ''
} catch {
    Write-Host ''
    Say "  Kurulum tamamlanamadı: $($_.Exception.Message)" 'Red'
    Say '  Komutu tekrar çalıştırabilirsin; inen parçalar doğrulanır, panoların silinmez.' 'DarkGray'
    Write-Host ''
}
}
