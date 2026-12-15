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
            Console.Error.WriteLine("Starting Chat Journal. Close this window to stop the local server.");
            string installation = EnsureRuntime();
            string python = Path.Combine(installation, "runtime", "python.exe");
            bool diagnose = false;
            bool noOpen = false;
            var passThrough = new System.Collections.Generic.List<string>();
            foreach (string argument in args)
            {
                if (argument == "--diagnose")
                    diagnose = true;
                else if (argument == "--no-open")
                    noOpen = true;
                else
                    passThrough.Add(argument);
            }
            string command = diagnose ? "diagnose" : "serve --port 0";
            if (!diagnose && !noOpen)
                command += " --open";
            string options = "-I -B -X utf8 -u -m wechat_insight " + command;
            if (passThrough.Count > 0)
                options += " " + String.Join(" ", passThrough.ConvertAll(QuoteArgument).ToArray());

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
                Console.Error.WriteLine("Unpacking the embedded runtime for this Windows user…");
                Console.Error.WriteLine("Target: " + installation);
                payload.Position = 0;
                ExtractRuntime(payload, staging);
                File.WriteAllText(Path.Combine(staging, ".complete"), hash);
                if (!TryMove(staging, installation, hash))
                {
                    // Antivirus can briefly hold freshly extracted files and block the
                    // directory rename; copying the finished tree gets around that.
                    CopyTree(staging, installation);
                    if (!IsReady(installation, hash))
                        throw new IOException("The unpacked runtime could not be installed: " + installation);
                }
            }
            finally
            {
                try
                {
                    if (Directory.Exists(Extended(staging)))
                        Directory.Delete(Extended(staging), true);
                }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
            return installation;
        }
    }

    private static string Extended(string path)
    {
        if (path.StartsWith(@"\\?\"))
            return path;
        if (path.StartsWith(@"\\"))
            return @"\\?\UNC\" + path.Substring(2);
        return @"\\?\" + path;
    }

    private static void ExtractRuntime(Stream payload, string staging)
    {
        string root = Path.GetFullPath(staging);
        if (!root.EndsWith(Path.DirectorySeparatorChar.ToString()))
            root += Path.DirectorySeparatorChar;
        using (var zip = new ZipArchive(payload, ZipArchiveMode.Read, true))
        {
            int total = zip.Entries.Count;
            int done = 0;
            long written = 0;
            byte[] buffer = new byte[81920];
            DateTime lastReport = DateTime.UtcNow;
            foreach (ZipArchiveEntry entry in zip.Entries)
            {
                string destination = Path.GetFullPath(Path.Combine(staging, entry.FullName));
                if (!destination.StartsWith(root, StringComparison.OrdinalIgnoreCase))
                    throw new IOException("Invalid runtime archive entry: " + entry.FullName);
                if (entry.FullName.EndsWith("/") || entry.FullName.EndsWith("\\"))
                {
                    Directory.CreateDirectory(Extended(destination));
                    done++;
                    continue;
                }
                string parent = Path.GetDirectoryName(destination);
                if (!String.IsNullOrEmpty(parent))
                    Directory.CreateDirectory(Extended(parent));
                using (Stream input = entry.Open())
                using (var output = new FileStream(Extended(destination), FileMode.Create, FileAccess.Write,
                                                   FileShare.None, buffer.Length))
                {
                    int read;
                    while ((read = input.Read(buffer, 0, buffer.Length)) > 0)
                    {
                        output.Write(buffer, 0, read);
                        written += read;
                    }
                }
                done++;
                DateTime now = DateTime.UtcNow;
                if (done == total || (now - lastReport).TotalMilliseconds >= 700)
                {
                    int percent = total == 0 ? 100 : (int)(done * 100L / total);
                    Console.Error.Write("\rUnpacking runtime: {0}% ({1}/{2} files, {3:0} MB)",
                                  percent, done, total, written / 1048576.0);
                    Console.Error.Flush();
                    lastReport = now;
                }
            }
            Console.Error.WriteLine();
            Console.Error.Flush();
        }
    }

    private static bool TryMove(string staging, string installation, string hash)
    {
        for (int attempt = 0; attempt < 6; attempt++)
        {
            try
            {
                Directory.Move(Extended(staging), Extended(installation));
                return true;
            }
            catch (IOException)
            {
                if (IsReady(installation, hash))
                    return true;
            }
            catch (UnauthorizedAccessException)
            {
                if (IsReady(installation, hash))
                    return true;
            }
            if (attempt < 5)
                System.Threading.Thread.Sleep(400 * (attempt + 1));
        }
        return IsReady(installation, hash);
    }

    private static void CopyTree(string source, string destination)
    {
        Directory.CreateDirectory(Extended(destination));
        foreach (string file in Directory.GetFiles(Extended(source)))
        {
            string target = Path.Combine(destination, Path.GetFileName(file));
            for (int attempt = 0; attempt < 4; attempt++)
            {
                try
                {
                    File.Copy(Extended(file), Extended(target), true);
                    break;
                }
                catch (IOException)
                {
                    if (attempt == 3)
                        throw;
                    System.Threading.Thread.Sleep(400 * (attempt + 1));
                }
                catch (UnauthorizedAccessException)
                {
                    if (attempt == 3)
                        throw;
                    System.Threading.Thread.Sleep(400 * (attempt + 1));
                }
            }
        }
        foreach (string directory in Directory.GetDirectories(Extended(source)))
        {
            CopyTree(Path.Combine(source, Path.GetFileName(directory)),
                     Path.Combine(destination, Path.GetFileName(directory)));
        }
    }

    private static bool IsReady(string installation, string hash)
    {
        string marker = Path.Combine(installation, ".complete");
        return File.Exists(Extended(marker))
            && File.ReadAllText(Extended(marker)) == hash
            && File.Exists(Extended(Path.Combine(installation, "runtime", "python.exe")));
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
