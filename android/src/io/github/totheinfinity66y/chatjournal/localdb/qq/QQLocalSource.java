package io.github.totheinfinity66y.chatjournal.localdb.qq;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;

import java.io.File;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import io.github.totheinfinity66y.chatjournal.localdb.LocalChatSource;
import io.github.totheinfinity66y.chatjournal.localdb.LocalContact;
import io.github.totheinfinity66y.chatjournal.localdb.LocalDbException;

/**
 * Reads QQ NT's Android database on a rooted phone. The key is recovered from
 * QQ's own process memory, used only in memory, and the decrypted copy is deleted
 * by {@link #close()}. This path is experimental: some QQ builds keep the key in
 * a form the printable-run scan cannot find.
 */
public final class QQLocalSource implements LocalChatSource {
    private static final String SENDER = "\"40020\"";
    private static final String PEER = "\"40021\"";
    private static final String TIMESTAMP = "\"40050\"";
    private static final String LOCAL = "\"40001\"";
    private static final String NAME = "\"40094\"";
    private static final String REMARK = "\"40095\"";

    private final Context context;
    private File encryptedDb;
    private File plainDb;
    private SQLiteDatabase database;
    private List<LocalContact> cachedContacts;
    private String selfUid;

    public QQLocalSource(Context context) {
        this.context = context.getApplicationContext();
        cleanupCache();
    }

    @Override
    public String sourceKey() {
        return "qq";
    }

    @Override
    public String sourceLabel() {
        return "QQ";
    }

    @Override
    public List<LocalContact> contacts() throws LocalDbException {
        if (cachedContacts != null) return cachedContacts;
        openDatabase();
        List<LocalContact> contacts = readContacts();
        cachedContacts = contacts;
        return contacts;
    }

    @Override
    public List<long[]> messages(LocalContact contact) throws LocalDbException {
        if (contact == null || contact.id == null) throw new LocalDbException("未选择联系人。");
        openDatabase();
        if (selfUid == null) selfUid = readSelfUid();
        List<long[]> rows = new ArrayList<>();
        try (Cursor cursor = database.rawQuery(
                "SELECT " + TIMESTAMP + ", " + SENDER + " FROM c2c_msg_table WHERE "
                    + PEER + " = ? AND " + TIMESTAMP + " > 0 ORDER BY " + TIMESTAMP + ", " + LOCAL,
                new String[]{contact.id})) {
            int timeIndex = cursor.getColumnIndex("40050");
            int senderIndex = cursor.getColumnIndex("40020");
            while (cursor.moveToNext()) {
                long timestamp = cursor.getLong(timeIndex);
                if (timestamp <= 0) continue;
                if (timestamp > 1_000_000_000_000L) timestamp /= 1000;
                String sender = cursor.isNull(senderIndex) ? "" : cursor.getString(senderIndex);
                int side;
                if (selfUid != null && !selfUid.isEmpty()) {
                    side = selfUid.equals(sender) ? 0 : 1;
                } else {
                    side = contact.id.equals(sender) ? 1 : 0;
                }
                rows.add(new long[]{timestamp, side});
            }
        } catch (RuntimeException error) {
            throw new LocalDbException("读取 QQ 消息失败：" + error.getMessage(), error);
        }
        return rows;
    }

    @Override
    public void close() {
        cachedContacts = null;
        selfUid = null;
        if (database != null) {
            try {
                database.close();
            } catch (RuntimeException ignored) {
            }
            database = null;
        }
        deleteQuietly(plainDb);
        deleteQuietly(encryptedDb);
        plainDb = null;
        encryptedDb = null;
    }

    private void openDatabase() throws LocalDbException {
        if (database != null && database.isOpen()) return;
        ensurePlaintext();
        try {
            database = SQLiteDatabase.openDatabase(
                plainDb.getAbsolutePath(), null, SQLiteDatabase.OPEN_READONLY);
        } catch (RuntimeException error) {
            close();
            throw new LocalDbException("解密后的 QQ 数据库无法打开，可能版本结构变化。", error);
        }
        if (!tableExists("c2c_msg_table")) {
            close();
            throw new LocalDbException("QQ 数据库缺少私聊消息表，可能版本结构变化。");
        }
    }

    private void ensurePlaintext() throws LocalDbException {
        if (plainDb != null && plainDb.exists()) return;
        if (!QqRoot.available()) {
            throw new LocalDbException("未获得 Root 权限，无法读取 QQ 数据库。请在 Root 管理器允许本应用授权。");
        }
        List<String> databases = locateDatabases();
        if (databases.isEmpty()) {
            throw new LocalDbException("未找到 QQ 数据库。请先登录 QQ 并至少打开一次聊天。");
        }
        String path = largest(databases);
        File encrypted = new File(context.getCacheDir(), "qq-enc-" + System.nanoTime() + ".db");
        encryptedDb = encrypted;
        QqRoot.copyTo(path, encrypted, 300);
        try {
            if (!QqCipher.validContainer(encrypted)) {
                throw new LocalDbException("QQ 数据库长度异常，可能正在写入，请稍后重试。");
            }
            byte[] page1 = QqCipher.readPage1(encrypted);
            String key = QqKeyScanner.findKey(page1);
            QqCipher.Params params = QqCipher.probe(page1, key);
            if (params == null) {
                throw new LocalDbException("无法用找到的密钥解开 QQ 数据库，可能版本已变化。");
            }
            File plain = new File(context.getCacheDir(), "qq-plain-" + System.nanoTime() + ".db");
            try {
                QqCipher.decryptDatabase(encrypted, plain, key, params);
                plainDb = plain;
            } catch (IOException | GeneralSecurityException error) {
                deleteQuietly(plain);
                throw new LocalDbException("解密 QQ 数据库失败：" + error.getMessage(), error);
            }
        } catch (IOException error) {
            throw new LocalDbException("读取 QQ 数据库失败：" + error.getMessage(), error);
        } catch (GeneralSecurityException error) {
            throw new LocalDbException("QQ 密钥校验失败：" + error.getMessage(), error);
        } finally {
            deleteQuietly(encryptedDb);
            encryptedDb = null;
        }
    }

    private List<String> locateDatabases() {
        Set<String> paths = new LinkedHashSet<>();
        paths.addAll(QqRoot.lines(
            "find /data/data/com.tencent.mobileqq/databases/nt_db "
                + "/data/user/0/com.tencent.mobileqq/databases/nt_db "
                + "-maxdepth 2 -type f -name nt_msg.db 2>/dev/null"));
        return new ArrayList<>(paths);
    }

    private String largest(List<String> paths) {
        String best = paths.get(0);
        long bestSize = -1;
        for (String path : paths) {
            String size = QqRoot.runText("wc -c " + quote(path) + " 2>/dev/null", 20);
            if (size == null) continue;
            String[] parts = size.trim().split("\\s+");
            try {
                long value = Long.parseLong(parts[0]);
                if (value > bestSize) {
                    bestSize = value;
                    best = path;
                }
            } catch (NumberFormatException ignored) {
            }
        }
        return best;
    }

    private List<LocalContact> readContacts() throws LocalDbException {
        if (selfUid == null) selfUid = readSelfUid();
        Map<String, String> labels = readLabels();
        Map<String, Integer> counts = new HashMap<>();
        try (Cursor cursor = database.rawQuery(
                "SELECT " + PEER + ", COUNT(*) FROM c2c_msg_table WHERE " + PEER + " <> '' AND "
                    + TIMESTAMP + " > 0 GROUP BY " + PEER, null)) {
            while (cursor.moveToNext()) {
                String peer = cursor.isNull(0) ? null : cursor.getString(0);
                if (peer == null || peer.isEmpty()) continue;
                counts.put(peer, cursor.getInt(1));
            }
        } catch (RuntimeException error) {
            throw new LocalDbException("QQ 私聊消息表结构无法读取，可能版本已变化。", error);
        }
        List<LocalContact> contacts = new ArrayList<>();
        for (Map.Entry<String, Integer> entry : counts.entrySet()) {
            String uid = entry.getKey();
            if (selfUid != null && selfUid.equals(uid)) continue;
            String label = labels.get(uid);
            if (label == null || label.isEmpty()) label = uid;
            contacts.add(new LocalContact(uid, label, entry.getValue()));
        }
        Collections.sort(contacts, (left, right) -> Integer.compare(right.messages, left.messages));
        if (contacts.size() > 500) return new ArrayList<>(contacts.subList(0, 500));
        return contacts;
    }

    private Map<String, String> readLabels() {
        Map<String, String> labels = new HashMap<>();
        if (!tableExists("recent_contact_v3_table")) return labels;
        try (Cursor cursor = database.rawQuery(
                "SELECT " + PEER + ", " + NAME + ", " + REMARK
                    + " FROM recent_contact_v3_table", null)) {
            while (cursor.moveToNext()) {
                String uid = cursor.isNull(0) ? null : cursor.getString(0);
                if (uid == null || uid.isEmpty()) continue;
                String name = cursor.isNull(1) ? "" : cursor.getString(1);
                String remark = cursor.isNull(2) ? "" : cursor.getString(2);
                String label = !empty(remark) ? remark.trim() : (!empty(name) ? name.trim() : null);
                if (label != null) labels.put(uid, label);
            }
        } catch (RuntimeException ignored) {
        }
        return labels;
    }

    private String readSelfUid() {
        try (Cursor cursor = database.rawQuery(
                "SELECT " + SENDER + ", COUNT(*) AS n FROM c2c_msg_table WHERE " + SENDER
                    + " <> '' AND " + SENDER + " <> " + PEER + " GROUP BY " + SENDER
                    + " ORDER BY n DESC LIMIT 1", null)) {
            if (cursor.moveToFirst()) return cursor.getString(0);
        } catch (RuntimeException ignored) {
        }
        return null;
    }

    private boolean tableExists(String table) {
        try (Cursor cursor = database.rawQuery(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", new String[]{table})) {
            return cursor.moveToFirst();
        }
    }

    private static boolean empty(String value) {
        return value == null || value.trim().isEmpty();
    }

    private static String quote(String value) {
        return "'" + value.replace("'", "'\\''") + "'";
    }

    private void cleanupCache() {
        File[] files = context.getCacheDir().listFiles();
        if (files == null) return;
        for (File file : files) {
            String name = file.getName();
            if (name.startsWith("qq-plain-") || name.startsWith("qq-enc-")) {
                deleteQuietly(file);
            }
        }
    }

    private static void deleteQuietly(File file) {
        if (file != null && file.exists()) {
            //noinspection ResultOfMethodCallIgnored
            file.delete();
        }
    }
}
