package io.github.totheinfinity66y.chatjournal.localdb;

import java.util.List;

/**
 * A chat database that lives on this Android device and is read directly from the
 * other app's private storage. Every implementation needs root: an ordinary app
 * cannot read {@code /data/data/...} or scan another process's memory.
 *
 * All heavy methods block; call them from a worker thread. Keys must never be
 * written to logs, saved in prefs, or returned to callers.
 */
public interface LocalChatSource extends AutoCloseable {
    /** Stable source key used by the existing source switcher: "wechat" / "qq". */
    String sourceKey();

    /** Human readable name shown in the UI: "微信" / "QQ". */
    String sourceLabel();

    /**
     * Checks root, locates and decrypts the database, and returns contacts that
     * actually have messages. May prompt for root permission, so it can take a
     * while and must not run on the UI thread.
     */
    List<LocalContact> contacts() throws LocalDbException;

    /**
     * Messages for one contact as rows of {epochSecond, side}, where side 0 is
     * "me" and side 1 is the peer. Sorted by timestamp; body text is never read.
     */
    List<long[]> messages(LocalContact contact) throws LocalDbException;

    /** Removes decrypted cache files; must be idempotent and must not throw. */
    @Override
    void close();
}
