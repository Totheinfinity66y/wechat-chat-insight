using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;

internal static class WindowsLauncher
{
    private const string ResourceName = "ChatJournal.Runtime.zip";

    private static int Main(string[] args)
    {
        AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
        AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            Console.WriteLine("Starting Chat Journal. Close this window to stop the local server.");
            string installation = EnsureRuntime();
            string python = Path.Combine(installation, "runtime", "python.exe");
            string options = "-I -B -X utf8 -u -m wechat_insight serve --port 0 --open";
            if (args.Length > 0)
                options += " " + String.Join(" ", Array.ConvertAll(args, QuoteArgument));

            var start = new ProcessStartInfo(python, options);
            start.UseShellExecute = false;
            // Python receives Ctrl+C on the same console and shuts down the local server.
            Console.CancelKeyPress += (sender, eventArgs) => eventArgs.Cancel = true;
            using (Process child = Process.Start(start))
            {
                child.WaitForExit();
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            Console.Error.WriteLine("Chat Journal could not start: " + error.Message);
            if (!Console.IsInputRedirected)
            {
                Console.WriteLine("Press Enter to close this window.");
                Console.ReadLine();
            }
            return 1;
        }
    }

    private static string EnsureRuntime()
    {
        var assembly = Assembly.GetExecutingAssembly();
        using (Stream payload = assembly.GetManifestResourceStream(ResourceName))
        using (var sha = SHA256.Create())
        {
            if (payload == null)
                throw new InvalidOperationException("The bundled runtime is missing.");

            string hash = BitConverter.ToString(sha.ComputeHash(payload)).Replace("-", "").ToLowerInvariant();
            string localData = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (String.IsNullOrWhiteSpace(localData))
                localData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (!Path.IsPathRooted(localData))
                throw new IOException("The Windows local application data folder is unavailable.");

            string cache = Path.Combine(localData, "ChatJournal", "runtimes");
            string installation = Path.Combine(cache, hash.Substring(0, 24));
            if (IsReady(installation, hash))
                return installation;

            Directory.CreateDirectory(cache);
            string staging = Path.Combine(cache, "tmp-" + Guid.NewGuid().ToString("N").Substring(0, 16));
            Directory.CreateDirectory(staging);
            try
            {
                Console.WriteLine("Unpacking the embedded runtime for this Windows user…");
                payload.Position = 0;
                using (var zip = new ZipArchive(payload, ZipArchiveMode.Read, true))
                    zip.ExtractToDirectory(staging);
                File.WriteAllText(Path.Combine(staging, ".complete"), hash);
                try
                {
                    Directory.Move(staging, installation);
                }
                catch (IOException)
                {
                    // Another instance may have finished unpacking the same payload first.
                    if (!IsReady(installation, hash))
                        throw;
                }
            }
            finally
            {
                if (Directory.Exists(staging))
                    Directory.Delete(staging, true);
            }
            return installation;
        }
    }

    private static bool IsReady(string installation, string hash)
    {
        string marker = Path.Combine(installation, ".complete");
        return File.Exists(marker) && File.ReadAllText(marker) == hash
            && File.Exists(Path.Combine(installation, "runtime", "python.exe"));
    }

    private static string QuoteArgument(string value)
    {
        var result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char character in value)
        {
            if (character == '\\')
            {
                slashes++;
                continue;
            }
            result.Append('\\', character == '"' ? slashes * 2 + 1 : slashes);
            result.Append(character);
            slashes = 0;
        }
        result.Append('\\', slashes * 2);
        result.Append('"');
        return result.ToString();
    }
}
