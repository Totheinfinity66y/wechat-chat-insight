package io.github.totheinfinity66y.chatjournal.localdb;

/** One chat partner found in a device-local database. */
public final class LocalContact {
    public final String id;
    public final String label;
    public final int messages;

    public LocalContact(String id, String label, int messages) {
        this.id = id;
        this.label = label;
        this.messages = messages;
    }
}
