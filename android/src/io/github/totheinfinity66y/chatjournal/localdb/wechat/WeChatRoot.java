package io.github.totheinfinity66y.chatjournal.localdb.wechat;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import io.github.totheinfinity66y.chatjournal.localdb.LocalDbException;

/** Minimal root helper: runs read-only commands through {@code su} and never keeps keys on disk. */
final class WeChatRoot {
    private static final int TEXT_LIMIT = 512 * 1024;

    private WeChatRoot() {}

    static boolean available() {
        String output = runText("id", 20);
        return output != null && output.contains("uid=0(root)");
    }

    /** Runs {@code su -c command} and returns stdout as UTF-8, or null on any failure. */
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
            process.waitFor(timeoutSeconds, TimeUnit.SECONDS);
            stderr.join(1000);
            if (process.isAlive()) {
                process.destroyForcibly();
                return null;
            }
            return stdout.toString("UTF-8");
        } catch (IOException | InterruptedException error) {
            process.destroyForcibly();
            Thread.currentThread().interrupt();
            return null;
        }
    }

    /** Copies a root-only file into the app cache by streaming it through su (no root-owned file). */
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
                throw new LocalDbException("读取微信数据库超时，请稍后重试。");
            }
            stderr.join(1000);
            if (process.exitValue() != 0 || target.length() == 0) {
                throw new LocalDbException("无法读取 " + remote + "；请确认微信已登录且 Root 授权正常。");
            }
        } catch (IOException | InterruptedException error) {
            process.destroyForcibly();
            Thread.currentThread().interrupt();
            throw new LocalDbException("读取微信数据库失败：" + error.getMessage(), error);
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

    static boolean exists(String path) {
        String output = runText("[ -f " + quote(path) + " ] && echo yes", 15);
        return output != null && output.contains("yes");
    }

    private static Process start(String command) {
        try {
            return new ProcessBuilder("su", "-c", command).redirectErrorStream(false).start();
        } catch (IOException error) {
            return null;
        }
    }

    private static Thread drain(InputStream stream) {
        Thread thread = new Thread(() -> {
            byte[] buffer = new byte[4096];
            try {
                while (stream.read(buffer) > 0) {
                    // Discard diagnostics; they may mention paths but not keys.
                }
            } catch (IOException ignored) {
            }
        });
        thread.setDaemon(true);
        thread.start();
        return thread;
    }

    private static String quote(String value) {
        return "'" + value.replace("'", "'\\''") + "'";
    }
}
