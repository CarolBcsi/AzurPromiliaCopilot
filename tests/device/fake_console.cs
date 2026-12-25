// The console of an emulator for tests/device/test_emulator.py on Windows, compiled there with the csc of .NET.
// It does the same as FAKE_CONSOLE in that file.
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

class FakeConsole
{
    static int Main(string[] args)
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string exe = Path.GetFileName(Process.GetCurrentProcess().MainModule.FileName);
        string line = string.Join(" ", args);
        string key = Path.Combine(folder, exe + "." + Regex.Replace(line, "[^A-Za-z0-9]+", "_"));
        // Two of them at the same time: the file is locked while the other one writes
        for (int trial = 0; ; trial++)
            try { File.AppendAllText(Path.Combine(folder, "calls.txt"), exe + " " + line + "\n"); break; }
            catch (IOException) { if (trial == 100) throw; Thread.Sleep(20); }
        if (File.Exists(key + ".out"))
        {
            byte[] data = File.ReadAllBytes(key + ".out");
            using (Stream stdout = Console.OpenStandardOutput()) stdout.Write(data, 0, data.Length);
        }
        if (File.Exists(key + ".slow")) Thread.Sleep(3000);
        if (File.Exists(key + ".do"))
            foreach (string row in File.ReadAllLines(key + ".do", Encoding.UTF8))
            {
                string[] names = row.Split('>');
                File.Copy(Path.Combine(folder, names[0]), Path.Combine(folder, names[1]), true);
            }
        if (File.Exists(key + ".child"))
        {
            // Inherits stdout, like an emulator its console opened
            ProcessStartInfo info = new ProcessStartInfo("ping", "-n 20 127.0.0.1");
            info.UseShellExecute = false;
            Process.Start(info);
        }
        if (File.Exists(key + ".stay")) Thread.Sleep(60000);
        return 0;
    }
}
