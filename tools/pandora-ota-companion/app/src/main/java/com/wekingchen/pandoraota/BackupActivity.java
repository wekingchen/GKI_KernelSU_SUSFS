package com.wekingchen.pandoraota;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.DocumentsContract;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class BackupActivity extends Activity {
    static final String START_TASK = "start_ota_task";
    static final String OPEN_BACKUP = "open_ota_backup";
    private static final int EXPORT = 201, HISTORY = 202;
    private static final int BG = Color.rgb(247, 249, 253), INK = Color.rgb(24, 34, 53);
    private static final int MUTED = OtaUi.MUTED, BLUE = Color.rgb(35, 105, 230);
    private static final int LIGHT_BLUE = Color.rgb(233, 241, 255), WARNING = Color.rgb(173, 86, 45);

    private enum Step { FORM, REVIEW, SAVED }

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private LinearLayout form, review, saved, header;
    private AlertDialog historyDialog, deleteDialog;
    private TextView pageTitle, aceRootState;
    private Button headerBack;
    private ImageView headerBrand;
    private ScrollView scroll;
    private EditText version;
    private CheckBox installed;
    private TextView slots, summary, status, secondary;
    private Button primary, deleteBackup, aceHistory, aceRoot;
    private ProgressBar progress;
    private PreRebootBackup.Record record;
    private Step step = Step.FORM;
    private boolean busy, transferring;
    private final boolean ace = PreRebootBackup.isAce3Pro();
    private String runningBuild, targetBuild, exportName;
    private PreRebootBackup.Slots confirmedSlots;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        exportName = state == null ? null : state.getString("export_name");
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN
                | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);

        buildContent(ace);
        if (exportName == null) loadRecent();
    }

    // Presentation is separate from the immutable real-device authorization profile.
    // Instrumentation can exercise both layouts without granting a different device access.
    void buildContent(boolean acePresentation) {
        LinearLayout shell = column();
        boolean aceHome = acePresentation && !getIntent().hasExtra(OPEN_BACKUP);
        if (aceHome) {
            shell.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                    new int[]{Color.rgb(251, 253, 255), Color.rgb(244, 248, 255), Color.rgb(251, 253, 255)}));
        } else shell.setBackgroundColor(BG);
        setContentView(shell);
        if (Build.VERSION.SDK_INT >= 35) shell.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            int ime = insets.getInsets(WindowInsets.Type.ime()).bottom;
            shell.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, ime));
            return insets;
        });

        header = new LinearLayout(this);
        shell.addView(header, new LinearLayout.LayoutParams(-1, -2));
        renderHeader(acePresentation);

        scroll = new ScrollView(this);
        scroll.setClipToPadding(false);
        scroll.setFillViewport(true);
        shell.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout body = column();
        body.setPadding(dp(OtaUi.PAGE_INSET), dp(aceHome ? 2 : 8), dp(OtaUi.PAGE_INSET), dp(aceHome ? 36 : 30));
        scroll.addView(body);

        aceRootState = null;
        if (acePresentation) {
            LinearLayout identity = card(body, "一加 Ace 3 Pro");
            identity.addView(text("PJX110 · 本地备份模式", 13, MUTED, false), space(6));
            identity.addView(text("当前系统：" + PreRebootBackup.runningBuild(), 13, INK, false), space(10));
            identity.addView(text("当前运行槽：" + RootCollector.currentSlotLabel(), 13, INK, false), space(4));
            aceRootState = text("Root 授权：尚未检查", 13, MUTED, true);
            identity.addView(aceRootState, space(8));
        }
        form = card(body, "确认 OTA 已安装");
        form.addView(text(acePresentation ? "ColorOS 安装完成后，先备份，再修补另一槽。仅在本机保存，不上传、不刷写。" : "小米更新器显示「立即重启」后，先在这里备份。", 13, MUTED, false), space(8));
        form.addView(text(acePresentation ? "目标版本备注（选填）" : "更新页上的目标系统版本", 13, INK, true), space(16));
        version = new EditText(this);
        version.setSingleLine(false);
        version.setHorizontallyScrolling(false);
        version.setMaxLines(4);
        version.setMinHeight(dp(OtaUi.TOUCH));
        version.setId(101);
        version.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        version.setTextSize(14);
        version.setTextColor(INK);
        version.setHint(acePresentation ? "可留空，例如 16.0.5" : "例如 OS4.0.8.0.XBLCNXM");
        version.setHintTextColor(MUTED);
        version.setPadding(dp(13), dp(11), dp(13), dp(11));
        version.setBackground(round(LIGHT_BLUE, 12));
        form.addView(version, space(7));
        if (acePresentation) form.addView(text("当前版本自动读取；新版本无法确认时，按目标槽和备份时间归档。", 12, MUTED, false), space(6));
        installed = new CheckBox(this);
        installed.setId(102);
        installed.setText(acePresentation ? "OTA 已安装完成、未重启，且尚未用 APatch 修补目标槽" : "更新器已显示「立即重启」，目标槽镜像还未修补");
        installed.setTextSize(14);
        installed.setMinHeight(dp(OtaUi.TOUCH));
        installed.setPadding(dp(2), dp(6), dp(2), dp(6));
        installed.setTextColor(INK);
        installed.setButtonTintList(ColorStateList.valueOf(BLUE));
        form.addView(installed, space(12));

        review = card(body, "核对运行槽和目标槽");
        slots = text("", 14, INK, false);
        review.addView(slots, space(12));
        review.addView(text("将保存以下四个镜像", 13, MUTED, false), space(12));
        for (String partition : new String[]{"boot", "init_boot", "vendor_boot", "dtbo"}) {
            TextView item = text(partition + ".img", 13, INK, false);
            review.addView(item, space(4));
        }

        saved = card(body, "四个镜像已校验");
        summary = text("", 14, INK, false);
        saved.addView(summary, space(12));

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(4);
        progress.setProgressTintList(ColorStateList.valueOf(BLUE));
        progress.setProgressBackgroundTintList(ColorStateList.valueOf(LIGHT_BLUE));
        LinearLayout.LayoutParams bar = space(14);
        bar.height = dp(5);
        body.addView(progress, bar);
        status = text("", 13, MUTED, false);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        body.addView(status, space(10));
        primary = button("检查版本和槽位", true);
        body.addView(primary, space(14));
        primary.setOnClickListener(v -> performNextStep());
        secondary = text("", 13, BLUE, true);
        secondary.setGravity(Gravity.CENTER);
        OtaUi.textAction(secondary, BLUE);
        secondary.setGravity(Gravity.CENTER);
        body.addView(secondary, space(3));
        secondary.setOnClickListener(v -> {
            showStep(step == Step.FORM ? Step.SAVED : Step.FORM);
            setStatus("", false);
        });
        deleteBackup = button("删除本地备份", false);
        deleteBackup.setTextColor(OtaUi.actionText(WARNING));
        body.addView(deleteBackup, space(8));
        aceHistory = null;
        aceRoot = null;
        if (acePresentation && !getIntent().hasExtra(OPEN_BACKUP)) {
            aceHistory = button("历史备份", false);
            body.addView(aceHistory, space(8));
            aceHistory.setOnClickListener(v -> showAceHistory());
            aceRoot = button("检查 Root 授权", false);
            body.addView(aceRoot, space(8));
            aceRoot.setOnClickListener(v -> run("正在检查 APatch Root 授权…", false, () -> {
                checkAceRoot();
                return "Root 授权正常。请在 OTA 安装完成后再备份。";
            }));
        }
        deleteBackup.setOnClickListener(v -> confirmDeleteBackup());
        showStep(Step.FORM);
        shell.requestApplyInsets();
    }

    // Presentation-only: permits UI tests to exercise the OnePlus header on the
    // emulator without changing the device identity, record store or launch Intent.
    void renderHeader(boolean acePresentation) {
        LinearLayout top = header;
        top.removeAllViews();
        boolean aceHome = acePresentation && !getIntent().hasExtra(OPEN_BACKUP);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(dp(aceHome ? OtaUi.PAGE_INSET : 12), dp(aceHome ? 7 : 8), dp(OtaUi.PAGE_INSET), dp(aceHome ? 7 : 8));
        top.setMinimumHeight(0);
        headerBack = null;
        headerBrand = null;
        if (aceHome) {
            // Same visual language as MainActivity's workbench, with no false navigation.
            top.setMinimumHeight(dp(58));
            headerBrand = new ImageView(this);
            headerBrand.setImageResource(R.drawable.ic_pandora_ota);
            headerBrand.setScaleType(ImageView.ScaleType.FIT_CENTER);
            headerBrand.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            top.addView(headerBrand, new LinearLayout.LayoutParams(dp(34), dp(34)));
            LinearLayout brandCopy = column();
            LinearLayout.LayoutParams brandParams = new LinearLayout.LayoutParams(0, -2, 1);
            brandParams.leftMargin = dp(10);
            top.addView(brandCopy, brandParams);
            pageTitle = text("OTA 助手", 19, INK, true);
            brandCopy.addView(pageTitle, new LinearLayout.LayoutParams(-1, -2));
            brandCopy.addView(text("重启前备份", 12, MUTED, false), new LinearLayout.LayoutParams(-1, -2));
        } else {
            headerBack = button("返回", false);
            headerBack.setContentDescription(acePresentation ? "返回历史备份" : "返回工作台");
            top.addView(headerBack, new LinearLayout.LayoutParams(-2, -2));
            headerBack.setOnClickListener(v -> { if (!busy) finish(); });
            pageTitle = text(acePresentation ? "备份详情" : "重启前备份", 20, INK, true);
            pageTitle.setPadding(dp(12), 0, 0, 0);
            top.addView(pageTitle, new LinearLayout.LayoutParams(0, -2, 1));
        }

    }

    private void checkAceRoot() throws Exception {
        try {
            RootCollector.checkRoot();
            runOnUiThread(() -> setAceRootState("Root 授权：已通过", Color.rgb(27, 112, 77)));
        } catch (RootCollector.RootAccessException e) {
            runOnUiThread(() -> setAceRootState("Root 授权：未通过", WARNING));
            throw e;
        }
    }

    private void setAceRootState(String value, int color) {
        if (isDestroyed() || aceRootState == null) return;
        aceRootState.setText(value);
        aceRootState.setTextColor(color);
    }

    private void showAceHistory() {
        if (busy) return;
        run("正在读取历史备份…", false, () -> {
            java.util.List<PreRebootBackup.Record> records = PreRebootBackup.list(this);
            String[] labels = new String[records.size()];
            for (int i = 0; i < labels.length; i++) {
                PreRebootBackup.Record item = records.get(i);
                labels[i] = PreRebootBackup.aceTargetLabel(item.build) + " · 槽 " + item.target + "\n" + item.exportName();
            }
            runOnUiThread(() -> {
                if (isDestroyed() || isFinishing()) return;
                AlertDialog.Builder dialog = new AlertDialog.Builder(this).setTitle("历史备份");
                if (labels.length == 0) dialog.setMessage("暂无备份。");
                else dialog.setItems(labels, (d, index) -> startActivityForResult(new Intent(this, BackupActivity.class)
                        .putExtra(OPEN_BACKUP, records.get(index).directory.getName()), HISTORY));
                historyDialog = dialog.setNegativeButton("关闭", null).create();
                historyDialog.setOnDismissListener(d -> historyDialog = null);
                historyDialog.show();
            });
            return "";
        });
    }

    private void loadRecent() {
        run("正在读取最近的备份…", false, () -> {
            String requested = getIntent().getStringExtra(OPEN_BACKUP);
            if (requested == null && getIntent().getBooleanExtra(START_TASK, false)) {
                SecretStore.OtaTask task = new SecretStore(this).otaTask();
                if (task == null || task.backup.isEmpty()) return "";
                requested = task.backup;
            }
            boolean explicit = requested != null;
            PreRebootBackup.Record recent = requested == null
                    ? PreRebootBackup.latest(this) : PreRebootBackup.find(this, requested);
            String current = PreRebootBackup.runningBuild();
            String slot = RootCollector.currentSlotLabel();
            boolean beforeRestart = recent != null && current.equals(recent.runningBuild)
                    && ("A".equals(slot) || "B".equals(slot)) && !slot.equals(recent.target);
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                record = recent;
                if (recent != null && (beforeRestart || explicit)) showStep(Step.SAVED);
                else if (step == Step.SAVED) showStep(Step.FORM);
            });
            return recent == null && explicit ? "这份备份已不可读取。" : "";
        });
    }

    private void confirmDeleteBackup() {
        PreRebootBackup.Record selected = record;
        if (busy || selected == null) return;
        deleteDialog = new AlertDialog.Builder(this).setTitle("删除 App 内的备份？")
                .setMessage((ace ? PreRebootBackup.aceTargetLabel(selected.build) : selected.build) + " · 目标槽 " + selected.target
                        + "\n" + selected.exportName()
                        + "\n\n请确认仍保有导出的 ZIP。删除后，文件管理器中的导出 ZIP 会继续保留。")
                .setNegativeButton("保留备份", null)
                .setPositiveButton("删除本地备份", (dialog, which) ->
                        run("正在删除本地备份…", false, () -> {
                            PreRebootBackup.deleteExported(this, selected.directory.getName());
                            runOnUiThread(() -> {
                                if (!isDestroyed()) finish();
                            });
                            return "";
                        })).create();
        deleteDialog.setOnDismissListener(d -> deleteDialog = null);
        deleteDialog.show();
    }

    private void performNextStep() {
        switch (step) {
            case FORM: inspect(); break;
            case REVIEW: save(); break;
            case SAVED: chooseExport(); break;
        }
    }

    private void inspect() {
        String target = version.getText().toString().trim();
        if (!ace && target.isEmpty()) {
            setStatus("请填写更新页上的目标系统版本。", true);
            version.requestFocus();
            return;
        }
        if (!installed.isChecked()) {
            setStatus("请先确认更新已经安装完成，手机还没有重启。", true);
            return;
        }
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(version.getWindowToken(), 0);
        run("正在核对版本、Root 和槽位…", false, () -> {
            String source = PreRebootBackup.runningBuild();
            String build = PreRebootBackup.targetBuildForDevice(target, source);
            if (ace) checkAceRoot();
            PreRebootBackup.Slots checked = PreRebootBackup.inspectSlots();
            runOnUiThread(() -> showReview(source, build, checked));
            return "";
        });
    }

    void showReview(String source, String build, PreRebootBackup.Slots checked) {
        if (isFinishing() || isDestroyed()) return;
        runningBuild = source;
        targetBuild = build;
        confirmedSlots = checked;
        slots.setText("当前运行槽 " + checked.running + "\n" + source
                + "\n\n更新目标槽 " + checked.target + (checked.verified ? "" : "（根据运行槽推断）")
                + "\n" + (ace ? PreRebootBackup.aceTargetLabel(build) : build) + (checked.verified ? "" : "\n\n请再核对更新器确实已经显示「立即重启」。"));
        setStatus("", false);
        showStep(Step.REVIEW);
    }

    private void save() {
        String source = runningBuild;
        String target = targetBuild;
        PreRebootBackup.Slots checked = confirmedSlots;
        progress.setProgress(0);
        run("开始只读备份，请保持手机在当前系统…", true, () -> {
            PreRebootBackup.Record result = PreRebootBackup.save(this, source, target, checked,
                    (completed, detail) -> runOnUiThread(() -> {
                        if (isDestroyed()) return;
                        progress.setProgress(completed);
                        setStatus(detail, false);
                    }));
            if (!ace && getIntent().getBooleanExtra(START_TASK, false)) {
                new SecretStore(this).saveOtaTask(new SecretStore.OtaTask(
                        result.build, result.target, "", result.directory.getName(), "", true));
            }
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                record = result;
                showStep(Step.SAVED);
            });
            return "";
        });
    }

    private void chooseExport() {
        if (record == null) return;
        exportName = record.exportName();
        startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType("application/zip")
                .putExtra(Intent.EXTRA_TITLE, exportName), EXPORT);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == HISTORY && ace) { loadRecent(); return; }
        if (request != EXPORT) return;
        String expectedName = exportName;
        exportName = null;
        if (result != RESULT_OK || data == null || data.getData() == null) {
            if (record == null) loadRecent();
            return;
        }
        Uri destination = data.getData();
        progress.setIndeterminate(true);
        run("正在导出并回读校验…", true, () -> {
            PreRebootBackup.Record current;
            try {
                current = expectedName != null && expectedName.endsWith(".zip")
                        ? PreRebootBackup.find(this, expectedName.substring(0, expectedName.length() - 4)) : null;
                if (current == null || !current.exportName().equals(expectedName))
                    throw new IOException("待导出的备份已变化，请重新选择。");
                OutputStream output = getContentResolver().openOutputStream(destination, "w");
                if (output == null) throw new IOException("无法打开导出位置。");
                String sha = PreRebootBackup.export(current, output);
                try (InputStream input = getContentResolver().openInputStream(destination)) {
                    if (input == null) throw new IOException("无法回读导出文件进行校验。");
                    PreRebootBackup.confirmExport(this, current, input, sha);
                }
            } catch (Exception e) {
                try { DocumentsContract.deleteDocument(getContentResolver(), destination); }
                catch (Exception cleanup) { e.addSuppressed(cleanup); }
                throw e;
            }
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                record = current;
                showStep(Step.SAVED);
            });
            return "导出完成，已回读校验 ZIP。";
        });
    }

    private void showStep(Step next) {
        step = next;
        render();
    }

    private void render() {
        boolean viewOnly = getIntent().hasExtra(OPEN_BACKUP);
        form.setVisibility(step == Step.FORM && !viewOnly ? View.VISIBLE : View.GONE);
        review.setVisibility(step == Step.REVIEW ? View.VISIBLE : View.GONE);
        saved.setVisibility(step == Step.SAVED ? View.VISIBLE : View.GONE);
        progress.setVisibility(transferring ? View.VISIBLE : View.GONE);
        if (headerBack != null) headerBack.setEnabled(!busy);
        if (aceHistory != null) aceHistory.setEnabled(!busy);
        if (aceRoot != null) aceRoot.setEnabled(!busy);
        version.setEnabled(!busy);
        installed.setEnabled(!busy);
        primary.setEnabled(!busy);
        primary.setAlpha(busy ? .5f : 1f);
        primary.setVisibility(!viewOnly || step == Step.SAVED ? View.VISIBLE : View.GONE);
        deleteBackup.setVisibility(View.GONE);
        secondary.setVisibility(!busy && !viewOnly && (step != Step.FORM || record != null)
                ? View.VISIBLE : View.GONE);
        switch (step) {
            case FORM:
                primary.setText("检查版本和槽位");
                secondary.setText("查看最近一次备份");
                break;
            case REVIEW:
                primary.setText("开始只读备份");
                secondary.setText("返回修改");
                break;
            case SAVED:
                if (getIntent().getBooleanExtra(START_TASK, false)) secondary.setVisibility(View.GONE);
                boolean exported = PreRebootBackup.wasExported(this, record);
                boolean currentTask = viewOnly && PreRebootBackup.usedByCurrentTask(this, record);
                if (viewOnly && exported && !currentTask && !busy) deleteBackup.setVisibility(View.VISIBLE);
                summary.setText((ace ? PreRebootBackup.aceTargetLabel(record.build) : record.build) + " · 目标槽 " + record.target + "\n\n" + (viewOnly
                        ? ((exported ? "曾导出并校验过 ZIP。" : "四个镜像已保存在助手。")
                            + (currentTask ? "\n当前任务正在使用这份备份。" : ""))
                        : exported
                        ? (ace ? "ZIP 已导出并校验。请保留原件；如需保留 Root，现在才使用 APatch 修补另一槽，再重启。" : "ZIP 已导出并校验。继续处理 init_boot 时，请使用副本。重启后回到工作台。")
                        : "四个镜像已保存到助手。导出后请保留原件和 SHA-256 清单。"));
                primary.setText(exported ? "再次导出 ZIP" : "导出镜像和校验清单");
                secondary.setText("开始新的备份");
                break;
        }
    }

    private interface Operation { String run() throws Exception; }

    private void run(String label, boolean transfer, Operation operation) {
        if (busy) return;
        busy = true;
        transferring = transfer;
        if (transfer) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setStatus(label, false);
        render();
        worker.execute(() -> {
            String outcome;
            boolean failed;
            try {
                outcome = operation.run();
                failed = false;
            } catch (Exception e) {
                if (ace && e instanceof RootCollector.RootAccessException)
                    runOnUiThread(() -> setAceRootState("Root 授权：未通过", WARNING));
                outcome = e.getMessage() == null ? "操作未完成，请重试。" : e.getMessage();
                failed = true;
            }
            String message = outcome;
            boolean error = failed;
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                busy = false;
                transferring = false;
                progress.setIndeterminate(false);
                getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                setStatus(message, error);
                render();
            });
        });
    }

    private void setStatus(String value, boolean error) {
        status.setText(value);
        status.setTextColor(error ? WARNING : MUTED);
        status.setVisibility(value.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private LinearLayout card(LinearLayout parent, String title) {
        LinearLayout view = column();
        view.setPadding(dp(18), dp(17), dp(18), dp(18));
        view.setBackground(round(Color.WHITE, OtaUi.CARD_RADIUS));
        view.setElevation(dp(1));
        parent.addView(view, space(10));
        view.addView(text(title, 17, INK, true));
        return view;
    }

    private LinearLayout column() {
        LinearLayout view = new LinearLayout(this);
        view.setOrientation(LinearLayout.VERTICAL);
        return view;
    }

    private TextView text(String value, int size, int color, boolean strong) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        view.setLineSpacing(dp(3), 1);
        if (strong) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private Button button(String title, boolean primary) {
        return OtaUi.button(this, title, primary);
    }

    private GradientDrawable round(int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radius));
        return shape;
    }

    private LinearLayout.LayoutParams space(int top) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(top);
        return lp;
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putString("export_name", exportName);
    }

    @Override public void onBackPressed() {
        if (!busy) {
            if (step == Step.REVIEW) {
                showStep(Step.FORM);
                setStatus("", false);
            } else super.onBackPressed();
        }
    }

    @Override protected void onDestroy() { worker.shutdown(); super.onDestroy(); }
}
