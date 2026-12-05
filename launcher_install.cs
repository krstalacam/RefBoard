// RefBoard launcher — installed-copy support: paths, applying a staged update (with the
// "RefBoard güncelleniyor" screen, health check and rollback), self-update, uninstall.
// C# 5 (compiled with the .NET Framework csc.exe), no external libraries.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Install {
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

    public static string Health(int port) {
        try {
            var req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/api/health");
            req.Timeout = 1000;
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream())) return sr.ReadToEnd();
        } catch { return ""; }
    }
}

// The screen shown while a downloaded update is switched in. Reads nothing from the network:
// the server already downloaded and verified everything into app\<ver> and runtime\<id>.
class UpdateScreen : Form {
    readonly string root;
    readonly Label step;
    readonly ProgressBar bar;
    public bool LauncherReplaced;

    public UpdateScreen(string root) {
        this.root = root;
        Text = "RefBoard güncelleniyor";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        ControlBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(440, 168);
        BackColor = Color.FromArgb(17, 19, 26);
        ForeColor = Color.FromArgb(230, 232, 240);
        TopMost = true;
        ShowInTaskbar = true;
        try { string ico = Path.Combine(root, "RefBoard.ico"); if (File.Exists(ico)) Icon = new Icon(ico); } catch { }

        var title = new Label { Text = "RefBoard güncelleniyor", Font = new Font("Segoe UI Semibold", 14f), AutoSize = true, Location = new Point(26, 22) };
        step = new Label { Text = "Hazırlanıyor…", Font = new Font("Segoe UI", 10f), AutoSize = false, Size = new Size(390, 22), Location = new Point(28, 64), ForeColor = Color.FromArgb(170, 176, 192) };
        bar = new ProgressBar { Location = new Point(28, 96), Size = new Size(384, 8), Style = ProgressBarStyle.Continuous, Maximum = 100 };
        var note = new Label { Text = "Panoların ve görsellerin olduğu gibi kalır.", Font = new Font("Segoe UI", 9f), AutoSize = true, Location = new Point(26, 124), ForeColor = Color.FromArgb(120, 126, 142) };
        Controls.Add(title); Controls.Add(step); Controls.Add(bar); Controls.Add(note);
        Shown += (s, e) => new Thread(Run) { IsBackground = true }.Start();
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try { int dark = 1; Native.DwmSetWindowAttribute(Handle, 20, ref dark, sizeof(int)); } catch { }
    }

    void Ui(string text, int pct) {
        try { BeginInvoke(new Action(() => { step.Text = text; bar.Value = Math.Max(bar.Value, Math.Min(100, pct)); })); } catch { }
    }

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
            LauncherReplaced = UpdateShell(Path.Combine(newApp, "shell"));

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

static class Uninstaller {
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\RefBoard";

    public static void Run(string root) {
        if (MessageBox.Show("RefBoard bu bilgisayardan kaldırılsın mı?", "RefBoard'u kaldır",
                MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
        bool wipeData = MessageBox.Show(
            "Panoların ve görsellerin de silinsin mi?\n\n" +
            "Hayır: \"" + Path.Combine(root, "data") + "\" saklanır; RefBoard'u yeniden kurarsan kaldığın yerden devam edersin.",
            "RefBoard'u kaldır", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;

        StopServer(root);
        RemoveSkills(root);
        foreach (string d in new[] { "app", "runtime", "updates" }) TryDeleteDir(Path.Combine(root, d));
        foreach (string f in new[] { "current.txt", "AGENT_GUIDE.md" }) TryDelete(Path.Combine(root, f));
        if (wipeData) { TryDeleteDir(Path.Combine(root, "data")); TryDeleteDir(Path.Combine(root, "exports")); }
        TryDelete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "RefBoard.lnk"));
        TryDelete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "RefBoard.lnk"));
        try { Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false); } catch { }
        TryDelete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RefBoard", "install.json"));

        // This exe and its dlls are in use: delete them (and the folder, if now empty) once we've exited.
        string cmd = "/c ping 127.0.0.1 -n 3 >nul & del /f /q \"" + Path.Combine(root, "RefBoard.exe") + "\" \"" +
                     Path.Combine(root, "*.dll") + "\" \"" + Path.Combine(root, "*.old") + "\" \"" +
                     Path.Combine(root, "RefBoard.ico") + "\" & rmdir \"" + root + "\"";
        try { Process.Start(new ProcessStartInfo("cmd.exe", cmd) { CreateNoWindow = true, UseShellExecute = false }); } catch { }
        MessageBox.Show(wipeData ? "RefBoard kaldırıldı." : "RefBoard kaldırıldı. Verilerin saklandı:\n" + Path.Combine(root, "data"), "RefBoard");
    }

    static void StopServer(string root) {
        try {
            string rt = File.ReadAllText(Path.Combine(root, "data", "runtime.json"));
            var m = System.Text.RegularExpressions.Regex.Match(rt, "\"pid\"\\s*:\\s*(\\d+)");
            if (m.Success) { var p = Process.GetProcessById(int.Parse(m.Groups[1].Value)); p.Kill(); p.WaitForExit(3000); }
        } catch { }
    }

    static void RemoveSkills(string root) {
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var dirs = new List<string> {
            Path.Combine(home, ".claude", "skills", "refboard-studio"),
            Path.Combine(home, ".gemini", "config", "skills", "refboard-studio"),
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
