package io.github.totheinfinity66y.chatjournal.localdb.qq;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.Arrays;

import javax.crypto.Mac;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;
import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;

/**
 * QQ NT's database is a 1024-byte container header followed by SQLCipher pages.
 * The desktop reader uses PBKDF2-HMAC-SHA512 normally, but we probe the same
 * variants it does so a version change does not get misdetected as a bad key.
 */
final class QqCipher {
    static final int HEADER_SIZE = 1024;
    static final int PAGE_SIZE = 4096;
    static final int IV_SIZE = 16;
    static final int DIGEST_SHA1 = 20;
    static final int DIGEST_SHA256 = 32;
    static final int DIGEST_SHA512 = 64;
    private static final byte[] SQLITE_MAGIC =
        "SQLite format 3\u0000".getBytes(StandardCharsets.ISO_8859_1);
    private static final String[] KDFS = {"SHA512", "SHA256", "SHA1"};
    private static final int[] ITERATIONS = {4000, 1000, 256000};
    private static final int[] DIGESTS = {DIGEST_SHA1, DIGEST_SHA256, DIGEST_SHA512};

    private QqCipher() {}

    static final class Params {
        final String kdf;
        final int iterations;
        final int reserve;

        Params(String kdf, int iterations, int reserve) {
            this.kdf = kdf;
            this.iterations = iterations;
            this.reserve = reserve;
        }
    }

    static int reserveFor(int digestSize) {
        return ((IV_SIZE + digestSize + 15) / 16) * 16;
    }

    /** Returns the 4096-byte encrypted page after the 1024-byte container header. */
    static byte[] readPage1(File encrypted) throws IOException {
        try (RandomAccessFile input = new RandomAccessFile(encrypted, "r")) {
            if (input.length() < HEADER_SIZE + PAGE_SIZE) {
                throw new IOException("QQ 数据库长度异常。");
            }
            input.seek(HEADER_SIZE);
            byte[] page = new byte[PAGE_SIZE];
            input.readFully(page);
            return page;
        }
    }

    static boolean validContainer(File encrypted) throws IOException {
        long length = encrypted.length();
        return length > HEADER_SIZE && (length - HEADER_SIZE) % PAGE_SIZE == 0;
    }

    static Params probe(byte[] page1, String passphrase) throws GeneralSecurityException {
        byte[] salt = salt(page1);
        byte[] password = passphrase.getBytes(StandardCharsets.UTF_8);
        for (String kdf : KDFS) {
            for (int iterations : ITERATIONS) {
                byte[] key = pbkdf2(kdf, password, salt, iterations, 32);
                for (int digest : DIGESTS) {
                    int reserve = reserveFor(digest);
                    byte[] plain = decryptPage1(page1, key, reserve);
                    if (plain != null && validHeader(plain)) {
                        return new Params(kdf, iterations, reserve);
                    }
                }
            }
        }
        return null;
    }

    /** The cheap page-1 HMAC check used by the root memory key scanner. */
    static boolean verify(byte[] page1, String passphrase) {
        if (page1 == null || page1.length < PAGE_SIZE) return false;
        try {
            byte[] salt = salt(page1);
            byte[] password = passphrase.getBytes(StandardCharsets.UTF_8);
            byte[] aesKey = pbkdf2("SHA512", password, salt, 4000, 32);
            byte[] hmacSalt = new byte[16];
            for (int index = 0; index < 16; index++) hmacSalt[index] = (byte) (salt[index] ^ 0x3A);
            byte[] hmacKey = pbkdf2("SHA512", aesKey, hmacSalt, 2, 32);
            byte[] pageNumber = {1, 0, 0, 0};
            for (int digestSize : DIGESTS) {
                int reserve = reserveFor(digestSize);
                int dataEnd = PAGE_SIZE - reserve;
                byte[] message = new byte[dataEnd + 4];
                System.arraycopy(page1, IV_SIZE, message, 0, dataEnd - IV_SIZE);
                System.arraycopy(page1, dataEnd, message, dataEnd - IV_SIZE, IV_SIZE);
                System.arraycopy(pageNumber, 0, message, dataEnd, 4);
                byte[] stored = Arrays.copyOfRange(page1, dataEnd + IV_SIZE, dataEnd + IV_SIZE + digestSize);
                String algorithm = digestSize == DIGEST_SHA1 ? "HmacSHA1"
                    : digestSize == DIGEST_SHA256 ? "HmacSHA256" : "HmacSHA512";
                Mac mac = Mac.getInstance(algorithm);
                mac.init(new SecretKeySpec(hmacKey, algorithm));
                byte[] computed = mac.doFinal(message);
                if (constantTimeEquals(computed, stored)) return true;
            }
        } catch (GeneralSecurityException | RuntimeException error) {
            return false;
        }
        return false;
    }

    static void decryptDatabase(File encrypted, File plain, String passphrase, Params params)
            throws IOException, GeneralSecurityException {
        byte[] page1 = readPage1(encrypted);
        byte[] key = pbkdf2(params.kdf, passphrase.getBytes(StandardCharsets.UTF_8),
            salt(page1), params.iterations, 32);
        try (InputStream input = new BufferedInputStream(new FileInputStream(encrypted), 256 * 1024);
             OutputStream output = new BufferedOutputStream(new FileOutputStream(plain), 256 * 1024)) {
            input.skip(HEADER_SIZE);
            byte[] page = new byte[PAGE_SIZE];
            int number = 0;
            while (true) {
                int offset = 0;
                while (offset < page.length) {
                    int read = input.read(page, offset, page.length - offset);
                    if (read < 0) break;
                    offset += read;
                }
                if (offset == 0) break;
                if (offset < page.length) break;
                byte[] decrypted = decryptPage(page, key, number, params.reserve);
                if (decrypted == null) {
                    throw new GeneralSecurityException("第 " + (number + 1) + " 页解密失败，密钥可能已变化。");
                }
                output.write(decrypted);
                number++;
            }
        }
        sanitizeHeader(plain);
    }

    private static byte[] decryptPage1(byte[] page, byte[] key, int reserve) {
        int encryptedLength = PAGE_SIZE - IV_SIZE - reserve;
        byte[] body = decryptBody(page, key, IV_SIZE, encryptedLength);
        if (body == null) return null;
        byte[] plain = new byte[PAGE_SIZE];
        System.arraycopy(SQLITE_MAGIC, 0, plain, 0, 16);
        System.arraycopy(body, 0, plain, 16, body.length);
        return plain;
    }

    private static byte[] decryptPage(byte[] page, byte[] key, int number, int reserve) {
        int skip = number == 0 ? IV_SIZE : 0;
        int encryptedLength = PAGE_SIZE - skip - reserve;
        byte[] body = decryptBody(page, key, skip, encryptedLength);
        if (body == null) return null;
        byte[] plain = new byte[PAGE_SIZE];
        if (number == 0) {
            System.arraycopy(SQLITE_MAGIC, 0, plain, 0, 16);
            System.arraycopy(body, 0, plain, 16, body.length);
        } else {
            System.arraycopy(body, 0, plain, 0, body.length);
        }
        return plain;
    }

    private static byte[] decryptBody(byte[] page, byte[] key, int skip, int encryptedLength) {
        if (encryptedLength <= 0 || encryptedLength % 16 != 0) return null;
        byte[] iv = new byte[16];
        System.arraycopy(page, skip + encryptedLength, iv, 0, 16);
        try {
            Cipher cipher = Cipher.getInstance("AES/CBC/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"), new IvParameterSpec(iv));
            return cipher.doFinal(page, skip, encryptedLength);
        } catch (GeneralSecurityException | RuntimeException error) {
            return null;
        }
    }

    private static boolean validHeader(byte[] plain) {
        for (int index = 0; index < 16; index++) {
            if (plain[index] != SQLITE_MAGIC[index]) return false;
        }
        return plain[16] == 0x10 && plain[17] == 0x00;
    }

    private static void sanitizeHeader(File plain) throws IOException {
        try (RandomAccessFile file = new RandomAccessFile(plain, "rw")) {
            if (file.length() < 20) return;
            file.seek(18);
            file.write(new byte[]{1, 1});
        }
    }

    private static byte[] salt(byte[] page) {
        byte[] salt = new byte[IV_SIZE];
        System.arraycopy(page, 0, salt, 0, IV_SIZE);
        return salt;
    }

    static byte[] pbkdf2(String kdf, byte[] password, byte[] salt, int iterations, int length)
            throws GeneralSecurityException {
        String algorithm = "Hmac" + kdf;
        Mac mac = Mac.getInstance(algorithm);
        mac.init(new SecretKeySpec(password, algorithm));
        int hashLength = mac.getMacLength();
        int blocks = (length + hashLength - 1) / hashLength;
        byte[] output = new byte[blocks * hashLength];
        byte[] block = new byte[hashLength];
        for (int index = 1; index <= blocks; index++) {
            byte[] counter = {
                (byte) (index >>> 24), (byte) (index >>> 16), (byte) (index >>> 8), (byte) index};
            mac.reset();
            mac.update(salt);
            mac.update(counter);
            byte[] u = mac.doFinal();
            System.arraycopy(u, 0, block, 0, hashLength);
            for (int round = 1; round < iterations; round++) {
                mac.reset();
                u = mac.doFinal(u);
                for (int i = 0; i < hashLength; i++) block[i] ^= u[i];
            }
            System.arraycopy(block, 0, output, (index - 1) * hashLength, hashLength);
        }
        return Arrays.copyOf(output, length);
    }

    private static boolean constantTimeEquals(byte[] left, byte[] right) {
        if (left.length != right.length) return false;
        int difference = 0;
        for (int index = 0; index < left.length; index++) {
            difference |= left[index] ^ right[index];
        }
        return difference == 0;
    }
}
