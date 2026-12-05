// RefBoard-Setup.exe — downloads the latest RefBoard from the GitHub "feed" release and installs it
// per user (no admin) into a folder the user picks. Later updates are done by RefBoard itself.
// C# 5, .NET Framework 4.x: csc /r:System.Web.Extensions.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("RefBoard Kurulumu")]
[assembly: AssemblyProduct("RefBoard")]
[assembly: AssemblyVersion("1.0.0.0")]

class SetupForm : Form {
    const string DefaultFeed = "https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json";
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\RefBoard";

    readonly string feed;
    readonly TextBox folder;
    readonly CheckBox desktop, importData;
    readonly Button change, install, open;
    readonly ProgressBar bar;
    readonly Label status, importFrom;
    string legacyData = "";
    string root = "";

    static readonly Color Bg = Color.FromArgb(17, 19, 26), Fg = Color.FromArgb(230, 232, 240), Muted = Color.FromArgb(150, 156, 172);

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int a, ref int v, int s);

    public SetupForm(string feed) {
        this.feed = feed;
        Text = "RefBoard Kurulumu";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(540, 330);
        BackColor = Bg; ForeColor = Fg;
        Font = new Font("Segoe UI", 9.5f);
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

        Controls.Add(new Label { Text = "RefBoard", Font = new Font("Segoe UI Semibold", 18f), AutoSize = true, Location = new Point(26, 18) });
        Controls.Add(new Label { Text = "Referans panosu. Kurulduktan sonra kendini otomatik günceller.", ForeColor = Muted, AutoSize = true, Location = new Point(29, 58) });

        Controls.Add(new Label { Text = "Kurulum klasörü", AutoSize = true, Location = new Point(28, 96) });
        folder = new TextBox { Location = new Point(30, 120), Size = new Size(380, 26), BackColor = Color.FromArgb(28, 31, 41), ForeColor = Fg, BorderStyle = BorderStyle.FixedSingle };
        change = Btn("Değiştir", new Point(420, 118), 92);
        change.Click += (s, e) => PickFolder();
        Controls.Add(folder);

        desktop = new CheckBox { Text = "Masaüstüne kısayol koy", Checked = true, AutoSize = true, Location = new Point(30, 160) };
        importData = new CheckBox { Text = "", Checked = true, AutoSize = true, Location = new Point(30, 188), Visible = false };
        importFrom = new Label { Text = "", ForeColor = Muted, Font = new Font("Segoe UI", 8.5f), AutoSize = false, Size = new Size(462, 18), Location = new Point(48, 208), Visible = false };
        Controls.Add(desktop); Controls.Add(importData); Controls.Add(importFrom);

        bar = new ProgressBar { Location = new Point(30, 238), Size = new Size(482, 8), Maximum = 1000 };
        status = new Label { Text = "", ForeColor = Muted, AutoSize = false, Size = new Size(482, 20), Location = new Point(28, 252) };
        Controls.Add(bar); Controls.Add(status);

        install = Btn("Kur", new Point(392, 282), 120);
        install.BackColor = Color.FromArgb(37, 99, 235);
        install.Click += (s, e) => Start();
        open = Btn("RefBoard'u aç", new Point(372, 282), 140);
        open.Visible = false;
        open.BackColor = Color.FromArgb(22, 128, 61);
        open.Click += (s, e) => { try { Process.Start(Path.Combine(root, "RefBoard.exe")); } catch { } Close(); };

        Prefill();
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try { int d = 1; DwmSetWindowAttribute(Handle, 20, ref d, 4); } catch { }
    }

    Button Btn(string text, Point at, int w) {
        var b = new Button { Text = text, Location = at, Size = new Size(w, 32), FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(38, 42, 54), ForeColor = Fg };
        b.FlatAppearance.BorderColor = Color.FromArgb(60, 66, 82);
        Controls.Add(b);
        return b;
    }

    static string LocalApp { get { return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData); } }

    void Prefill() {
        string def = Path.Combine(LocalApp, "Programs", "RefBoard");
        try {
            var info = Json(File.ReadAllText(Path.Combine(LocalApp, "RefBoard", "install.json")));
            string r = (string)info["root"];
            if (File.Exists(Path.Combine(r, "current.txt"))) { def = r; install.Text = "Yeniden kur"; }
        } catch { }
        folder.Text = def;
        // A RefBoard that was run from a source folder: offer to bring its boards and images along.
        try {
            var leg = Json(File.ReadAllText(Path.Combine(LocalApp, "RefBoard", "legacy.json")));
            string d = (string)leg["data_dir"];
            if (Directory.Exists(Path.Combine(d, "projects"))) {
                legacyData = d;
                importData.Text = "Mevcut panolarımı ve görsellerimi kopyala";
                importFrom.Text = Shorten(d, 70);
                importData.Visible = importFrom.Visible = true;
            }
        } catch { }
    }

    static string Shorten(string s, int n) { return s.Length <= n ? s : "…" + s.Substring(s.Length - n + 1); }

    void PickFolder() {
        using (var dlg = new FolderBrowserDialog { Description = "RefBoard'un kurulacağı klasörü seç (içinde RefBoard klasörü oluşturulur)", ShowNewFolderButton = true }) {
            try { dlg.SelectedPath = Path.GetDirectoryName(folder.Text); } catch { }
            if (dlg.ShowDialog(this) == DialogResult.OK) {
                string p = dlg.SelectedPath;
                folder.Text = Path.GetFileName(p.TrimEnd('\\')).Equals("RefBoard", StringComparison.OrdinalIgnoreCase) ? p : Path.Combine(p, "RefBoard");
            }
        }
    }

    public string SilentLog = null;  // --silent: no window, progress goes to this file

    void Ui(string text, double frac) {
        if (SilentLog != null) { try { File.AppendAllText(SilentLog, text + "\r\n"); } catch { } return; }
        BeginInvoke(new Action(() => {
            status.Text = text;
            if (frac >= 0) bar.Value = Math.Max(0, Math.Min(1000, (int)(frac * 1000)));
        }));
    }

    void Start() {
        root = folder.Text.Trim().TrimEnd('\\');
        if (root.Length < 3 || !Path.IsPathRooted(root)) { MessageBox.Show(this, "Geçerli bir klasör seç.", "RefBoard"); return; }
        foreach (var p in Process.GetProcessesByName("RefBoard")) {
            try {
                if (Path.GetDirectoryName(p.MainModule.FileName).TrimEnd('\\').Equals(root, StringComparison.OrdinalIgnoreCase)) {
                    MessageBox.Show(this, "RefBoard şu an açık. Kapatıp tekrar \"Kur\"a bas.", "RefBoard"); return;
                }
            } catch { }
        }
        install.Enabled = change.Enabled = folder.Enabled = desktop.Enabled = importData.Enabled = false;
        bool wantDesktop = desktop.Checked, wantImport = importData.Visible && importData.Checked;
        new Thread(() => {
            try {
                Run(wantDesktop, wantImport);
                BeginInvoke(new Action(() => { install.Visible = false; open.Visible = true; open.Focus(); }));
            } catch (Exception ex) {
                Ui("Hata: " + ex.Message, -1);
                BeginInvoke(new Action(() => { install.Enabled = change.Enabled = folder.Enabled = true; install.Text = "Tekrar dene"; }));
            }
        }) { IsBackground = true }.Start();
    }

    // Unattended install: RefBoard-Setup.exe --silent [--dir <folder>] [--no-desktop] [--import]
    public int RunSilent(string dir, bool wantDesktop, bool wantImport) {
        root = (string.IsNullOrEmpty(dir) ? folder.Text : dir).Trim().TrimEnd('\\');
        try { Run(wantDesktop, wantImport && legacyData != ""); return 0; }
        catch (Exception ex) { Ui("Hata: " + ex.Message, -1); return 1; }
    }

    void Run(bool wantDesktop, bool wantImport) {
        Ui("Sürüm bilgisi alınıyor…", 0.01);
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
        foreach (var part in new[] { Tuple.Create(app, appDir, "RefBoard " + ver), Tuple.Create(rt, rtDir, "Python ve bileşenler") }) {
            if (File.Exists(Path.Combine(part.Item2, ".complete"))) continue;
            string file = (string)part.Item1["file"];
            string zip = Path.Combine(dl, file);
            long size = Convert.ToInt64(part.Item1["size"]);
            long baseDone = done;
            Download(Join(feed, file), zip, (string)part.Item1["sha256"], n =>
                Ui(part.Item3 + " indiriliyor… " + ((baseDone + n) / 1048576) + " / " + (Math.Max(total, 1) / 1048576) + " MB",
                   0.02 + 0.78 * (baseDone + n) / Math.Max(total, 1)));
            done += size;
            Ui(part.Item3 + " açılıyor…", -1);
            Extract(zip, part.Item2);
            File.Delete(zip);
        }

        Ui("Uygulama dosyaları yerleştiriliyor…", 0.82);
        string shell = Path.Combine(appDir, "shell");
        foreach (string f in Directory.GetFiles(shell)) File.Copy(f, Path.Combine(root, Path.GetFileName(f)), true);

        var cur = new StringBuilder();
        cur.Append("version=" + ver + "\n");
        cur.Append("sequence=" + latest["sequence"] + "\n");
        cur.Append("app=app\\" + ver + "\n");
        cur.Append("runtime=runtime\\" + rt["id"] + "\n");
        File.WriteAllText(Path.Combine(root, "current.txt"), cur.ToString(), new UTF8Encoding(false));
        try { File.Delete(Path.Combine(root, "updates", "pending.txt")); } catch { }

        string data = Path.Combine(root, "data");
        if (wantImport && !Directory.Exists(Path.Combine(data, "projects"))) {
            Ui("Panoların ve görsellerin kopyalanıyor…", 0.85);
            CopyDir(legacyData, data, 0.85, 0.97);
        }
        Directory.CreateDirectory(data);

        if (Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1") {  // tests: leave the PC untouched
            Ui("Kuruldu (deneme): RefBoard " + ver + " → " + root, 1.0);
            return;
        }
        Ui("Kısayollar ve kaldırma kaydı oluşturuluyor…", 0.97);
        string exe = Path.Combine(root, "RefBoard.exe");
        Shortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "RefBoard.lnk"), exe, root);
        if (wantDesktop) Shortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "RefBoard.lnk"), exe, root);
        using (var k = Registry.CurrentUser.CreateSubKey(UninstallKey)) {
            k.SetValue("DisplayName", "RefBoard");
            k.SetValue("DisplayVersion", ver);
            k.SetValue("Publisher", "RefBoard");
            k.SetValue("DisplayIcon", exe + ",0");
            k.SetValue("InstallLocation", root);
            k.SetValue("UninstallString", "\"" + exe + "\" --uninstall");
            k.SetValue("NoModify", 1, RegistryValueKind.DWord);
            k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        Directory.CreateDirectory(Path.Combine(LocalApp, "RefBoard"));
        File.WriteAllText(Path.Combine(LocalApp, "RefBoard", "install.json"),
            "{\"root\": " + new JavaScriptSerializer().Serialize(root) + "}", new UTF8Encoding(false));
        Ui("Kuruldu: RefBoard " + ver + " → " + root, 1.0);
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
        using (var wc = new WebClient()) {
            wc.Headers.Add("User-Agent", "RefBoard-Setup");
            return wc.DownloadData(url);
        }
    }

    static void Download(string url, string dest, string sha256, Action<long> progress) {
        string tmp = dest + ".part";
        Stream src;
        if (url.Contains("://")) {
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
            if (hex != sha256.ToLowerInvariant()) throw new Exception(Path.GetFileName(dest) + " bozuk indi (sha256 tutmadı); tekrar dene.");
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

    void CopyDir(string src, string dst, double from, double to) {
        var files = Directory.GetFiles(src, "*", SearchOption.AllDirectories);
        int i = 0;
        foreach (string f in files) {
            i++;
            string rel = f.Substring(src.TrimEnd('\\').Length + 1);
            if (rel.StartsWith("webview2_profile", StringComparison.OrdinalIgnoreCase) ||
                rel.Equals("runtime.json", StringComparison.OrdinalIgnoreCase) ||
                rel.Equals("AGENT_GUIDE.md", StringComparison.OrdinalIgnoreCase)) continue;
            string t = Path.Combine(dst, rel);
            Directory.CreateDirectory(Path.GetDirectoryName(t));
            File.Copy(f, t, true);
            if (i % 25 == 0) Ui("Panoların ve görsellerin kopyalanıyor… " + i + " / " + files.Length, from + (to - from) * i / files.Length);
        }
    }

    static void Shortcut(string lnk, string target, string workDir) {
        Type t = Type.GetTypeFromProgID("WScript.Shell");
        object sh = Activator.CreateInstance(t);
        object sc = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, sh, new object[] { lnk });
        Type st = sc.GetType();
        st.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { target });
        st.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { workDir });
        st.InvokeMember("IconLocation", BindingFlags.SetProperty, null, sc, new object[] { target + ",0" });
        st.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { "RefBoard" });
        st.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, null);
        Marshal.FinalReleaseComObject(sc);
        Marshal.FinalReleaseComObject(sh);
    }
}

static class Program {
    [STAThread]
    static void Main(string[] args) {
        ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072; // TLS 1.2 for GitHub
        string feed = Environment.GetEnvironmentVariable("REFBOARD_FEED");
        for (int i = 0; i < args.Length - 1; i++) if (args[i] == "--feed") feed = args[i + 1];
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        var form = new SetupForm(string.IsNullOrEmpty(feed) ? "https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json" : feed);
        if (Array.IndexOf(args, "--silent") >= 0) {
            string dir = null, log = null;
            for (int i = 0; i < args.Length - 1; i++) { if (args[i] == "--dir") dir = args[i + 1]; if (args[i] == "--log") log = args[i + 1]; }
            form.SilentLog = log ?? Path.Combine(Path.GetTempPath(), "RefBoard-Setup.log");
            Environment.Exit(form.RunSilent(dir, Array.IndexOf(args, "--no-desktop") < 0, Array.IndexOf(args, "--import") >= 0));
        }
        Application.Run(form);
    }
}
