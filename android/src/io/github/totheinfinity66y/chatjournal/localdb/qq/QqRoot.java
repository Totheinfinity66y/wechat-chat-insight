package io.github.totheinfinity66y.chatjournal.localdb.qq;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import io.github.totheinfinity66y.chatjournal.localdb.LocalDbException;

/** Runs the handful of read-only commands QQ needs as root, without keeping copies of keys. */
final class QqRoot {
    private static final int TEXT_LIMIT = 512 * 1024;

    private QqRoot() {}

    static boolean available() {
        String output = runText("id", 20);
        return output != null && output.contains("uid=0(root)");
    }

    static String runText(String command, int timeoutSeconds) {
        Process process = start(command);
        if (process == null) return null;
        try {
            ByteArrayOutputStream stdout = new ByteArrayOutputStream();
            Thread stderr = drain(process.getErrorStream());
            byte[] buffer = new byte[8192];
            int read;
            while ((read = process.getInputStream().read(buffer)) > 0) {
                if (stdout.size() < TEXT_LIMIT) {
                    int keep = Math.min(read, TEXT_LIMIT - stdout.size());
                    stdout.write(buffer, 0, keep);
                }
            }
            if (!process.waitFor(timeoutSeconds, TimeUnit.SECONDS)) {
                process.destroyForcibly();
                return null;
            }
            stderr.join(1000);
            return stdout.toString("UTF-8");
        } catch (IOException | InterruptedException error) {
            process.destroyForcibly();
            Thread.currentThread().interrupt();
            return null;
        }
    }

    static List<String> lines(String command) {
        String output = runText(command, 30);
        List<String> result = new ArrayList<>();
        if (output == null) return result;
        for (String line : output.split("\n")) {
            String value = line.trim();
            if (!value.isEmpty()) result.add(value);
        }
        return result;
    }

    static void copyTo(String remote, File target, int timeoutSeconds) throws LocalDbException {
        Process process = start("cat " + quote(remote));
        if (process == null) throw new LocalDbException("无法启动 su，请确认手机已 Root 并允许授权。");
        Thread stderr = drain(process.getErrorStream());
        try (OutputStream output = new FileOutputStream(target)) {
            byte[] buffer = new byte[64 * 1024];
            int read;
            while ((read = process.getInputStream().read(buffer)) > 0) {
                output.write(buffer, 0, read);
            }
            if (!process.waitFor(timeoutSeconds, TimeUnit.SECONDS)) {
                process.destroyForcibly();
                throw new LocalDbException("读取 QQ 数据库超时，请稍后重试。");
            }
            stderr.join(1000);
            if (process.exitValue() != 0 || target.length() == 0) {
                throw new LocalDbException("无法读取 QQ 数据库；请确认 QQ 已登录且 Root 授权正常。");
            }
        } catch (IOException | InterruptedException error) {
            process.destroyForcibly();
            Thread.currentThread().interrupt();
            throw new LocalDbException("读取 QQ 数据库失败：" + error.getMessage(), error);
        }
    }

    /** PIDs of the QQ main process (and its :MSF helpers) that are still alive. */
    static List<Integer> pids() {
        List<Integer> result = new ArrayList<>();
        for (String line : lines("ps -A -o PID,NAME 2>/dev/null")) {
            String[] parts = line.trim().split("\\s+");
            if (parts.length < 2) continue;
            if (!parts[1].startsWith("com.tencent.mobileqq")) continue;
            try {
                int pid = Integer.parseInt(parts[0]);
                if (pid > 0 && !result.contains(pid)) result.add(pid);
            } catch (NumberFormatException ignored) {
            }
        }
        if (result.isEmpty()) {
            for (String line : lines("pidof com.tencent.mobileqq 2>/dev/null")) {
                for (String token : line.split("\\s+")) {
                    try {
                        int pid = Integer.parseInt(token);
                        if (pid > 0 && !result.contains(pid)) result.add(pid);
                    } catch (NumberFormatException ignored) {
                    }
                }
            }
        }
        return result;
    }

    static final class Region {
        final long start;
        final long length;
        final String path;

        Region(long start, long length, String path) {
            this.start = start;
            this.length = length;
            this.path = path;
        }
    }

    /** Parses writable, committed mappings of a process from /proc/&lt;pid&gt;/maps. */
    static List<Region> writableRegions(int pid) {
        List<Region> regions = new ArrayList<>();
        String maps = runText("cat /proc/" + pid + "/maps", 30);
        if (maps == null) return regions;
        for (String line : maps.split("\n")) {
            String[] parts = line.trim().split("\\s+", 6);
            if (parts.length < 2) continue;
            String[] bounds = parts[0].split("-");
            if (bounds.length != 2) continue;
            if (!parts[1].startsWith("rw")) continue;
            String path = parts.length >= 6 ? parts[5] : "";
            if (path.startsWith("/dev/") || path.startsWith("/system/")
                || path.startsWith("/apex/") || path.startsWith("/vendor/")) continue;
            try {
                long start = Long.parseLong(bounds[0], 16);
                long end = Long.parseLong(bounds[1], 16);
                long size = end - start;
                if (size <= 0 || size > 512L * 1024 * 1024) continue;
                regions.add(new Region(start, size, path));
            } catch (NumberFormatException ignored) {
            }
        }
        return regions;
    }

    /**
     * Starts a root-side dd of one memory region. The caller reads stdout and must
     * destroy the process when finished or when the scan's deadline expires.
     */
    static Process streamRegion(int pid, Region region) {
        long pages = (region.length + 4095) / 4096;
        long skip = region.start / 4096;
        String command = "dd if=/proc/" + pid + "/mem bs=4096 skip=" + skip
            + " count=" + pages + " 2>/dev/null";
        try {
            return new ProcessBuilder("su", "-c", command).redirectErrorStream(false).start();
        } catch (IOException error) {
            return null;
        }
    }

    static Thread drain(InputStream stream) {
        Thread thread = new Thread(() -> {
            byte[] buffer = new byte[4096];
            try {
                while (stream.read(buffer) > 0) {
                    // Discard diagnostics.
                }
            } catch (IOException ignored) {
            }
        });
        thread.setDaemon(true);
        thread.start();
        return thread;
    }

    private static Process start(String command) {
        try {
            return new ProcessBuilder("su", "-c", command).redirectErrorStream(false).start();
        } catch (IOException error) {
            return null;
        }
    }

    private static String quote(String value) {
        return "'" + value.replace("'", "'\\''") + "'";
    }
}
