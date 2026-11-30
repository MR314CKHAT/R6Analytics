// R6 Analytics launcher: double-click to start the local web app.
//
// What it does (no console, no typing):
//   1. finds Python >= 3.14 (the project's .venv first, then the py launcher, then PATH),
//   2. starts `python -m r6analytics.web --no-open` hidden, with PYTHONPATH=<root>\src,
//   3. waits until http://127.0.0.1:8766/api/status answers and opens the browser,
//   4. shows a tray icon: Open / Show log / Quit (Quit stops the server).
// If the app already runs on the port, it only opens the browser.
//
// The launcher never downloads anything and binds nothing itself; the server
// stays on 127.0.0.1 (see src/r6analytics/web/__main__.py).
//
// Build: launcher\build.ps1 (uses the C# compiler that ships with Windows / .NET Framework 4).

using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher
{
    private const int Port = 8766;
    private static readonly string Url = "http://127.0.0.1:" + Port + "/";

    private static string root;
    private static string logPath;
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
            if (!created || ServerAnswers())
            {
                // another launcher (or a manually started server) already serves the app
                OpenBrowser();
                return 0;
            }

            root = FindRoot();
            if (root == null)
            {
                Fail("R6Analytics.exe must sit in the R6Analytics project folder (next to the 'src' folder).");
                return 1;
            }

            string python = FindPython();
            if (python == null)
            {
                DialogResult answer = MessageBox.Show(
                    "Python 3.14 or newer was not found.\n\nInstall it from python.org (tick \"Add python.exe to PATH\"), then start R6 Analytics again.\n\nOpen the download page now?",
                    "R6 Analytics", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                if (answer == DialogResult.Yes) Process.Start("https://www.python.org/downloads/windows/");
                return 1;
            }

            if (!StartServer(python)) return 1;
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

    // ---------------------------------------------------------------- setup

    private static string FindRoot()
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        for (int i = 0; i < 3 && dir != null; i++)
        {
            if (Directory.Exists(Path.Combine(dir, "src", "r6analytics"))) return dir.TrimEnd('\\');
            DirectoryInfo parent = Directory.GetParent(dir.TrimEnd('\\'));
            dir = parent == null ? null : parent.FullName;
        }
        return null;
    }

    private static string FindPython()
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
            if (IsPython314(c[0], c[1])) return c[0] + "\u0000" + c[1];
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

    private static bool StartServer(string python)
    {
        string[] parts = python.Split('\u0000');
        string logDir = Path.Combine(root, "out", "web");
        Directory.CreateDirectory(logDir);
        logPath = Path.Combine(logDir, "launcher.log");
        log = new StreamWriter(logPath, false, new UTF8Encoding(false));
        log.AutoFlush = true;
        log.WriteLine("[launcher] " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  python: " + parts[0] + " " + parts[1]);

        ProcessStartInfo info = new ProcessStartInfo(parts[0], parts[1] + "-m r6analytics.web --no-open --port " + Port);
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.WorkingDirectory = root;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        string src = Path.Combine(root, "src");
        string existing = Environment.GetEnvironmentVariable("PYTHONPATH");
        info.EnvironmentVariables["PYTHONPATH"] = string.IsNullOrEmpty(existing) ? src : src + ";" + existing;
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
        for (int i = 0; i < 120; i++) // up to 60 s (first start compiles the modules)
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
                // whole tree: the venv python.exe starts the real python as a child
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
        catch (Exception) { } // without a job, Quit still kills the direct child
    }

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
