// R6 Analytics launcher: double-click to start the local web app. Nothing else to install.
//
// Two modes, picked automatically:
//   * Standalone (the normal case for people who only download R6Analytics.exe):
//     the exe carries payload.zip (an isolated Python 3.14 runtime + the app's src/ and
//     config/, see launcher/make_payload.py). On the first start of a build it extracts it
//     to %LOCALAPPDATA%\R6Analytics\runtime-<hash> and removes older runtimes. The database,
//     the log and map images live in %LOCALAPPDATA%\R6Analytics\data, so they survive an
//     update of the exe.
//   * Project folder (developer): if the exe sits next to src\r6analytics and a Python >= 3.14
//     is found (.venv, py launcher, PATH), it runs that checkout with PYTHONPATH=src and the
//     project's out\web database.
// Then: start `python -m r6analytics.web --no-open` hidden, wait for /api/status, open the
// browser, show a tray icon (Open / Open data folder / Show log / Quit).
// A second start only opens the browser. The server tree is tied to a kill-on-close job
// object, so it never outlives the launcher.
//
// The launcher never downloads anything; the server stays on 127.0.0.1
// (see src/r6analytics/web/__main__.py).
//
// Build: launcher\build.ps1 (C# compiler that ships with Windows / .NET Framework 4).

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
using System.Windows.Forms;

internal static class Launcher
{
    private const int Port = 8766;
    private const string PayloadName = "payload.zip";
    private static readonly string Url = "http://127.0.0.1:" + Port + "/";

    private static string pythonExe;
    private static string pythonArgs = "";
    private static string workDir;
    private static string dataDir;
    private static string logPath;
    private static readonly Dictionary<string, string> extraEnv = new Dictionary<string, string>();

    private static Process server;
    private static NotifyIcon tray;
    private static StreamWriter log;
    private static bool quitting;
    private static IntPtr job = IntPtr.Zero; // kill-on-close job holding the launcher and the server tree

    [STAThread]
    private static int Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        bool created;
        using (Mutex mutex = new Mutex(true, "R6AnalyticsLauncher", out created))
        {
            if (!created)
            {
                // another launcher is starting or running: wait for its server, then open it
                for (int i = 0; i < 180 && !ServerAnswers(); i++) Thread.Sleep(500);
                OpenBrowser();
                return 0;
            }
            if (ServerAnswers())
            {
                OpenBrowser(); // a manually started server already serves the app
                return 0;
            }

            if (!Prepare()) return 1;
            if (!StartServer()) return 1;
            if (!WaitForServer())
            {
                StopServer();
                Fail("The web app did not start.\n\n" + LogTail());
                return 1;
            }

            OpenBrowser();
            ShowTray();
            Application.Run();
            return 0;
        }
    }

    // ---------------------------------------------------------------- modes

    private static bool Prepare()
    {
        string root = FindProjectRoot();
        if (root != null)
        {
            string[] python = FindPython(root);
            if (python != null)
            {
                pythonExe = python[0];
                pythonArgs = python[1];
                workDir = root;
                dataDir = Path.Combine(root, "out", "web");
                string src = Path.Combine(root, "src");
                string existing = Environment.GetEnvironmentVariable("PYTHONPATH");
                extraEnv["PYTHONPATH"] = string.IsNullOrEmpty(existing) ? src : src + ";" + existing;
                return true;
            }
        }
        if (HasPayload()) return PrepareStandalone();
        Fail(root != null
            ? "Python 3.14 or newer was not found, and this build of R6Analytics.exe has no embedded runtime."
            : "This build of R6Analytics.exe has no embedded runtime. Rebuild it with launcher\\build.ps1.");
        return false;
    }

    private static bool PrepareStandalone()
    {
        string baseDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "R6Analytics");
        dataDir = Path.Combine(baseDir, "data");
        string mapImages = Path.Combine(dataDir, "map_images");
        try
        {
            Directory.CreateDirectory(mapImages);
            string runtime = Path.Combine(baseDir, "runtime-" + PayloadId());
            if (!File.Exists(Path.Combine(runtime, ".complete")))
            {
                using (NotifyIcon busy = new NotifyIcon())
                {
                    busy.Icon = MakeIcon();
                    busy.Text = "R6 Analytics - preparing";
                    busy.Visible = true;
                    busy.ShowBalloonTip(5000, "R6 Analytics", "Preparing the first start (a few seconds) ...", ToolTipIcon.Info);
                    Extract(runtime);
                    busy.Visible = false;
                }
            }
            RemoveOldRuntimes(baseDir, runtime);
            pythonExe = Path.Combine(runtime, "python", "python.exe");
            workDir = Path.Combine(runtime, "app");
            pythonArgs = "";
            extraEnv["R6A_MAP_IMAGE_DIR"] = mapImages;
            return true;
        }
        catch (Exception ex)
        {
            Fail("Could not prepare R6 Analytics in " + baseDir + ":\n" + ex.Message);
            return false;
        }
    }

    private static bool HasPayload()
    {
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadName)) return s != null;
    }

    private static string PayloadId()
    {
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadName))
        using (SHA256 sha = SHA256.Create())
        {
            byte[] hash = sha.ComputeHash(s);
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < 8; i++) sb.Append(hash[i].ToString("x2"));
            return sb.ToString();
        }
    }

    private static void Extract(string runtime)
    {
        string tmp = runtime + ".tmp";
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        if (Directory.Exists(runtime)) Directory.Delete(runtime, true); // incomplete earlier attempt
        string tmpFull = Path.GetFullPath(tmp) + Path.DirectorySeparatorChar;
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadName))
        using (ZipArchive zip = new ZipArchive(s, ZipArchiveMode.Read))
        {
            foreach (ZipArchiveEntry entry in zip.Entries)
            {
                string target = Path.GetFullPath(Path.Combine(tmp, entry.FullName));
                if (!target.StartsWith(tmpFull, StringComparison.OrdinalIgnoreCase)) continue; // never write outside
                if (entry.FullName.EndsWith("/")) { Directory.CreateDirectory(target); continue; }
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                entry.ExtractToFile(target, true);
            }
        }
        Directory.Move(tmp, runtime);
        File.WriteAllText(Path.Combine(runtime, ".complete"), DateTime.Now.ToString("o"));
    }

    private static void RemoveOldRuntimes(string baseDir, string keep)
    {
        foreach (string dir in Directory.GetDirectories(baseDir, "runtime-*"))
        {
            if (string.Equals(dir.TrimEnd('\\'), keep.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase)) continue;
            try { Directory.Delete(dir, true); } catch (Exception) { } // in use or locked: next start
        }
    }

    private static string FindProjectRoot()
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        if (Directory.Exists(Path.Combine(dir, "src", "r6analytics"))) return dir;
        return null;
    }

    private static string[] FindPython(string root)
    {
        string venv = Path.Combine(root, ".venv", "Scripts", "python.exe");
        string[][] candidates = new string[][]
        {
            new string[] { venv, "" },
            new string[] { "py.exe", "-3.14 " },
            new string[] { "py.exe", "-3 " },
            new string[] { "python.exe", "" },
        };
        foreach (string[] c in candidates)
        {
            if (c[0] == venv && !File.Exists(venv)) continue;
            if (IsPython314(c[0], c[1])) return c;
        }
        return null;
    }

    private static bool IsPython314(string exe, string prefixArgs)
    {
        try
        {
            ProcessStartInfo info = new ProcessStartInfo(exe, prefixArgs + "-c \"import sys; print(sys.version_info >= (3, 14))\"");
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            using (Process p = Process.Start(info))
            {
                string output = p.StandardOutput.ReadToEnd();
                if (!p.WaitForExit(15000)) { try { p.Kill(); } catch (Exception) { } return false; }
                return p.ExitCode == 0 && output.Trim() == "True";
            }
        }
        catch (Exception)
        {
            return false; // not installed / not on PATH
        }
    }

    // ---------------------------------------------------------------- server

    private static bool StartServer()
    {
        Directory.CreateDirectory(dataDir);
        logPath = Path.Combine(dataDir, "launcher.log");
        log = new StreamWriter(new FileStream(logPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite), new UTF8Encoding(false));
        log.AutoFlush = true;
        log.WriteLine("[launcher] " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  python: " + pythonExe + " " + pythonArgs);

        ProcessStartInfo info = new ProcessStartInfo(pythonExe,
            pythonArgs + "-m r6analytics.web --no-open --port " + Port + " --data-dir \"" + dataDir + "\"");
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.WorkingDirectory = workDir;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        foreach (KeyValuePair<string, string> kv in extraEnv) info.EnvironmentVariables[kv.Key] = kv.Value;
        info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";

        try
        {
            server = new Process();
            server.StartInfo = info;
            server.EnableRaisingEvents = true;
            server.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { WriteLog(e.Data); };
            server.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { WriteLog(e.Data); };
            server.Exited += OnServerExited;
            AttachToJob(Process.GetCurrentProcess()); // before Start: every child inherits the job, no race
            server.Start();
            server.BeginOutputReadLine();
            server.BeginErrorReadLine();
            return true;
        }
        catch (Exception ex)
        {
            Fail("Could not start Python: " + ex.Message);
            return false;
        }
    }

    private static bool WaitForServer()
    {
        for (int i = 0; i < 180; i++) // up to 90 s (the first start compiles the modules)
        {
            if (server.HasExited) return false;
            if (ServerAnswers()) return true;
            Thread.Sleep(500);
        }
        return false;
    }

    private static bool ServerAnswers()
    {
        try
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(Url + "api/status");
            req.Timeout = 1500;
            req.Proxy = null;
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            {
                return resp.StatusCode == HttpStatusCode.OK;
            }
        }
        catch (Exception)
        {
            return false;
        }
    }

    // ---------------------------------------------------------------- tray

    private static void ShowTray()
    {
        ContextMenuStrip menu = new ContextMenuStrip();
        ToolStripItem open = menu.Items.Add("Open R6 Analytics", null, delegate { OpenBrowser(); });
        open.Font = new Font(open.Font, FontStyle.Bold);
        menu.Items.Add("Open data folder", null, delegate { Process.Start("explorer.exe", "\"" + dataDir + "\""); });
        menu.Items.Add("Show log", null, delegate { Process.Start("notepad.exe", "\"" + logPath + "\""); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Quit (stop the server)", null, delegate { Quit(); });

        tray = new NotifyIcon();
        tray.Icon = MakeIcon();
        tray.Text = "R6 Analytics - " + Url;
        tray.ContextMenuStrip = menu;
        tray.DoubleClick += delegate { OpenBrowser(); };
        tray.Visible = true;
        tray.ShowBalloonTip(4000, "R6 Analytics is running", "Opened in your browser. Right-click this icon to quit.", ToolTipIcon.Info);
    }

    private static Icon MakeIcon()
    {
        Bitmap bmp = new Bitmap(32, 32);
        using (Graphics g = Graphics.FromImage(bmp))
        using (SolidBrush bg = new SolidBrush(Color.FromArgb(232, 72, 44)))
        using (Font font = new Font("Segoe UI", 12f, FontStyle.Bold, GraphicsUnit.Pixel))
        {
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
            g.FillEllipse(bg, 0, 0, 31, 31);
            StringFormat center = new StringFormat();
            center.Alignment = StringAlignment.Center;
            center.LineAlignment = StringAlignment.Center;
            g.DrawString("R6", font, Brushes.White, new RectangleF(0, 1, 32, 32), center);
        }
        return Icon.FromHandle(bmp.GetHicon());
    }

    // ---------------------------------------------------------------- helpers

    private static void OpenBrowser()
    {
        try { Process.Start(Url); }
        catch (Exception ex) { Fail("Could not open the browser: " + ex.Message + "\n\nOpen " + Url + " manually."); }
    }

    private static void OnServerExited(object sender, EventArgs e)
    {
        if (quitting || tray == null) return;
        // the server died while the tray was up: tell the user and end the launcher
        MessageBox.Show("The R6 Analytics server stopped unexpectedly.\n\n" + LogTail(), "R6 Analytics", MessageBoxButtons.OK, MessageBoxIcon.Error);
        quitting = true;
        tray.Visible = false;
        Application.Exit();
    }

    private static void Quit()
    {
        quitting = true;
        StopServer();
        if (tray != null) tray.Visible = false;
        Application.Exit();
    }

    private static void StopServer()
    {
        quitting = true;
        try
        {
            if (server != null && !server.HasExited)
            {
                // whole tree: in project mode the venv python.exe starts the real python as a child
                ProcessStartInfo kill = new ProcessStartInfo("taskkill.exe", "/T /F /PID " + server.Id);
                kill.UseShellExecute = false;
                kill.CreateNoWindow = true;
                using (Process k = Process.Start(kill)) k.WaitForExit(5000);
                if (!server.HasExited) server.Kill();
                server.WaitForExit(5000);
            }
        }
        catch (Exception) { }
    }

    // ---------------------------------------------------------------- job object

    [StructLayout(LayoutKind.Sequential)]
    private struct BasicLimits
    {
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
    private struct IoCounters
    {
        public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
        public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ExtendedLimits
    {
        public BasicLimits Basic;
        public IoCounters Io;
        public UIntPtr ProcessMemoryLimit;
        public UIntPtr JobMemoryLimit;
        public UIntPtr PeakProcessMemoryUsed;
        public UIntPtr PeakJobMemoryUsed;
    }

    private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;
    private const int JobObjectExtendedLimitInformation = 9;

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr CreateJobObject(IntPtr attributes, string name);

    [DllImport("kernel32.dll")]
    private static extern bool SetInformationJobObject(IntPtr job, int infoClass, ref ExtendedLimits info, int length);

    [DllImport("kernel32.dll")]
    private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

    private static void AttachToJob(Process p)
    {
        try
        {
            IntPtr handle = CreateJobObject(IntPtr.Zero, null);
            if (handle == IntPtr.Zero) return;
            ExtendedLimits info = new ExtendedLimits();
            info.Basic.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if (SetInformationJobObject(handle, JobObjectExtendedLimitInformation, ref info, Marshal.SizeOf(typeof(ExtendedLimits)))
                && AssignProcessToJobObject(handle, p.Handle))
            {
                job = handle; // never closed explicitly: when the launcher exits (even killed), Windows closes it and ends the server tree
            }
        }
        catch (Exception) { } // without a job, Quit still kills the server tree
    }

    // ---------------------------------------------------------------- log

    private static readonly object logLock = new object();

    private static void WriteLog(string line)
    {
        if (line == null) return;
        lock (logLock) { try { log.WriteLine(line); } catch (Exception) { } }
    }

    private static string LogTail()
    {
        try
        {
            string text;
            lock (logLock)
            {
                using (FileStream fs = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                using (StreamReader r = new StreamReader(fs)) text = r.ReadToEnd();
            }
            if (text.Length > 1200) text = "..." + text.Substring(text.Length - 1200);
            return "Log (" + logPath + "):\n" + text;
        }
        catch (Exception)
        {
            return "Log: " + logPath;
        }
    }

    private static void Fail(string message)
    {
        MessageBox.Show(message, "R6 Analytics", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}
