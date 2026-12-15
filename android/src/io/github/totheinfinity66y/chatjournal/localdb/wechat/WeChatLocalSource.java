package io.github.totheinfinity66y.chatjournal.localdb.wechat;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.provider.Settings;
import android.telephony.TelephonyManager;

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
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import io.github.totheinfinity66y.chatjournal.localdb.LocalChatSource;
import io.github.totheinfinity66y.chatjournal.localdb.LocalContact;
import io.github.totheinfinity66y.chatjournal.localdb.LocalDbException;

/**
 * Reads WeChat's Android message database on a rooted phone. The encrypted database
 * is copied into the app cache, decrypted in memory/on disk, and the plaintext copy
 * is deleted by {@link #close()}. Keys are never written anywhere.
 */
public final class WeChatLocalSource implements LocalChatSource {
    private static final Pattern UIN_FIRST =
        Pattern.compile("name=\"_auth_uin\"[^>]*value=\"([^\"]+)\"");
    private static final Pattern UIN_LAST =
        Pattern.compile("value=\"([^\"]+)\"[^>]*name=\"_auth_uin\"");

    private final Context context;
    private File encryptedDb;
    private File plainDb;
    private SQLiteDatabase database;
    private List<LocalContact> cachedContacts;

    public WeChatLocalSource(Context context) {
        this.context = context.getApplicationContext();
        cleanupCache();
    }

    @Override
    public String sourceKey() {
        return "wechat";
    }

    @Override
    public String sourceLabel() {
        return "微信";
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
        List<long[]> rows = new ArrayList<>();
        try (Cursor cursor = database.rawQuery(
                "SELECT createTime, isSend FROM message WHERE talker = ? ORDER BY createTime ASC",
                new String[]{contact.id})) {
            int timeIndex = cursor.getColumnIndex("createTime");
            int sendIndex = cursor.getColumnIndex("isSend");
            while (cursor.moveToNext()) {
                long timestamp = cursor.getLong(timeIndex);
                if (timestamp <= 0) continue;
                if (timestamp > 1_000_000_000_000L) timestamp /= 1000;
                int side = cursor.getInt(sendIndex) == 1 ? 0 : 1;
                rows.add(new long[]{timestamp, side});
            }
        } catch (RuntimeException error) {
            throw new LocalDbException("读取微信消息失败：" + error.getMessage(), error);
        }
        return rows;
    }

    @Override
    public void close() {
        cachedContacts = null;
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
            throw new LocalDbException("解密后的微信数据库无法打开，可能版本结构变化。", error);
        }
        requireTable("message");
        requireTable("rcontact");
    }

    private void ensurePlaintext() throws LocalDbException {
        if (plainDb != null && plainDb.exists()) return;
        if (!WeChatRoot.available()) {
            throw new LocalDbException("未获得 Root 权限，无法读取微信数据库。请在 Root 管理器允许本应用授权。");
        }
        List<String> databases = locateDatabases();
        if (databases.isEmpty()) {
            throw new LocalDbException("未找到微信数据库。请先登录微信并至少打开一次聊天。");
        }
        String uin = readUin();
        if (uin == null || uin.isEmpty()) {
            throw new LocalDbException("未找到微信账号信息（_auth_uin），请重新登录微信后重试。");
        }
        List<String> uins = new ArrayList<>();
        uins.add(uin);
        String stripped = uin.replace("-", "").replace("+", "");
        if (!stripped.equals(uin)) uins.add(stripped);
        List<String> identifiers = identifiers();
        List<String> passphrases = WeChatCipher.passphrases(identifiers, uins);

        WeChatCipher.Params params = null;
        String passphrase = null;
        for (String path : databases) {
            File encrypted = new File(context.getCacheDir(), "wechat-enc-" + System.nanoTime() + ".db");
            encryptedDb = encrypted;
            WeChatRoot.copyTo(path, encrypted, 300);
            for (String candidate : passphrases) {
                try {
                    WeChatCipher.Params found = WeChatCipher.probe(encrypted, candidate);
                    if (found != null) {
                        params = found;
                        passphrase = candidate;
                        break;
                    }
                } catch (IOException | GeneralSecurityException error) {
                    deleteQuietly(encrypted);
                    encryptedDb = null;
                    throw new LocalDbException("读取微信数据库失败：" + error.getMessage(), error);
                }
            }
            if (params != null) break;
            deleteQuietly(encrypted);
            encryptedDb = null;
        }
        if (params == null) {
            throw new LocalDbException("无法解密微信数据库。微信版本或密钥规则可能已变化，可改用电脑导出导入。");
        }
        File plain = new File(context.getCacheDir(), "wechat-plain-" + System.nanoTime() + ".db");
        try {
            WeChatCipher.decryptDatabase(encryptedDb, plain, passphrase, params);
            plainDb = plain;
        } catch (IOException | GeneralSecurityException error) {
            deleteQuietly(plain);
            throw new LocalDbException("解密微信数据库失败：" + error.getMessage(), error);
        } finally {
            deleteQuietly(encryptedDb);
            encryptedDb = null;
        }
    }

    private List<String> locateDatabases() {
        Set<String> paths = new LinkedHashSet<>();
        paths.addAll(WeChatRoot.lines(
            "find /data/data/com.tencent.mm /data/user/0/com.tencent.mm -maxdepth 3 -type f -name EnMicroMsg.db 2>/dev/null"));
        if (paths.isEmpty()) {
            for (String root : new String[]{"/data/data/com.tencent.mm/MicroMsg",
                                             "/data/user/0/com.tencent.mm/MicroMsg"}) {
                for (String folder : WeChatRoot.lines("ls -1 " + root + " 2>/dev/null")) {
                    if (folder.startsWith(".")) continue;
                    String path = root + "/" + folder + "/EnMicroMsg.db";
                    if (WeChatRoot.exists(path)) paths.add(path);
                }
            }
        }
        return new ArrayList<>(paths);
    }

    private String readUin() {
        for (String path : new String[]{
            "/data/data/com.tencent.mm/shared_prefs/auth_info_key_prefs.xml",
            "/data/user/0/com.tencent.mm/shared_prefs/auth_info_key_prefs.xml",
            "/data/data/com.tencent.mm/shared_prefs/system_config_prefs.xml",
            "/data/user/0/com.tencent.mm/shared_prefs/system_config_prefs.xml"}) {
            if (!WeChatRoot.exists(path)) continue;
            String xml = WeChatRoot.runText("cat " + quote(path), 20);
            if (xml == null) continue;
            Matcher first = UIN_FIRST.matcher(xml);
            if (first.find()) return first.group(1).trim();
            Matcher last = UIN_LAST.matcher(xml);
            if (last.find()) return last.group(1).trim();
        }
        return null;
    }

    private List<String> identifiers() {
        List<String> values = new ArrayList<>();
        add(values, "1234567890ABCDEF");
        try {
            TelephonyManager telephony =
                (TelephonyManager) context.getSystemService(Context.TELEPHONY_SERVICE);
            if (telephony != null) {
                String deviceId = telephony.getDeviceId();
                add(values, deviceId);
                if (deviceId != null && deviceId.length() >= 14) {
                    add(values, deviceId.substring(0, 14));
                }
            }
        } catch (RuntimeException ignored) {
            // Permission is intentionally not requested; the default IMEI still matches most builds.
        }
        try {
            add(values, Settings.Secure.getString(context.getContentResolver(), Settings.Secure.ANDROID_ID));
        } catch (RuntimeException ignored) {
        }
        return values;
    }

    private static void add(List<String> values, String value) {
        if (value == null || value.isEmpty()) return;
        if (!values.contains(value)) values.add(value);
    }

    private List<LocalContact> readContacts() throws LocalDbException {
        Map<String, String> labels = readLabels();
        Map<String, Integer> counts = readCounts();
        List<LocalContact> contacts = new ArrayList<>();
        for (Map.Entry<String, Integer> entry : counts.entrySet()) {
            String username = entry.getKey();
            if (username == null || username.isEmpty()) continue;
            if (username.contains("@chatroom")) continue;
            if (username.startsWith("gh_")) continue;
            if (username.equals("filehelper")) continue;
            String label = labels.get(username);
            if (label == null || label.isEmpty()) continue;
            contacts.add(new LocalContact(username, label, entry.getValue()));
        }
        Collections.sort(contacts, (left, right) -> Integer.compare(right.messages, left.messages));
        if (contacts.size() > 500) {
            return new ArrayList<>(contacts.subList(0, 500));
        }
        return contacts;
    }

    private Map<String, String> readLabels() {
        Map<String, String> labels = new HashMap<>();
        Set<String> columns = columns("rcontact");
        List<String> selected = new ArrayList<>();
        for (String name : new String[]{"username", "nickname", "remark", "alias"}) {
            if (columns.contains(name)) selected.add(name);
        }
        if (!selected.contains("username")) return labels;
        String sql = "SELECT " + join(selected) + " FROM rcontact";
        try (Cursor cursor = database.rawQuery(sql, null)) {
            while (cursor.moveToNext()) {
                String username = value(cursor, "username");
                if (username == null || username.isEmpty()) continue;
                String remark = value(cursor, "remark");
                String nickname = value(cursor, "nickname");
                String alias = value(cursor, "alias");
                String label = !empty(remark) ? remark : (!empty(nickname) ? nickname : alias);
                if (!empty(label)) labels.put(username, label);
            }
        } catch (RuntimeException ignored) {
            // Fall back to usernames only when the contact table shape is unexpected.
        }
        return labels;
    }

    private Map<String, Integer> readCounts() throws LocalDbException {
        Map<String, Integer> counts = new HashMap<>();
        try (Cursor cursor = database.rawQuery(
                "SELECT talker, COUNT(*) FROM message GROUP BY talker", null)) {
            while (cursor.moveToNext()) {
                String talker = cursor.isNull(0) ? null : cursor.getString(0);
                if (talker == null || talker.isEmpty()) continue;
                counts.put(talker, cursor.getInt(1));
            }
        } catch (RuntimeException error) {
            throw new LocalDbException("微信消息表结构无法读取，可能版本已变化。", error);
        }
        return counts;
    }

    private void requireTable(String table) throws LocalDbException {
        try (Cursor cursor = database.rawQuery(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", new String[]{table})) {
            if (!cursor.moveToFirst()) {
                throw new LocalDbException("微信数据库缺少 " + table + " 表，可能版本结构变化。");
            }
        }
    }

    private Set<String> columns(String table) {
        Set<String> names = new LinkedHashSet<>();
        try (Cursor cursor = database.rawQuery("PRAGMA table_info(" + table + ")", null)) {
            int nameIndex = cursor.getColumnIndex("name");
            while (cursor.moveToNext()) {
                names.add(cursor.getString(nameIndex));
            }
        }
        return names;
    }

    private static String value(Cursor cursor, String column) {
        int index = cursor.getColumnIndex(column);
        if (index < 0 || cursor.isNull(index)) return null;
        return cursor.getString(index);
    }

    private static boolean empty(String value) {
        return value == null || value.trim().isEmpty();
    }

    private static String join(List<String> values) {
        StringBuilder builder = new StringBuilder();
        for (String value : values) {
            if (builder.length() > 0) builder.append(", ");
            builder.append(value);
        }
        return builder.toString();
    }

    private static String quote(String value) {
        return "'" + value.replace("'", "'\\''") + "'";
    }

    private void cleanupCache() {
        File[] files = context.getCacheDir().listFiles();
        if (files == null) return;
        for (File file : files) {
            String name = file.getName();
            if (name.startsWith("wechat-plain-") || name.startsWith("wechat-enc-")) {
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
