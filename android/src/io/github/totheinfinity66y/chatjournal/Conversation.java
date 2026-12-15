package io.github.totheinfinity66y.chatjournal;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.HashSet;
import java.util.Set;

final class Conversation {
    static final String FORMAT = "chat-journal-timing-v1";
    static final int MAX_MESSAGES = 250_000;
    static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    private static final int HALF_HOUR = 1800;

    static final class Message {
        final long second;
        final int side;

        Message(long second, int side) {
            if (second < 0 || second > 4102444800L || (side != 0 && side != 1)) {
                throw new IllegalArgumentException("消息时间或发送方格式无效。");
            }
            this.second = second;
            this.side = side;
        }
    }

    final String contact;
    final String source;
    private final List<Message> messages;

    Conversation(String contact, List<Message> messages) {
        this(contact, messages, "wechat");
    }

    Conversation(String contact, List<Message> messages, String source) {
        if (messages.isEmpty() || messages.size() > MAX_MESSAGES) {
            throw new IllegalArgumentException("记录为空或超过 25 万条，请检查文件或缩短导出范围。");
        }
        this.contact = contact;
        this.source = source == null || source.isEmpty() ? "wechat" : source;
        this.messages = new ArrayList<>(messages);
        this.messages.sort(Comparator.comparingLong(message -> message.second));
    }

    static String sourceLabel(String key) {
        if ("qq".equals(key)) return "QQ";
        if ("demo".equals(key)) return "演示";
        if ("wechat".equals(key)) return "微信";
        return key;
    }

    private static LocalDate date(long second) {
        return Instant.ofEpochSecond(second).atZone(ZONE).toLocalDate();
    }

    LocalDate firstDay() { return date(messages.get(0).second); }
    LocalDate lastDay() { return date(messages.get(messages.size() - 1).second); }

    List<Message> messages() { return messages; }

    Summary summarise(LocalDate start, LocalDate end) {
        if (start.isAfter(end)) throw new IllegalArgumentException("开始日期不能晚于结束日期。");
        long since = start.atStartOfDay(ZONE).toEpochSecond();
        long until = end.plusDays(1).atStartOfDay(ZONE).toEpochSecond();
        int[] starts = new int[2];
        int[] opportunities = new int[2];
        int[] timely = new int[2];
        Set<LocalDate> days = new HashSet<>();
        Message first = null;
        Message previous = null;
        int total = 0;
        for (Message message : messages) {
            if (message.second < since) continue;
            if (message.second >= until) break;
            if (first == null) first = message;
            days.add(date(message.second));
            total++;
            if (previous != null) {
                long gap = message.second - previous.second;
                if (gap > HALF_HOUR) starts[message.side]++;
                if (message.side != previous.side) {
                    opportunities[message.side]++;
                    if (gap <= HALF_HOUR) timely[message.side]++;
                }
            }
            previous = message;
        }
        if (first == null) throw new IllegalArgumentException("所选日期内没有聊天记录。");

        String peer = contact.isEmpty() || contact.equals("我") ? "对方" : contact;
        String[] names = {"我", peer};
        int startSample = starts[0] + starts[1];
        String opening = "目前还看不出谁更常先开口";
        if (startSample >= 4) {
            int difference = starts[0] - starts[1];
            opening = Math.abs(difference) >= Math.max(2, (startSample + 9) / 10)
                ? names[difference < 0 ? 1 : 0] + "更常主动开口" : "双方主动开口的次数接近";
        }
        String reply = "目前还看不出谁接话更及时";
        if (Math.min(opportunities[0], opportunities[1]) >= 5) {
            long gap = (long) timely[0] * opportunities[1] - (long) timely[1] * opportunities[0];
            reply = 10 * Math.abs(gap) >= (long) opportunities[0] * opportunities[1]
                ? names[gap < 0 ? 1 : 0] + "回应更及时" : "双方接话的及时程度接近";
        }
        return new Summary(
            peer, date(first.second), date(previous.second), total, days.size(),
            opening, "间隔超过半小时后，我先开口 " + starts[0] + " 次，" + peer + "先开口 " + starts[1] + " 次。",
            reply, "换人接话时，半小时内接上的次数为我 " + timely[0] + "/" + opportunities[0]
                + "、" + peer + " " + timely[1] + "/" + opportunities[1] + "。", source);
    }

    static Conversation demo() {
        List<Message> entries = new ArrayList<>();
        long first = LocalDate.of(2026, 5, 1).atStartOfDay(ZONE).toEpochSecond() + 9 * 3600;
        for (int day = 0; day < 14; day++) {
            long at = first + day * 86400L;
            entries.add(new Message(at, 0));
            entries.add(new Message(at + 180, 1));
            entries.add(new Message(at + (day % 4 == 0 ? 240 : 2700), 0));
            entries.add(new Message(at + 3000, 1));
        }
        return new Conversation("演示好友", entries, "demo");
    }

    static final class Summary {
        final String contact;
        final String source;
        final LocalDate start, end;
        final int total, activeDays;
        final String opening, openingBasis, reply, replyBasis;

        Summary(String contact, LocalDate start, LocalDate end, int total, int activeDays,
                String opening, String openingBasis, String reply, String replyBasis, String source) {
            this.contact = contact;
            this.source = source;
            this.start = start;
            this.end = end;
            this.total = total;
            this.activeDays = activeDays;
            this.opening = opening;
            this.openingBasis = openingBasis;
            this.reply = reply;
            this.replyBasis = replyBasis;
        }

        String scope() {
            return contact + " · " + start + " 至 " + end + " · " + total + " 条消息 · "
                + sourceLabel(source);
        }

        String html() {
            return "<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\">"
                + "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                + "<title>聊天记录报告</title><style>"
                + "body{margin:32px auto;padding:0 18px;max-width:700px;font:16px/1.7 system-ui;color:#253a35;background:#f7f6f0}"
                + "article{padding:14px 18px;margin:12px 0;border:1px solid #d8ded6;border-radius:12px;background:#fffefa}"
                + "h1,h2,p{margin:0 0 8px}summary{cursor:pointer;color:#526b62}</style>"
                + "<main><h1>聊天记录报告</h1><p>" + escape(scope()) + "</p>"
                + card("谁更主动", opening, openingBasis) + card("谁接话更及时", reply, replyBasis)
                + "<p>有聊天记录的日期共 " + activeDays + " 天。时间按北京时间统计。</p>"
                + "<p>这些结论描述开口和接话的习惯，依据是消息时间。</p></main></html>";
        }

        private static String card(String label, String title, String basis) {
            return "<article><p>" + escape(label) + "</p><h2>" + escape(title)
                + "</h2><details><summary>查看依据</summary><p>" + escape(basis) + "</p></details></article>";
        }

        private static String escape(String text) {
            return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace("\"", "&quot;").replace("'", "&#39;");
        }
    }
}
