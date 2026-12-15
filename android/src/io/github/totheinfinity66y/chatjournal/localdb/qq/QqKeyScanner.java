package io.github.totheinfinity66y.chatjournal.localdb.qq;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import io.github.totheinfinity66y.chatjournal.localdb.LocalDbException;

/**
 * Best-effort QQ key recovery on a rooted phone: stream writable regions of the
 * running QQ process, collect printable runs (SQLCipher's passphrase is 16 ASCII
 * bytes on the desktop builds), and keep the one whose page-1 HMAC verifies.
 *
 * This is why QQ auto-read is marked experimental: the key may not stay as a
 * printable run in every Android build, and the scan can legitimately fail.
 */
final class QqKeyScanner {
    private static final int MAX_CANDIDATES = 250_000;
    private static final long MAX_BYTES = 512L * 1024 * 1024;
    private static final long SCAN_DEADLINE_MS = 5 * 60 * 1000;
    private static final long VERIFY_DEADLINE_MS = 5 * 60 * 1000;

    private QqKeyScanner() {}

    static String findKey(byte[] page1) throws LocalDbException {
        if (!QqRoot.available()) {
            throw new LocalDbException("未获得 Root 权限，无法扫描 QQ 进程内存。请在 Root 管理器允许本应用授权。");
        }
        List<Integer> pids = QqRoot.pids();
        if (pids.isEmpty()) {
            throw new LocalDbException("QQ 未运行。请先打开并登录 QQ，再返回本应用重试。");
        }
        Set<String> candidates = scan(pids);
        if (candidates.isEmpty()) {
            throw new LocalDbException("没有从 QQ 进程内存中读到可用候选。可改用电脑导出导入。");
        }
        List<String> ordered = new ArrayList<>(candidates);
        Collections.sort(ordered, (left, right) -> Integer.compare(priority(left), priority(right)));
        String key = verify(ordered, page1);
        if (key == null) {
            throw new LocalDbException("未能在 QQ 进程内存中找到数据库密钥；部分 QQ 版本需要专门注入工具，"
                + "本应用不支持，可改用电脑导出导入。");
        }
        return key;
    }

    private static Set<String> scan(List<Integer> pids) {
        Set<String> candidates = new LinkedHashSet<>();
        long deadline = System.currentTimeMillis() + SCAN_DEADLINE_MS;
        long bytesRead = 0;
        for (int pid : pids) {
            for (QqRoot.Region region : QqRoot.writableRegions(pid)) {
                if (System.currentTimeMillis() > deadline || candidates.size() >= MAX_CANDIDATES
                    || bytesRead >= MAX_BYTES) {
                    return candidates;
                }
                if (bytesRead + region.length > MAX_BYTES) continue;
                Process process = QqRoot.streamRegion(pid, region);
                if (process == null) continue;
                Thread stderr = QqRoot.drain(process.getErrorStream());
                Scanner scanner = new Scanner(candidates);
                try (InputStream input = process.getInputStream()) {
                    byte[] buffer = new byte[64 * 1024];
                    int read;
                    while ((read = input.read(buffer)) > 0) {
                        scanner.feed(buffer, 0, read);
                        bytesRead += read;
                        if (candidates.size() >= MAX_CANDIDATES
                            || bytesRead >= MAX_BYTES
                            || System.currentTimeMillis() > deadline) {
                            break;
                        }
                    }
                    scanner.finish();
                } catch (IOException ignored) {
                    // A region can become unreadable while it is being streamed.
                } finally {
                    process.destroyForcibly();
                    stderr.interrupt();
                }
            }
        }
        return candidates;
    }

    private static String verify(List<String> candidates, byte[] page1) {
        long deadline = System.currentTimeMillis() + VERIFY_DEADLINE_MS;
        int threads = Math.min(4, Math.max(1, Runtime.getRuntime().availableProcessors()));
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        AtomicReference<String> found = new AtomicReference<>();
        List<Future<?>> futures = new ArrayList<>();
        final int chunk = 64;
        try {
            for (int start = 0; start < candidates.size(); start += chunk) {
                final int from = start;
                final int to = Math.min(candidates.size(), start + chunk);
                futures.add(pool.submit(() -> {
                    for (int index = from; index < to; index++) {
                        if (found.get() != null) return;
                        if (System.currentTimeMillis() > deadline) return;
                        String candidate = candidates.get(index);
                        if (QqCipher.verify(page1, candidate)) {
                            found.compareAndSet(null, candidate);
                            return;
                        }
                    }
                }));
                if (found.get() != null) break;
            }
            for (Future<?> future : futures) {
                try {
                    future.get(30, TimeUnit.SECONDS);
                } catch (Exception ignored) {
                    // Keep waiting for the remaining batches via the deadline below.
                }
                if (found.get() != null) break;
            }
        } finally {
            pool.shutdownNow();
        }
        return found.get();
    }

    private static int priority(String value) {
        int length = value.length();
        if (length == 16) return 0;
        if (length >= 8 && length <= 32) return 10 + Math.abs(length - 16);
        return 40 + length;
    }

    /** Incremental printable-run collector. */
    private static final class Scanner {
        private final Set<String> output;
        private final byte[] run = new byte[128];
        private int runLength;
        private final StringBuilder utf16 = new StringBuilder();
        private boolean expectZero;
        private byte pending;

        Scanner(Set<String> output) {
            this.output = output;
        }

        void feed(byte[] data, int offset, int length) {
            for (int index = offset; index < offset + length; index++) {
                byte value = data[index];
                boolean printable = value >= 0x21 && value <= 0x7e;
                if (printable) {
                    appendAscii(value);
                } else {
                    flushAscii();
                }
                if (expectZero) {
                    if (value == 0) {
                        utf16.append((char) pending);
                        expectZero = false;
                    } else {
                        flushUtf16();
                        if (printable) {
                            pending = value;
                            expectZero = true;
                        } else {
                            expectZero = false;
                        }
                    }
                } else if (printable) {
                    pending = value;
                    expectZero = true;
                }
                if (utf16.length() > 64) flushUtf16();
            }
        }

        void finish() {
            flushAscii();
            flushUtf16();
        }

        private void appendAscii(byte value) {
            if (runLength == run.length) {
                emitChunk();
            }
            run[runLength++] = value;
        }

        private void emitChunk() {
            if (runLength >= 8) {
                String text = new String(run, 0, runLength, StandardCharsets.US_ASCII);
                add(text);
                for (int start = 0; start + 16 <= runLength; start++) {
                    add(text.substring(start, start + 16));
                }
            }
            runLength = 0;
        }

        private void flushAscii() {
            if (runLength == 0) return;
            emitChunk();
        }

        private void flushUtf16() {
            if (utf16.length() >= 8) add(utf16.toString());
            utf16.setLength(0);
        }

        private void add(String text) {
            if (text.isEmpty() || output.size() >= MAX_CANDIDATES) return;
            output.add(text);
        }
    }
}
