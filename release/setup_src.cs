// RefBoard-Setup.exe — downloads the latest RefBoard from the GitHub "feed" release and installs it
// per user (no admin) into a folder the user picks, then starts it. Later updates are done by RefBoard itself.
// C# 5, .NET Framework 4.x. Build: see release/release.py (embeds RefBoard.ico as a resource).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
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
[assembly: AssemblyVersion("1.1.0.0")]

// ---------- Windows' modern folder picker (the same one Explorer uses) ----------
[ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IShellItem {
    void BindToHandler();
    void GetParent();
    void GetDisplayName(uint sigdnName, [MarshalAs(UnmanagedType.LPWStr)] out string ppszName);
    void GetAttributes();
    void Compare();
}

[ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")]
class FileOpenDialogRCW { }

[ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileDialog {
    [PreserveSig] int Show(IntPtr parent);
    void SetFileTypes();
    void SetFileTypeIndex();
    void GetFileTypeIndex();
    void Advise();
    void Unadvise();
    void SetOptions(uint fos);
    void GetOptions(out uint pfos);
    void SetDefaultFolder(IShellItem psi);
    void SetFolder(IShellItem psi);
    void GetFolder(out IShellItem ppsi);
    void GetCurrentSelection(out IShellItem ppsi);
    void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string pszName);
    void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string pszName);
    void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string pszTitle);
    void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string pszText);
    void SetFileNameLabel();
    void GetResult(out IShellItem ppsi);
}

static class FolderPicker {
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHCreateItemFromParsingName([MarshalAs(UnmanagedType.LPWStr)] string path, IntPtr pbc,
        [MarshalAs(UnmanagedType.LPStruct)] Guid riid, [MarshalAs(UnmanagedType.Interface)] out IShellItem item);

    public static string Pick(IntPtr owner, string initialDir, string title) {
        var dlg = (IFileDialog)new FileOpenDialogRCW();
        try {
            uint opts;
            dlg.GetOptions(out opts);
            dlg.SetOptions(opts | 0x20 | 0x40);  // FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM
            dlg.SetTitle(title);
            dlg.SetOkButtonLabel("Bu klasöre kur");
            while (!string.IsNullOrEmpty(initialDir) && !Directory.Exists(initialDir)) initialDir = Path.GetDirectoryName(initialDir);
            if (!string.IsNullOrEmpty(initialDir)) {
                try { IShellItem f; SHCreateItemFromParsingName(initialDir, IntPtr.Zero, typeof(IShellItem).GUID, out f); dlg.SetFolder(f); } catch { }
            }
            if (dlg.Show(owner) == 0) {
                IShellItem r; dlg.GetResult(out r);
                string path; r.GetDisplayName(0x80058000, out path);  // SIGDN_FILESYSPATH
                return path ?? "";
            }
        } catch { }
        finally { Marshal.ReleaseComObject(dlg); }
        return "";
    }
}

// ---------- small custom-drawn controls ----------
class FlatButton : Button {
    public FlatButton(string text, Color baseColor, Color hover) {
        Text = text;
        FlatStyle = FlatStyle.Flat; FlatAppearance.BorderSize = 0;
        FlatAppearance.MouseOverBackColor = hover; FlatAppearance.MouseDownBackColor = hover;
        BackColor = baseColor; ForeColor = Color.White; Cursor = Cursors.Hand;
        Font = new Font("Segoe UI Semibold", 10f);
    }
}

class SlimProgress : Control {
    double value;
    public double Value { get { return value; } set { this.value = Math.Max(0, Math.Min(1, value)); Invalidate(); } }
    public SlimProgress() { DoubleBuffered = true; Height = 6; }
    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics; g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(Parent.BackColor);
        using (var bg = new SolidBrush(Color.FromArgb(36, 40, 52))) Fill(g, bg, Width);
        int w = (int)(Width * value);
        if (w > 0) using (var fg = new LinearGradientBrush(new Rectangle(0, 0, Math.Max(w, 2), Height), Color.FromArgb(59, 130, 246), Color.FromArgb(139, 92, 246), 0f)) Fill(g, fg, w);
    }
    void Fill(Graphics g, Brush b, int w) {
        using (var p = new GraphicsPath()) {
            int r = Height;
            p.AddArc(0, 0, r, r, 90, 180); p.AddArc(Math.Max(0, w - r), 0, r, r, 270, 180); p.CloseFigure();
            g.FillPath(b, p);
        }
    }
}

class SetupForm : Form {
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\RefBoard";

    static readonly Color Bg = Color.FromArgb(15, 17, 23), Card = Color.FromArgb(24, 27, 36), Line = Color.FromArgb(44, 49, 63),
        Fg = Color.FromArgb(232, 234, 242), Muted = Color.FromArgb(140, 147, 166),
        Blue = Color.FromArgb(37, 99, 235), BlueHover = Color.FromArgb(59, 118, 245),
        Gray = Color.FromArgb(38, 42, 54), GrayHover = Color.FromArgb(52, 57, 72);

    readonly string feed;
    readonly Label folderText, status;
    readonly CheckBox desktop;
    readonly FlatButton change, install;
    readonly SlimProgress bar;
    readonly Panel folderBox;
    string root = "";
    public string SilentLog = null;  // --silent: no window, progress goes to this file

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int a, ref int v, int s);

    public SetupForm(string feed) {
        this.feed = feed;
        Text = "RefBoard Kurulumu";
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(560, 340);
        BackColor = Bg; ForeColor = Fg;
        Font = new Font("Segoe UI", 9.75f);
        Icon small = LoadIcon(32);
        if (small != null) Icon = small;

        // header: big icon + title
        var logo = new PictureBox { Location = new Point(32, 30), Size = new Size(56, 56), SizeMode = PictureBoxSizeMode.Zoom, BackColor = Bg };
        logo.Image = LoadLogo();
        Controls.Add(logo);
        Controls.Add(new Label { Text = "RefBoard", Font = new Font("Segoe UI Semibold", 20f), AutoSize = true, Location = new Point(100, 28), BackColor = Bg });
        Controls.Add(new Label { Text = "Referans panon. Kurulduktan sonra kendini güncel tutar.", ForeColor = Muted, AutoSize = true, Location = new Point(103, 66), BackColor = Bg });

        // install folder "card"
        Controls.Add(new Label { Text = "KURULUM KLASÖRÜ", Font = new Font("Segoe UI Semibold", 8.25f), ForeColor = Muted, AutoSize = true, Location = new Point(32, 116), BackColor = Bg });
        folderBox = new Panel { Location = new Point(32, 138), Size = new Size(496, 44), BackColor = Card };
        folderBox.Paint += (s, e) => { using (var p = new Pen(Line)) e.Graphics.DrawRectangle(p, 0, 0, folderBox.Width - 1, folderBox.Height - 1); };
        folderText = new Label { AutoSize = false, AutoEllipsis = true, Location = new Point(14, 1), Size = new Size(368, 42), TextAlign = ContentAlignment.MiddleLeft, BackColor = Card, ForeColor = Fg, Cursor = Cursors.Hand };
        change = new FlatButton("Değiştir…", Gray, GrayHover) { Location = new Point(392, 7), Size = new Size(96, 30), Font = new Font("Segoe UI", 9.5f) };
        change.Click += (s, e) => PickFolder();
        folderText.Click += (s, e) => PickFolder();
        folderBox.Controls.Add(folderText); folderBox.Controls.Add(change);
        Controls.Add(folderBox);

        desktop = new CheckBox { Text = "Masaüstüne kısayol koy", Checked = true, AutoSize = true, Location = new Point(33, 196), BackColor = Bg, Cursor = Cursors.Hand };
        Controls.Add(desktop);

        bar = new SlimProgress { Location = new Point(32, 244), Width = 496, Visible = false };
        status = new Label { Text = "", ForeColor = Muted, AutoSize = false, AutoEllipsis = true, Size = new Size(496, 22), Location = new Point(30, 256), BackColor = Bg };
        Controls.Add(bar); Controls.Add(status);

        install = new FlatButton("Kur", Blue, BlueHover) { Location = new Point(388, 286), Size = new Size(140, 36) };
        install.Click += (s, e) => Start();
        Controls.Add(install);
        AcceptButton = install;

        Prefill();
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try { int d = 1; DwmSetWindowAttribute(Handle, 20, ref d, 4); int c = 0x00171110; DwmSetWindowAttribute(Handle, 35, ref c, 4); } catch { }
    }

    // The largest picture in RefBoard.ico (PNG frames can't go through Icon.ToBitmap).
    static Image LoadLogo() {
        try {
            byte[] ico;
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("RefBoard.ico"))
            using (var ms = new MemoryStream()) { s.CopyTo(ms); ico = ms.ToArray(); }
            int count = BitConverter.ToUInt16(ico, 4), best = -1, bestW = 0;
            for (int i = 0; i < count; i++) {
                int w = ico[6 + i * 16]; if (w == 0) w = 256;
                if (w > bestW) { bestW = w; best = i; }
            }
            int size = BitConverter.ToInt32(ico, 6 + best * 16 + 8), off = BitConverter.ToInt32(ico, 6 + best * 16 + 12);
            if (ico[off] == 0x89 && ico[off + 1] == 0x50) return Image.FromStream(new MemoryStream(ico, off, size));
            using (var s2 = new MemoryStream(ico)) return new Icon(s2, bestW, bestW).ToBitmap();
        } catch { return null; }
    }

    static Icon LoadIcon(int size) {
        try {
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("RefBoard.ico"))
                if (s != null) return new Icon(s, size, size);
        } catch { }
        try { return Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { return null; }
    }

    static string LocalApp { get { return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData); } }

    void SetFolder(string path) { root = path.Trim().TrimEnd('\\'); folderText.Text = root; }

    void Prefill() {
        string def = Path.Combine(LocalApp, "Programs", "RefBoard");
        try {
            var info = Json(File.ReadAllText(Path.Combine(LocalApp, "RefBoard", "install.json")));
            string r = (string)info["root"];
            if (File.Exists(Path.Combine(r, "current.txt"))) { def = r; install.Text = "Yeniden kur"; }
        } catch { }
        SetFolder(def);
    }

    void PickFolder() {
        if (!change.Enabled) return;
        string p = FolderPicker.Pick(Handle, root, "RefBoard'un kurulacağı yeri seç");
        if (string.IsNullOrEmpty(p)) return;
        // Picking "D:\" or "D:\Programlar" installs into "...\RefBoard" inside it.
        SetFolder(Path.GetFileName(p.TrimEnd('\\')).Equals("RefBoard", StringComparison.OrdinalIgnoreCase) ? p : Path.Combine(p, "RefBoard"));
    }

    void Ui(string text, double frac) {
        if (SilentLog != null) { try { File.AppendAllText(SilentLog, text + "\r\n"); } catch { } return; }
        BeginInvoke(new Action(() => {
            status.Text = text;
            if (frac >= 0) bar.Value = frac;
        }));
    }

    void Start() {
        if (root.Length < 3 || !Path.IsPathRooted(root)) { MessageBox.Show(this, "Geçerli bir klasör seç.", "RefBoard"); return; }
        foreach (var p in Process.GetProcessesByName("RefBoard")) {
            try {
                if (Path.GetDirectoryName(p.MainModule.FileName).TrimEnd('\\').Equals(root, StringComparison.OrdinalIgnoreCase)) {
                    MessageBox.Show(this, "RefBoard şu an açık. Kapatıp tekrar dene.", "RefBoard"); return;
                }
            } catch { }
        }
        install.Enabled = change.Enabled = desktop.Enabled = false;
        install.Text = "Kuruluyor…";
        bar.Visible = true;
        bool wantDesktop = desktop.Checked;
        new Thread(() => {
            try {
                Run(wantDesktop);
                BeginInvoke(new Action(() => {
                    // done: start RefBoard and get out of the way
                    try { Process.Start(new ProcessStartInfo(Path.Combine(root, "RefBoard.exe")) { WorkingDirectory = root }); } catch { }
                    var t = new System.Windows.Forms.Timer { Interval = 900 };
                    t.Tick += (s, e) => { t.Stop(); Close(); };
                    t.Start();
                }));
            } catch (Exception ex) {
                Ui("Hata: " + ex.Message, -1);
                BeginInvoke(new Action(() => { install.Enabled = change.Enabled = true; install.Text = "Tekrar dene"; }));
            }
        }) { IsBackground = true }.Start();
    }

    // Unattended install: RefBoard-Setup.exe --silent [--dir <folder>] [--no-desktop] [--log <file>]
    public int RunSilent(string dir, bool wantDesktop) {
        if (!string.IsNullOrEmpty(dir)) SetFolder(dir);
        try { Run(wantDesktop); return 0; }
        catch (Exception ex) { Ui("Hata: " + ex.Message, -1); return 1; }
    }

    void Run(bool wantDesktop) {
        Ui("Sürüm bilgisi alınıyor…", 0.02);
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
        foreach (var part in new[] { Tuple.Create(app, appDir, "RefBoard " + ver), Tuple.Create(rt, rtDir, "Bileşenler") }) {
            if (File.Exists(Path.Combine(part.Item2, ".complete"))) continue;
            string file = (string)part.Item1["file"];
            string zip = Path.Combine(dl, file);
            long size = Convert.ToInt64(part.Item1["size"]);
            long baseDone = done;
            Download(Join(feed, file), zip, (string)part.Item1["sha256"], n =>
                Ui(part.Item3 + " indiriliyor… " + ((baseDone + n) / 1048576) + " / " + Math.Max(1, total / 1048576) + " MB",
                   0.04 + 0.80 * (baseDone + n) / Math.Max(total, 1)));
            done += size;
            Ui(part.Item3 + " yerleştiriliyor…", -1);
            Extract(zip, part.Item2);
            File.Delete(zip);
        }

        Ui("Son dokunuşlar…", 0.9);
        foreach (string f in Directory.GetFiles(Path.Combine(appDir, "shell"))) File.Copy(f, Path.Combine(root, Path.GetFileName(f)), true);
        var cur = new StringBuilder();
        cur.Append("version=" + ver + "\n");
        cur.Append("sequence=" + latest["sequence"] + "\n");
        cur.Append("app=app\\" + ver + "\n");
        cur.Append("runtime=runtime\\" + rt["id"] + "\n");
        File.WriteAllText(Path.Combine(root, "current.txt"), cur.ToString(), new UTF8Encoding(false));
        try { File.Delete(Path.Combine(root, "updates", "pending.txt")); } catch { }
        Directory.CreateDirectory(Path.Combine(root, "data"));

        if (Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1") {  // tests: leave the PC untouched
            Ui("Kuruldu (deneme): RefBoard " + ver + " → " + root, 1.0);
            return;
        }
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
        Ui("Kuruldu. RefBoard açılıyor…", 1.0);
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
        if (string.IsNullOrEmpty(feed)) feed = "https://github.com/krstalacam/RefBoard/releases/download/feed/latest.json";
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        var form = new SetupForm(feed);
        if (Array.IndexOf(args, "--silent") >= 0) {
            string dir = null, log = null;
            for (int i = 0; i < args.Length - 1; i++) { if (args[i] == "--dir") dir = args[i + 1]; if (args[i] == "--log") log = args[i + 1]; }
            form.SilentLog = log ?? Path.Combine(Path.GetTempPath(), "RefBoard-Setup.log");
            Environment.Exit(form.RunSilent(dir, Array.IndexOf(args, "--no-desktop") < 0));
        }
        Application.Run(form);
    }
}
