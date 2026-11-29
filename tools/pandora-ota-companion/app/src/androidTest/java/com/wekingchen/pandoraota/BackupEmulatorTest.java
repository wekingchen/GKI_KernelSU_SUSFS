package com.wekingchen.pandoraota;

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
}
