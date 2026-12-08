using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class Setup {
    static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Tempera",
        Environment.GetEnvironmentVariable("TEMPERA_SETUP_REHEARSAL") == "1" ? "Console-Rehearsal" : "Console");
    static readonly string Self = Assembly.GetExecutingAssembly().Location;
    static readonly string WindowsSystem = Environment.GetFolderPath(Environment.SpecialFolder.System);
    static readonly string Saved = Path.Combine(Root, "TemperaSetup.exe");
    static string Quote(string s) { return "\"" + s + "\""; }

    static int Run(string exe, string args, bool elevate = false, bool docker = false) {
        var p = new ProcessStartInfo(exe, args) { WorkingDirectory = Root, UseShellExecute = elevate };
        if (elevate) p.Verb = "runas";
        if (docker) {
            p.EnvironmentVariables.Remove("DOCKER_CONTEXT");
            p.EnvironmentVariables["DOCKER_HOST"] = "npipe:////./pipe/dockerDesktopLinuxEngine";
        }
        using (var child = Process.Start(p)) { child.WaitForExit(); return child.ExitCode; }
    }

    static string DockerCli() {
        foreach (string path in new [] {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\DockerDesktop\resources\bin\docker.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Docker\Docker\resources\bin\docker.exe") })
            if (File.Exists(path)) return path;
        return null;
    }

    static void ResumeAfterSignIn() {
        if (!String.Equals(Self, Saved, StringComparison.OrdinalIgnoreCase)) File.Copy(Self, Saved, true);
        using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\RunOnce"))
            k.SetValue("TemperaConsoleSetup", Quote(Saved));
        MessageBox.Show("Windows를 다시 시작하고 같은 계정으로 로그인하면 설치를 이어갑니다.", "Tempera");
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
            foreach (string name in new [] {"compose.yaml", "tempera-console.tar", "start.bat", "stop.bat", "diagnose.bat", "start.ps1", "stop.ps1", "diagnose.ps1", "README.md"}) {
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

    // Ollama is only for reading RoE documents with a local model. Tempera works without it, so it is asked, never assumed,
    // and a failure here leaves the finished install as it is. TEMPERA_WITH_OLLAMA=1/0 answers for unattended setups.
    static void InstallOllamaIfChosen(string docker) {
        string preset = Environment.GetEnvironmentVariable("TEMPERA_WITH_OLLAMA");
        bool want = preset == "1" || (preset != "0" && MessageBox.Show(
            "RoE(교전 규칙) 문서를 읽는 로컬 LLM(Ollama)도 설치할까요?\n\n아니요를 눌러도 Tempera는 모두 동작합니다. 이 경우 RoE 문서는 정해진 형식의 항목만 읽습니다.\n설치하면 내려받는 데 수 GB와 시간이 듭니다.",
            "Tempera 설치", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes);
        if (!want) return;
        try {
            string model = Environment.GetEnvironmentVariable("TEMPERA_OLLAMA_MODEL") ?? "qwen2.5:7b";
            if (Run(docker, "compose --profile ollama pull ollama", false, true) != 0) throw new Exception("Ollama 이미지를 내려받지 못했습니다.");
            File.WriteAllText(Path.Combine(Root, ".with-ollama"), "1");
            if (Run(docker, "compose --profile ollama up -d --no-build --pull never --wait --wait-timeout 120", false, true) != 0) throw new Exception("Ollama를 시작하지 못했습니다.");
            if (Run(docker, "compose exec -T ollama ollama pull " + model, false, true) != 0) throw new Exception("모델 " + model + "을(를) 내려받지 못했습니다.");
        } catch (Exception e) {
            Console.Error.WriteLine(e.Message);
            if (Environment.GetEnvironmentVariable("TEMPERA_SETUP_NO_BROWSER") != "1")
                MessageBox.Show(e.Message + "\n\nTempera는 Ollama 없이 설치됐습니다. 나중에 TEMPERA_WITH_OLLAMA=1 로 start.bat을 실행하면 다시 시도합니다.", "Tempera 설치");
        }
    }

    [STAThread]
    static int Main(string[] args) {
        try {
            if (!Environment.Is64BitOperatingSystem || !Environment.Is64BitProcess ||
                String.Equals(Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE"), "ARM64", StringComparison.OrdinalIgnoreCase))
                throw new Exception("Windows x64와 Linux AMD64 Docker 엔진이 필요합니다.");
            Directory.CreateDirectory(Root);
            using (var busy = new Mutex(false, @"Local\TemperaConsoleSetup")) {
                if (!busy.WaitOne(0)) throw new Exception("Tempera 설치가 이미 진행 중입니다.");
                if (!PrepareDocker()) return 0;
                string docker = DockerCli();
                string stage = Directory.CreateDirectory(Path.Combine(Root, ".install-" + Guid.NewGuid().ToString("N"))).FullName;
                try {
                    Extract(stage);
                    if (Run(docker, "image load -i " + Quote(Path.Combine(stage,"tempera-console.tar")), false, true) != 0)
                        throw new Exception("Tempera 이미지 불러오기 실패");
                    PrepareExports(Root, "agent", "attacker");
                    PrepareExports(Root, "gateway", "gateway");
                    File.Copy(Path.Combine(stage,"compose.yaml"),Path.Combine(Root,"compose.yaml"),true);
                    foreach (string name in new [] {"start.bat", "stop.bat", "diagnose.bat", "start.ps1", "stop.ps1", "diagnose.ps1", "README.md"})
                        File.Copy(Path.Combine(stage, name), Path.Combine(Root, name), true);
                    if (Run(docker, "compose up -d --no-build --pull never --wait --wait-timeout 90", false, true) != 0)
                        throw new Exception("콘솔 시작 실패. 8080 포트 사용 여부와 Docker 상태를 확인하세요.");
                    InstallOllamaIfChosen(docker);
                } finally { Directory.Delete(stage, true); }
                if (!String.Equals(Environment.GetEnvironmentVariable("TEMPERA_SETUP_NO_BROWSER"), "1")) {
                    string port = Environment.GetEnvironmentVariable("TEMPERA_PORT") ?? "8080";
                    int number; if (!int.TryParse(port, out number) || number < 1 || number > 65535) throw new Exception("잘못된 콘솔 포트");
                    Process.Start(new ProcessStartInfo("http://127.0.0.1:" + number) { UseShellExecute = true });
                }
                return 0;
            }
        } catch (Exception e) {
            Console.Error.WriteLine(e.Message);
            if (Environment.GetEnvironmentVariable("TEMPERA_SETUP_NO_BROWSER") != "1") MessageBox.Show(e.Message, "Tempera 설치");
            return 1;
        }
    }
}
