using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;

internal static class Program
{
    static int Main(string[] args)
    {
        try
        {
            string location = Assembly.GetExecutingAssembly().Location;
            if (NeedsAsciiHost(location))
            {
                return RelaunchFromTemp(location, args);
            }
            return Run(args);
        }
        catch (Exception ex)
        {
            byte[] msg = Encoding.UTF8.GetBytes(ex.GetType().FullName + ": " + ex.Message + "\n");
            Console.OpenStandardError().Write(msg, 0, msg.Length);
            return 1;
        }
    }

    static bool NeedsAsciiHost(string path)
    {
        foreach (char c in path)
        {
            if (c > 127)
            {
                return true;
            }
        }
        return false;
    }

    static int RelaunchFromTemp(string location, string[] args)
    {
        string srcDir = Path.GetDirectoryName(location);
        string dstDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "TingyinWslHost");
        Directory.CreateDirectory(dstDir);
        string[] names = new string[] { "audiowmark.exe", "audiowmark.bin", "run-audiowmark.sh" };
        for (int i = 0; i < names.Length; i++)
        {
            CopyIfNewer(Path.Combine(srcDir, names[i]), Path.Combine(dstDir, names[i]));
        }
        var quoted = new StringBuilder();
        for (int i = 0; i < args.Length; i++)
        {
            if (i > 0)
            {
                quoted.Append(' ');
            }
            quoted.Append(WinQuote(args[i]));
        }
        var psi = new ProcessStartInfo();
        psi.FileName = Path.Combine(dstDir, "audiowmark.exe");
        psi.Arguments = quoted.ToString();
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardOutput = true;
        psi.RedirectStandardError = true;
        psi.StandardOutputEncoding = new UTF8Encoding(false);
        psi.StandardErrorEncoding = new UTF8Encoding(false);
        psi.WorkingDirectory = dstDir;
        using (Process process = Process.Start(psi))
        {
            string stdout = process.StandardOutput.ReadToEnd();
            string stderr = process.StandardError.ReadToEnd();
            process.WaitForExit();
            byte[] outBytes = Encoding.UTF8.GetBytes(stdout);
            byte[] errBytes = Encoding.UTF8.GetBytes(stderr);
            if (outBytes.Length > 0) Console.OpenStandardOutput().Write(outBytes, 0, outBytes.Length);
            if (errBytes.Length > 0) Console.OpenStandardError().Write(errBytes, 0, errBytes.Length);
            return process.ExitCode;
        }
    }

    static void CopyIfNewer(string src, string dst)
    {
        if (!File.Exists(src))
        {
            return;
        }
        if (File.Exists(dst))
        {
            FileInfo s = new FileInfo(src);
            FileInfo d = new FileInfo(dst);
            if (d.Length == s.Length && d.LastWriteTimeUtc >= s.LastWriteTimeUtc)
            {
                return;
            }
        }
        File.Copy(src, dst, true);
    }

    static int Run(string[] args)
    {
        string exeDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        string linuxBinWin = Path.Combine(exeDir, "audiowmark.bin");
        string runnerWin = Path.Combine(exeDir, "run-audiowmark.sh");
        if (!File.Exists(linuxBinWin) || !File.Exists(runnerWin))
        {
            byte[] missing = Encoding.UTF8.GetBytes("missing audiowmark runtime files\n");
            Console.OpenStandardError().Write(missing, 0, missing.Length);
            return 1;
        }
        string token = Guid.NewGuid().ToString("N");
        string outPath = "/tmp/tingyin-" + token + ".out";
        string errPath = "/tmp/tingyin-" + token + ".err";
        string codePath = "/tmp/tingyin-" + token + ".code";
        var script = new StringBuilder();
        script.Append("bash ");
        script.Append(BashSingle(ToWsl(runnerWin)));
        script.Append(' ');
        script.Append(BashSingle(ToWsl(linuxBinWin)));
        for (int i = 0; i < args.Length; i++)
        {
            script.Append(' ');
            string value = args[i];
            if (LooksLikeWinPath(value))
            {
                value = ToWsl(Path.GetFullPath(value));
            }
            script.Append(BashSingle(value));
        }
        script.Append(" > ");
        script.Append(outPath);
        script.Append(" 2> ");
        script.Append(errPath);
        script.Append("; echo $? > ");
        script.Append(codePath);
        var psi = new ProcessStartInfo();
        psi.FileName = Path.Combine(Environment.SystemDirectory, "wsl.exe");
        psi.Arguments = "-d Ubuntu -- bash -lc " + WinQuote(script.ToString());
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        int code = 1;
        using (Process process = Process.Start(psi))
        {
            process.WaitForExit();
            if (process.ExitCode != 0)
            {
                byte[] fail = Encoding.UTF8.GetBytes("wsl failed: " + process.ExitCode + "\n");
                Console.OpenStandardError().Write(fail, 0, fail.Length);
                return process.ExitCode;
            }
        }
        WriteWslFile(outPath, Console.OpenStandardOutput());
        WriteWslFile(errPath, Console.OpenStandardError());
        string codeText = ReadWslFile(codePath).Trim();
        int.TryParse(codeText, out code);
        RunWsl("-d Ubuntu -- rm -f " + outPath + " " + errPath + " " + codePath);
        return code;
    }

    static void WriteWslFile(string linuxPath, Stream dest)
    {
        byte[] data = Encoding.UTF8.GetBytes(ReadWslFile(linuxPath));
        if (data.Length > 0)
        {
            dest.Write(data, 0, data.Length);
        }
    }

    static string ReadWslFile(string linuxPath)
    {
        var psi = new ProcessStartInfo();
        psi.FileName = Path.Combine(Environment.SystemDirectory, "wsl.exe");
        psi.Arguments = "-d Ubuntu -- cat " + linuxPath;
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardOutput = true;
        psi.StandardOutputEncoding = new UTF8Encoding(false);
        using (Process process = Process.Start(psi))
        {
            string text = process.StandardOutput.ReadToEnd();
            process.WaitForExit();
            return text ?? "";
        }
    }

    static void RunWsl(string arguments)
    {
        var psi = new ProcessStartInfo();
        psi.FileName = Path.Combine(Environment.SystemDirectory, "wsl.exe");
        psi.Arguments = arguments;
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        using (Process process = Process.Start(psi))
        {
            process.WaitForExit();
        }
    }

    static bool LooksLikeWinPath(string value)
    {
        if (string.IsNullOrEmpty(value)) return false;
        if (value.Length >= 2 && char.IsLetter(value[0]) && value[1] == ':') return true;
        return value.IndexOf('\\') >= 0;
    }

    static string ToWsl(string path)
    {
        path = path.Replace('/', '\\');
        char drive = char.ToLowerInvariant(path[0]);
        string rest = path.Substring(2).Replace('\\', '/');
        if (!rest.StartsWith("/")) rest = "/" + rest;
        return "/mnt/" + drive + rest;
    }

    static string BashSingle(string value)
    {
        return "'" + value.Replace("'", "'\\''") + "'";
    }

    static string WinQuote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }
}
