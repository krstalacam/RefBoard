// RefBoard launcher — first-time install window ("RefBoard.exe --setup").
// get-refboard.ps1 downloads the small app zip into %TEMP%, starts its RefBoard.exe with --setup and exits;
// this window lets the user pick the folder, downloads the rest from the GitHub feed, installs per user
// (no admin), creates the shortcuts, starts the installed RefBoard and closes itself.
// C# 5 (.NET Framework csc.exe).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

static class Theme {
    public static readonly Color Bg = Color.FromArgb(15, 17, 23), Card = Color.FromArgb(24, 27, 36), Line = Color.FromArgb(44, 49, 63),
        Fg = Color.FromArgb(232, 234, 242), Muted = Color.FromArgb(140, 147, 166),
        Blue = Color.FromArgb(37, 99, 235), BlueHover = Color.FromArgb(59, 118, 245),
        Gray = Color.FromArgb(38, 42, 54), GrayHover = Color.FromArgb(52, 57, 72);

    public static GraphicsPath Round(RectangleF r, float radius) {
        var p = new GraphicsPath();
        float d = radius * 2;
        p.AddArc(r.X, r.Y, d, d, 180, 90);
        p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        p.CloseFigure();
        return p;
    }

    // The biggest frame of an .ico (PNG frames included, which Icon.ToBitmap cannot read).
    public static Image LoadLogo(string path) {
        try {
            byte[] ico = File.ReadAllBytes(path);
            int count = BitConverter.ToUInt16(ico, 4), best = -1, bestW = 0;
            for (int i = 0; i < count; i++) {
                int w = ico[6 + i * 16]; if (w == 0) w = 256;
                if (w > bestW) { bestW = w; best = i; }
            }
            int size = BitConverter.ToInt32(ico, 6 + best * 16 + 8), off = BitConverter.ToInt32(ico, 6 + best * 16 + 12);
            if (ico[off] == 0x89 && ico[off + 1] == 0x50) return Image.FromStream(new MemoryStream(ico, off, size));
            using (var s = new MemoryStream(ico)) return new Icon(s, bestW, bestW).ToBitmap();
        } catch { return null; }
    }
}

// Soft, rounded button (owner-drawn: the WinForms flat button only has hard corners).
class RoundButton : Control {
    Color baseColor, hoverColor;
    bool hover, down;
    public RoundButton(string text, Color baseColor, Color hoverColor) {
        Text = text; this.baseColor = baseColor; this.hoverColor = hoverColor;
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint
                 | ControlStyles.SupportsTransparentBackColor | ControlStyles.ResizeRedraw, true);
        BackColor = Theme.Bg; ForeColor = Color.White; Cursor = Cursors.Hand;
        Font = new Font("Segoe UI Semibold", 10f);
    }
    public void SetColors(Color b, Color h) { baseColor = b; hoverColor = h; Invalidate(); }
    protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = down = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) { down = true; Invalidate(); base.OnMouseDown(e); }
    protected override void OnMouseUp(MouseEventArgs e) { down = false; Invalidate(); base.OnMouseUp(e); }
    protected override void OnEnabledChanged(EventArgs e) { Cursor = Enabled ? Cursors.Hand : Cursors.Default; Invalidate(); base.OnEnabledChanged(e); }
    protected override void OnTextChanged(EventArgs e) { Invalidate(); base.OnTextChanged(e); }
    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(BackColor);
        Color c = !Enabled ? Color.FromArgb(120, baseColor) : (hover ? hoverColor : baseColor);
        if (down && Enabled) c = ControlPaint.Dark(c, 0.05f);
        using (var path = Theme.Round(new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f), Math.Min(9, Height / 2f)))
        using (var b = new SolidBrush(c)) g.FillPath(b, path);
        TextRenderer.DrawText(g, Text, Font, ClientRectangle, Enabled ? ForeColor : Color.FromArgb(170, ForeColor),
            TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
    }
}

class SetupForm : Form {
    const string DefaultFeed = "https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json";

    readonly string feed;
    readonly TextBox folderText;
    readonly Label status, closeX;
    readonly RoundButton change, install;
    readonly SlimBar bar;
    readonly Panel folderCard;
    string root = "";
    bool busy, existing;
    public string SilentLog;           // --silent: no window, progress goes to this file
    public string CleanupDir;          // --cleanup <dir>: the throw-away %TEMP% copy this window runs from

    static string LocalApp { get { return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData); } }
    static string Here { get { return AppDomain.CurrentDomain.BaseDirectory; } }

    public SetupForm(string feed) {
        this.feed = string.IsNullOrEmpty(feed) ? DefaultFeed : feed;
        Text = "RefBoard Kurulumu";
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(560, 318);
        BackColor = Theme.Bg; ForeColor = Theme.Fg;
        Font = new Font("Segoe UI", 9.75f);
        DoubleBuffered = true;
        ShowInTaskbar = true;
        string ico = Path.Combine(Here, "RefBoard.ico");
        try { if (File.Exists(ico)) Icon = new Icon(ico); } catch { }

        closeX = new Label { Text = "✕", Font = new Font("Segoe UI", 11f), ForeColor = Theme.Muted, AutoSize = false, Size = new Size(36, 32),
                             TextAlign = ContentAlignment.MiddleCenter, Location = new Point(ClientSize.Width - 44, 8), BackColor = Theme.Bg, Cursor = Cursors.Hand };
        closeX.MouseEnter += (s, e) => closeX.ForeColor = Theme.Fg;
        closeX.MouseLeave += (s, e) => closeX.ForeColor = Theme.Muted;
        closeX.Click += (s, e) => { if (!busy) Close(); };
        Controls.Add(closeX);

        var logo = new PictureBox { Location = new Point(34, 34), Size = new Size(58, 58), SizeMode = PictureBoxSizeMode.Zoom, BackColor = Theme.Bg, Image = Theme.LoadLogo(ico) };
        Controls.Add(logo);
        Controls.Add(new Label { Text = "RefBoard", Font = new Font("Segoe UI Semibold", 20f), AutoSize = true, Location = new Point(104, 32), BackColor = Theme.Bg });
        Controls.Add(new Label { Text = "Referans panon. Kurulduktan sonra kendini güncel tutar.", ForeColor = Theme.Muted, AutoSize = true, Location = new Point(107, 70), BackColor = Theme.Bg });

        Controls.Add(new Label { Text = "KURULUM KLASÖRÜ", Font = new Font("Segoe UI Semibold", 8.25f), ForeColor = Theme.Muted, AutoSize = true, Location = new Point(34, 122), BackColor = Theme.Bg });
        folderCard = new Panel { Location = new Point(34, 144), Size = new Size(492, 48), BackColor = Theme.Bg };
        folderCard.Paint += (s, e) => {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (var path = Theme.Round(new RectangleF(0.5f, 0.5f, folderCard.Width - 1.5f, folderCard.Height - 1.5f), 10))
            using (var b = new SolidBrush(Theme.Card)) using (var pen = new Pen(Theme.Line)) { e.Graphics.FillPath(b, path); e.Graphics.DrawPath(pen, path); }
        };
        folderText = new TextBox { BorderStyle = BorderStyle.None, Location = new Point(14, 14), Size = new Size(362, 22),
                                   BackColor = Theme.Card, ForeColor = Theme.Fg, Font = new Font("Segoe UI", 9.75f) };
        folderText.TextChanged += (s, e) => { root = folderText.Text.Trim().TrimEnd('\\'); };
        change = new RoundButton("Değiştir…", Theme.Gray, Theme.GrayHover) { Location = new Point(386, 8), Size = new Size(96, 32), Font = new Font("Segoe UI", 9.5f) };
        change.BackColor = Theme.Card;
        change.Click += (s, e) => PickFolder();
        folderCard.Controls.Add(folderText); folderCard.Controls.Add(change);
        Controls.Add(folderCard);

        bar = new SlimBar { Location = new Point(34, 222), Size = new Size(492, 6), Visible = false };
        status = new Label { Text = "", ForeColor = Theme.Muted, AutoSize = false, AutoEllipsis = true,
                             Size = new Size(492, 22), Location = new Point(32, 234), BackColor = Theme.Bg };
        Controls.Add(bar); Controls.Add(status);

        install = new RoundButton("Kur", Theme.Blue, Theme.BlueHover) { Location = new Point(386, 262), Size = new Size(140, 38) };
        install.Click += (s, e) => Start();
        Controls.Add(install);

        // borderless window: drag it from anywhere that isn't a control
        MouseDown += (s, e) => { if (e.Button == MouseButtons.Left) { Native.ReleaseCapture(); Native.SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero); } };
        KeyPreview = true;
        KeyDown += (s, e) => { if (e.KeyCode == Keys.Enter && install.Enabled) Start(); else if (e.KeyCode == Keys.Escape && !busy) Close(); };
        Shown += (s, e) => { ActiveControl = null; folderText.SelectionLength = 0; };
        Prefill();
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try { int dark = 1; Native.DwmSetWindowAttribute(Handle, 20, ref dark, sizeof(int)); } catch { }
        try { int round = 2; Native.DwmSetWindowAttribute(Handle, 33, ref round, sizeof(int)); } catch { }      // rounded corners (Windows 11)
        try { int edge = 0x003F312C; Native.DwmSetWindowAttribute(Handle, 34, ref edge, sizeof(int)); } catch { } // border colour (BGR)
    }

    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);
        using (var p = new Pen(Theme.Line)) e.Graphics.DrawRectangle(p, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1);
    }

    protected override void OnFormClosing(FormClosingEventArgs e) {
        if (busy) { e.Cancel = true; return; }
        base.OnFormClosing(e);
    }

    protected override void OnFormClosed(FormClosedEventArgs e) {
        base.OnFormClosed(e);
        RemoveTempCopy();
    }

    void SetFolder(string path) {
        root = path.Trim().TrimEnd('\\');
        if (folderText.Text != root) folderText.Text = root;
    }

    static string ValidateFolder(string path) {
        if (string.IsNullOrWhiteSpace(path) || path.Length < 4) return "Bir klasör yolu gir (ör. D:\\RefBoard).";
        if (path.IndexOfAny(Path.GetInvalidPathChars()) >= 0) return "Klasör yolunda geçersiz karakter var.";
        int colon = path.IndexOf(':');
        if (colon != 1 || !char.IsLetter(path[0])) return "Tam bir sürücü yolu gir (ör. D:\\RefBoard).";
        string rest = path.Substring(2);
        if (rest.IndexOfAny(new[] { '*', '?', '"', '<', '>', '|', ':' }) >= 0) return "Klasör yolunda geçersiz karakter var.";
        try {
            string full = Path.GetFullPath(path);
            string drive = Path.GetPathRoot(full);
            if (string.IsNullOrEmpty(drive) || !Directory.Exists(drive)) return "Sürücü bulunamadı: " + (drive ?? path);
            string probeDir = full;
            while (!string.IsNullOrEmpty(probeDir) && !Directory.Exists(probeDir)) probeDir = Path.GetDirectoryName(probeDir);
            if (string.IsNullOrEmpty(probeDir) || !Directory.Exists(probeDir)) return "Bu konuma erişilemiyor.";
            string testFile = Path.Combine(probeDir, ".refboard_write_test_" + Guid.NewGuid().ToString("N").Substring(0, 6));
            File.WriteAllText(testFile, "ok");
            File.Delete(testFile);
            return null;
        } catch {
            return "Klasör yolu geçersiz veya bu konuma yazma izni yok.";
        }
    }

    void Prefill() {
        string def = Path.Combine(LocalApp, "Programs", "RefBoard");
        string remembered = null;
        try {
            var info = Json(File.ReadAllText(Path.Combine(LocalApp, "RefBoard", "install.json")));
            string r = (string)info["root"];
            if (!string.IsNullOrEmpty(r)) {
                remembered = r;
                if (File.Exists(Path.Combine(r, "current.txt"))) { def = r; existing = true; install.Text = "Yeniden kur"; }
            }
        } catch { }
        if (!existing) {
            if (string.IsNullOrEmpty(remembered)) {
                try {
                    using (var k = Registry.CurrentUser.OpenSubKey(@"Software\RefBoard")) {
                        if (k != null) remembered = k.GetValue("LastInstallDir") as string;
                    }
                } catch { }
            }
            if (!string.IsNullOrEmpty(remembered)) {
                try {
                    string drv = Path.GetPathRoot(remembered);
                    if (!string.IsNullOrEmpty(drv) && Directory.Exists(drv)) def = remembered;
                } catch { }
            }
        }
        if (existing) {
            status.Text = "RefBoard burada zaten kurulu: yeniden kurulur, panoların ve görsellerin kalır.";
        } else if (Directory.Exists(Path.Combine(def, "data"))) {
            status.Text = "Bu klasörde önceki panoların bulundu — kurulum onları koruyarak devam eder.";
        }
        SetFolder(def);
    }

    void PickFolder() {
        if (busy) return;
        string start = root;
        while (!string.IsNullOrEmpty(start) && !Directory.Exists(start)) start = Path.GetDirectoryName(start);
        string p = ModernFolderPicker.Pick(Handle, start, "RefBoard'un kurulacağı yeri seç");
        if (string.IsNullOrEmpty(p)) return;
        // Picking "D:\" or "D:\Programlar" installs into "...\RefBoard" inside it.
        SetFolder(Path.GetFileName(p.TrimEnd('\\')).Equals("RefBoard", StringComparison.OrdinalIgnoreCase) ? p : Path.Combine(p, "RefBoard"));
    }

    void Report(string text, double frac) {
        if (SilentLog != null) { try { File.AppendAllText(SilentLog, text + "\r\n"); } catch { } return; }
        try {
            BeginInvoke(new Action(() => {
                status.ForeColor = Theme.Muted;
                status.Text = text;
                if (frac >= 0) bar.Value = frac;
            }));
        } catch { }
    }

    void Start() {
        if (busy) return;
        root = folderText.Text.Trim().TrimEnd('\\');
        string err = ValidateFolder(root);
        if (err != null) { status.ForeColor = Color.FromArgb(251, 191, 36); status.Text = err; folderText.Focus(); return; }
        root = Path.GetFullPath(root).TrimEnd('\\');
        SetFolder(root);
        busy = true;
        install.Enabled = change.Enabled = false;
        folderText.ReadOnly = true;
        install.Text = "Kuruluyor…";
        closeX.Visible = false;
        bar.Value = 0; bar.Visible = true;
        new Thread(() => {
            try {
                Run();
                BeginInvoke(new Action(() => {
                    // done: start RefBoard and get out of the way
                    try { Process.Start(new ProcessStartInfo(Path.Combine(root, "RefBoard.exe")) { WorkingDirectory = root }); } catch { }
                    var t = new System.Windows.Forms.Timer { Interval = 900 };
                    t.Tick += (s, e) => { t.Stop(); busy = false; Close(); };
                    t.Start();
                }));
            } catch (Exception ex) {
                BeginInvoke(new Action(() => {
                    busy = false;
                    status.ForeColor = Color.FromArgb(248, 113, 113);
                    status.Text = "Kurulamadı: " + ex.Message;
                    install.Enabled = change.Enabled = true; install.Text = "Tekrar dene";
                    folderText.ReadOnly = false;
                    closeX.Visible = true;
                }));
            }
        }) { IsBackground = true }.Start();
    }

    // Unattended (tests, scripts): RefBoard.exe --setup --silent --dir <folder> [--log <file>]
    public int RunSilent(string dir) {
        if (!string.IsNullOrEmpty(dir)) SetFolder(dir);
        try { Run(); return 0; }
        catch (Exception ex) { Report("Hata: " + ex.Message, -1); return 1; }
        finally { RemoveTempCopy(); }
    }

    void Run() {
        CloseRunningCopy();
        Report("Sürüm bilgisi alınıyor…", 0.02);
        var latest = Json(Encoding.UTF8.GetString(Fetch(feed)));
        string ver = (string)latest["version"];
        var app = (Dictionary<string, object>)latest["app"];
        var rt = (Dictionary<string, object>)latest["runtime"];
        Directory.CreateDirectory(root);
        string dl = Path.Combine(root, "updates", "dl");
        Directory.CreateDirectory(dl);

        string appDir = Path.Combine(root, "app", ver);
        string rtDir = Path.Combine(root, "runtime", (string)rt["id"]);
        long total = 0;
        if (!File.Exists(Path.Combine(appDir, ".complete"))) total += Convert.ToInt64(app["size"]);
        if (!File.Exists(Path.Combine(rtDir, ".complete"))) total += Convert.ToInt64(rt["size"]);
        long done = 0;
        foreach (var part in new[] { Tuple.Create(app, appDir, "RefBoard " + ver), Tuple.Create(rt, rtDir, "Python ve paketler") }) {
            if (File.Exists(Path.Combine(part.Item2, ".complete"))) continue;
            string file = (string)part.Item1["file"];
            string zip = Path.Combine(dl, file);
            long baseDone = done;
            Download(Join(feed, file), zip, (string)part.Item1["sha256"], n =>
                Report(part.Item3 + " indiriliyor…  " + ((baseDone + n) / 1048576) + " / " + Math.Max(1, total / 1048576) + " MB",
                       0.04 + 0.84 * (baseDone + n) / Math.Max(total, 1)));
            done += Convert.ToInt64(part.Item1["size"]);
            Report(part.Item3 + " yerleştiriliyor…", -1);
            Extract(zip, part.Item2);
            File.Delete(zip);
        }

        Report("Son dokunuşlar…", 0.92);
        foreach (string f in Directory.GetFiles(Path.Combine(appDir, "shell"))) {
            string to = Path.Combine(root, Path.GetFileName(f));
            try { File.Copy(f, to, true); }
            catch (IOException) {  // still locked: move it aside, the launcher removes *.old later
                File.Move(to, to + "." + Guid.NewGuid().ToString("N").Substring(0, 6) + ".old");
                File.Copy(f, to, true);
            }
        }
        var cur = new StringBuilder();
        cur.Append("version=" + ver + "\n");
        cur.Append("sequence=" + latest["sequence"] + "\n");
        cur.Append("app=app\\" + ver + "\n");
        cur.Append("runtime=runtime\\" + rt["id"] + "\n");
        File.WriteAllText(Path.Combine(root, "current.txt"), cur.ToString(), new UTF8Encoding(false));
        try { File.Delete(Path.Combine(root, "updates", "pending.txt")); } catch { }
        Directory.CreateDirectory(Path.Combine(root, "data"));

        if (Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1") {  // tests: leave the PC untouched
            Report("Kuruldu (deneme): RefBoard " + ver + " → " + root, 1.0);
            return;
        }
        Install.Register(root, true);
        Report("Kuruldu. RefBoard açılıyor…", 1.0);
    }

    // A RefBoard already running from this folder holds its files: close it first (its data is kept).
    void CloseRunningCopy() {
        var mine = new List<Process>();
        foreach (var p in Process.GetProcesses()) {
            try {
                string f = p.MainModule.FileName;
                if (f.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase)) mine.Add(p);
            } catch { }
        }
        if (mine.Count == 0) return;
        Report("Açık olan RefBoard kapatılıyor…", -1);
        foreach (var p in mine) { try { p.CloseMainWindow(); } catch { } }
        foreach (var p in mine) { try { if (!p.WaitForExit(4000)) p.Kill(); } catch { } }
        Thread.Sleep(400);
    }

    // The %TEMP% copy we were started from removes itself once this process has exited.
    void RemoveTempCopy() {
        Install.RemoveTempCopy(CleanupDir, "refboard-setup-");
        CleanupDir = null;
    }

    // ---------- helpers ----------
    static Dictionary<string, object> Json(string s) {
        return (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(s);
    }

    static string Join(string feed, string name) {
        if (feed.Contains("://")) return feed.Substring(0, feed.LastIndexOf('/') + 1) + name;
        return Path.Combine(Path.GetDirectoryName(feed), name);
    }

    static byte[] Fetch(string url) {
        if (!url.Contains("://")) return File.ReadAllBytes(url);
        ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
        using (var wc = new WebClient()) {
            wc.Headers.Add("User-Agent", "RefBoard-Setup");
            wc.Headers.Add("Cache-Control", "no-cache");
            return wc.DownloadData(url);
        }
    }

    static void Download(string url, string dest, string sha256, Action<long> progress) {
        string tmp = dest + ".part";
        Stream src;
        if (url.Contains("://")) {
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            var req = (HttpWebRequest)WebRequest.Create(url);
            req.UserAgent = "RefBoard-Setup";
            req.Timeout = 60000;
            src = req.GetResponse().GetResponseStream();
        } else {
            src = File.OpenRead(url);
        }
        using (var sha = SHA256.Create())
        using (src)
        using (var outf = File.Create(tmp)) {
            var buf = new byte[1 << 16];
            long n = 0; int r; var last = DateTime.MinValue;
            while ((r = src.Read(buf, 0, buf.Length)) > 0) {
                outf.Write(buf, 0, r);
                sha.TransformBlock(buf, 0, r, null, 0);
                n += r;
                if ((DateTime.Now - last).TotalMilliseconds > 120) { progress(n); last = DateTime.Now; }
            }
            sha.TransformFinalBlock(buf, 0, 0);
            progress(n);
            string hex = BitConverter.ToString(sha.Hash).Replace("-", "").ToLowerInvariant();
            if (hex != sha256.ToLowerInvariant()) throw new Exception(Path.GetFileName(dest) + " bozuk indi; tekrar dene.");
        }
        if (File.Exists(dest)) File.Delete(dest);
        File.Move(tmp, dest);
    }

    static void Extract(string zip, string dest) {
        string tmp = dest + ".tmp";
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        ZipFile.ExtractToDirectory(zip, tmp);
        File.WriteAllText(Path.Combine(tmp, ".complete"), "ok");
        if (Directory.Exists(dest)) Directory.Delete(dest, true);
        Directory.Move(tmp, dest);
    }

    // --setup [--feed <url|path>] [--cleanup <dir>] [--silent --dir <folder> --log <file>]
    public static int Main2(string[] args) {
        Func<string, string> arg = name => {
            int i = Array.IndexOf(args, name);
            return i >= 0 && i + 1 < args.Length ? args[i + 1] : null;
        };
        var form = new SetupForm(arg("--feed") ?? Environment.GetEnvironmentVariable("REFBOARD_FEED"));
        form.CleanupDir = arg("--cleanup");
        if (Array.IndexOf(args, "--silent") >= 0) {
            form.SilentLog = arg("--log") ?? Path.Combine(Path.GetTempPath(), "refboard-setup.log");
            return form.RunSilent(arg("--dir"));
        }
        Application.Run(form);
        return 0;
    }
}
