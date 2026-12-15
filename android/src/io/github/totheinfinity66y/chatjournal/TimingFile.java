package io.github.totheinfinity66y.chatjournal;

import android.util.JsonReader;
import android.util.JsonToken;
import android.util.JsonWriter;

import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

final class TimingFile {
    private static final int MAX_BYTES = 12 * 1024 * 1024;

    static Conversation read(InputStream source) throws IOException {
        if (source == null) throw new IOException("文件无法打开。");
        try (JsonReader reader = new JsonReader(new InputStreamReader(new LimitedInput(source), StandardCharsets.UTF_8))) {
            String format = null;
            String contact = "";
            String origin = "wechat";
            List<Conversation.Message> messages = new ArrayList<>();
            reader.beginObject();
            while (reader.hasNext()) {
                String key = reader.nextName();
                switch (key) {
                    case "format":
                        format = reader.nextString();
                        break;
                    case "source":
                        origin = cleanSource(reader.nextString());
                        break;
                    case "contact":
                        contact = reader.nextString().trim();
                        if (contact.length() > 120) contact = contact.substring(0, 120);
                        break;
                    case "messages":
                        reader.beginArray();
                        while (reader.hasNext()) {
                            if (messages.size() >= Conversation.MAX_MESSAGES) {
                                throw new IllegalArgumentException("文件超过 25 万条消息，请缩短导出范围。");
                            }
                            reader.beginArray();
                            long second = integer(reader);
                            long side = integer(reader);
                            if (side < 0 || side > 1) {
                                throw new IllegalArgumentException("发送方须为 0（我）或 1（对方）。");
                            }
                            reader.endArray();
                            messages.add(new Conversation.Message(second, (int) side));
                        }
                        reader.endArray();
                        break;
                    default:
                        reader.skipValue();
                }
            }
            reader.endObject();
            if (!Conversation.FORMAT.equals(format) || reader.peek() != JsonToken.END_DOCUMENT) {
                throw new IllegalArgumentException("请选择聊天记录小站导出的 Android 导入文件。");
            }
            return new Conversation(contact, messages, origin);
        }
    }

    /** Persist an imported timing record in the app-private cache, keeping its data source. */
    static void write(Conversation value, OutputStream target) throws IOException {
        try (JsonWriter writer = new JsonWriter(new OutputStreamWriter(target, StandardCharsets.UTF_8))) {
            writer.beginObject();
            writer.name("format").value(Conversation.FORMAT);
            writer.name("source").value(value.source);
            writer.name("contact").value(value.contact);
            writer.name("messages").beginArray();
            for (Conversation.Message message : value.messages()) {
                writer.beginArray().value(message.second).value(message.side).endArray();
            }
            writer.endArray();
            writer.endObject();
        }
    }

    private static String cleanSource(String value) {
        return value != null && value.matches("[a-z0-9_-]{1,24}") ? value : "wechat";
    }

    private static long integer(JsonReader reader) throws IOException {
        if (reader.peek() != JsonToken.NUMBER) throw new IllegalArgumentException("消息时间或发送方格式无效。");
        return Long.parseLong(reader.nextString());
    }

    private static final class LimitedInput extends FilterInputStream {
        private int readBytes;

        LimitedInput(InputStream input) { super(input); }

        private void check(int amount) throws IOException {
            if (amount > 0 && (readBytes += amount) > MAX_BYTES) {
                throw new IOException("文件超过 12 MiB，请缩短导出范围。");
            }
        }

        @Override public int read() throws IOException {
            int value = super.read();
            check(value < 0 ? 0 : 1);
            return value;
        }

        @Override public int read(byte[] target, int offset, int count) throws IOException {
            int amount = super.read(target, offset, count);
            check(amount);
            return amount;
        }
    }
}
