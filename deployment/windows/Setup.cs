using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class Setup {
    static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Tempera",
        Environment.GetEnvironmentVariable("TEMPERA_SETUP_REHEARSAL") == "1" ? "Console-Rehearsal" : "Console");
    static readonly string Self = Assembly.GetExecutingAssembly().Location;
    static readonly string WindowsSystem = Environment.GetFolderPath(Environment.SpecialFolder.System);
    static readonly string Saved = Path.Combine(Root, "Tempera.exe");
    static Form StatusForm;
    static Label StatusLabel;
    static Label ElapsedLabel;
    static ProgressBar Progress;
    static System.Windows.Forms.Timer StatusTimer;
    static DateTime InstallStarted;
    static System.Drawing.Image BrandLogo;
    static string Quote(string s) { return "\"" + s + "\""; }

    static string GetOrCreateProject() {
        string path = Path.Combine(Root, "tempera-project.txt");
        if (File.Exists(path)) {
            string existing = File.ReadAllText(path).Trim();
            if (existing.Length > 0) return existing;
        }
        string project = "tempera-" + Guid.NewGuid().ToString("N").Substring(0, 10);
        File.WriteAllText(path, project + Environment.NewLine);
        return project;
    }

    static int FindAvailablePort() {
        int requested;
        if (!Int32.TryParse(Environment.GetEnvironmentVariable("TEMPERA_PORT"), out requested) || requested < 1 || requested > 65535)
            requested = 8080;
        for (int port = requested; port < requested + 100 && port <= 65535; port++) {
            try {
                using (var client = new TcpClient()) {
                    var pending = client.BeginConnect(IPAddress.Loopback, port, null, null);
                    if (pending.AsyncWaitHandle.WaitOne(150) && client.Connected) continue;
                }
            } catch (SocketException) { }
            TcpListener listener = null;
            try {
                listener = new TcpListener(IPAddress.Loopback, port);
                listener.Start();
                return port;
            } catch (SocketException) { }
            finally { if (listener != null) listener.Stop(); }
        }
        throw new Exception("사용 가능한 Console 포트를 찾지 못했습니다.");
    }

    static void Status(string message) {
        if (StatusLabel == null) return;
        StatusLabel.Text = message;
        StatusForm.Refresh();
    }

    static void Phase(string message, int percent, string estimate, bool busy) {
        Status(message);
        if (Progress != null) {
            Progress.Style = busy ? ProgressBarStyle.Marquee : ProgressBarStyle.Continuous;
            if (!busy) Progress.Value = Math.Max(0, Math.Min(100, percent));
        }
        if (ElapsedLabel != null) ElapsedLabel.Text = "경과 시간: 00:00   ·   예상: " + estimate;
        StatusForm.Refresh();
    }

    static void ShowStatus(string message) {
        InstallStarted = DateTime.UtcNow;
        try {
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("release.zip"))
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
            using (var logoStream = zip.GetEntry("logo-header.png").Open())
            using (var memory = new MemoryStream()) {
                logoStream.CopyTo(memory);
                memory.Position = 0;
                using (var source = System.Drawing.Image.FromStream(memory)) BrandLogo = new System.Drawing.Bitmap(source);
            }
        } catch { BrandLogo = null; }
        StatusForm = new Form { Text = "Tempera 설치", Width = 560, Height = 205,
            FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
            MinimizeBox = false, StartPosition = FormStartPosition.CenterScreen, ControlBox = false,
            BackColor = System.Drawing.Color.White };
        if (BrandLogo != null) StatusForm.Controls.Add(new PictureBox { Left = 24, Top = 22, Width = 112, Height = 52, SizeMode = PictureBoxSizeMode.Zoom, Image = BrandLogo });
        StatusLabel = new Label { Left = 150, Top = 30, Width = 380, Height = 38, TextAlign = System.Drawing.ContentAlignment.MiddleLeft, Text = message,
            Font = new System.Drawing.Font("Segoe UI", 11F), ForeColor = System.Drawing.Color.FromArgb(20, 31, 55) };
        Progress = new ProgressBar { Left = 24, Top = 82, Width = 512, Height = 22, Style = ProgressBarStyle.Marquee, MarqueeAnimationSpeed = 28 };
        ElapsedLabel = new Label { Left = 24, Top = 120, Width = 512, Height = 28, TextAlign = System.Drawing.ContentAlignment.MiddleCenter, Text = "경과 시간: 00:00   ·   예상: 준비 중",
            Font = new System.Drawing.Font("Segoe UI", 9F), ForeColor = System.Drawing.Color.FromArgb(100, 116, 139) };
        StatusForm.Controls.Add(StatusLabel);
        StatusForm.Controls.Add(Progress);
        StatusForm.Controls.Add(ElapsedLabel);
        StatusTimer = new System.Windows.Forms.Timer { Interval = 1000 };
        StatusTimer.Tick += (sender, args) => {
            if (ElapsedLabel != null) {
                TimeSpan elapsed = DateTime.UtcNow - InstallStarted;
                string current = ElapsedLabel.Text;
                int marker = current.IndexOf("   ·");
                ElapsedLabel.Text = "경과 시간: " + elapsed.ToString(@"mm\:ss") + (marker >= 0 ? current.Substring(marker) : "");
            }
        };
        StatusTimer.Start();
        StatusForm.Show();
        StatusForm.Refresh();
    }

    static void CloseStatus() {
        if (StatusTimer != null) { StatusTimer.Stop(); StatusTimer.Dispose(); StatusTimer = null; }
        if (StatusForm != null) { StatusForm.Close(); StatusForm.Dispose(); StatusForm = null; StatusLabel = null; ElapsedLabel = null; Progress = null; }
        if (BrandLogo != null) { BrandLogo.Dispose(); BrandLogo = null; }
    }

    static int Run(string exe, string args, bool elevate = false, bool docker = false) {
        var p = new ProcessStartInfo(exe, args) { WorkingDirectory = Root, UseShellExecute = elevate,
            CreateNoWindow = !elevate, WindowStyle = ProcessWindowStyle.Hidden };
        if (elevate) p.Verb = "runas";
        if (docker) {
            p.EnvironmentVariables.Remove("DOCKER_CONTEXT");
            p.EnvironmentVariables["DOCKER_HOST"] = "npipe:////./pipe/dockerDesktopLinuxEngine";
        }
        using (var child = Process.Start(p)) { child.WaitForExit(); return child.ExitCode; }
    }

    static string DockerCli() {
        var candidates = new System.Collections.Generic.List<string>(new [] {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\DockerDesktop\resources\bin\docker.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Docker\Docker\resources\bin\docker.exe") });
        string pathEnvironment = Environment.GetEnvironmentVariable("PATH") ?? String.Empty;
        foreach (string directory in pathEnvironment.Split(new [] { Path.PathSeparator }, StringSplitOptions.RemoveEmptyEntries))
            candidates.Add(Path.Combine(directory.Trim(), "docker.exe"));
        foreach (string path in candidates)
            if (File.Exists(path)) return path;
        return null;
    }

    static void InstallLauncher() {
        if (String.Equals(Self, Saved, StringComparison.OrdinalIgnoreCase)) return;
        try {
            File.Copy(Self, Saved, true);
        } catch (IOException error) {
            throw new IOException("기존 Tempera가 실행 중이거나 설치 폴더가 사용 중입니다. Tempera를 종료한 뒤 다시 설치해 주세요.", error);
        }
    }

    static void ResumeAfterSignIn() {
        InstallLauncher();
        using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\RunOnce"))
            k.SetValue("TemperaConsoleSetup", Quote(Saved));
        MessageBox.Show("Windows를 다시 시작하고 같은 계정으로 로그인하면 설치를 이어갑니다.", "Tempera");
    }

    static string EdgeCli() {
        foreach (string path in new [] {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), @"Microsoft\Edge\Application\msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Microsoft\Edge\Application\msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Microsoft\Edge\Application\msedge.exe") })
            if (File.Exists(path)) return path;
        return null;
    }

    static void CreateShortcut(string path, string target, string arguments, string description) {
        var shellType = Type.GetTypeFromProgID("WScript.Shell");
        dynamic shell = Activator.CreateInstance(shellType);
        dynamic shortcut = shell.CreateShortcut(path);
        shortcut.TargetPath = target;
        shortcut.Arguments = arguments;
        shortcut.WorkingDirectory = Root;
        shortcut.Description = description;
        string icon = Path.Combine(Root, "Tempera.ico");
        shortcut.IconLocation = (File.Exists(icon) ? icon : target) + ",0";
        shortcut.Save();
    }

    static void InstallShortcuts() {
        string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.StartMenu), "Programs", "Tempera");
        Directory.CreateDirectory(startMenu);
        CreateShortcut(Path.Combine(desktop, "Tempera.lnk"), Saved, "--launch", "Tempera Console");
        CreateShortcut(Path.Combine(startMenu, "Tempera.lnk"), Saved, "--launch", "Tempera Console");
        // One more icon for the Android lab: it fetches the JDK, SDK, emulator and training app on its own, so nothing is installed by hand.
        string lab = Path.Combine(Root, "start-mobile-lab.bat");
        CreateShortcut(Path.Combine(desktop, "Tempera Mobile Lab.lnk"), lab, "", "Tempera Android lab (first run downloads about 1.5 GB)");
        CreateShortcut(Path.Combine(startMenu, "Tempera Mobile Lab.lnk"), lab, "", "Tempera Android lab (first run downloads about 1.5 GB)");
    }

    static void RemoveShortcut(string path) {
        try { if (File.Exists(path)) File.Delete(path); } catch { }
    }

    static void RemoveShortcuts() {
        string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.StartMenu), "Programs", "Tempera");
        RemoveShortcut(Path.Combine(desktop, "Tempera.lnk"));
        RemoveShortcut(Path.Combine(desktop, "Tempera Mobile Lab.lnk"));
        RemoveShortcut(Path.Combine(startMenu, "Tempera.lnk"));
        RemoveShortcut(Path.Combine(startMenu, "Tempera Mobile Lab.lnk"));
        try { if (Directory.Exists(startMenu) && Directory.GetFileSystemEntries(startMenu).Length == 0) Directory.Delete(startMenu); } catch { }
    }

    static string ExistingProject() {
        string path = Path.Combine(Root, "tempera-project.txt");
        if (!File.Exists(path)) return null;
        string project = File.ReadAllText(path).Trim();
        return project.Length == 0 ? null : project;
    }

    static void RegisterUninstall() {
        using (var key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Tempera")) {
            key.SetValue("DisplayName", "Tempera Console");
            key.SetValue("DisplayVersion", "20261202.4-rc2");
            key.SetValue("Publisher", "Tempera");
            key.SetValue("InstallLocation", Root);
            key.SetValue("DisplayIcon", Path.Combine(Root, "Tempera.ico"));
            key.SetValue("UninstallString", Quote(Saved) + " --uninstall");
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
    }

    static void ScheduleRootRemoval() {
        string powershell = Path.Combine(WindowsSystem, @"WindowsPowerShell\v1.0\powershell.exe");
        string cleanup = Path.Combine(Path.GetTempPath(), "Tempera-remove-" + Guid.NewGuid().ToString("N") + ".ps1");
        string escapedRoot = Root.Replace("'", "''");
        File.WriteAllText(cleanup,
            "Start-Sleep -Seconds 2; Remove-Item -LiteralPath '" + escapedRoot + "' -Recurse -Force -ErrorAction SilentlyContinue; " +
            "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue");
        Process.Start(new ProcessStartInfo(powershell,
            "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File " + Quote(cleanup)) {
                UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Path.GetTempPath()
            });
    }

    static int Uninstall() {
        if (MessageBox.Show("Tempera Console과 로컬 설정, 컨테이너를 제거할까요?", "Tempera 제거",
                MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes) return 0;
        string docker = DockerCli();
        string project = ExistingProject();
        string compose = Path.Combine(Root, "compose.yaml");
        if (docker != null && project != null && File.Exists(compose))
            Run(docker, "compose -p " + Quote(project) + " -f " + Quote(compose) + " down --remove-orphans", false, true);
        RemoveShortcuts();
        using (var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Tempera", true))
            if (key != null) Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Tempera", false);
        ScheduleRootRemoval();
        return 0;
    }

    static bool InstallMobileLab;

    // The choice is made once, before anything is installed. TEMPERA_SETUP_MOBILE_LAB=1/0 answers it for unattended installs.
    static bool AskComponents() {
        string forced = Environment.GetEnvironmentVariable("TEMPERA_SETUP_MOBILE_LAB");
        if (forced == "1" || forced == "0") { InstallMobileLab = forced == "1"; return true; }
        if (Environment.GetEnvironmentVariable("TEMPERA_SETUP_NO_BROWSER") == "1") return true;
        using (var form = new Form { Text = "Tempera 설치", Width = 560, Height = 285, FormBorderStyle = FormBorderStyle.FixedDialog,
            MaximizeBox = false, MinimizeBox = false, StartPosition = FormStartPosition.CenterScreen, BackColor = System.Drawing.Color.White })
        using (var box = new CheckBox { Left = 28, Top = 66, Width = 490, Height = 26, Checked = true, Text = "Android 모바일 점검 랩도 함께 설치" })
        using (var ok = new Button { Left = 340, Top = 202, Width = 90, Height = 32, Text = "설치", DialogResult = DialogResult.OK })
        using (var cancel = new Button { Left = 440, Top = 202, Width = 90, Height = 32, Text = "취소", DialogResult = DialogResult.Cancel }) {
            form.Controls.Add(new Label { Left = 28, Top = 24, Width = 500, Height = 28, Text = "설치할 구성 요소를 선택하세요." });
            form.Controls.Add(new Label { Left = 28, Top = 100, Width = 500, Height = 90, ForeColor = System.Drawing.Color.DimGray,
                Text = "Android 에뮬레이터와 연습용 앱을 자동으로 준비하고 콘솔에 연결합니다. 별도로 설치할 것은 없습니다.\r\n" +
                       "처음 한 번 약 1.5GB를 내려받고, 디스크 여유 8GB와 10~20분이 필요합니다.\r\n" +
                       "체크하지 않아도 나중에 바탕화면의 Tempera Mobile Lab으로 설치할 수 있습니다." });
            form.Controls.Add(box); form.Controls.Add(ok); form.Controls.Add(cancel);
            form.AcceptButton = ok; form.CancelButton = cancel;
            if (form.ShowDialog() != DialogResult.OK) return false;
            InstallMobileLab = box.Checked;
            return true;
        }
    }

    // A lab that fails to install never fails Tempera itself: the Console already works, and the desktop icon can be run again.
    static void SetUpMobileLab() {
        Phase("Android 모바일 랩을 준비하는 중입니다...", 92, "처음에는 10~20분", true);
        Status("Android 에뮬레이터와 연습용 앱을 내려받는 중입니다. 창을 닫지 마세요.");
        Environment.SetEnvironmentVariable("TEMPERA_START_NO_BROWSER", "1");
        string log = Path.Combine(Root, "mobile-lab.log");
        string powershell = Path.Combine(WindowsSystem, @"WindowsPowerShell\v1.0\powershell.exe");
        string script = Path.Combine(Root, "start.ps1");
        int code = Run(Path.Combine(WindowsSystem, "cmd.exe"),
            "/c \"" + Quote(powershell) + " -NoProfile -ExecutionPolicy Bypass -File " + Quote(script) + " -MobileLab > " + Quote(log) + " 2>&1\"");
        if (code != 0 && Environment.GetEnvironmentVariable("TEMPERA_SETUP_NO_BROWSER") != "1")
            MessageBox.Show("Android 모바일 랩을 설치하지 못했습니다. Tempera는 정상적으로 설치되었습니다.\r\n바탕화면의 Tempera Mobile Lab으로 다시 시도할 수 있습니다.\r\n\r\n자세한 기록: " + log, "Tempera 설치");
    }

    static void LaunchApp() {
        Environment.SetEnvironmentVariable("TEMPERA_START_NO_BROWSER", "1");
        string powershell = Path.Combine(WindowsSystem, @"WindowsPowerShell\v1.0\powershell.exe");
        string start = Path.Combine(Root, "start.ps1");
        if (File.Exists(start) && Run(powershell, "-NoProfile -ExecutionPolicy Bypass -File " + Quote(start)) != 0)
            throw new Exception("Tempera 서비스를 시작하지 못했습니다.");
        string port = Environment.GetEnvironmentVariable("TEMPERA_PORT") ?? "8080";
        string url = "http://127.0.0.1:" + port;
        string edge = EdgeCli();
        if (edge != null) Process.Start(new ProcessStartInfo(edge, "--app=" + url) { UseShellExecute = false, WorkingDirectory = Root });
        else Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
    }

    static bool PrepareDocker() {
        var docker = DockerCli();
        if (docker == null) {
            var answer = MessageBox.Show("Docker Desktop과 WSL 2가 필요합니다. Microsoft WSL 설정과 Docker 공식 설치 프로그램을 시작할까요? 관리자 승인이나 재부팅이 필요할 수 있습니다.", "Tempera", MessageBoxButtons.OKCancel);
            if (answer != DialogResult.OK) return false;
            var wsl = Path.Combine(WindowsSystem, "wsl.exe");
            if (!File.Exists(wsl)) throw new Exception("이 Windows 버전에서 WSL 설치 도구를 찾을 수 없습니다.");
            if (Run(wsl, "--status") != 0) {
                string marker = Path.Combine(Root, ".wsl-restart-pending");
                if (File.Exists(marker)) throw new Exception("재시작 후에도 WSL 2가 준비되지 않았습니다. Windows 가상화 기능과 BIOS 가상화를 확인한 뒤 다시 실행하세요.");
                int code = Run(wsl, "--install --no-distribution", true);
                if (code != 0 && code != 3010 && code != 1641) throw new Exception("WSL 설치 실패 (" + code + ")");
                File.WriteAllText(marker, DateTime.UtcNow.ToString("o"));
                ResumeAfterSignIn(); return false;
            }
            File.Delete(Path.Combine(Root, ".wsl-restart-pending"));
            int updated = Run(wsl, "--update", true);
            if (updated == 3010 || updated == 1641) { ResumeAfterSignIn(); return false; }
            if (updated != 0) throw new Exception("WSL 업데이트 실패 (" + updated + ")");
            string installer = Path.Combine(Root, "Docker Desktop Installer.exe");
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using (var wc = new WebClient()) wc.DownloadFile("https://desktop.docker.com/win/main/amd64/Docker%20Desktop%20Installer.exe", installer);
            // Fixed command and environment value keep local paths out of the PowerShell program.
            Environment.SetEnvironmentVariable("TEMPERA_DOCKER_INSTALLER", installer);
            string verify = "$s=Get-AuthenticodeSignature -LiteralPath $env:TEMPERA_DOCKER_INSTALLER; if($s.Status -ne 'Valid'){exit 1}; $n=$s.SignerCertificate.GetNameInfo('SimpleName',$false); if($n -notmatch '^Docker,? Inc\\.?$'){exit 1}";
            if (Run(Path.Combine(WindowsSystem, @"WindowsPowerShell\v1.0\powershell.exe"),
                    "-NoProfile -NonInteractive -EncodedCommand " + Convert.ToBase64String(System.Text.Encoding.Unicode.GetBytes(verify))) != 0)
                throw new Exception("Docker 설치 프로그램의 서명을 확인할 수 없습니다.");
            int result = Run(installer, "install --backend=wsl-2", true);
            if (result == 3010 || result == 1641) { ResumeAfterSignIn(); return false; }
            if (result != 0) throw new Exception("Docker Desktop 설치 실패 (" + result + ")");
            docker = DockerCli();
        }
        if (docker == null) throw new Exception("Docker Desktop CLI를 찾을 수 없습니다.");
        if (Run(docker, "info --format \"{{.OSType}}\"", false, true) != 0) {
            var desktop = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(docker), @"..\..\Docker Desktop.exe"));
            if (!File.Exists(desktop)) throw new Exception("Docker Desktop 실행 파일을 찾을 수 없습니다.");
            Process.Start(new ProcessStartInfo(desktop) { UseShellExecute = true });
            Console.WriteLine("Docker Desktop 초기 설정을 완료하세요. Linux 엔진을 기다립니다.");
            var end = DateTime.UtcNow.AddMinutes(5);
            while (Run(docker, "info --format \"{{.OSType}}\"", false, true) != 0) {
                if (DateTime.UtcNow >= end) throw new Exception("Docker Linux 엔진 시작을 기다리는 시간이 만료됐습니다.");
                Thread.Sleep(4000);
            }
        }
        return true;
    }

    static void Extract(string stage) {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("release.zip"))
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
            foreach (string name in new [] {"compose.yaml", "tempera-images.tar", "logo-header.png", "Tempera.ico", "start.bat", "start-mobile-lab.bat", "stop.bat", "diagnose.bat", "start.ps1", "initialize-mobile-lab.ps1", "stop.ps1", "diagnose.ps1", "README.md"}) {
                var entry = zip.GetEntry(name);
                if (entry == null) throw new InvalidDataException(name);
                entry.ExtractToFile(Path.Combine(stage, name));
            }
        }
    }

    static void PrepareExports(string root, string source, string component) {
        string previous = Path.Combine(root, "input", source);
        string destination = Path.Combine(root, component);
        if (Directory.Exists(previous) && !Directory.Exists(destination)) {
            Directory.Move(previous, destination);
        } else {
            if (Directory.Exists(previous) && Directory.GetFileSystemEntries(previous).Length > 0)
                throw new IOException("기존 기록 폴더와 새 폴더가 모두 있습니다. 실행 ID별 파일을 확인해 합쳐 주세요.\n" + previous + "\n" + destination);
            Directory.CreateDirectory(destination);
        }
    }

    [STAThread]
    static int Main(string[] args) {
        try {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (!Environment.Is64BitOperatingSystem || !Environment.Is64BitProcess ||
                String.Equals(Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE"), "ARM64", StringComparison.OrdinalIgnoreCase))
                throw new Exception("Windows x64와 Linux AMD64 Docker 엔진이 필요합니다.");
            Directory.CreateDirectory(Root);
            if (args.Length > 0 && String.Equals(args[0], "--uninstall", StringComparison.OrdinalIgnoreCase))
                return Uninstall();
            if (args.Length > 0 && String.Equals(args[0], "--launch", StringComparison.OrdinalIgnoreCase)) {
                LaunchApp();
                return 0;
            }
            if (!AskComponents()) return 0;
            ShowStatus("Tempera 설치를 준비하는 중입니다...");
            Phase("설치 준비 중입니다...", 5, "잠시만 기다려 주세요", false);
            using (var busy = new Mutex(false, @"Local\TemperaConsoleSetup")) {
                if (!busy.WaitOne(0)) throw new Exception("Tempera 설치가 이미 진행 중입니다.");
                Status("Docker와 WSL 2를 확인하는 중입니다...");
                Phase("Docker와 WSL 2를 확인하는 중입니다...", 10, "약 10초", false);
                if (!PrepareDocker()) return 0;
                Status("Tempera 구성 요소를 설치하는 중입니다...");
                Phase("Tempera 구성 요소를 준비하는 중입니다...", 18, "약 1~3분", false);
                Environment.SetEnvironmentVariable("TEMPERA_TOOL_RUNNER_TOKEN",
                    Guid.NewGuid().ToString("N") + Guid.NewGuid().ToString("N"));
                string project = GetOrCreateProject();
                int port = FindAvailablePort();
                string kaliContainer = project + "-kali";
                Environment.SetEnvironmentVariable("TEMPERA_COMPOSE_PROJECT", project);
                Environment.SetEnvironmentVariable("TEMPERA_PORT", port.ToString());
                Environment.SetEnvironmentVariable("TEMPERA_KALI_CONTAINER", kaliContainer);
                File.WriteAllText(Path.Combine(Root, "tempera-port.txt"), port.ToString() + Environment.NewLine);
                File.WriteAllText(Path.Combine(Root, ".env"),
                    "TEMPERA_PORT=" + port + Environment.NewLine +
                    "TEMPERA_KALI_CONTAINER=" + kaliContainer + Environment.NewLine);
                string docker = DockerCli();
                string stage = Directory.CreateDirectory(Path.Combine(Root, ".install-" + Guid.NewGuid().ToString("N"))).FullName;
                try {
                    Phase("설치 패키지를 여는 중입니다...", 20, "약 1~3분", false);
                    Extract(stage);
                    Phase("대용량 이미지(약 935MB)를 Docker에 등록하는 중입니다...", 25, "보통 1~3분", true);
                    if (Run(docker, "image load -i " + Quote(Path.Combine(stage,"tempera-images.tar")), false, true) != 0)
                        throw new Exception("Tempera 이미지 불러오기 실패");
                    Status("Tempera 서비스를 시작하는 중입니다...");
                    Phase("Tempera 서비스를 시작하는 중입니다...", 85, "약 30~90초", true);
                    PrepareExports(Root, "agent", "attacker");
                    PrepareExports(Root, "gateway", "gateway");
                    File.Copy(Path.Combine(stage,"compose.yaml"),Path.Combine(Root,"compose.yaml"),true);
                    File.Copy(Path.Combine(stage,"Tempera.ico"),Path.Combine(Root,"Tempera.ico"),true);
                    foreach (string name in new [] {"start.bat", "start-mobile-lab.bat", "stop.bat", "diagnose.bat", "start.ps1", "initialize-mobile-lab.ps1", "stop.ps1", "diagnose.ps1", "README.md"})
                        File.Copy(Path.Combine(stage, name), Path.Combine(Root, name), true);
                    if (Run(docker, "compose -p " + Quote(project) + " up -d --no-build --pull never --wait --wait-timeout 90", false, true) != 0)
                        throw new Exception("콘솔 시작 실패. 8080 포트 사용 여부와 Docker 상태를 확인하세요.");
                } finally { Directory.Delete(stage, true); }
                if (Environment.GetEnvironmentVariable("TEMPERA_LEGACY_BROWSER") == "1") {
                    string legacyPort = Environment.GetEnvironmentVariable("TEMPERA_PORT") ?? "8080";
                    int number; if (!int.TryParse(legacyPort, out number) || number < 1 || number > 65535) throw new Exception("잘못된 콘솔 포트");
                    Process.Start(new ProcessStartInfo("http://127.0.0.1:" + number) { UseShellExecute = true });
                }
                Phase("바로가기를 만드는 중입니다...", 98, "거의 완료", false);
                InstallLauncher();
                InstallShortcuts();
                RegisterUninstall();
                if (InstallMobileLab) SetUpMobileLab();
                CloseStatus();
                LaunchApp();
                return 0;
            }
        } catch (Exception e) {
            CloseStatus();
            if (Environment.GetEnvironmentVariable("TEMPERA_SETUP_NO_BROWSER") != "1") MessageBox.Show(e.Message, "Tempera 설치");
            return 1;
        }
    }
}
