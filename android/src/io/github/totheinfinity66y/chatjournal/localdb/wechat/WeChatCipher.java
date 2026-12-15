package io.github.totheinfinity66y.chatjournal.localdb.wechat;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;

import javax.crypto.Cipher;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * Decrypts WeChat's Android SQLCipher pages. WeChat uses PBKDF2-HMAC-SHA1 over a
 * 7-character passphrase (MD5(IMEI + uin)[:7]); the main database uses 1024-byte
 * pages, 4000 iterations, and no page HMAC by default. Other SQLCipher variants
 * (HMAC on / 4096 pages) are probed too because a few builds changed the format.
 */
final class WeChatCipher {
    private static final byte[] SQLITE_MAGIC = "SQLite format 3\u0000".getBytes(StandardCharsets.ISO_8859_1);
    private static final int[] PAGE_SIZES = {1024, 4096};
    private static final int[] ITERATIONS = {4000, 64000};
    private static final int[] RESERVES = {16, 48, 64, 80};

    private WeChatCipher() {}

    static final class Params {
        final int pageSize;
        final int iterations;
        final int reserve;

        Params(int pageSize, int iterations, int reserve) {
            this.pageSize = pageSize;
            this.iterations = iterations;
            this.reserve = reserve;
        }
    }

    /** Turns a 7-character WeChat passphrase into its 32-byte AES key for a database salt. */
    static byte[] keyFor(String passphrase, byte[] salt, int iterations) throws GeneralSecurityException {
        SecretKeyFactory factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1");
        return factory.generateSecret(new PBEKeySpec(passphrase.toCharArray(), salt, iterations, 256))
            .getEncoded();
    }

    static String derivePassphrase(String imei, String uin) throws GeneralSecurityException {
        String digest = md5(imei + uin);
        return digest.substring(0, 7).toLowerCase();
    }

    private static String md5(String text) throws GeneralSecurityException {
        MessageDigest digest = MessageDigest.getInstance("MD5");
        byte[] bytes = digest.digest(text.getBytes(StandardCharsets.UTF_8));
        StringBuilder hex = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) hex.append(String.format("%02x", value & 0xff));
        return hex.toString();
    }

    /** Reads only the first page and returns the parameters that produce a valid SQLite header. */
    static Params probe(File encrypted, String passphrase) throws IOException, GeneralSecurityException {
        try (RandomAccessFile input = new RandomAccessFile(encrypted, "r")) {
            for (int pageSize : PAGE_SIZES) {
                if (input.length() < pageSize) continue;
                input.seek(0);
                byte[] page = new byte[pageSize];
                input.readFully(page);
                for (int iterations : ITERATIONS) {
                    byte[] key = keyFor(passphrase, salt(page), iterations);
                    for (int reserve : RESERVES) {
                        if (pageSize - 16 - reserve <= 0) continue;
                        byte[] plain = decryptPage(page, key, pageSize, 1, reserve);
                        if (plain != null && validHeader(plain, pageSize)) {
                            return new Params(pageSize, iterations, reserve);
                        }
                    }
                }
            }
        }
        return null;
    }

    /** Decrypts the whole database into a plaintext SQLite file. */
    static void decryptDatabase(File encrypted, File plain, String passphrase, Params params)
            throws IOException, GeneralSecurityException {
        byte[] key = keyFor(passphrase, salt(readFirstPage(encrypted, params.pageSize)), params.iterations);
        try (InputStream input = new BufferedInputStream(new java.io.FileInputStream(encrypted), 128 * 1024);
             OutputStream output = new BufferedOutputStream(new FileOutputStream(plain), 128 * 1024)) {
            byte[] page = new byte[params.pageSize];
            int number = 1;
            while (true) {
                int offset = 0;
                while (offset < page.length) {
                    int read = input.read(page, offset, page.length - offset);
                    if (read < 0) break;
                    offset += read;
                }
                if (offset == 0) break;
                if (offset < page.length) break;
                byte[] decrypted = decryptPage(page, key, params.pageSize, number, params.reserve);
                if (decrypted == null) {
                    throw new GeneralSecurityException("第 " + number + " 页解密失败，密钥可能已变化。");
                }
                output.write(decrypted);
                number++;
            }
        }
        sanitizeHeader(plain);
    }

    private static byte[] readFirstPage(File encrypted, int pageSize) throws IOException {
        try (RandomAccessFile input = new RandomAccessFile(encrypted, "r")) {
            if (input.length() < pageSize) throw new IOException("数据库长度不足一页。");
            byte[] page = new byte[pageSize];
            input.readFully(page);
            return page;
        }
    }

    private static byte[] salt(byte[] page) {
        byte[] salt = new byte[16];
        System.arraycopy(page, 0, salt, 0, 16);
        return salt;
    }

    /**
     * SQLCipher page layout: first page starts with the 16-byte salt; the encrypted
     * body is followed by an IV and the reserved HMAC. Plain pages use the SQLite
     * magic for page 1 and zero-filled reserved bytes.
     */
    private static byte[] decryptPage(byte[] page, byte[] key, int pageSize, int number, int reserve) {
        int skip = number == 1 ? 16 : 0;
        int encryptedLength = pageSize - skip - reserve;
        if (encryptedLength <= 0 || encryptedLength % 16 != 0) return null;
        byte[] iv = new byte[16];
        System.arraycopy(page, skip + encryptedLength, iv, 0, 16);
        try {
            Cipher cipher = Cipher.getInstance("AES/CBC/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"), new IvParameterSpec(iv));
            byte[] body = cipher.doFinal(page, skip, encryptedLength);
            byte[] plain = new byte[pageSize];
            if (number == 1) {
                System.arraycopy(SQLITE_MAGIC, 0, plain, 0, 16);
                System.arraycopy(body, 0, plain, 16, body.length);
            } else {
                System.arraycopy(body, 0, plain, 0, body.length);
            }
            return plain;
        } catch (GeneralSecurityException | RuntimeException error) {
            return null;
        }
    }

    private static boolean validHeader(byte[] plain, int pageSize) {
        if (plain.length < 20) return false;
        for (int index = 0; index < 16; index++) {
            if (plain[index] != SQLITE_MAGIC[index]) return false;
        }
        int declared = ((plain[16] & 0xff) << 8) | (plain[17] & 0xff);
        return declared == pageSize;
    }

    /** SQLite expects the file format version bytes to be 1; SQLCipher leaves them zeroed. */
    private static void sanitizeHeader(File plain) throws IOException {
        try (RandomAccessFile file = new RandomAccessFile(plain, "rw")) {
            if (file.length() < 20) return;
            file.seek(18);
            file.write(new byte[]{1, 1});
        }
    }

    /** Builds the ordered passphrase candidates from IMEI-like identifiers and uin values. */
    static List<String> passphrases(List<String> identifiers, List<String> uins) {
        List<String> result = new ArrayList<>();
        for (String identifier : identifiers) {
            if (identifier == null || identifier.isEmpty()) continue;
            for (String uin : uins) {
                if (uin == null || uin.isEmpty()) continue;
                add(result, identifier, uin);
                add(result, uin, identifier);
            }
        }
        return result;
    }

    private static void add(List<String> result, String imei, String uin) {
        try {
            String value = derivePassphrase(imei, uin);
            if (!result.contains(value)) result.add(value);
            String upper = derivePassphrase(imei.toLowerCase(), uin);
            if (!result.contains(upper)) result.add(upper);
        } catch (GeneralSecurityException ignored) {
        }
    }
}
