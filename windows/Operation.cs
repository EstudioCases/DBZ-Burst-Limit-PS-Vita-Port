// Windows x64 launcher. All conversion files are private to the current job.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

[assembly: AssemblyTitle("Burst Limit · PS Vita Builder")]
[assembly: AssemblyCompany("EstudioCases")]
[assembly: AssemblyProduct("Burst Limit · Arena 224")]
[assembly: AssemblyVersion("2.24.1.0")]
[assembly: AssemblyFileVersion("2.24.1.0")]

namespace Arena224
{
    internal sealed class WorkerGroup : IDisposable
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct BasicLimits {
            public long ProcessTime, JobTime;
            public uint Flags;
            public UIntPtr Min, Max;
            public uint Count;
            public UIntPtr Affinity;
            public uint Priority, Schedule;
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct JobLimits {
            public BasicLimits Limits;
            public ulong ReadOps, WriteOps, OtherOps, ReadBytes, WriteBytes, OtherBytes;
            public UIntPtr ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
        }
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        private static extern IntPtr CreateJobObject(IntPtr attributes, string name);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool SetInformationJobObject(IntPtr job, int type, ref JobLimits limits, int len);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool CloseHandle(IntPtr handle);

        private IntPtr handle;
        internal WorkerGroup() {
            handle = CreateJobObject(IntPtr.Zero, null);
            JobLimits info = new JobLimits();
            info.Limits.Flags = 0x2000; // Kill only our child processes when the last handle closes.
            if (handle == IntPtr.Zero || !SetInformationJobObject(handle, 9, ref info, Marshal.SizeOf(info))) {
                int err = Marshal.GetLastWin32Error();
                Dispose();
                throw new Win32Exception(err);
            }
        }
        internal void Add(Process process) {
            if (!AssignProcessToJobObject(handle, process.Handle)) {
                int err = Marshal.GetLastWin32Error();
                try { if (!process.HasExited) process.Kill(); } catch (InvalidOperationException) {}
                throw new Win32Exception(err);
            }
        }
        public void Dispose() {
            IntPtr old = Interlocked.Exchange(ref handle, IntPtr.Zero);
            if (old != IntPtr.Zero) CloseHandle(old);
        }
    }

    internal sealed class Request
    {
        public string Mode = "build";
        public string Source;
        public string Output;
        public bool Offline, Keep;
        public string AppDir { get { return Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location); } }
    }

    internal sealed class Operation
    {
        internal Action<string, int, string> Notify = delegate {};
        internal string OutputPath = "", LogPath = "", ErrorCode = "";
        private readonly object gate = new object();
        private int lastAmount = 0;
        private StreamWriter log;
        private string pendingTag, pendingText;

        private static string Quote(string value) {
            if (value.IndexOf('"') >= 0 || value.IndexOf('\0') >= 0)
                throw new ArgumentException("Invalid path");
            int tail = value.Length - value.TrimEnd('\\').Length;
            return "\"" + value + new string('\\', tail) + "\"";
        }
        private void Report(string tag, int amount, string text) {
            if (tag == "error") ErrorCode = text;
            if (tag == "complete" || tag == "verified" || tag == "valid") {
                OutputPath = text;
                pendingTag = tag;
                pendingText = text;
                return;
            }
            lastAmount = Math.Max(lastAmount, amount);
            Notify(tag, lastAmount, text);
        }
        private void Capture(object ignored, DataReceivedEventArgs evt) {
            if (evt.Data == null) return;
            lock (gate) {
                if (log != null) { try { log.WriteLine(evt.Data); } catch (IOException) {} }
                if (!evt.Data.StartsWith("ARENA|", StringComparison.Ordinal)) return;
                var parts = evt.Data.Split(new[]{'|'}, 4);
                int progress;
                if (parts.Length == 4 && int.TryParse(parts[2], out progress))
                    Report(parts[1], progress, parts[3]);
            }
        }
        internal static string Hash(Stream stream) {
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        }
        private static Stream Payload() {
            Stream src = Assembly.GetExecutingAssembly().GetManifestResourceStream("Arena.Payload");
            if (src == null) throw new InvalidDataException("payload");
            if (Hash(src) != BuildIdentity.PayloadHash) {
                src.Dispose();
                throw new InvalidDataException("SHA-256");
            }
            src.Position = 0;
            return src;
        }
        internal static void CopyCore(string destination) {
            using (Stream src = Payload())
            using (var kit = new ZipArchive(src, ZipArchiveMode.Read)) {
                var member = kit.GetEntry("core/arena224.arm");
                if (member == null) throw new InvalidDataException("core");
                using (var input = member.Open())
                using (var file = File.Open(destination, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    input.CopyTo(file);
            }
        }
        private void Stage(string working, CancellationToken token) {
            Report("unpack", 1, "");
            string prefix = working.TrimEnd('\\') + "\\";
            using (Stream src = Payload())
            using (var kit = new ZipArchive(src, ZipArchiveMode.Read)) {
                int processed = 0;
                foreach (ZipArchiveEntry entry in kit.Entries) {
                    token.ThrowIfCancellationRequested();
                    string path = Path.GetFullPath(Path.Combine(working, entry.FullName));
                    if (!path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) ||
                        entry.FullName.Contains(":") || entry.Name.Length == 0)
                        throw new InvalidDataException(entry.FullName);
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using (var input = entry.Open())
                    using (var file = File.Open(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                        input.CopyTo(file);
                    int value = 1 + (++processed * 28 / kit.Entries.Count);
                    if (value != lastAmount) Report("unpack", value, "");
                }
            }
        }
        private static bool Ntfs(string folder) {
            try { return new DriveInfo(Path.GetPathRoot(folder)).DriveFormat == "NTFS"; }
            catch { return false; }
        }
        private int Execute(Request spec, string root, string source, string destination, CancellationToken token) {
            string interpreter = Path.Combine(root, "runtime", "python.exe");
            string options = "-I -B -u -X utf8 converter\\runner.py " + spec.Mode + " " +
                Quote(source) + " " + Quote(destination) + " " + Quote(spec.AppDir) +
                (spec.Offline ? " --offline" : "") + (Ntfs(destination) ? " --ntfs" : "");
            var info = new ProcessStartInfo(interpreter, options) {
                UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = root,
                RedirectStandardError = true, RedirectStandardOutput = true, RedirectStandardInput = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            string temp = Path.Combine(root, "temp");
            Directory.CreateDirectory(temp);
            info.EnvironmentVariables["TEMP"] = temp;
            info.EnvironmentVariables["TMP"] = temp;
            info.EnvironmentVariables["PATH"] = Path.Combine(root, "video") + ";" +
                Environment.SystemDirectory + ";" + Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            using (var group = new WorkerGroup())
            using (var process = new Process { StartInfo = info }) {
                process.OutputDataReceived += Capture;
                process.ErrorDataReceived += Capture;
                token.ThrowIfCancellationRequested();
                process.Start();
                group.Add(process);
                process.StandardInput.Close();
                using (token.Register(group.Dispose)) {
                    process.BeginOutputReadLine();
                    process.BeginErrorReadLine();
                    process.WaitForExit();
                    token.ThrowIfCancellationRequested();
                    return process.ExitCode;
                }
            }
        }
        private void IncludeFailures(string root) {
            string logs = Path.Combine(root, "logs");
            if (!Directory.Exists(logs) || log == null) return;
            foreach (string file in Directory.EnumerateFiles(logs, "*.log")) {
                if (File.Exists(Path.Combine(root, "done", Path.GetFileNameWithoutExtension(file)))) continue;
                try {
                    log.WriteLine("--- " + Path.GetFileName(file));
                    using (var stream = File.OpenRead(file)) {
                        stream.Position = Math.Max(0, stream.Length - 8192);
                        using (var reader = new StreamReader(stream, Encoding.UTF8))
                            log.WriteLine(reader.ReadToEnd());
                    }
                } catch (IOException) {}
            }
        }
        internal int Run(Request spec, CancellationToken token) {
            string job = "Arena224-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" +
                Guid.NewGuid().ToString("N").Substring(0, 10);
            string working = null;
            int rc = 1;
            try {
                string source = Path.GetFullPath(spec.Source);
                string parent = Path.GetFullPath(spec.Output);
                if (!File.Exists(source) && !Directory.Exists(source)) {
                    Report("error", 0, "folder,");
                    return 3;
                }
                if (spec.Mode == "build" && Directory.Exists(source)) {
                    string input = source.TrimEnd('\\') + "\\";
                    if ((parent.TrimEnd('\\') + "\\").StartsWith(input, StringComparison.OrdinalIgnoreCase)) {
                        Report("error", 0, "separate,");
                        return 3;
                    }
                }
                if (parent.Length > 90) { Report("error", 0, "long,"); return 3; }
                Directory.CreateDirectory(parent);
                LogPath = Path.Combine(parent, job + ".log");
                string scratch = Path.Combine(parent, "." + job);
                if (Directory.Exists(scratch)) throw new IOException("Workspace already exists.");
                Directory.CreateDirectory(scratch);
                working = scratch;
                log = new StreamWriter(new FileStream(LogPath, FileMode.CreateNew, FileAccess.Write, FileShare.Read),
                                       new UTF8Encoding(false)) { AutoFlush = true };
                log.WriteLine("Arena 224 | " + spec.Mode + " | " + DateTime.UtcNow.ToString("o"));
                Stage(working, token);
                rc = Execute(spec, working, source, parent, token);
                if (rc != 0 || pendingTag == null) {
                    IncludeFailures(working);
                    if (ErrorCode == "") Report("error", 0, "process," + rc);
                    return rc != 0 ? rc : 6;
                }
            } catch (OperationCanceledException) {
                Report("cancelled", lastAmount, "");
                return 130;
            } catch (Exception ex) {
                if (log != null) { try { log.WriteLine(ex.ToString()); } catch (IOException) {} }
                Report("error", 0, "io," + ex.Message);
                return 7;
            } finally {
                // Only the fresh workspace owned by this invocation. User inputs, results and logs are separate.
                if (working != null && !spec.Keep && Path.GetFileName(working) == "." + job) {
                    try {
                        if ((File.GetAttributes(working) & FileAttributes.ReparsePoint) == 0)
                            Directory.Delete(working, true);
                    } catch (Exception ex) {
                        if (log != null) { try { log.WriteLine("Scratch: " + ex.Message); } catch (IOException) {} }
                    }
                }
                lock (gate) { if (log != null) { try { log.Dispose(); } catch (IOException) {} log = null; } }
            }
            Notify(pendingTag, 1000, pendingText);
            return rc;
        }
    }
}
