package com.wekingchen.pandoraota;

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
