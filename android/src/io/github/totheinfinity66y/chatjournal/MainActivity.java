package io.github.totheinfinity66y.chatjournal;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DatePickerDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import io.github.totheinfinity66y.chatjournal.localdb.LocalChatSource;
import io.github.totheinfinity66y.chatjournal.localdb.LocalContact;
import io.github.totheinfinity66y.chatjournal.localdb.LocalDbException;
import io.github.totheinfinity66y.chatjournal.localdb.qq.QQLocalSource;
import io.github.totheinfinity66y.chatjournal.localdb.wechat.WeChatLocalSource;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int OPEN_FILE = 1;
    private static final int SAVE_REPORT = 2;
    private static final int PAGE = Color.rgb(247, 246, 240);
    private static final int INK = Color.rgb(42, 58, 52);
    private static final int MUTED = Color.rgb(82, 100, 92);
    private static final int ACCENT = Color.rgb(64, 109, 94);

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Map<String, Conversation> sources = new HashMap<>();
    private LinearLayout readerPanel, results;
    private TextView status;
    private Button importButton, wechatButton, qqButton, demoButton, autoWechatButton, autoQQButton,
        startButton, endButton, saveButton, viewButton;
    private Conversation conversation;
    private Conversation.Summary summary;
    private LocalDate start, end;
    private String activeSource;
    private String pendingReport, lastSavedReport;
    private LocalChatSource pendingAuto;
    private boolean busy;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(PAGE);
        if (Build.VERSION.SDK_INT >= 35) {
            scroll.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                    | android.view.WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }
        getWindow().getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        LinearLayout page = column();
        page.setPadding(dp(18), dp(20), dp(18), dp(24));
        scroll.addView(page);
        setContentView(scroll);

        addText(page, "聊天记录小站", 31, INK, true);
        addText(page, "导入一段聊天记录，看看谁更常开口、谁接话更及时。", 16, MUTED, false);

        LinearLayout sourceCard = card(page);
        addText(sourceCard, "数据源", 18, INK, true);
        addText(sourceCard, "已读取或导入的微信、QQ 记录按来源保存在应用内，点选即可切换，重开应用仍保留。", 15, MUTED, false);
        LinearLayout sourceRow = column();
        sourceRow.setOrientation(LinearLayout.HORIZONTAL);
        wechatButton = sourceButton(sourceRow, () -> selectSource("wechat"));
        qqButton = sourceButton(sourceRow, () -> selectSource("qq"));
        demoButton = sourceButton(sourceRow, () -> selectSource("demo"));
        sourceCard.addView(sourceRow, new LinearLayout.LayoutParams(-1, -2));

        LinearLayout autoCard = card(page);
        addText(autoCard, "本机自动读取（需 Root）", 18, INK, true);
        addText(autoCard, "直接从手机的微信 / QQ 数据库读取，不必先从电脑导出。仅支持已 Root 的设备；密钥只在内存中使用、不保存，解密缓存用完即删。", 15, MUTED, false);
        LinearLayout autoRow = column();
        autoRow.setOrientation(LinearLayout.HORIZONTAL);
        autoWechatButton = sourceButton(autoRow, () -> autoRead("wechat"));
        autoQQButton = sourceButton(autoRow, () -> autoRead("qq"));
        autoCard.addView(autoRow, new LinearLayout.LayoutParams(-1, -2));

        LinearLayout importCard = card(page);
        addText(importCard, "导入聊天记录", 18, INK, true);
        addText(importCard, "没有 Root 或自动读取失败时，可从电脑端小站「导出 Android 导入文件」后在这里导入；文件会带上来源（微信 / QQ）。", 15, MUTED, false);
        importButton = button(importCard, "导入聊天记录", true, this::openFile);
        status = addText(page, "", 14, MUTED, false);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);

        readerPanel = column();
        page.addView(readerPanel);
        readerPanel.setVisibility(View.GONE);
        LinearLayout filters = card(readerPanel);
        addText(filters, "分析日期 · 北京时间", 16, INK, true);
        startButton = button(filters, "开始日期", false, () -> chooseDate(true));
        endButton = button(filters, "结束日期", false, () -> chooseDate(false));
        results = column();
        readerPanel.addView(results);

        saveButton = button(readerPanel, "保存报告", true, this::chooseSaveLocation);
        viewButton = button(page, "查看刚保存的报告", false, this::viewSaved);
        if (state != null) {
            pendingReport = state.getString("pendingReport");
            lastSavedReport = state.getString("lastSavedReport");
        }
        String remembered = getPreferences(MODE_PRIVATE).getString("activeSource", "");
        worker.execute(() -> {
            Map<String, Conversation> loaded = restoreSources();
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                sources.putAll(loaded);
                paintSources();
                if (loaded.containsKey(remembered)) showConversation(loaded.get(remembered));
            });
        });
        updateControls();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("pendingReport", pendingReport);
        state.putString("lastSavedReport", lastSavedReport);
    }

    @Override protected void onDestroy() {
        closeQuietly(pendingAuto);
        pendingAuto = null;
        worker.shutdown();
        super.onDestroy();
    }

    private int dp(int pixels) {
        return Math.round(pixels * getResources().getDisplayMetrics().density);
    }

    private LinearLayout column() {
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        return column;
    }

    private LinearLayout card(LinearLayout parent) {
        LinearLayout panel = column();
        GradientDrawable background = new GradientDrawable();
        background.setColor(Color.rgb(255, 254, 250));
        background.setCornerRadius(dp(15));
        background.setStroke(dp(1), Color.rgb(218, 224, 215));
        panel.setBackground(background);
        panel.setPadding(dp(14), dp(12), dp(14), dp(12));
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(-1, -2);
        layout.topMargin = dp(12);
        parent.addView(panel, layout);
        return panel;
    }

    private TextView addText(LinearLayout parent, String text, int size, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(color);
        view.setLineSpacing(dp(3), 1);
        if (bold) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(-1, -2);
        layout.bottomMargin = dp(5);
        parent.addView(view, layout);
        return view;
    }

    private Button button(LinearLayout parent, String text, boolean primary, Runnable action) {
        Button button = new Button(this);
        button.setText(text);
        button.setAllCaps(false);
        button.setTextColor(primary ? Color.WHITE : ACCENT);
        button.setBackgroundTintList(ColorStateList.valueOf(primary ? ACCENT : Color.rgb(232, 239, 232)));
        button.setMinimumHeight(dp(48));
        button.setOnClickListener(view -> action.run());
        parent.addView(button, new LinearLayout.LayoutParams(-1, -2));
        return button;
    }

    private Button sourceButton(LinearLayout row, Runnable action) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setMinimumHeight(dp(44));
        button.setOnClickListener(view -> action.run());
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(0, -2, 1);
        layout.setMargins(dp(3), dp(2), dp(3), dp(2));
        row.addView(button, layout);
        return button;
    }

    private void paintSources() {
        paintSource(wechatButton, "wechat", "微信");
        paintSource(qqButton, "qq", "QQ");
        paintSource(demoButton, "demo", "演示");
    }

    private void paintSource(Button button, String key, String label) {
        if (button == null) return;
        Conversation value = sources.get(key);
        String text = label;
        if (value != null) text = label + " · " + (value.contact.isEmpty() ? "已导入" : value.contact);
        button.setText(text);
        boolean selected = key.equals(activeSource);
        boolean available = value != null || "demo".equals(key);
        button.setEnabled(!busy);
        button.setBackgroundTintList(ColorStateList.valueOf(
            selected ? ACCENT : available ? Color.rgb(232, 239, 232) : Color.rgb(228, 231, 226)));
        button.setTextColor(selected ? Color.WHITE : available ? ACCENT : MUTED);
    }

    private void selectSource(String key) {
        if (busy) return;
        Conversation value = sources.get(key);
        if (value == null && "demo".equals(key)) value = Conversation.demo();
        if (value == null) {
            String label = Conversation.sourceLabel(key);
            status.setText("尚未读取" + label + "记录。可在「本机自动读取」点「自动读取" + label
                + "」（需要 Root），或从电脑端小站「导出 Android 导入文件」后在下方导入。");
            return;
        }
        showConversation(value);
        getPreferences(MODE_PRIVATE).edit().putString("activeSource", key).apply();
    }

    private File sourceFile(String key) {
        return new File(getFilesDir(), "source-" + key + ".json");
    }

    private Map<String, Conversation> restoreSources() {
        Map<String, Conversation> loaded = new HashMap<>();
        for (String key : new String[]{"wechat", "qq", "demo"}) {
            File file = sourceFile(key);
            if (!file.isFile()) continue;
            try (FileInputStream input = new FileInputStream(file)) {
                Conversation value = TimingFile.read(input);
                if (key.equals(value.source)) loaded.put(key, value);
            } catch (IOException | IllegalArgumentException ignored) {
                // A damaged cache is dropped; the original import file can be picked again.
            }
        }
        return loaded;
    }

    private void persistSource(Conversation value) {
        try (OutputStream output = new FileOutputStream(sourceFile(value.source))) {
            TimingFile.write(value, output);
        } catch (IOException | SecurityException ignored) {
            // The record still works for this session even if the cache cannot be written.
        }
    }

    private void autoRead(String key) {
        if (busy) return;
        final String label = Conversation.sourceLabel(key);
        busy = true;
        status.setText("正在通过 Root 读取" + label + "数据库…首次可能需要在 Root 管理器中允许授权。");
        updateControls();
        worker.execute(() -> {
            LocalChatSource source = null;
            try {
                source = "wechat".equals(key) ? new WeChatLocalSource(MainActivity.this)
                    : new QQLocalSource(MainActivity.this);
                List<LocalContact> contacts = source.contacts();
                if (contacts.isEmpty()) throw new LocalDbException("没有找到有聊天记录的联系人。");
                LocalChatSource ready = source;
                runOnUiThread(() -> {
                    if (isDestroyed()) {
                        closeQuietly(ready);
                        return;
                    }
                    busy = false;
                    updateControls();
                    status.setText("已读取" + label + " · 共 " + contacts.size() + " 位联系人，选择要分析的人。");
                    showContactPicker(ready, key, contacts);
                });
            } catch (LocalDbException error) {
                closeQuietly(source);
                showImportError(label + "自动读取失败：" + error.getMessage());
            } catch (RuntimeException error) {
                closeQuietly(source);
                showImportError(label + "自动读取失败：" + error.getClass().getSimpleName());
            }
        });
    }

    private void showContactPicker(LocalChatSource source, String key, List<LocalContact> contacts) {
        pendingAuto = source;
        String[] items = new String[contacts.size()];
        for (int index = 0; index < contacts.size(); index++) {
            LocalContact item = contacts.get(index);
            items[index] = item.label + " · " + item.messages + " 条消息";
        }
        AlertDialog dialog = new AlertDialog.Builder(this)
            .setTitle(Conversation.sourceLabel(key) + " · 选择联系人")
            .setItems(items, (picker, which) -> {
                pendingAuto = null;
                loadLocalMessages(source, key, contacts.get(which));
            })
            .setNegativeButton("取消", null)
            .create();
        dialog.setOnDismissListener(ignored -> {
            if (pendingAuto == source) {
                pendingAuto = null;
                closeQuietly(source);
                if (!busy) status.setText("已取消自动读取。");
            }
        });
        dialog.show();
    }

    private void loadLocalMessages(LocalChatSource source, String key, LocalContact contact) {
        final String label = Conversation.sourceLabel(key);
        busy = true;
        status.setText("正在读取 " + contact.label + " 的" + label + "记录…");
        updateControls();
        worker.execute(() -> {
            try {
                List<long[]> rows = source.messages(contact);
                if (rows == null || rows.isEmpty()) {
                    throw new LocalDbException("该联系人在本机没有可分析的消息。");
                }
                List<Conversation.Message> messages = new ArrayList<>();
                for (long[] row : rows) {
                    if (row == null || row.length < 2) continue;
                    messages.add(new Conversation.Message(row[0], (int) row[1]));
                }
                if (messages.isEmpty()) throw new LocalDbException("该联系人在本机没有可分析的消息。");
                Conversation value = new Conversation(contact.label, messages, key);
                persistSource(value);
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    sources.put(key, value);
                    getPreferences(MODE_PRIVATE).edit().putString("activeSource", key).apply();
                    showConversation(value);
                });
            } catch (LocalDbException | IllegalArgumentException error) {
                showImportError(label + "自动读取失败：" + error.getMessage());
            } catch (RuntimeException error) {
                showImportError(label + "自动读取失败：" + error.getClass().getSimpleName());
            } finally {
                closeQuietly(source);
            }
        });
    }

    private static void closeQuietly(LocalChatSource source) {
        if (source == null) return;
        try {
            source.close();
        } catch (RuntimeException ignored) {
            // Cache cleanup is best-effort; never crash the UI for it.
        }
    }

    private void paintAutoButtons() {
        paintAutoButton(autoWechatButton, "自动读取微信");
        paintAutoButton(autoQQButton, "自动读取QQ");
    }

    private void paintAutoButton(Button button, String text) {
        if (button == null) return;
        button.setText(text);
        button.setEnabled(!busy);
        button.setBackgroundTintList(ColorStateList.valueOf(
            busy ? Color.rgb(228, 231, 226) : Color.rgb(232, 239, 232)));
        button.setTextColor(busy ? MUTED : ACCENT);
    }

    private void updateControls() {
        importButton.setEnabled(!busy);
        startButton.setEnabled(!busy);
        endButton.setEnabled(!busy);
        saveButton.setEnabled(!busy && summary != null && pendingReport == null);
        viewButton.setVisibility(lastSavedReport == null ? View.GONE : View.VISIBLE);
        paintAutoButtons();
        paintSources();
    }

    private void openFile() {
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.setType("*/*");
        picker.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/json", "text/plain", "application/octet-stream"});
        try {
            startActivityForResult(picker, OPEN_FILE);
        } catch (ActivityNotFoundException error) {
            status.setText("系统文件选择器不可用。");
        }
    }

    private void importFile(Uri uri) {
        busy = true;
        status.setText("正在读取所选文件…");
        updateControls();
        worker.execute(() -> {
            try {
                Conversation imported = TimingFile.read(getContentResolver().openInputStream(uri));
                persistSource(imported);
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    sources.put(imported.source, imported);
                    getPreferences(MODE_PRIVATE).edit().putString("activeSource", imported.source).apply();
                    showConversation(imported);
                });
            } catch (IllegalArgumentException error) {
                showImportError("导入失败：" + error.getMessage());
            } catch (IOException | IllegalStateException | SecurityException error) {
                showImportError("无法读取此文件。请选择聊天记录小站导出的 Android 导入文件。");
            }
        });
    }

    private void showImportError(String error) {
        runOnUiThread(() -> {
            if (isDestroyed()) return;
            busy = false;
            status.setText(error);
            updateControls();
        });
    }

    private void showConversation(Conversation value) {
        conversation = value;
        activeSource = value.source;
        start = value.firstDay();
        end = value.lastDay();
        readerPanel.setVisibility(View.VISIBLE);
        paintSources();
        analyse();
    }

    private void chooseDate(boolean first) {
        LocalDate selected = first ? start : end;
        if (selected == null) return;
        DatePickerDialog dialog = new DatePickerDialog(this, (picker, y, m, d) -> {
            LocalDate date = LocalDate.of(y, m + 1, d);
            if ((first && date.isAfter(end)) || (!first && date.isBefore(start))) {
                status.setText("开始日期不能晚于结束日期。");
                return;
            }
            if (first) start = date;
            else end = date;
            analyse();
        }, selected.getYear(), selected.getMonthValue() - 1, selected.getDayOfMonth());
        dialog.show();
    }

    private void analyse() {
        busy = true;
        summary = null;
        results.removeAllViews();
        startButton.setText("开始日期 · " + start);
        endButton.setText("结束日期 · " + end);
        String origin = Conversation.sourceLabel(conversation == null ? "wechat" : conversation.source);
        status.setText("正在分析… · " + origin);
        updateControls();
        Conversation active = conversation;
        LocalDate since = start, until = end;
        worker.execute(() -> {
            try {
                Conversation.Summary answer = active.summarise(since, until);
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    summary = answer;
                    busy = false;
                    status.setText("分析完成 · " + Conversation.sourceLabel(active.source));
                    renderSummary(answer);
                    updateControls();
                });
            } catch (IllegalArgumentException error) {
                showImportError(error.getMessage());
            }
        });
    }

    private void renderSummary(Conversation.Summary answer) {
        LinearLayout header = card(results);
        addText(header, "这段聊天的两个发现", 21, INK, true);
        addText(header, answer.scope(), 14, MUTED, false);
        finding("谁更主动", answer.opening, answer.openingBasis);
        finding("谁接话更及时", answer.reply, answer.replyBasis);
        addText(results, "有聊天记录的日期共 " + answer.activeDays + " 天。结论依据消息时间。", 14, MUTED, false);
    }

    private void finding(String name, String title, String basis) {
        LinearLayout panel = card(results);
        addText(panel, name, 14, ACCENT, false);
        addText(panel, title, 21, INK, true);
        TextView evidence = new TextView(this);
        evidence.setText(basis);
        evidence.setTextSize(14);
        evidence.setTextColor(MUTED);
        evidence.setVisibility(View.GONE);
        Button toggle = button(panel, "查看依据", false, () -> {
            boolean visible = evidence.getVisibility() == View.VISIBLE;
            evidence.setVisibility(visible ? View.GONE : View.VISIBLE);
        });
        toggle.setAccessibilityDelegate(new View.AccessibilityDelegate() {
            @Override public void onInitializeAccessibilityNodeInfo(View host, android.view.accessibility.AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(host, info);
                info.setContentDescription(name + " · " + toggle.getText());
            }
        });
        panel.addView(evidence);
    }

    private void chooseSaveLocation() {
        if (summary == null) return;
        pendingReport = summary.html();
        updateControls();
        Intent picker = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.setType("text/html");
        picker.putExtra(Intent.EXTRA_TITLE, "ChatJournal-" + summary.end + ".html");
        try {
            startActivityForResult(picker, SAVE_REPORT);
        } catch (ActivityNotFoundException error) {
            pendingReport = null;
            status.setText("系统保存窗口不可用。");
            updateControls();
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (request == OPEN_FILE && uri != null) importFile(uri);
        if (request != SAVE_REPORT) return;
        String html = pendingReport;
        pendingReport = null;
        if (uri == null || html == null) {
            status.setText(uri == null ? "已取消保存。" : "报告已失效，请重新分析并保存。");
            updateControls();
            return;
        }
        busy = true;
        status.setText("正在写入报告…");
        updateControls();
        worker.execute(() -> writeReport(uri, html));
    }

    private void writeReport(Uri uri, String html) {
        try (OutputStream output = getContentResolver().openOutputStream(uri, "wt")) {
            if (output == null) throw new IOException("无法写入所选目录。");
            output.write(html.getBytes(StandardCharsets.UTF_8));
        } catch (IOException | SecurityException error) {
            runOnUiThread(() -> finishSave("保存失败，请重新选择可写入的文件夹。", null));
            return;
        }
        runOnUiThread(() -> finishSave("报告已保存到所选位置。", html));
    }

    private void finishSave(String message, String html) {
        if (isDestroyed()) return;
        if (html != null) lastSavedReport = html;
        busy = false;
        status.setText(message);
        updateControls();
    }

    private void viewSaved() {
        if (lastSavedReport == null) return;
        WebView preview = new WebView(this);
        preview.getSettings().setBlockNetworkLoads(true);
        preview.getSettings().setAllowFileAccess(false);
        preview.getSettings().setAllowContentAccess(false);
        preview.loadDataWithBaseURL(null, lastSavedReport, "text/html", "UTF-8", null);
        new AlertDialog.Builder(this).setTitle("刚保存的报告").setView(preview)
            .setPositiveButton("关闭", null).setOnDismissListener(dialog -> preview.destroy()).show();
    }
}
