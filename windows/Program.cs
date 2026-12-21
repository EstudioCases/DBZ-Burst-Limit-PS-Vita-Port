using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace Arena224
{
    internal static class Program
    {
        [DllImport("user32.dll")] private static extern bool SetProcessDPIAware();

        [STAThread]
        public static int Main(string[] args) {
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args.Length == 0) {
                Application.Run(new MainWindow());
                return 0;
            }
            try {
#if PREVIEW
                if (args.Length == 3 && args[0] == "--preview") {
                    using (var window = new MainWindow(args[1] == "es")) {
                        window.SavePreview(args[2]);
                    }
                    return 0;
                }
#endif
                if (args.Length == 2 && args[0] == "--extract-core") {
                    Operation.CopyCore(Path.GetFullPath(args[1]));
                    return 0;
                }
                if (args.Length == 1 && (args[0] == "--help" || args[0] == "/?")) {
                    MessageBox.Show("--build <PAL> <Output> [--offline] [--keep-work]\n" +
                        "--check <PAL> [--keep-work]\n--verify <BurstLimitVita> [--keep-work]\n" +
                        "--extract-core <arena224.arm>\n\n" +
                        "https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port",
                        "Arena 224 · Windows x64");
                    return 0;
                }
                var parts = args.ToList();
                var req = new Request { Offline = parts.Remove("--offline"), Keep = parts.Remove("--keep-work") };
                if (parts.Count == 3 && parts[0] == "--build") {
                    req.Source = parts[1]; req.Output = parts[2];
                } else if (parts.Count == 2 && (parts[0] == "--check" || parts[0] == "--verify")) {
                    req.Mode = parts[0].Substring(2);
                    req.Source = parts[1]; req.Output = Path.GetTempPath();
                } else return 2;
                var op = new Operation();
                op.Notify = (tag, count, text) => Console.WriteLine("{0} {1} {2}", count, tag, text);
                return op.Run(req, CancellationToken.None);
            } catch (Exception ex) {
                Console.Error.WriteLine(ex.Message);
                return 8;
            }
        }
    }
}
