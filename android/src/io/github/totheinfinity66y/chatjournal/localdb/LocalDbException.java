package io.github.totheinfinity66y.chatjournal.localdb;

/** A user-facing failure while reading the on-device database. */
public final class LocalDbException extends Exception {
    public LocalDbException(String message) {
        super(message);
    }

    public LocalDbException(String message, Throwable cause) {
        super(message, cause);
    }
}
