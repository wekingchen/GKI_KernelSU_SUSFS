package com.wekingchen.pandoraota;

import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.os.SystemClock;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.*;
import java.util.Arrays;
import org.json.*;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class BackupEmulatorTest {
    @Test public void backupUsesOneActionAndKeepsInferredSlotExplicit() throws Exception {
        try (ActivityScenario<BackupActivity> scenario = ActivityScenario.launch(BackupActivity.class)) {
            long deadline = SystemClock.uptimeMillis() + 10000;
            boolean[] ready = {false};
            while (!ready[0] && SystemClock.uptimeMillis() < deadline) {
                scenario.onActivity(activity -> ready[0] = view(activity, "primary", Button.class).isEnabled());
                if (!ready[0]) SystemClock.sleep(100);
            }
            assertTrue("Backup page did not finish loading", ready[0]);
            scenario.onActivity(activity -> {
                try {
                    Button action = view(activity, "primary", Button.class);
                    View form = view(activity, "form", View.class);
                    View review = view(activity, "review", View.class);
                    View saved = view(activity, "saved", View.class);
                    assertEquals("检查版本和槽位", action.getText().toString());
                    assertEquals(View.VISIBLE, form.getVisibility());
                    assertEquals(View.GONE, review.getVisibility());
                    assertEquals(View.GONE, saved.getVisibility());
                    EmulatorPreview.capture(activity, "backup-form.png");

                    view(activity, "version", EditText.class).setText("OS4.0.8.0.XBLCNXM");
                    action.performClick();
                    assertTrue(view(activity, "status", TextView.class).getText().toString()
                            .contains("确认更新已经安装完成"));

                    // Render a sample check without pretending this emulator has Xiaomi OTA partitions.
                    activity.showReview("OS4.0.6.0.XBLCNXM", "OS4.0.8.0.XBLCNXM",
                            PreRebootBackup.resolveSlots("B", ""));
                    assertEquals("开始只读备份", action.getText().toString());
                    assertEquals(View.GONE, form.getVisibility());
                    assertEquals(View.VISIBLE, review.getVisibility());
                    String slots = view(activity, "slots", TextView.class).getText().toString();
                    assertTrue(slots.contains("当前运行槽 B"));
                    assertTrue(slots.contains("更新目标槽 A（根据运行槽推断）"));
                } catch (Exception error) {
                    throw new AssertionError(error);
                }
            });
            InstrumentationRegistry.getInstrumentation().waitForIdleSync();
            scenario.onActivity(activity -> {
                try {
                    EmulatorPreview.capture(activity, "backup-slots.png");
                    Button action = view(activity, "primary", Button.class);
                    view(activity, "secondary", TextView.class).performClick();
                    assertEquals("检查版本和槽位", action.getText().toString());
                    assertEquals("OS4.0.8.0.XBLCNXM", view(activity, "version", EditText.class).getText().toString());
                } catch (Exception error) {
                    throw new AssertionError(error);
                }
            });
        }
    }

    private static <T> T view(BackupActivity activity, String fieldName, Class<T> type) {
        try {
            java.lang.reflect.Field field = BackupActivity.class.getDeclaredField(fieldName);
            field.setAccessible(true);
            return type.cast(field.get(activity));
        } catch (ReflectiveOperationException error) {
            throw new AssertionError(error);
        }
    }

    @Test public void compressedScreenshotMustBeDecodableAndNonblank() throws Exception {
        Bitmap source = Bitmap.createBitmap(128, 128, Bitmap.Config.ARGB_8888);
        source.eraseColor(Color.WHITE);
        try {
            assertThrows(AssertionError.class,
                    () -> EmulatorPreview.validateScreenshot(source, 128, 128, "blank"));
            for (int y = 32; y < 96; y++) {
                for (int x = 32; x < 96; x++) source.setPixel(x, y, Color.BLUE);
            }
            ByteArrayOutputStream png = new ByteArrayOutputStream();
            assertTrue(source.compress(Bitmap.CompressFormat.PNG, 100, png));
            byte[] bytes = png.toByteArray();
            assertTrue("Fixture must be smaller than retired threshold", bytes.length < 30000);
            Bitmap decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
            assertNotNull(decoded);
            try {
                EmulatorPreview.validateScreenshot(decoded, 128, 128, "small valid PNG");
                assertThrows(AssertionError.class,
                        () -> EmulatorPreview.validateScreenshot(decoded, 129, 128, "wrong dimensions"));
            } finally {
                decoded.recycle();
            }
        } finally {
            source.recycle();
        }
    }

    @Test public void neverTreatRunningSlotAsTheUpdateTarget() throws Exception {
        PreRebootBackup.Slots verified = PreRebootBackup.resolveSlots("B", "A");
        assertEquals("B", verified.running);
        assertEquals("A", verified.target);
        assertTrue(verified.verified);
        PreRebootBackup.Slots inferred = PreRebootBackup.resolveSlots("A", "");
        assertEquals("B", inferred.target);
        assertFalse(inferred.verified);
        assertThrows(IOException.class, () -> PreRebootBackup.resolveSlots("A", "A"));
        assertThrows(IOException.class, () -> PreRebootBackup.resolveSlots("未知", "B"));
    }

    @Test public void ace3ProProfileDoesNotMatchOtherModels() {
        assertTrue(PreRebootBackup.isAce3ProModel("PJX110", "unknown", "unknown"));
        assertTrue(PreRebootBackup.isAce3ProModel("other", "pjx110", "unknown"));
        assertFalse(PreRebootBackup.isAce3ProModel("OnePlus", "unknown", "unknown"));
        assertFalse(PreRebootBackup.isAce3ProModel("Xiaomi 17 Pro", "pandora", "pandora"));
        assertFalse(PreRebootBackup.isAce3ProModel("PJX110-test", "", ""));
    }

    @Test public void colorOsIdentityAndLiveCallbackMatchDeviceEvidence() throws Exception {
        String current = "PJX110_16.0.5.1301(CN01)";
        assertEquals(current, PreRebootBackup.aceRunningBuild(current, "U.1161b4b_1510d9c_1510d9a"));
        assertEquals(current, PreRebootBackup.aceRunningBuild("", current));
        assertEquals("未知版本", PreRebootBackup.aceRunningBuild("16.0.5", "U.1161b4b"));
        assertEquals("16.0.5", PreRebootBackup.aceTargetBuild("16.0.5", current));
        assertEquals("unknown", PreRebootBackup.aceTargetBuild("", current));
        assertEquals("unknown", PreRebootBackup.aceTargetBuild("unknown", current));
        assertEquals("目标版本未获取", PreRebootBackup.aceTargetLabel("unknown"));
        assertTrue(PreRebootBackup.aceTargetLabel("16.0.5").contains("未核实"));
        assertThrows(IllegalArgumentException.class, () -> PreRebootBackup.aceTargetBuild("", "未知版本"));
        assertThrows(IllegalArgumentException.class, () -> PreRebootBackup.aceTargetBuild(current, current));
        assertEquals("CURRENT_OP=UPDATED_NEED_REBOOT", PreRebootBackup.aceFollowStatus("INFO onStatusUpdate(UPDATED_NEED_REBOOT (6), 1)"));
        assertEquals("CURRENT_OP=NOT_READY", PreRebootBackup.aceFollowStatus("INFO onStatusUpdate(IDLE (0), 0)"));
        assertEquals("CURRENT_OP=NOT_READY", PreRebootBackup.aceFollowStatus("[INFO:update_engine_client_android.cc(96)] onStatusUpdate(UPDATE_STATUS_IDLE (0), 0)"));
        assertEquals("CURRENT_OP=UPDATED_NEED_REBOOT", PreRebootBackup.aceFollowStatus("[INFO:update_engine_client_android.cc(96)] onStatusUpdate(UPDATE_STATUS_UPDATED_NEED_REBOOT (6), 1)"));
        assertEquals("CURRENT_OP=NOT_READY", PreRebootBackup.aceFollowStatus("INFO onStatusUpdate(UPDATED_NEED_REBOOT (5), 1)"));
        assertEquals("", PreRebootBackup.aceFollowStatus("ERROR: unknown command line flag 'follow'"));
        assertEquals("CURRENT_OP=NOT_READY", PreRebootBackup.aceFollowStatus("onStatusUpdate(UPDATED_NEED_REBOOT (6), 1)\nonStatusUpdate(IDLE (0), 0)"));
        assertTrue(RootCollector.rootFailure(true, true).contains("APatch"));
        assertTrue(RootCollector.rootFailure(true, false).contains("手动授权"));
        assertTrue(RootCollector.rootHelp(false).contains("KernelSU"));
    }

    @Test public void ace3ProBuildAndSlotChecksFailClosed() throws Exception {
        assertEquals("PJX110_16.0.5.1401(CN01)",
                PreRebootBackup.aceTargetBuild(" PJX110_16.0.5.1401(CN01) ", "PJX110_16.0.5.1301(CN01)"));
        assertThrows(IllegalArgumentException.class,
                () -> PreRebootBackup.aceTargetBuild("../boot", "old"));
        assertThrows(IllegalArgumentException.class,
                () -> PreRebootBackup.aceTargetBuild("same", "same"));
        assertTrue(PreRebootBackup.resolveAceSlots("A", "B", "").verified);
        assertEquals("A", PreRebootBackup.resolveAceSlots("B", "", "CURRENT_OP=UPDATED_NEED_REBOOT").target);
        assertFalse(PreRebootBackup.resolveAceSlots("B", "", "CURRENT_OP=UPDATED_NEED_REBOOT").verified);
        assertThrows(IOException.class, () -> PreRebootBackup.resolveAceSlots("A", "", ""));
        assertThrows(IOException.class, () -> PreRebootBackup.resolveAceSlots("A", "A", "CURRENT_OP=UPDATED_NEED_REBOOT"));
        assertThrows(IOException.class, () -> PreRebootBackup.resolveAceSlots("A", "B", "CURRENT_OP=IDLE"));
        assertThrows(IOException.class, () -> PreRebootBackup.resolveAceSlots("A", "B", "CURRENT_OP=UPDATED_NEED_REBOOT_WRONG"));
        assertThrows(IOException.class, () -> PreRebootBackup.resolveAceSlots("未知", "B", "CURRENT_OP=UPDATED_NEED_REBOOT"));
    }

    @Test public void newBuildAndSoftwareRevisionAreSeparate() {
        String current = "OS4.0.6.0.XBLCNXM";
        assertEquals("OS4.0.8.0.XBLCNXM", PreRebootBackup.targetBuild("4.0.8.0.XBLCNXM", current));
        assertThrows(IllegalArgumentException.class, () -> PreRebootBackup.targetBuild(current, current));
        assertThrows(IllegalArgumentException.class, () -> PreRebootBackup.targetBuild(current + ".D02", current));
    }

    @Test public void exportChecksSourceAndRejectsTruncatedCopy() throws Exception {
        File cache = InstrumentationRegistry.getInstrumentation().getTargetContext().getCacheDir();
        File folder = File.createTempFile("backup-test", ".staging", cache);
        assertTrue(folder.delete() && folder.mkdir());
        try {
            JSONArray images = new JSONArray();
            for (String name : new String[]{"boot_a.img", "init_boot_a.img", "vendor_boot_a.img", "dtbo_a.img"}) {
                File image = new File(folder, name);
                try (FileOutputStream stream = new FileOutputStream(image)) { stream.write(new byte[4096]); }
                images.put(new JSONObject().put("name", name).put("bytes", 4096)
                        .put("sha256", GitHubUploader.sha256(image)));
            }
            for (String name : new String[]{"manifest.json", "SHA256SUMS.txt"})
                assertTrue(new File(folder, name).createNewFile());
            PreRebootBackup.Record record = new PreRebootBackup.Record(
                    folder, "OS4.0.6.0.XBLCNXM", "OS4.0.8.0.XBLCNXM", "A", images);
            ByteArrayOutputStream zip = new ByteArrayOutputStream();
            String hash = PreRebootBackup.export(record, zip);
            byte[] bytes = zip.toByteArray();
            PreRebootBackup.verifyExport(new ByteArrayInputStream(bytes), hash);
            assertThrows(IOException.class, () -> PreRebootBackup.verifyExport(
                    new ByteArrayInputStream(Arrays.copyOf(bytes, bytes.length - 16)), hash));
            try (RandomAccessFile image = new RandomAccessFile(new File(folder, "boot_a.img"), "rw")) {
                image.writeByte(1);
            }
            assertThrows(IOException.class, () -> PreRebootBackup.export(record, new ByteArrayOutputStream()));
        } finally {
            for (File file : folder.listFiles()) file.delete();
            folder.delete();
        }
    }
    @Test public void exportedBackupResumesOnlyOnTheExpectedBuildAndSlot() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        File folder = backupFixture(context, "OS4.0.6.0.XBLCNXM", "OS4.0.8.0.XBLCNXM");
        SecretStore store = new SecretStore(context);
        SecretStore.OtaTask prior = store.otaTask();
        try {
            PreRebootBackup.Record backup = PreRebootBackup.find(context, folder.getName());
            SecretStore.OtaTask task = new SecretStore.OtaTask(
                    backup.build, "A", "", folder.getName(), "", true);
            store.saveOtaTask(task);
            assertEquals(PreRebootBackup.Resume.EXPORT,
                    PreRebootBackup.resume(context, task, backup, backup.runningBuild, "B"));

            ByteArrayOutputStream zip = new ByteArrayOutputStream();
            String sha = PreRebootBackup.export(backup, zip);
            byte[] bytes = zip.toByteArray();
            assertThrows(IOException.class, () -> PreRebootBackup.confirmExport(context, backup,
                    new ByteArrayInputStream(Arrays.copyOf(bytes, bytes.length - 16)), sha));
            assertFalse(PreRebootBackup.wasExported(context, backup));
            PreRebootBackup.confirmExport(context, backup, new ByteArrayInputStream(bytes), sha);

            SecretStore.OtaTask reopened = new SecretStore(context).otaTask();
            assertEquals(folder.getName(), reopened.backup);
            assertEquals(PreRebootBackup.Resume.RESTART,
                    PreRebootBackup.resume(context, reopened, backup, backup.runningBuild, "B"));
            assertEquals(PreRebootBackup.Resume.READY,
                    PreRebootBackup.resume(context, reopened, backup, backup.build, "A"));
            assertEquals(PreRebootBackup.Resume.PAUSED,
                    PreRebootBackup.resume(context, reopened, backup, backup.build, "B"));
            assertEquals(PreRebootBackup.Resume.PAUSED,
                    PreRebootBackup.resume(context, reopened, backup, "OS4.0.9.0.XBLCNXM", "A"));
            assertEquals(PreRebootBackup.Resume.PAUSED,
                    PreRebootBackup.resume(context, reopened, backup, backup.runningBuild, "A"));
        } finally {
            restoreTask(store, prior);
            removeFixture(context, folder);
        }
    }

    @Test public void onlyAnExportedHistoricalBackupCanBeDeleted() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        File history = backupFixture(context, "OS4.0.5.0.XBLCNXM", "OS4.0.6.0.XBLCNXM");
        File current = backupFixture(context, "OS4.0.6.0.XBLCNXM", "OS4.0.8.0.XBLCNXM");
        File export = File.createTempFile("exported-mirrors", ".zip", context.getCacheDir());
        SecretStore store = new SecretStore(context);
        SecretStore.OtaTask prior = store.otaTask();
        try {
            PreRebootBackup.Record historical = PreRebootBackup.find(context, history.getName());
            PreRebootBackup.Record active = PreRebootBackup.find(context, current.getName());
            store.saveOtaTask(new SecretStore.OtaTask(active.build, "A", "", current.getName(), "", true));
            assertThrows(IOException.class, () -> PreRebootBackup.deleteExported(context, history.getName()));
            assertTrue(history.isDirectory());
            String sha = PreRebootBackup.export(historical, new FileOutputStream(export));
            try (FileInputStream exportedZip = new FileInputStream(export)) {
                PreRebootBackup.confirmExport(context, historical, exportedZip, sha);
            }
            ByteArrayOutputStream zip = new ByteArrayOutputStream();
            String activeSha = PreRebootBackup.export(active, zip);
            PreRebootBackup.confirmExport(context, active, new ByteArrayInputStream(zip.toByteArray()), activeSha);
            assertThrows(IOException.class, () -> PreRebootBackup.deleteExported(context, current.getName()));

            assertDeleteVisibility(context, current.getName(), View.GONE);
            assertDeleteVisibility(context, history.getName(), View.VISIBLE);
            PreRebootBackup.deleteExported(context, history.getName());
            assertNull(PreRebootBackup.find(context, history.getName()));
            assertFalse(history.exists());
            assertFalse(PreRebootBackup.wasExported(context, historical));
            assertTrue(current.isDirectory());
            try (FileInputStream remainingZip = new FileInputStream(export)) {
                PreRebootBackup.verifyExport(remainingZip, sha);
            }
        } finally {
            restoreTask(store, prior);
            removeFixture(context, history);
            removeFixture(context, current);
            export.delete();
        }
    }

    private static void assertDeleteVisibility(Context context, String name, int visibility) {
        Intent intent = new Intent(context, BackupActivity.class).putExtra(BackupActivity.OPEN_BACKUP, name);
        try (ActivityScenario<BackupActivity> scenario = ActivityScenario.launch(intent)) {
            long deadline = SystemClock.uptimeMillis() + 10000;
            boolean[] loaded = {false};
            do {
                scenario.onActivity(activity -> {
                    View saved = view(activity, "saved", View.class);
                    Button primary = view(activity, "primary", Button.class);
                    loaded[0] = saved.getVisibility() == View.VISIBLE && primary.isEnabled();
                    if (loaded[0]) assertEquals(visibility, view(activity, "deleteBackup", View.class).getVisibility());
                });
                if (!loaded[0]) SystemClock.sleep(100);
            } while (!loaded[0] && SystemClock.uptimeMillis() < deadline);
            assertTrue("Backup detail did not finish loading", loaded[0]);
        }
    }

    private static File backupFixture(Context context, String source, String target) throws Exception {
        File root = new File(context.getFilesDir(), "pre-reboot-backups");
        assertTrue(root.isDirectory() || root.mkdirs());
        File folder = new File(root, "pandora-original-test-" + java.util.UUID.randomUUID());
        assertTrue(folder.mkdir());
        JSONArray images = new JSONArray();
        for (String name : new String[]{"boot_a.img", "init_boot_a.img", "vendor_boot_a.img", "dtbo_a.img"}) {
            File image = new File(folder, name);
            try (FileOutputStream stream = new FileOutputStream(image)) { stream.write(new byte[4096]); }
            images.put(new JSONObject().put("name", name).put("bytes", 4096)
                    .put("sha256", GitHubUploader.sha256(image)));
        }
        File sums = new File(folder, "SHA256SUMS.txt");
        java.nio.file.Files.write(sums.toPath(), "test checksums".getBytes(java.nio.charset.StandardCharsets.UTF_8));
        JSONObject manifest = new JSONObject().put("schema", "pandora-pre-reboot-v1").put("device", "pandora")
                .put("target_build_user_confirmed", target).put("running_build", source).put("target_slot", "A")
                .put("images", images).put("sha256sums_sha256", GitHubUploader.sha256(sums));
        java.nio.file.Files.write(new File(folder, "manifest.json").toPath(),
                manifest.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
        return folder;
    }

    private static void restoreTask(SecretStore store, SecretStore.OtaTask prior) throws Exception {
        if (prior == null) store.clearOtaTask();
        else store.saveOtaTask(prior);
    }

    private static void removeFixture(Context context, File folder) {
        File[] files = folder.listFiles();
        if (files != null) for (File file : files) file.delete();
        folder.delete();
        context.getSharedPreferences("pre_reboot_backups", Context.MODE_PRIVATE)
                .edit().remove(folder.getName()).apply();
    }

}
