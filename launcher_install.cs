// RefBoard launcher — installed-copy support: paths, applying a staged update (with the
// "RefBoard güncelleniyor" screen, health check and rollback), self-update, uninstall.
// C# 5 (compiled with the .NET Framework csc.exe), no external libraries.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Install {
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\RefBoard";
    const string AppPathsKey = @"Software\Microsoft\Windows\CurrentVersion\App Paths\RefBoard.exe";

    // Start menu (+ desktop) shortcut, "Uygulamalar" entry and %LOCALAPPDATA%\RefBoard\install.json for <root>.
    public static void Register(string root, bool desktop) {
        if (Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1") return;  // tests: leave the PC untouched
        string exe = Path.Combine(root, "RefBoard.exe");
        Shortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "RefBoard.lnk"), exe, root);
        if (desktop) Shortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "RefBoard.lnk"), exe, root);
        string ver = Get(ReadKv(Path.Combine(root, "current.txt")), "version");
        using (var k = Registry.CurrentUser.CreateSubKey(UninstallKey)) {
            k.SetValue("DisplayName", "RefBoard");
            if (ver != "") k.SetValue("DisplayVersion", ver);
            k.SetValue("Publisher", "RefBoard");
            k.SetValue("DisplayIcon", exe + ",0");
            k.SetValue("InstallLocation", root);
            k.SetValue("UninstallString", "\"" + exe + "\" --uninstall");
            k.SetValue("NoModify", 1, RegistryValueKind.DWord);
            k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        UpdateRegisteredVersion(root, ver);
    }

    // Keeps Windows "Uygulamalar" DisplayVersion and install.json in sync after auto-updates.
    public static void UpdateRegisteredVersion(string root, string ver) {
        if (Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1") return;
        try {
            if (!string.IsNullOrEmpty(ver)) {
                using (var k = Registry.CurrentUser.OpenSubKey(UninstallKey, true) ?? Registry.CurrentUser.CreateSubKey(UninstallKey)) {
                    if (k != null) k.SetValue("DisplayVersion", ver);
                }
            }
        } catch { }
        try {
            using (var k = Registry.CurrentUser.CreateSubKey(@"Software\RefBoard")) {
                if (k != null && !string.IsNullOrEmpty(root)) k.SetValue("LastInstallDir", root.TrimEnd('\\'));
            }
        } catch { }
        try {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            Directory.CreateDirectory(Path.Combine(local, "RefBoard"));
            string escRoot = root.Replace("\\", "\\\\").Replace("\"", "\\\"");
            string escVer = (ver ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");
            File.WriteAllText(Path.Combine(local, "RefBoard", "install.json"),
                "{\"root\": \"" + escRoot + "\", \"version\": \"" + escVer + "\"}", new UTF8Encoding(false));
        } catch { }
        RefreshShortcuts(root);
    }

    // Ensures Start Menu (and existing Desktop) shortcuts carry System.AppUserModel.ID = RefBoard.Studio.Desktop.
    public static void RefreshShortcuts(string root) {
        if (Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1") return;
        try {
            string exe = Path.Combine(root, "RefBoard.exe");
            if (!File.Exists(exe)) return;
            Shortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "RefBoard.lnk"), exe, root);
            string desk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "RefBoard.lnk");
            if (File.Exists(desk)) Shortcut(desk, exe, root);
            using (var ap = Registry.CurrentUser.CreateSubKey(AppPathsKey)) {
                if (ap != null) { ap.SetValue("", exe); ap.SetValue("Path", root); }
            }
        } catch { }
    }

    // Gracefully closes any running RefBoard processes launched from <root> (except the caller).
    public static void CloseRunningCopies(string root) {
        string normRoot = root.TrimEnd('\\') + "\\";
        int selfPid = Process.GetCurrentProcess().Id;
        var mine = new List<Process>();
        foreach (var p in Process.GetProcesses()) {
            try {
                if (p.Id == selfPid) continue;
                string f = p.MainModule.FileName;
                if (f.StartsWith(normRoot, StringComparison.OrdinalIgnoreCase)) mine.Add(p);
            } catch { }
        }
        if (mine.Count == 0) return;
        foreach (var p in mine) { try { p.CloseMainWindow(); } catch { } }
        var until = DateTime.Now.AddSeconds(5);
        while (DateTime.Now < until) {
            bool anyAlive = false;
            foreach (var p in mine) { try { if (!p.HasExited) anyAlive = true; } catch { } }
            if (!anyAlive) break;
            Thread.Sleep(200);
        }
        foreach (var p in mine) { try { if (!p.HasExited) { p.Kill(); p.WaitForExit(1500); } } catch { } }
        Thread.Sleep(350);
    }

    const string AppModelId = "RefBoard.Studio.Desktop";

    [DllImport("shell32.dll")]
    static extern void SHChangeNotify(int wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);

    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLinkCoClass { }

    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellLinkW {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cchMaxPath, IntPtr pfd, uint fFlags);
        void GetIDList(out IntPtr ppidl);
        void SetIDList(IntPtr pidl);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cchMaxName);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cchMaxPath);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cchMaxPath);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
        void GetHotkey(out short pwHotkey);
        void SetHotkey(short wHotkey);
        void GetShowCmd(out int piShowCmd);
        void SetShowCmd(int iShowCmd);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cchIconPath, out int piIcon);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, uint dwReserved);
        void Resolve(IntPtr hwnd, uint fFlags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
    }

    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    struct PROPERTYKEY {
        public Guid fmtid;
        public uint pid;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct PROPVARIANT {
        public ushort vt;
        public ushort r1;
        public ushort r2;
        public ushort r3;
        public IntPtr ptr;
        public IntPtr ptr2;
    }

    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        void GetCount(out uint cProps);
        void GetAt(uint iProp, out PROPERTYKEY pkey);
        void GetValue(ref PROPERTYKEY key, out PROPVARIANT pv);
        void SetValue(ref PROPERTYKEY key, ref PROPVARIANT pv);
        void Commit();
    }

    static void Shortcut(string lnk, string target, string workDir) {
        var link = (IShellLinkW)new ShellLinkCoClass();
        IntPtr strPtr = IntPtr.Zero;
        try {
            link.SetPath(target);
            link.SetWorkingDirectory(workDir);
            link.SetIconLocation(target, 0);
            link.SetDescription("RefBoard");
            var store = (IPropertyStore)link;
            var key = new PROPERTYKEY { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
            strPtr = Marshal.StringToCoTaskMemUni(AppModelId);
            var pv = new PROPVARIANT { vt = 31 /* VT_LPWSTR */, ptr = strPtr };
            store.SetValue(ref key, ref pv);
            store.Commit();
            ((IPersistFile)link).Save(lnk, true);
            try { SHChangeNotify(0x08000000, 0, IntPtr.Zero, IntPtr.Zero); } catch { }
        } finally {
            if (strPtr != IntPtr.Zero) Marshal.FreeCoTaskMem(strPtr);
            Marshal.FinalReleaseComObject(link);
        }
    }

    // A throw-away %TEMP%\<prefix>… copy of the launcher removes itself after this process has exited.
    public static void RemoveTempCopy(string dir, string prefix) {
        if (string.IsNullOrEmpty(dir)) return;
        try {
            dir = Path.GetFullPath(dir).TrimEnd('\\');
            string temp = Path.GetFullPath(Path.GetTempPath()).TrimEnd('\\');
            if (!dir.StartsWith(temp + "\\", StringComparison.OrdinalIgnoreCase) || !Path.GetFileName(dir).StartsWith(prefix)) return;
            Process.Start(new ProcessStartInfo("cmd.exe", "/c ping -n 4 127.0.0.1 >nul & rmdir /s /q \"" + dir + "\"") {
                CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden, UseShellExecute = false });
        } catch { }
    }

    // Installed when current.txt sits next to the exe; otherwise a source folder (server.py beside the exe).
    public static bool IsInstalled(string root) { return File.Exists(Path.Combine(root, "current.txt")); }

    public static Dictionary<string, string> ReadKv(string path) {
        var d = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        try {
            foreach (string line in File.ReadAllLines(path, Encoding.UTF8)) {
                int i = line.IndexOf('=');
                if (i > 0) d[line.Substring(0, i).Trim()] = line.Substring(i + 1).Trim();
            }
        } catch { }
        return d;
    }

    public static void WriteKv(string path, Dictionary<string, string> d) {
        var sb = new StringBuilder();
        foreach (var kv in d) if (kv.Value != null) sb.Append(kv.Key + "=" + kv.Value + "\n");
        string tmp = path + ".tmp";
        File.WriteAllText(tmp, sb.ToString(), new UTF8Encoding(false));
        if (File.Exists(path)) File.Delete(path);
        File.Move(tmp, path);
    }

    public static string Get(Dictionary<string, string> d, string k) {
        string v; return d.TryGetValue(k, out v) ? v : "";
    }

    public static string PythonExe(string root, Dictionary<string, string> cur) {
        return Path.Combine(root, Get(cur, "runtime"), "python.exe");
    }

    public static string AppDir(string root, Dictionary<string, string> cur) {
        return Path.Combine(root, Get(cur, "app"));
    }

    // Stops any RefBoard server python/pythonw processes running from <root>\runtime\.
    public static void StopServerProcesses(string root) {
        string rtPrefix = Path.Combine(root.TrimEnd('\\'), "runtime") + "\\";
        foreach (var p in Process.GetProcesses()) {
            try {
                string f = p.MainModule.FileName;
                if (f.StartsWith(rtPrefix, StringComparison.OrdinalIgnoreCase)) {
                    p.Kill();
                    p.WaitForExit(1500);
                }
            } catch { }
        }
    }

    // Leftovers of a launcher self-update (the running exe/dlls were renamed, not overwritten).
    public static void CleanOldFiles(string root) {
        try { foreach (string f in Directory.GetFiles(root, "*.old")) { try { File.Delete(f); } catch { } } } catch { }
    }

    public static int FreePort(int preferred) {
        for (int p = preferred; p < preferred + 40; p++) {
            TcpListener l = null;
            try { l = new TcpListener(IPAddress.Loopback, p); l.Start(); return p; }
            catch { } finally { if (l != null) try { l.Stop(); } catch { } }
        }
        var t = new TcpListener(IPAddress.Loopback, 0); t.Start();
        int port = ((IPEndPoint)t.LocalEndpoint).Port; t.Stop(); return port;
    }

    // Windows refuses a connection to a closed loopback port only after ~2 s, so an HTTP request to a server that is
    // still starting always burns its whole timeout. A bare socket answers in a few ms when the port is open.
    public static bool IsListening(int port) {
        using (var probe = new System.Net.Sockets.TcpClient()) {
            try {
                IAsyncResult attempt = probe.BeginConnect("127.0.0.1", port, null, null);
                return attempt.AsyncWaitHandle.WaitOne(150) && probe.Connected;
            } catch { return false; }
        }
    }

    public static string Health(int port) {
        if (!IsListening(port)) return "";
        try {
            var req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/api/health");
            req.Timeout = 1000;
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream())) return sr.ReadToEnd();
        } catch { return ""; }
    }
}

// Thin rounded progress bar with RefBoard's blue-violet gradient.
class SlimBar : Control {
    double value;
    public double Value { get { return value; } set { this.value = Math.Max(0, Math.Min(1, value)); Invalidate(); } }
    public SlimBar() { SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true); }
    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics; g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(Parent.BackColor);
        using (var bg = new SolidBrush(Color.FromArgb(36, 40, 54))) Pill(g, bg, Width);
        int w = (int)(Width * value);
        if (w > 0)
            using (var fg = new LinearGradientBrush(new Rectangle(0, 0, Width, Height), Color.FromArgb(59, 130, 246), Color.FromArgb(139, 92, 246), 0f))
                Pill(g, fg, Math.Max(w, Height));
    }
    void Pill(Graphics g, Brush b, int w) {
        using (var p = new GraphicsPath()) {
            int r = Height;
            p.AddArc(0, 0, r - 1, r - 1, 90, 180); p.AddArc(w - r, 0, r - 1, r - 1, 270, 180); p.CloseFigure();
            g.FillPath(b, p);
        }
    }
}

// The screen shown while a downloaded update is switched in. Reads nothing from the network:
// the server already downloaded and verified everything into app\<ver> and runtime\<id>.
// Small borderless status window (rounded on Windows 11): logo, title, one line of progress text, a slim bar.
// Used for "RefBoard güncelleniyor" and "RefBoard taşınıyor"; Work() runs on a background thread once shown.
class StatusScreen : Form {
    readonly Label step;
    readonly SlimBar bar;
    static readonly Color Bg = Color.FromArgb(17, 19, 26), Edge = Color.FromArgb(44, 48, 62), Muted = Color.FromArgb(150, 156, 174);

    public StatusScreen(string iconDir, string title, string note) {
        Text = title;
        FormBorderStyle = FormBorderStyle.None;  // own frame: rounded (Windows 11), no sharp system chrome
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(460, 176);
        BackColor = Bg;
        ForeColor = Color.FromArgb(232, 234, 242);
        Font = new Font("Segoe UI", 9.5f);
        DoubleBuffered = true;
        TopMost = true;
        ShowInTaskbar = true;
        string ico = Path.Combine(iconDir, "RefBoard.ico");
        try { if (File.Exists(ico)) Icon = new Icon(ico); } catch { }

        var logo = new PictureBox { Location = new Point(30, 30), Size = new Size(52, 52), SizeMode = PictureBoxSizeMode.Zoom, BackColor = Bg, Image = Theme.LoadLogo(ico) };
        var head = new Label { Text = title, Font = new Font("Segoe UI Semibold", 15f), AutoSize = true, Location = new Point(98, 30), BackColor = Bg };
        step = new Label { Text = "Hazırlanıyor…", AutoSize = false, AutoEllipsis = true, Size = new Size(330, 22), Location = new Point(100, 62), ForeColor = Muted, BackColor = Bg };
        bar = new SlimBar { Location = new Point(30, 112), Size = new Size(400, 6) };
        var foot = new Label { Text = note, Font = new Font("Segoe UI", 8.75f), AutoSize = true, Location = new Point(28, 132), ForeColor = Color.FromArgb(110, 116, 134), BackColor = Bg };
        Controls.Add(logo); Controls.Add(head); Controls.Add(step); Controls.Add(bar); Controls.Add(foot);
        // borderless: drag anywhere to move it
        MouseDown += (s, e) => { if (e.Button == MouseButtons.Left) { Native.ReleaseCapture(); Native.SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero); } };
        Shown += (s, e) => new Thread(Work) { IsBackground = true }.Start();
    }

    protected virtual void Work() { }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try { int dark = 1; Native.DwmSetWindowAttribute(Handle, 20, ref dark, sizeof(int)); } catch { }
        try { int round = 2; Native.DwmSetWindowAttribute(Handle, 33, ref round, sizeof(int)); } catch { }  // DWMWCP_ROUND
        try { int edge = 0x003E302C; Native.DwmSetWindowAttribute(Handle, 34, ref edge, sizeof(int)); } catch { }  // border colour (BGR)
    }

    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);
        using (var p = new Pen(Edge)) e.Graphics.DrawRectangle(p, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1);
    }

    protected void Ui(string text, int pct) {
        try { BeginInvoke(new Action(() => { step.Text = text; bar.Value = Math.Max(bar.Value, Math.Min(100, pct) / 100.0); })); } catch { }
    }
}

class UpdateScreen : StatusScreen {
    readonly string root;
    public bool LauncherReplaced;

    public UpdateScreen(string root) : base(root, "RefBoard güncelleniyor", "Panoların ve görsellerin olduğu gibi kalır.") {
        this.root = root;
    }

    protected override void Work() { Run(); }

    void Run() {
        string curFile = Path.Combine(root, "current.txt");
        string pendFile = Path.Combine(root, "updates", "pending.txt");
        string resultFile = Path.Combine(root, "updates", "last-result.txt");
        var cur = Install.ReadKv(curFile);
        var pend = Install.ReadKv(pendFile);
        string ver = Install.Get(pend, "version");
        try {
            Ui("Yeni sürüm denetleniyor (" + ver + ")…", 8);
            string newApp = Path.Combine(root, Install.Get(pend, "app"));
            string newRt = Path.Combine(root, Install.Get(pend, "runtime"));
            if (!File.Exists(Path.Combine(newApp, ".complete")) || !File.Exists(Path.Combine(newApp, "server.py"))
                || !File.Exists(Path.Combine(newRt, ".complete")) || !File.Exists(Path.Combine(newRt, "python.exe"))) {
                File.Delete(pendFile);  // incomplete download: the server fetches it again
                Done(null);
                return;
            }

            Ui("Yeni sürüme geçiliyor…", 22);
            var next = new Dictionary<string, string>();
            next["version"] = ver;
            next["sequence"] = Install.Get(pend, "sequence");
            next["app"] = Install.Get(pend, "app");
            next["runtime"] = Install.Get(pend, "runtime");
            next["prev_version"] = Install.Get(cur, "version");
            next["prev_sequence"] = Install.Get(cur, "sequence");
            next["prev_app"] = Install.Get(cur, "app");
            next["prev_runtime"] = Install.Get(cur, "runtime");
            Install.WriteKv(curFile, next);
            File.Delete(pendFile);

            Ui("Yeni sürüm başlatılıp kontrol ediliyor…", 40);
            string err = HealthCheck(next, ver);
            if (err != null) {
                Install.WriteKv(curFile, cur);  // roll back: the previous version stays live
                var r = new Dictionary<string, string>();
                r["result"] = "fail"; r["version"] = ver; r["sequence"] = Install.Get(pend, "sequence"); r["error"] = err.Replace("\n", " ");
                Install.WriteKv(resultFile, r);
                Ui("Güncelleme kurulamadı; önceki sürümle devam ediliyor.", 100);
                Thread.Sleep(2500);
                Done(null);
                return;
            }

            Ui("Masaüstü uygulaması güncelleniyor…", 85);
            // Stop any lingering detached server (e.g. CLI-started pythonw.exe from the old version)
            // so the reopened window always connects to the updated server.
            Install.StopServerProcesses(root);
            LauncherReplaced = UpdateShell(Path.Combine(newApp, "shell"));
            Install.UpdateRegisteredVersion(root, ver);

            var ok = new Dictionary<string, string>();
            ok["result"] = "ok"; ok["version"] = ver; ok["from"] = Install.Get(cur, "version");
            Install.WriteKv(resultFile, ok);
            Ui("Güncellendi: " + ver, 100);
            Thread.Sleep(900);
            Done(null);
        } catch (Exception ex) {
            try { if (cur.Count > 0) Install.WriteKv(curFile, cur); } catch { }
            Done(ex.Message);
        }
    }

    void Done(string error) {
        try {
            BeginInvoke(new Action(() => {
                if (error != null) MessageBox.Show(this, "Güncelleme sırasında hata: " + error + "\nÖnceki sürümle devam ediliyor.", "RefBoard");
                Close();
            }));
        } catch { }
    }

    // Start the new version on a spare port and wait for it to answer with the new version number.
    string HealthCheck(Dictionary<string, string> cur, string ver) {
        int port = Install.FreePort(8790);
        Process p = null;
        try {
            var psi = new ProcessStartInfo {
                FileName = Install.PythonExe(root, cur),
                Arguments = "\"" + Path.Combine(Install.AppDir(root, cur), "server.py") + "\"",
                WorkingDirectory = Install.AppDir(root, cur),
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true,
            };
            psi.EnvironmentVariables["REFBOARD_PORT"] = port.ToString();
            psi.EnvironmentVariables["REFBOARD_HOME"] = root;
            psi.EnvironmentVariables["REFBOARD_HEALTHCHECK"] = "1";
            p = Process.Start(psi);
            var errText = new StringBuilder();
            p.ErrorDataReceived += (s, e) => { if (e.Data != null && errText.Length < 2000) errText.AppendLine(e.Data); };
            p.BeginErrorReadLine();
            var sw = Stopwatch.StartNew();
            while (sw.Elapsed.TotalSeconds < 60) {
                if (p.HasExited) return "yeni sürüm açılmadı: " + Last(errText.ToString());
                string h = Install.Health(port);
                if (h.Contains("\"ok\":true") || h.Contains("\"ok\": true")) {
                    if (h.Contains("\"" + ver + "\"")) return null;
                    return "beklenmeyen sürüm yanıt verdi";
                }
                Ui("Yeni sürüm başlatılıp kontrol ediliyor…", 40 + (int)(sw.Elapsed.TotalSeconds * 0.7));
                Thread.Sleep(250);
            }
            return "yeni sürüm 60 sn içinde yanıt vermedi";
        } catch (Exception ex) {
            return ex.Message;
        } finally {
            try { if (p != null && !p.HasExited) { p.Kill(); p.WaitForExit(3000); } } catch { }
        }
    }

    static string Last(string s) {
        var lines = s.Trim().Split('\n');
        return lines.Length == 0 ? "" : lines[lines.Length - 1].Trim();
    }

    // Copy the launcher files shipped with the new version. Files in use (this exe, loaded dlls)
    // can't be overwritten but can be renamed, so: rename to *.old, then copy.
    bool UpdateShell(string shellDir) {
        if (!Directory.Exists(shellDir)) return false;
        bool exeChanged = false;
        foreach (string src in Directory.GetFiles(shellDir)) {
            string name = Path.GetFileName(src);
            string dst = Path.Combine(root, name);
            if (File.Exists(dst) && SameFile(src, dst)) continue;
            if (File.Exists(dst)) {
                string old = dst + ".old";
                try { if (File.Exists(old)) File.Delete(old); } catch { }
                try { File.Copy(src, dst, true); }
                catch { File.Move(dst, old); File.Copy(src, dst, true); }
            } else {
                File.Copy(src, dst, true);
            }
            if (name.Equals("RefBoard.exe", StringComparison.OrdinalIgnoreCase)) exeChanged = true;
        }
        return exeChanged;
    }

    static bool SameFile(string a, string b) {
        var fa = new FileInfo(a); var fb = new FileInfo(b);
        if (fa.Length != fb.Length) return false;
        return File.ReadAllBytes(a).SequenceEqual(File.ReadAllBytes(b));
    }
}

// "Hakkında → Taşı": runs from a %TEMP% copy of the launcher once RefBoard has closed, moves the whole install
// folder (code, Python, panolar, görseller), points shortcuts / Apps entry / install.json at it and reopens RefBoard.
class MoveScreen : StatusScreen {
    readonly string from, to, tempDir;

    public MoveScreen(string from, string to, string tempDir)
        : base(AppDomain.CurrentDomain.BaseDirectory, "RefBoard taşınıyor", "Panoların ve görsellerin de birlikte taşınır.") {
        this.from = from; this.to = to; this.tempDir = tempDir;
    }

    protected override void Work() {
        string error = null;
        bool moved = false;
        try {
            Ui("RefBoard'un kapanması bekleniyor…", 4);
            WaitForCopiesToExit(from);
            if (Directory.Exists(to)) {
                if (Directory.EnumerateFileSystemEntries(to).Any()) throw new Exception("Hedef klasör boş değil: " + to);
                Directory.Delete(to);
            }
            Directory.CreateDirectory(Path.GetDirectoryName(to));
            if (string.Equals(Path.GetPathRoot(from), Path.GetPathRoot(to), StringComparison.OrdinalIgnoreCase)) {
                Ui("Taşınıyor…", 40);
                MoveWithRetry(from, to);
            } else {
                CopyTree(from, to);
                Ui("Eski klasör siliniyor…", 92);
                try { Directory.Delete(from, true); } catch { }  // whatever is still locked stays behind; the copy is complete
            }
            moved = true;
            File.WriteAllText(Path.Combine(to, "data", "moved-from.txt"), from, new UTF8Encoding(false));
            Ui("Kısayollar güncelleniyor…", 96);
            Install.Register(to, File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "RefBoard.lnk")));
            Ui("Taşındı. RefBoard açılıyor…", 100);
        } catch (Exception ex) {
            error = ex.Message;
            if (!moved) {
                // nothing changed yet (or a cross-drive copy failed): the old folder is still the install
                try { if (Directory.Exists(to) && !string.Equals(from, to, StringComparison.OrdinalIgnoreCase) && Directory.Exists(from)) Directory.Delete(to, true); } catch { }
            }
        }
        string root = moved ? to : from;
        try {
            BeginInvoke(new Action(() => {
                if (error != null) MessageBox.Show(this, "RefBoard taşınamadı: " + error + (moved ? "" : "\nEski yerinde açılıyor."), "RefBoard");
                try { Process.Start(new ProcessStartInfo(Path.Combine(root, "RefBoard.exe")) { WorkingDirectory = root }); } catch { }
                Close();
            }));
        } catch { }
        Install.RemoveTempCopy(tempDir, "refboard-move-");
    }

    static void WaitForCopiesToExit(string root) {
        var until = DateTime.Now.AddSeconds(20);
        while (true) {
            var left = new List<Process>();
            foreach (var p in Process.GetProcesses()) {
                try { if (p.MainModule.FileName.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase)) left.Add(p); } catch { }
            }
            if (left.Count == 0) break;
            if (DateTime.Now > until) { foreach (var p in left) { try { p.Kill(); } catch { } } Thread.Sleep(800); break; }
            Thread.Sleep(300);
        }
        Thread.Sleep(500);  // WebView2 helpers let go of the profile a moment later
    }

    static void MoveWithRetry(string a, string b) {
        for (int i = 0; ; i++) {
            try { Directory.Move(a, b); return; }
            catch (IOException) { if (i >= 20) throw; Thread.Sleep(500); }
            catch (UnauthorizedAccessException) { if (i >= 20) throw; Thread.Sleep(500); }
        }
    }

    void CopyTree(string src, string dst) {
        var files = Directory.GetFiles(src, "*", SearchOption.AllDirectories);
        long total = 0, done = 0;
        foreach (var f in files) total += new FileInfo(f).Length;
        foreach (var d in Directory.GetDirectories(src, "*", SearchOption.AllDirectories))
            Directory.CreateDirectory(Path.Combine(dst, d.Substring(src.Length + 1)));
        Directory.CreateDirectory(dst);
        var last = DateTime.MinValue;
        foreach (var f in files) {
            File.Copy(f, Path.Combine(dst, f.Substring(src.Length + 1)), true);
            done += new FileInfo(f).Length;
            if ((DateTime.Now - last).TotalMilliseconds > 150) {
                Ui("Kopyalanıyor…  " + (done / 1048576) + " / " + Math.Max(1, total / 1048576) + " MB", 5 + (int)(85 * done / Math.Max(1, total)));
                last = DateTime.Now;
            }
        }
    }

    // RefBoard.exe --move "<from>" "<to>" --cleanup "<temp dir>"
    public static void Main2(string[] args) {
        int i = Array.IndexOf(args, "--move");
        int c = Array.IndexOf(args, "--cleanup");
        if (i < 0 || i + 2 >= args.Length) return;
        Application.Run(new MoveScreen(args[i + 1].TrimEnd('\\'), args[i + 2].TrimEnd('\\'), c >= 0 && c + 1 < args.Length ? args[c + 1] : null));
    }
}

static class Uninstaller {
    public static void Run(string root) {
        Application.Run(new UninstallForm(root));
    }
}

// Custom dark-themed rounded checkbox (WinForms native CheckBox turns bright white/black when disabled).
class DarkCheckBox : Control {
    bool isChecked, hover;
    public event EventHandler CheckedChanged;
    public bool Checked {
        get { return isChecked; }
        set {
            if (isChecked == value) return;
            isChecked = value;
            Invalidate();
            if (CheckedChanged != null) CheckedChanged(this, EventArgs.Empty);
        }
    }
    public DarkCheckBox(string text) {
        Text = text;
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint
                 | ControlStyles.SupportsTransparentBackColor | ControlStyles.ResizeRedraw, true);
        BackColor = Theme.Card;
        ForeColor = Theme.Fg;
        Font = new Font("Segoe UI Semibold", 10f);
        Cursor = Cursors.Hand;
        Size = new Size(430, 26);
    }
    protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnClick(EventArgs e) { if (Enabled) Checked = !Checked; base.OnClick(e); }
    protected override void OnEnabledChanged(EventArgs e) { Cursor = Enabled ? Cursors.Hand : Cursors.Default; Invalidate(); base.OnEnabledChanged(e); }
    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(BackColor);
        var box = new RectangleF(1f, (Height - 18f) / 2f, 18f, 18f);
        Color fill = isChecked
            ? (Enabled ? Color.FromArgb(205, 45, 55) : Color.FromArgb(120, 48, 54))
            : (Enabled ? (hover ? Color.FromArgb(46, 52, 68) : Color.FromArgb(32, 36, 48)) : Color.FromArgb(28, 31, 41));
        Color border = isChecked
            ? (Enabled ? Color.FromArgb(239, 68, 68) : Color.FromArgb(140, 62, 68))
            : (Enabled ? (hover ? Color.FromArgb(110, 120, 145) : Theme.Line) : Color.FromArgb(52, 57, 72));
        using (var path = Theme.Round(box, 5f))
        using (var br = new SolidBrush(fill))
        using (var pen = new Pen(border, 1.3f)) {
            g.FillPath(br, path);
            g.DrawPath(pen, path);
        }
        if (isChecked) {
            using (var pen = new Pen(Enabled ? Color.White : Color.FromArgb(200, 204, 214), 2.1f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round }) {
                g.DrawLines(pen, new[] {
                    new PointF(box.X + 4.5f, box.Y + 9.2f),
                    new PointF(box.X + 8.0f, box.Y + 12.6f),
                    new PointF(box.X + 13.8f, box.Y + 5.6f)
                });
            }
        }
        Color textCol = Enabled ? ForeColor : Color.FromArgb(145, 152, 170);
        var textRect = new Rectangle(28, 0, Width - 28, Height);
        TextRenderer.DrawText(g, Text, Font, textRect, textCol, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
    }
}

class UninstallForm : Form {
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\RefBoard";
    const string AppPathsKey = @"Software\Microsoft\Windows\CurrentVersion\App Paths\RefBoard.exe";
    readonly string root;
    readonly Label closeX, dataNote, status;
    readonly DarkCheckBox wipeCheck;
    readonly Panel card;
    readonly SlimBar bar;
    readonly RoundButton cancelBtn, uninstallBtn, doneBtn;
    bool busy, finished, scheduleSelfDelete;

    public UninstallForm(string root) {
        this.root = root.TrimEnd('\\');
        Text = "RefBoard'u kaldır";
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(540, 326);
        BackColor = Theme.Bg; ForeColor = Theme.Fg;
        Font = new Font("Segoe UI", 9.75f);
        DoubleBuffered = true;
        ShowInTaskbar = true;
        string ico = Path.Combine(this.root, "RefBoard.ico");
        try { if (File.Exists(ico)) Icon = new Icon(ico); } catch { }

        closeX = new Label { Text = "✕", Font = new Font("Segoe UI", 11f), ForeColor = Theme.Muted, AutoSize = false, Size = new Size(36, 32),
                             TextAlign = ContentAlignment.MiddleCenter, Location = new Point(ClientSize.Width - 44, 8), BackColor = Theme.Bg, Cursor = Cursors.Hand };
        closeX.MouseEnter += (s, e) => closeX.ForeColor = Theme.Fg;
        closeX.MouseLeave += (s, e) => closeX.ForeColor = Theme.Muted;
        closeX.Click += (s, e) => { if (!busy) Close(); };
        Controls.Add(closeX);

        var logo = new PictureBox { Location = new Point(34, 32), Size = new Size(54, 54), SizeMode = PictureBoxSizeMode.Zoom, BackColor = Theme.Bg, Image = Theme.LoadLogo(ico) };
        Controls.Add(logo);
        Controls.Add(new Label { Text = "RefBoard'u kaldır", Font = new Font("Segoe UI Semibold", 18.5f), AutoSize = true, Location = new Point(102, 30), BackColor = Theme.Bg });
        Controls.Add(new Label { Text = "Uygulama, kısayollar ve ajan ayarları bu bilgisayardan kaldırılır.", ForeColor = Theme.Muted, AutoSize = true, Location = new Point(104, 65), BackColor = Theme.Bg });

        card = new Panel { Location = new Point(34, 114), Size = new Size(472, 92), BackColor = Theme.Bg };
        card.Paint += (s, e) => {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (var path = Theme.Round(new RectangleF(0.5f, 0.5f, card.Width - 1.5f, card.Height - 1.5f), 10))
            using (var b = new SolidBrush(Theme.Card)) using (var pen = new Pen(Theme.Line)) { e.Graphics.FillPath(b, path); e.Graphics.DrawPath(pen, path); }
        };
        wipeCheck = new DarkCheckBox("Panolarımı ve görsellerimi de sil") {
            Checked = false, Location = new Point(16, 14), Size = new Size(440, 26)
        };
        dataNote = new Label {
            AutoSize = false, AutoEllipsis = true, Location = new Point(18, 46), Size = new Size(436, 36),
            BackColor = Theme.Card, ForeColor = Theme.Muted, Font = new Font("Segoe UI", 8.75f)
        };
        wipeCheck.CheckedChanged += (s, e) => RefreshDataNote();
        card.Controls.Add(wipeCheck); card.Controls.Add(dataNote);
        Controls.Add(card);
        RefreshDataNote();

        bar = new SlimBar { Location = new Point(34, 226), Size = new Size(472, 6), Visible = false };
        status = new Label { Text = "", ForeColor = Theme.Muted, AutoSize = false, AutoEllipsis = true, Size = new Size(472, 22), Location = new Point(34, 238), BackColor = Theme.Bg };
        Controls.Add(bar); Controls.Add(status);

        cancelBtn = new RoundButton("Vazgeç", Theme.Gray, Theme.GrayHover) { Location = new Point(252, 268), Size = new Size(116, 38) };
        cancelBtn.Click += (s, e) => { if (!busy) Close(); };
        uninstallBtn = new RoundButton("Kaldır", Color.FromArgb(205, 45, 55), Color.FromArgb(225, 60, 70)) { Location = new Point(378, 268), Size = new Size(128, 38) };
        uninstallBtn.Click += (s, e) => BeginUninstall();
        doneBtn = new RoundButton("Kapat", Theme.Blue, Theme.BlueHover) { Location = new Point(378, 268), Size = new Size(128, 38), Visible = false };
        doneBtn.Click += (s, e) => Close();
        Controls.Add(cancelBtn); Controls.Add(uninstallBtn); Controls.Add(doneBtn);

        MouseDown += (s, e) => { if (e.Button == MouseButtons.Left) { Native.ReleaseCapture(); Native.SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero); } };
        KeyPreview = true;
        KeyDown += (s, e) => { if (e.KeyCode == Keys.Escape && !busy) Close(); };
    }

    void RefreshDataNote() {
        string dataPath = Path.Combine(root, "data");
        if (wipeCheck.Checked) {
            dataNote.ForeColor = Color.FromArgb(248, 113, 113);
            dataNote.Text = "Dikkat: \"" + dataPath + "\" ve dışa aktarımlar kalıcı olarak silinecek.";
        } else {
            dataNote.ForeColor = Theme.Muted;
            dataNote.Text = "Panoların ve görsellerin saklanır: " + dataPath;
        }
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try { int dark = 1; Native.DwmSetWindowAttribute(Handle, 20, ref dark, sizeof(int)); } catch { }
        try { int round = 2; Native.DwmSetWindowAttribute(Handle, 33, ref round, sizeof(int)); } catch { }
        try { int edge = 0x003F312C; Native.DwmSetWindowAttribute(Handle, 34, ref edge, sizeof(int)); } catch { }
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
        if (finished && scheduleSelfDelete) {
            string cmd = "/c ping 127.0.0.1 -n 3 >nul & del /f /q \"" + Path.Combine(root, "RefBoard.exe") + "\" \"" +
                         Path.Combine(root, "*.dll") + "\" \"" + Path.Combine(root, "*.old") + "\" \"" +
                         Path.Combine(root, "RefBoard.ico") + "\" & rmdir \"" + root + "\"";
            try { Process.Start(new ProcessStartInfo("cmd.exe", cmd) { CreateNoWindow = true, UseShellExecute = false }); } catch { }
        }
    }

    void Report(string text, double frac) {
        try {
            BeginInvoke(new Action(() => {
                status.Text = text;
                bar.Value = frac;
            }));
        } catch { }
    }

    void BeginUninstall() {
        if (busy || finished) return;
        bool wipeData = wipeCheck.Checked;
        busy = true;
        wipeCheck.Enabled = false;
        cancelBtn.Visible = false;
        uninstallBtn.Enabled = false;
        uninstallBtn.Text = "Kaldırılıyor…";
        closeX.Visible = false;
        bar.Value = 0.04; bar.Visible = true;

        new Thread(() => {
            bool sandbox = Environment.GetEnvironmentVariable("REFBOARD_SETUP_SANDBOX") == "1";
            Report("Açık RefBoard kapatılıyor…", 0.15);
            Install.CloseRunningCopies(root);
            StopServer(root);

            Report("Ajan skill'leri temizleniyor…", 0.35);
            RemoveSkills(root, sandbox);

            Report("Uygulama dosyaları siliniyor…", 0.65);
            foreach (string d in new[] { "app", "runtime", "updates" }) TryDeleteDir(Path.Combine(root, d));
            foreach (string f in new[] { "current.txt", "AGENT_GUIDE.md" }) TryDelete(Path.Combine(root, f));
            if (wipeData) { TryDeleteDir(Path.Combine(root, "data")); TryDeleteDir(Path.Combine(root, "exports")); }

            Report("Kısayollar ve kayıt temizleniyor…", 0.85);
            if (!sandbox) {
                TryDelete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "RefBoard.lnk"));
                TryDelete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "RefBoard.lnk"));
                try { Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false); } catch { }
                try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\App Paths\RefBoard.exe", false); } catch { }
                TryDelete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RefBoard", "install.json"));
                scheduleSelfDelete = true;
            }

            try {
                BeginInvoke(new Action(() => {
                    busy = false;
                    finished = true;
                    bar.Value = 1.0;
                    status.ForeColor = Color.FromArgb(134, 239, 172);
                    status.Text = wipeData
                        ? "RefBoard ve tüm veriler başarıyla kaldırıldı."
                        : "RefBoard kaldırıldı — panoların ve görsellerin yukarıdaki klasörde saklandı.";
                    uninstallBtn.Visible = false;
                    doneBtn.Visible = true;
                    closeX.Visible = true;
                }));
            } catch { busy = false; }
        }) { IsBackground = true }.Start();
    }

    static void StopServer(string root) {
        try {
            string rt = File.ReadAllText(Path.Combine(root, "data", "runtime.json"));
            var m = System.Text.RegularExpressions.Regex.Match(rt, "\"pid\"\\s*:\\s*(\\d+)");
            if (m.Success) { var p = Process.GetProcessById(int.Parse(m.Groups[1].Value)); if (!p.HasExited) { p.Kill(); p.WaitForExit(3000); } }
        } catch { }
    }

    static void RemoveSkills(string root, bool sandbox) {
        string skillHome = Environment.GetEnvironmentVariable("REFBOARD_SKILL_HOME");
        if (sandbox && string.IsNullOrEmpty(skillHome)) return;
        string home = !string.IsNullOrEmpty(skillHome) ? skillHome : Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var dirs = new List<string> {
            Path.Combine(home, ".claude", "skills", "refboard-studio"),
            Path.Combine(home, ".gemini", "config", "skills", "refboard-studio"),
            Path.Combine(home, ".gemini", "skills", "refboard-studio"),
            Path.Combine(home, ".codex", "skills", "refboard-studio"),
            Path.Combine(home, ".kiro", "skills", "refboard-studio"),
        };
        try {
            string reg = File.ReadAllText(Path.Combine(root, "data", "agent_registry.json"));
            foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(reg, "\"skills_dir\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\""))
                dirs.Add(Path.Combine(m.Groups[1].Value.Replace("\\\\", "\\"), "refboard-studio"));
        } catch { }
        foreach (string d in dirs) TryDeleteDir(d);
    }

    static void TryDelete(string f) { try { if (File.Exists(f)) File.Delete(f); } catch { } }
    static void TryDeleteDir(string d) { try { if (Directory.Exists(d)) Directory.Delete(d, true); } catch { } }
}
