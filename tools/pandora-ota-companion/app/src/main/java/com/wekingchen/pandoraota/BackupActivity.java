package com.wekingchen.pandoraota;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.DocumentsContract;
import android.view.WindowInsets;
import android.widget.*;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class BackupActivity extends Activity {
    private static final int EXPORT = 201;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private EditText version;
    private CheckBox installed;
    private TextView status, saved;
    private Button start, export;
    private ProgressBar progress;
    private PreRebootBackup.Record record;
    private boolean busy;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(20), dp(12), dp(20), dp(24));
        page.setBackgroundColor(Color.rgb(247, 249, 253));
        scroll.addView(page);
        setContentView(scroll);
        if (Build.VERSION.SDK_INT >= 35) scroll.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
            scroll.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });

        Button back = new Button(this);
        back.setText("返回工作台");
        back.setOnClickListener(v -> onBackPressed());
        page.addView(back);
        addText(page, "重启前备份", 23);
        addText(page, "在小米更新器显示「立即重启」后打开此页。准备把目标槽的 boot、init_boot、vendor_boot、dtbo 保存到本机。", 15);
        version = new EditText(this);
        version.setSingleLine(true);
        version.setHint("目标系统版本，如 OS4.0.8.0.XBLCNXM");
        version.setId(101);
        page.addView(version);
        installed = new CheckBox(this);
        installed.setText("更新器已显示等待重启，手机仍在旧系统，目标槽的镜像还未修补。");
        installed.setId(102);
        page.addView(installed);
        start = new Button(this);
        start.setText("检查版本和槽位");
        page.addView(start);
        start.setOnClickListener(v -> inspect());

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(4);
        page.addView(progress);
        status = addText(page, "请先确认 OTA 已安装完成。", 14);
        saved = addText(page, "正在读取最近的本地备份…", 14);
        export = new Button(this);
        export.setText("导出原始镜像和校验清单");
        page.addView(export);
        export.setOnClickListener(v -> startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType("application/zip")
                .putExtra(Intent.EXTRA_TITLE, record.exportName()), EXPORT));
        run("正在检查本地备份…", () -> {
            PreRebootBackup.Record recent = PreRebootBackup.latest(this);
            runOnUiThread(() -> showRecord(recent));
            return "请确认更新器显示「立即重启」，然后检查槽位。";
        });
    }

    private void inspect() {
        if (!installed.isChecked()) {
            status.setText("请先回到小米更新器确认安装已完成、等待重启。");
            return;
        }
        String target = version.getText().toString();
        run("正在核对版本、Root 和槽位…", () -> {
            String source = RootCollector.currentOsVersion();
            String build = PreRebootBackup.targetBuild(target, source);
            PreRebootBackup.Slots slots = PreRebootBackup.inspectSlots();
            runOnUiThread(() -> confirm(source, build, slots));
            return "请核对更新器上的版本和下面的槽位信息。";
        });
    }

    private void confirm(String source, String build, PreRebootBackup.Slots slots) {
        if (isFinishing() || isDestroyed()) return;
        String slotSource = slots.verified ? "已读到下次启动槽。" :
                "设备未报告下次启动槽，目标槽按另一槽推断。请再次核对更新器确已等待重启。";
        new AlertDialog.Builder(this).setTitle("核对本次 OTA")
                .setMessage("当前系统 " + source + " · 运行槽 " + slots.running
                        + "\n目标系统 " + build + " · 目标槽 " + slots.target + "\n\n" + slotSource)
                .setNegativeButton("返回核对", null)
                .setPositiveButton("开始只读备份", (dialog, which) -> {
                    progress.setProgress(0);
                    run("正在备份，请保持手机在当前系统…", () -> {
                        PreRebootBackup.Record result = PreRebootBackup.save(this, source, build, slots,
                                (completed, detail) -> runOnUiThread(() -> {
                                    progress.setProgress(completed);
                                    status.setText(detail);
                                }));
                        runOnUiThread(() -> showRecord(result));
                        return "4/4 已校验。先导出备份，再用 init_boot.img 的副本继续处理。";
                    });
                }).show();
    }

    private void showRecord(PreRebootBackup.Record item) {
        record = item;
        saved.setText(item == null ? "暂无本地备份" : "最近备份 · " + item.build
                + " · 目标槽 " + item.target + "\n保存位置：助手本地备份\n" + item.exportName());
        export.setEnabled(!busy && item != null);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != EXPORT || result != RESULT_OK || data == null || data.getData() == null) return;
        Uri destination = data.getData();
        run("正在导出四个镜像…", () -> {
            // Reload and verify the committed index after returning from the document picker.
            PreRebootBackup.Record current = PreRebootBackup.latest(this);
            if (current == null) throw new IOException("找不到可导出的本地备份。");
            try {
                OutputStream output = getContentResolver().openOutputStream(destination, "w");
                if (output == null) throw new IOException("无法打开导出位置。");
                String sha = PreRebootBackup.export(current, output);
                try (InputStream input = getContentResolver().openInputStream(destination)) {
                    if (input == null) throw new IOException("无法回读导出文件进行校验。");
                    PreRebootBackup.verifyExport(input, sha);
                }
                PreRebootBackup.markExported(this, current);
            } catch (Exception e) {
                try { DocumentsContract.deleteDocument(getContentResolver(), destination); }
                catch (Exception cleanup) { e.addSuppressed(cleanup); }
                throw e;
            }
            return "已导出并回读校验 4/4。请在电脑保留原件，修补时使用副本。";
        });
    }

    private interface Operation { String run() throws Exception; }

    private void run(String label, Operation operation) {
        if (busy) return;
        busy = true;
        start.setEnabled(false);
        export.setEnabled(false);
        version.setEnabled(false);
        installed.setEnabled(false);
        status.setText(label);
        worker.execute(() -> {
            String outcome;
            try { outcome = operation.run(); }
            catch (Exception e) { outcome = "操作未完成：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()); }
            String message = outcome;
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                busy = false;
                status.setText(message);
                start.setEnabled(true);
                export.setEnabled(record != null);
                version.setEnabled(true);
                installed.setEnabled(true);
            });
        });
    }

    private TextView addText(LinearLayout parent, String value, int size) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(Color.rgb(24, 34, 53));
        view.setPadding(0, dp(8), 0, dp(8));
        parent.addView(view);
        return view;
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    @Override public void onBackPressed() { if (!busy) super.onBackPressed(); }
    @Override protected void onDestroy() { worker.shutdown(); super.onDestroy(); }
}
