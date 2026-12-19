using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("RefBoard")]
[assembly: AssemblyProduct("RefBoard")]
[assembly: AssemblyDescription("RefBoard Studio")]
[assembly: AssemblyVersion("3.1.0.0")]

static class Native {
    [DllImport("dwmapi.dll")]
    public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

    [DllImport("user32.dll")]
    public static extern bool ReleaseCapture();

    [DllImport("user32.dll")]
    public static extern IntPtr SendMessage(IntPtr hWnd, int msg, IntPtr wParam, IntPtr lParam);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    public static extern int SetCurrentProcessExplicitAppUserModelID(string AppID);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    public static extern void SHCreateItemFromParsingName(
        [MarshalAs(UnmanagedType.LPWStr)] string pszPath,
        IntPtr pbc,
        [MarshalAs(UnmanagedType.LPStruct)] Guid riid,
        [MarshalAs(UnmanagedType.Interface)] out IShellItem ppv);

    // Windows Job Object API — guarantees child server.py dies even if RefBoard.exe is force-killed
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);

    [DllImport("kernel32.dll")]
    public static extern bool SetInformationJobObject(IntPtr hJob, int infoType, IntPtr lpJobObjectInfo, uint cbJobObjectInfoLength);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool CloseHandle(IntPtr hObject);

    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    public static extern bool IsIconic(IntPtr hWnd);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr SHBrowseForFolder(ref BROWSEINFO lpbi);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    public static extern bool SHGetPathFromIDList(IntPtr pidl, System.Text.StringBuilder pszPath);

    [DllImport("ole32.dll")]
    public static extern void CoTaskMemFree(IntPtr pv);
}

[StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
struct BROWSEINFO {
    public IntPtr hwndOwner;
    public IntPtr pidlRoot;
    public IntPtr pszDisplayName;
    public string lpszTitle;
    public uint ulFlags;
    public IntPtr lpfn;
    public IntPtr lParam;
    public int iImage;
}

[StructLayout(LayoutKind.Sequential)]
struct JOBOBJECT_BASIC_LIMIT_INFORMATION {
    public long PerProcessUserTimeLimit;
    public long PerJobUserTimeLimit;
    public uint LimitFlags;
    public UIntPtr MinimumWorkingSetSize;
    public UIntPtr MaximumWorkingSetSize;
    public uint ActiveProcessLimit;
    public UIntPtr Affinity;
    public uint PriorityClass;
    public uint SchedulingClass;
}

[StructLayout(LayoutKind.Sequential)]
struct IO_COUNTERS {
    public ulong ReadOperationCount;
    public ulong WriteOperationCount;
    public ulong OtherOperationCount;
    public ulong ReadTransferCount;
    public ulong WriteTransferCount;
    public ulong OtherTransferCount;
}

[StructLayout(LayoutKind.Sequential)]
struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION {
    public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
    public IO_COUNTERS IoInfo;
    public UIntPtr ProcessMemoryLimit;
    public UIntPtr JobMemoryLimit;
    public UIntPtr PeakProcessMemoryUsed;
    public UIntPtr PeakJobMemoryUsed;
}

class ChildJobGuard : IDisposable {
    private IntPtr handle;
    private const int JobObjectExtendedLimitInformation = 9;
    private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;

    public ChildJobGuard() {
        handle = Native.CreateJobObject(IntPtr.Zero, null);
        if (handle == IntPtr.Zero) return;
        var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        int len = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
        IntPtr ptr = Marshal.AllocHGlobal(len);
        try {
            Marshal.StructureToPtr(info, ptr, false);
            Native.SetInformationJobObject(handle, JobObjectExtendedLimitInformation, ptr, (uint)len);
        } finally {
            Marshal.FreeHGlobal(ptr);
        }
    }

    public void Attach(Process p) {
        if (handle != IntPtr.Zero && p != null && !p.HasExited) {
            try { Native.AssignProcessToJobObject(handle, p.Handle); } catch { }
        }
    }

    public void Dispose() {
        if (handle != IntPtr.Zero) {
            Native.CloseHandle(handle);
            handle = IntPtr.Zero;
        }
    }
}

[ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IShellItem {
    void BindToHandler();
    void GetParent();
    void GetDisplayName(uint sigdnName, [MarshalAs(UnmanagedType.LPWStr)] out string ppszName);
    void GetAttributes();
    void Compare();
}

[ComImport, Guid("B63EA76D-1F85-456F-A19C-48159EFA858B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IShellItemArray {
    void BindToHandler();
    void GetPropertyStore();
    void GetPropertyDescriptionList();
    void GetAttributes();
    void GetCount(out uint pdwNumItems);
    void GetItemAt(uint dwIndex, out IShellItem ppsi);
    void EnumItems();
}

[StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
struct COMDLG_FILTERSPEC {
    public string pszName;
    public string pszSpec;
}

[ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")]
class FileOpenDialogRCW { }

[ComImport, Guid("973510DB-7D7F-452B-8975-74A85828D354"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileDialogEvents {
    [PreserveSig] int OnFileOk(IFileDialog pfd);
    [PreserveSig] int OnFolderChanging(IFileDialog pfd, IShellItem psiFolder);
    [PreserveSig] int OnFolderChange(IFileDialog pfd);
    [PreserveSig] int OnSelectionChange(IFileDialog pfd);
    [PreserveSig] int OnShareViolation(IFileDialog pfd, IShellItem psi, out int pResponse);
    [PreserveSig] int OnTypeChange(IFileDialog pfd);
    [PreserveSig] int OnOverwrite(IFileDialog pfd, IShellItem psi, out int pResponse);
}

[ComImport, Guid("e6fdd21a-163f-4975-9c8c-a69f1ba37034"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileDialogCustomize {
    void EnableOpenDropDown(int dwIDCtl);
    void AddMenu(int dwIDCtl, [MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
    void AddPushButton(int dwIDCtl, [MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
}

[ComImport, Guid("36116642-D713-4b97-9B83-7484A9D00433"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileDialogControlEvents {
    [PreserveSig] int OnItemSelected(IFileDialogCustomize pfdc, int dwIDCtl, int dwIDItem);
    [PreserveSig] int OnButtonClicked(IFileDialogCustomize pfdc, int dwIDCtl);
    [PreserveSig] int OnCheckButtonToggled(IFileDialogCustomize pfdc, int dwIDCtl, bool bChecked);
    [PreserveSig] int OnControlActivating(IFileDialogCustomize pfdc, int dwIDCtl);
}

[ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileDialog {
    [PreserveSig] int Show(IntPtr parent);
    void SetFileTypes(uint cFileTypes, [In, MarshalAs(UnmanagedType.LPArray)] COMDLG_FILTERSPEC[] rgFilterSpec);
    void SetFileTypeIndex(uint iFileType);
    void GetFileTypeIndex(out uint piFileType);
    void Advise(IFileDialogEvents pfde, out uint pdwCookie);
    void Unadvise(uint dwCookie);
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
    void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
    void GetResult(out IShellItem ppsi);
    void AddPlace(IShellItem psi, int fdap);
    void SetDefaultExtension([MarshalAs(UnmanagedType.LPWStr)] string pszDefaultExtension);
    void Close([MarshalAs(UnmanagedType.Error)] int hr);
    void SetClientGuid(ref Guid guid);
    void ClearClientData();
    void SetFilter(IntPtr pFilter);
}

[ComImport, Guid("D57C7288-D4AD-4768-BE02-9D969532D960"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFileOpenDialog {
    [PreserveSig] int Show(IntPtr parent);
    void SetFileTypes(uint cFileTypes, [In, MarshalAs(UnmanagedType.LPArray)] COMDLG_FILTERSPEC[] rgFilterSpec);
    void SetFileTypeIndex(uint iFileType);
    void GetFileTypeIndex(out uint piFileType);
    void Advise(IFileDialogEvents pfde, out uint pdwCookie);
    void Unadvise(uint dwCookie);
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
    void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
    void GetResult(out IShellItem ppsi);
    void AddPlace(IShellItem psi, int fdap);
    void SetDefaultExtension([MarshalAs(UnmanagedType.LPWStr)] string pszDefaultExtension);
    void Close([MarshalAs(UnmanagedType.Error)] int hr);
    void SetClientGuid(ref Guid guid);
    void ClearClientData();
    void SetFilter(IntPtr pFilter);
    void GetResults(out IShellItemArray ppenum);
    void GetSelectedItems(out IShellItemArray ppsai);
}

class MediaDialogEvents : IFileDialogEvents, IFileDialogControlEvents {
    private const int E_NOTIMPL = unchecked((int)0x80004001);
    private const uint SIGDN_FILESYSPATH = 0x80058000;
    private readonly IFileOpenDialog dlg;
    public string PickedFolder = null;

    public MediaDialogEvents(IFileOpenDialog d) { dlg = d; }
    public int OnFileOk(IFileDialog pfd) { return 0; }
    public int OnFolderChanging(IFileDialog pfd, IShellItem psiFolder) { return 0; }
    public int OnFolderChange(IFileDialog pfd) { return 0; }
    public int OnSelectionChange(IFileDialog pfd) { return 0; }
    public int OnShareViolation(IFileDialog pfd, IShellItem psi, out int pResponse) { pResponse = 0; return E_NOTIMPL; }
    public int OnTypeChange(IFileDialog pfd) { return 0; }
    public int OnOverwrite(IFileDialog pfd, IShellItem psi, out int pResponse) { pResponse = 0; return E_NOTIMPL; }
    public int OnItemSelected(IFileDialogCustomize pfdc, int dwIDCtl, int dwIDItem) { return 0; }
    public int OnCheckButtonToggled(IFileDialogCustomize pfdc, int dwIDCtl, bool bChecked) { return 0; }
    public int OnControlActivating(IFileDialogCustomize pfdc, int dwIDCtl) { return 0; }

    public int OnButtonClicked(IFileDialogCustomize pfdc, int dwIDCtl) {
        if (dwIDCtl == 1001) {
            try {
                // If a folder is highlighted in the list, pick it; otherwise pick the currently opened folder.
                IShellItem sel = null;
                try { dlg.GetCurrentSelection(out sel); } catch { }
                if (sel != null) {
                    string sp = null;
                    try { sel.GetDisplayName(SIGDN_FILESYSPATH, out sp); } catch { }
                    if (!string.IsNullOrEmpty(sp) && Directory.Exists(sp)) {
                        PickedFolder = sp;
                    }
                }
                if (string.IsNullOrEmpty(PickedFolder)) {
                    IShellItem folder = null;
                    dlg.GetFolder(out folder);
                    if (folder != null) {
                        string fp = null;
                        folder.GetDisplayName(SIGDN_FILESYSPATH, out fp);
                        if (!string.IsNullOrEmpty(fp) && Directory.Exists(fp)) PickedFolder = fp;
                    }
                }
                if (!string.IsNullOrEmpty(PickedFolder)) {
                    dlg.Close(unchecked((int)0x800704C7)); // ERROR_CANCELLED to exit Show() cleanly; PickedFolder carries the result
                }
            } catch { }
        }
        return 0;
    }
}

static class ModernFolderPicker {
    private const uint FOS_PICKFOLDERS = 0x00000020;
    private const uint FOS_FORCEFILESYSTEM = 0x00000040;
    private const uint FOS_ALLOWMULTISELECT = 0x00000200;
    private const uint FOS_FILEMUSTEXIST = 0x00001000;
    private const uint SIGDN_FILESYSPATH = 0x80058000;

    public static string Pick(IntPtr ownerHwnd, string initialDir, string title) {
        var dlg = (IFileDialog)new FileOpenDialogRCW();
        try {
            uint opts;
            dlg.GetOptions(out opts);
            dlg.SetOptions(opts | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
            if (!string.IsNullOrEmpty(title)) dlg.SetTitle(title);
            dlg.SetOkButtonLabel("Seç");
            if (!string.IsNullOrEmpty(initialDir) && Directory.Exists(initialDir)) {
                try {
                    IShellItem folderItem;
                    Native.SHCreateItemFromParsingName(initialDir, IntPtr.Zero, typeof(IShellItem).GUID, out folderItem);
                    dlg.SetFolder(folderItem);
                } catch { }
            }
            int hr = dlg.Show(ownerHwnd);
            if (hr == 0) {
                IShellItem result;
                dlg.GetResult(out result);
                string path;
                result.GetDisplayName(SIGDN_FILESYSPATH, out path);
                return path ?? "";
            }
        } catch { }
        finally {
            Marshal.ReleaseComObject(dlg);
        }
        return "";
    }

    // Modern Windows 11 Explorer dialog: clean empty filename box, "Seç" button for 1+ images, and native "Klasörü Seç" button for folders.
    public static string[] PickMediaFilesOrFolder(IntPtr ownerHwnd, string title) {
        var dlg = (IFileOpenDialog)new FileOpenDialogRCW();
        uint cookie = 0;
        var ev = new MediaDialogEvents(dlg);
        try {
            uint opts;
            dlg.GetOptions(out opts);
            dlg.SetOptions(opts | FOS_ALLOWMULTISELECT | FOS_FORCEFILESYSTEM | FOS_FILEMUSTEXIST);
            dlg.SetTitle(title ?? "Görsel veya Klasör Seç");
            dlg.SetOkButtonLabel("Seç");
            var filters = new[] {
                new COMDLG_FILTERSPEC { pszName = "Görseller (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp)", pszSpec = "*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp" },
                new COMDLG_FILTERSPEC { pszName = "Tüm Dosyalar (*.*)", pszSpec = "*.*" }
            };
            dlg.SetFileTypes((uint)filters.Length, filters);
            try {
                var cust = (IFileDialogCustomize)dlg;
                cust.AddPushButton(1001, "Klasörü Seç");
            } catch { }
            dlg.Advise(ev, out cookie);
            int hr = dlg.Show(ownerHwnd);
            if (!string.IsNullOrEmpty(ev.PickedFolder)) {
                return new[] { ev.PickedFolder };
            }
            if (hr == 0) {
                IShellItemArray arr;
                dlg.GetResults(out arr);
                uint count;
                arr.GetCount(out count);
                var list = new System.Collections.Generic.List<string>();
                for (uint i = 0; i < count; i++) {
                    IShellItem item;
                    arr.GetItemAt(i, out item);
                    string path;
                    item.GetDisplayName(SIGDN_FILESYSPATH, out path);
                    if (!string.IsNullOrEmpty(path)) list.Add(path);
                }
                return list.ToArray();
            }
        } catch { }
        finally {
            if (cookie != 0) { try { dlg.Unadvise(cookie); } catch { } }
            Marshal.ReleaseComObject(dlg);
        }
        return new string[0];
    }
}

class RefBoardForm : Form {
    private WebView2 webView;
    private readonly string baseDir;
    private int activePort = 8765;
    private Process ownedServer = null;
    private ChildJobGuard jobGuard = null;
    private bool isFullscreen = false;
    private FormBorderStyle prevBorderStyle = FormBorderStyle.Sizable;
    private FormWindowState prevWindowState = FormWindowState.Normal;
    private Rectangle prevBounds;
    private bool closeReady = false;     // page confirmed pending edits are saved
    private bool closeRequested = false;
    private bool restartForUpdate = false; // "Yeniden başlat" on the update pill
    private readonly bool bringToFront;
    private string WindowStateFile { get { return Path.Combine(baseDir, "data", "window.txt"); } }

    public RefBoardForm(string dir, bool bringToFront) {
        this.baseDir = dir;
        this.bringToFront = bringToFront;
        this.Text = "RefBoard";
        this.Width = 1480;
        this.Height = 920;
        this.MinimumSize = new Size(960, 640);
        this.StartPosition = FormStartPosition.CenterScreen;
        RestoreWindowPlacement();
        this.BackColor = Color.FromArgb(10, 11, 15);

        string icoPath = Path.Combine(baseDir, "RefBoard.ico");
        if (File.Exists(icoPath)) {
            this.Icon = new Icon(icoPath);
        }

        this.webView = new WebView2 {
            Dock = DockStyle.Fill,
            DefaultBackgroundColor = Color.FromArgb(10, 11, 15)
        };
        this.Controls.Add(this.webView);
        this.Load += OnFormLoad;
        this.Shown += OnFormShown;
        this.FormClosing += OnFormClosing;
        this.FormClosed += OnFormClosed;
    }

    private void OnFormShown(object sender, EventArgs e) {
        if (!bringToFront) return;
        try {
            this.TopMost = true;
            Native.ShowWindow(this.Handle, this.WindowState == FormWindowState.Minimized ? 9 : 5);
            this.Activate();
            Native.SetForegroundWindow(this.Handle);
            this.TopMost = false;
        } catch { }
    }

    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        try {
            int dark = 1;
            Native.DwmSetWindowAttribute(this.Handle, 20, ref dark, sizeof(int));
            int captionBgr = 0x000F0B0A; // #0a0b0f
            Native.DwmSetWindowAttribute(this.Handle, 35, ref captionBgr, sizeof(int));
        } catch { }
    }

    private static bool IsPortFree(int port) {
        TcpListener listener = null;
        try {
            listener = new TcpListener(IPAddress.Loopback, port);
            listener.Start();
            return true;
        } catch {
            return false;
        } finally {
            if (listener != null) {
                try { listener.Stop(); } catch { }
            }
        }
    }

    private static int PickFreePort(int preferred) {
        if (IsPortFree(preferred)) return preferred;
        for (int p = preferred + 1; p <= preferred + 35; p++) {
            if (IsPortFree(p)) return p;
        }
        var ep = new TcpListener(IPAddress.Loopback, 0);
        ep.Start();
        int chosen = ((IPEndPoint)ep.LocalEndpoint).Port;
        ep.Stop();
        return chosen;
    }

    private static bool IsRefBoardHealthy(int port) {
        try {
            var req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/api/health");
            req.Timeout = 800;
            using (var resp = (HttpWebResponse)req.GetResponse()) {
                if (resp.StatusCode != HttpStatusCode.OK) return false;
                using (var sr = new StreamReader(resp.GetResponseStream())) {
                    string body = sr.ReadToEnd();
                    return body.Contains("\"ok\"") && body.Contains("true");
                }
            }
        } catch { return false; }
    }

    // A RefBoard server on 8765 may belong to another copy (e.g. the source folder): only reuse ours.
    private bool ServesThisCopy(int port) {
        string body = Install.Health(port);
        string mine = Path.Combine(baseDir, "exports").Replace("\\", "\\\\");
        return body.IndexOf(mine, StringComparison.OrdinalIgnoreCase) >= 0;
    }

    private string FindPython() {
        string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        // Prefer direct python.exe / pythonw.exe (avoid launcher shims so JobObject & Kill track the real process)
        string[] candidates = new string[] {
            Path.Combine(localApp, @"Python\pythoncore-3.14-64\python.exe"),
            Path.Combine(localApp, @"Python\pythoncore-3.13-64\python.exe"),
            Path.Combine(localApp, @"Python\pythoncore-3.12-64\python.exe"),
            Path.Combine(localApp, @"Programs\Python\Python314\python.exe"),
            Path.Combine(localApp, @"Programs\Python\Python313\python.exe"),
            Path.Combine(localApp, @"Programs\Python\Python312\python.exe"),
            Path.Combine(localApp, @"Python\bin\python.exe"),
            "python.exe",
            "pythonw.exe"
        };
        foreach (string c in candidates) {
            if (File.Exists(c)) return c;
        }
        return "python.exe";
    }

    private bool ServesCurrentVersion(string healthBody, string codeDir) {
        if (string.IsNullOrEmpty(healthBody) || string.IsNullOrEmpty(codeDir)) return false;
        string expected = Path.GetFullPath(codeDir).TrimEnd('\\').Replace("\\", "\\\\");
        return healthBody.IndexOf("\"app_dir\"", StringComparison.OrdinalIgnoreCase) >= 0 &&
               healthBody.IndexOf(expected, StringComparison.OrdinalIgnoreCase) >= 0;
    }

    private void EnsureServer() {
        bool installed = Install.IsInstalled(baseDir);
        var cur = installed ? Install.ReadKv(Path.Combine(baseDir, "current.txt")) : null;
        string py = installed ? Install.PythonExe(baseDir, cur) : FindPython();
        string codeDir = installed ? Install.AppDir(baseDir, cur) : baseDir;

        // 1. If preferred port 8765 already hosts RefBoard for this copy, reuse it only if it runs the current version.
        if (!IsPortFree(8765) && IsRefBoardHealthy(8765) && ServesThisCopy(8765)) {
            string health = Install.Health(8765);
            if (!installed || ServesCurrentVersion(health, codeDir)) {
                activePort = 8765;
                return;
            }
            // Stale detached server from an older app\<ver> (e.g. started by CLI): stop it and start the current one.
            Install.StopServerProcesses(baseDir);
            for (int w = 0; w < 20 && !IsPortFree(8765); w++) Thread.Sleep(100);
        }

        // 2. Otherwise pick 8765 (if free) or fallback to next available port
        activePort = PickFreePort(8765);

        try {
            var psi = new ProcessStartInfo {
                FileName = py,
                Arguments = "\"" + Path.Combine(codeDir, "server.py") + "\"",
                WorkingDirectory = codeDir,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            psi.EnvironmentVariables["REFBOARD_PORT"] = activePort.ToString();
            if (installed) psi.EnvironmentVariables["REFBOARD_HOME"] = baseDir;

            jobGuard = new ChildJobGuard();
            ownedServer = Process.Start(psi);
            if (ownedServer != null) {
                jobGuard.Attach(ownedServer);
            }
        } catch { }

        for (int i = 0; i < 250; i++) {
            if (IsRefBoardHealthy(activePort)) return;
            Thread.Sleep(40);
        }
    }

    private void StopOwnedServer() {
        try {
            if (ownedServer != null && !ownedServer.HasExited) {
                ownedServer.Kill();
                ownedServer.WaitForExit(1500);
            }
        } catch { }
        ownedServer = null;

        try {
            if (jobGuard != null) {
                jobGuard.Dispose();
                jobGuard = null;
            }
        } catch { }

        try {
            string runtimePath = Path.Combine(baseDir, "data", "runtime.json");
            if (File.Exists(runtimePath)) {
                File.Delete(runtimePath);
            }
        } catch { }
    }

    // Reopen on the monitor/position/size the window was last closed at.
    private void RestoreWindowPlacement() {
        try {
            if (!File.Exists(WindowStateFile)) return;
            string[] v = File.ReadAllText(WindowStateFile).Trim().Split(',');
            if (v.Length < 5) return;
            var r = new Rectangle(int.Parse(v[0]), int.Parse(v[1]), int.Parse(v[2]), int.Parse(v[3]));
            if (r.Width < this.MinimumSize.Width || r.Height < this.MinimumSize.Height) return;
            // Only if enough of the title bar is still on a connected screen (monitor may be gone).
            var grip = new Rectangle(r.X + 40, r.Y, Math.Max(100, r.Width - 80), 40);
            bool visible = false;
            foreach (Screen sc in Screen.AllScreens) {
                Rectangle hit = Rectangle.Intersect(sc.WorkingArea, grip);
                if (hit.Width >= 100 && hit.Height >= 20) { visible = true; break; }
            }
            if (!visible) return;
            this.StartPosition = FormStartPosition.Manual;
            this.Bounds = r;
            if (v[4] == "1") this.WindowState = FormWindowState.Maximized;
        } catch { }
    }

    private void SaveWindowPlacement() {
        try {
            Rectangle r = isFullscreen ? prevBounds
                : (this.WindowState == FormWindowState.Normal ? this.Bounds : this.RestoreBounds);
            bool max = isFullscreen ? prevWindowState == FormWindowState.Maximized
                : this.WindowState == FormWindowState.Maximized;
            Directory.CreateDirectory(Path.GetDirectoryName(WindowStateFile));
            File.WriteAllText(WindowStateFile, r.X + "," + r.Y + "," + r.Width + "," + r.Height + "," + (max ? "1" : "0"));
        } catch { }
    }

    private void OnFormClosing(object sender, FormClosingEventArgs e) {
        if (!closeReady && this.webView != null && this.webView.CoreWebView2 != null) {
            // Let the page save any pending edit before the server goes away; it answers
            // "close_ready". Never wait more than 4 s.
            e.Cancel = true;
            if (closeRequested) return;
            closeRequested = true;
            SaveWindowPlacement();
            this.Hide();
            try {
                this.webView.CoreWebView2.ExecuteScriptAsync(
                    "window.__refboardBeforeClose ? window.__refboardBeforeClose() : window.chrome.webview.postMessage('close_ready');");
            } catch { FinishClose(); return; }
            var t = new System.Windows.Forms.Timer { Interval = 4000 };
            t.Tick += (s2, e2) => { t.Stop(); FinishClose(); };
            t.Start();
            return;
        }
        if (!closeRequested) SaveWindowPlacement();
        StopOwnedServer();
    }

    private void FinishClose() {
        if (closeReady) return;
        closeReady = true;
        this.BeginInvoke(new Action(() => this.Close()));
    }

    // "Hakkında → Taşı": pick the new folder, then hand over to a %TEMP% copy of this launcher (this exe can't move
    // its own folder while it runs). The window closes normally first, so pending edits are saved.
    private string moveTo = null, moveHelper = null;
    private void StartMove() {
        if (!Install.IsInstalled(baseDir)) return;
        string from = baseDir.TrimEnd('\\');
        string start = Path.GetDirectoryName(from);
        string p = ModernFolderPicker.Pick(this.Handle, start, "RefBoard'u taşıyacağın yeri seç");
        if (string.IsNullOrEmpty(p)) return;
        string to = Path.GetFileName(p.TrimEnd('\\')).Equals("RefBoard", StringComparison.OrdinalIgnoreCase) ? p.TrimEnd('\\') : Path.Combine(p, "RefBoard");
        string why = null;
        if (string.Equals(to, from, StringComparison.OrdinalIgnoreCase)) why = "RefBoard zaten bu klasörde.";
        else if (to.StartsWith(from + "\\", StringComparison.OrdinalIgnoreCase)) why = "RefBoard kendi klasörünün içine taşınamaz.";
        else if (Directory.Exists(to) && Directory.EnumerateFileSystemEntries(to).GetEnumerator().MoveNext()) why = "Bu klasör boş değil:\n" + to;
        if (why != null) { MessageBox.Show(this, why, "RefBoard", MessageBoxButtons.OK, MessageBoxIcon.Information); return; }
        if (MessageBox.Show(this, "RefBoard panoların ve görsellerinle birlikte şuraya taşınacak:\n\n" + to +
                "\n\nRefBoard kapanıp yeni yerinde yeniden açılacak.", "RefBoard'u taşı",
                MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
        try {
            string tmp = Path.Combine(Path.GetTempPath(), "refboard-move-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            Directory.CreateDirectory(tmp);
            foreach (string f in Directory.GetFiles(from)) {
                string n = Path.GetFileName(f);
                if (n.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) || n.EndsWith(".dll", StringComparison.OrdinalIgnoreCase) || n.EndsWith(".ico", StringComparison.OrdinalIgnoreCase))
                    File.Copy(f, Path.Combine(tmp, n), true);
            }
            moveTo = to; moveHelper = tmp;
        } catch (Exception ex) {
            MessageBox.Show(this, "Taşıma başlatılamadı: " + ex.Message, "RefBoard");
            return;
        }
        this.Close();
    }

    private void OnFormClosed(object sender, FormClosedEventArgs e) {
        StopOwnedServer();
        if (moveTo != null) {
            try {
                Process.Start(new ProcessStartInfo(Path.Combine(moveHelper, "RefBoard.exe"),
                    "--move \"" + baseDir.TrimEnd('\\') + "\" \"" + moveTo + "\" --cleanup \"" + moveHelper + "\"") { WorkingDirectory = moveHelper });
            } catch { }
            return;
        }
        if (restartForUpdate) {
            try { Process.Start(Application.ExecutablePath, "--after-update"); } catch { }
        }
    }

    private bool IsLocalAppUrl(string uri) {
        Uri u;
        if (!Uri.TryCreate(uri, UriKind.Absolute, out u)) return false;
        return (u.Host == "127.0.0.1" || u.Host == "localhost") && u.Port == activePort;
    }

    private void OpenExternal(string uri) {
        if (string.IsNullOrEmpty(uri)) return;
        if (!uri.StartsWith("http://", StringComparison.OrdinalIgnoreCase) &&
            !uri.StartsWith("https://", StringComparison.OrdinalIgnoreCase)) return;
        try { Process.Start(new ProcessStartInfo(uri) { UseShellExecute = true }); } catch { }
    }

    private async void OnFormLoad(object sender, EventArgs e) {
        // Start server and WebView2 runtime in parallel to cut cold-start latency.
        var serverTask = Task.Run(() => EnsureServer());
        try {
            string userData = Path.Combine(baseDir, "data", "webview2_profile");
            Directory.CreateDirectory(userData);
            var env = await CoreWebView2Environment.CreateAsync(null, userData);
            await this.webView.EnsureCoreWebView2Async(env);
            this.webView.CoreWebView2.Settings.AreDefaultContextMenusEnabled = true;
            this.webView.CoreWebView2.Settings.IsStatusBarEnabled = false;
            this.webView.CoreWebView2.NewWindowRequested += (s2, ev) => {
                if (!IsLocalAppUrl(ev.Uri)) {
                    ev.Handled = true;
                    OpenExternal(ev.Uri);
                }
            };
            this.webView.CoreWebView2.NavigationStarting += (s2, ev) => {
                if (!IsLocalAppUrl(ev.Uri) &&
                    (ev.Uri.StartsWith("http://", StringComparison.OrdinalIgnoreCase) ||
                     ev.Uri.StartsWith("https://", StringComparison.OrdinalIgnoreCase))) {
                    ev.Cancel = true;
                    OpenExternal(ev.Uri);
                }
            };
            this.webView.CoreWebView2.WebMessageReceived += OnWebMessage;
            await serverTask;
            this.webView.Source = new Uri("http://127.0.0.1:" + activePort + "/");
        } catch (Exception ex) {
            MessageBox.Show("WebView2 başlatılamadı:\n" + ex.Message, "RefBoard", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void ToggleFullscreen() {
        if (!isFullscreen) {
            prevBorderStyle = this.FormBorderStyle;
            prevWindowState = this.WindowState;
            prevBounds = this.Bounds;
            this.WindowState = FormWindowState.Normal;
            this.FormBorderStyle = FormBorderStyle.None;
            this.Bounds = Screen.FromControl(this).Bounds;
            isFullscreen = true;
        } else {
            this.FormBorderStyle = prevBorderStyle;
            if (prevWindowState == FormWindowState.Maximized) {
                this.WindowState = FormWindowState.Maximized;
            } else {
                this.WindowState = FormWindowState.Normal;
                this.Bounds = prevBounds;
            }
            isFullscreen = false;
        }
    }

    private void OnWebMessage(object sender, CoreWebView2WebMessageReceivedEventArgs e) {
        try {
            string msg = e.TryGetWebMessageAsString();
            if (msg == "close_ready") {
                FinishClose();
                return;
            }
            if (msg == "apply_update") {
                restartForUpdate = true;
                this.Close(); // normal close (pending edits are saved), then restart into the update screen
                return;
            }
            if (msg == "move_install") {
                this.BeginInvoke(new Action(() => StartMove()));
                return;
            }
            if (msg == "toggle_fullscreen") {
                ToggleFullscreen();
                return;
            }
            if (msg == "toggle_topmost") {
                this.BeginInvoke(new Action(() => {
                    try {
                        this.TopMost = !this.TopMost;
                        string flag = this.TopMost ? "true" : "false";
                        this.webView.CoreWebView2.ExecuteScriptAsync("window.__refboardOnTopMostChanged && window.__refboardOnTopMostChanged(" + flag + ", false);");
                    } catch { }
                }));
                return;
            }
            if (msg == "query_topmost") {
                this.BeginInvoke(new Action(() => {
                    try {
                        string flag = this.TopMost ? "true" : "false";
                        this.webView.CoreWebView2.ExecuteScriptAsync("window.__refboardOnTopMostChanged && window.__refboardOnTopMostChanged(" + flag + ", true);");
                    } catch { }
                }));
                return;
            }
            if (msg != null && msg.StartsWith("open_external:")) {
                OpenExternal(msg.Substring("open_external:".Length).Trim());
                return;
            }
            if (msg != null && msg.StartsWith("pick_folder:")) {
                string initDir = msg.Substring("pick_folder:".Length).Trim();
                this.BeginInvoke(new Action(() => {
                    try {
                        string dir = (string.IsNullOrEmpty(initDir) || !Directory.Exists(initDir))
                            ? Path.Combine(baseDir, "exports") : initDir;
                        string chosen = ModernFolderPicker.Pick(this.Handle, dir, "Dışa Aktarma Klasörünü Seç");
                        string escaped = (chosen ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");
                        this.webView.CoreWebView2.ExecuteScriptAsync("window.__refboardOnFolderPicked && window.__refboardOnFolderPicked(\"" + escaped + "\");");
                    } catch { }
                }));
                return;
            }
            if (msg == "pick_project") {
                this.BeginInvoke(new Action(() => {
                    try {
                        string initDir = Path.Combine(baseDir, "exports");
                        string chosen = ModernFolderPicker.Pick(this.Handle, Directory.Exists(initDir) ? initDir : null, "RefBoard proje klasörünü seç");
                        string escaped = (chosen ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");
                        this.webView.CoreWebView2.ExecuteScriptAsync("window.__refboardOnProjectPicked && window.__refboardOnProjectPicked(\"" + escaped + "\");");
                    } catch { }
                }));
                return;
            }
            if (msg == "pick_media") {
                this.BeginInvoke(new Action(() => {
                    try {
                        string[] chosen = ModernFolderPicker.PickMediaFilesOrFolder(this.Handle, "Görsel veya Klasör Seç");
                        if (chosen == null || chosen.Length == 0) return;
                        var sb = new System.Text.StringBuilder("[");
                        for (int i = 0; i < chosen.Length; i++) {
                            if (i > 0) sb.Append(",");
                            sb.Append("\"").Append((chosen[i] ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"")).Append("\"");
                        }
                        sb.Append("]");
                        this.webView.CoreWebView2.ExecuteScriptAsync("window.__refboardOnMediaPicked && window.__refboardOnMediaPicked(" + sb.ToString() + ");");
                    } catch { }
                }));
                return;
            }
        } catch { }
    }
}

static class Program {
    [STAThread]
    static void Main(string[] args) {
        try { Native.SetCurrentProcessExplicitAppUserModelID("RefBoard.Studio.Desktop"); } catch { }
        string root = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        bool afterUpdate = Array.IndexOf(args, "--after-update") >= 0;
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (Array.IndexOf(args, "--move") >= 0) {  // "Hakkında → Taşı" helper, runs from %TEMP%
            MoveScreen.Main2(args);
            return;
        }
        if (Array.IndexOf(args, "--setup") >= 0) {  // first-time install window (started by get-refboard.ps1)
            Environment.ExitCode = SetupForm.Main2(args);
            return;
        }
        if (Array.IndexOf(args, "--uninstall") >= 0) {  // runs even if RefBoard is open; closes running copies inside UninstallForm
            Uninstaller.Run(root);
            return;
        }
        // One window only: a second launch brings the open window to the front instead.
        bool createdNew;
        // The source-folder copy (development) has its own lock, so it opens next to an installed RefBoard.
        string instance = (Install.IsInstalled(root) ? "" : ".Dev") + (Environment.GetEnvironmentVariable("REFBOARD_INSTANCE") ?? "");
        using (var mutex = new Mutex(true, "Local\\RefBoard.Studio.SingleInstance" + instance, out createdNew)) {
            if (!createdNew) {
                // Restarted by ourselves (update): wait for the old process to finish exiting.
                bool got = false;
                if (afterUpdate) { try { got = mutex.WaitOne(20000); } catch (AbandonedMutexException) { got = true; } }
                if (!got) { FocusExistingWindow(); return; }
            }
            bool updatedNow = afterUpdate;
            if (Install.IsInstalled(root)) {
                Install.CleanOldFiles(root);
                if (afterUpdate) Install.RefreshShortcuts(root);
                if (File.Exists(Path.Combine(root, "updates", "pending.txt"))) {
                    updatedNow = true;
                    var screen = new UpdateScreen(root);
                    Application.Run(screen);
                    if (screen.LauncherReplaced) {
                        // The new launcher takes over (it waits for this process to release the mutex).
                        try { Process.Start(Path.Combine(root, "RefBoard.exe"), "--after-update"); } catch { }
                        return;
                    }
                }
            }
            Application.Run(new RefBoardForm(root, updatedNow));
            GC.KeepAlive(mutex);
        }
    }

    static void FocusExistingWindow() {
        Process me = Process.GetCurrentProcess();
        for (int attempt = 0; attempt < 20; attempt++) {
            foreach (Process p in Process.GetProcessesByName(me.ProcessName)) {
                if (p.Id == me.Id) continue;
                try { if (!string.Equals(p.MainModule.FileName, me.MainModule.FileName, StringComparison.OrdinalIgnoreCase)) continue; } catch { continue; }
                IntPtr h = p.MainWindowHandle;
                if (h == IntPtr.Zero) continue;
                Native.ShowWindow(h, Native.IsIconic(h) ? 9 : 5); // SW_RESTORE : SW_SHOW
                Native.SetForegroundWindow(h);
                return;
            }
            Thread.Sleep(150); // the first instance may still be creating its window
        }
    }
}
