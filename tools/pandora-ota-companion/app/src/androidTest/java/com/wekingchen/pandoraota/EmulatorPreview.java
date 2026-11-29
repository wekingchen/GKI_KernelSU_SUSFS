package com.wekingchen.pandoraota;

import android.app.Activity;
import android.content.ContentValues;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.MediaStore;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.OutputStream;
import static org.junit.Assert.*;

final class EmulatorPreview {
    private EmulatorPreview() {}

    static void capture(Activity activity, String name) throws Exception {
        Bitmap screenshot = InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
        assertNotNull(screenshot);
        ContentValues values = new ContentValues();
        values.put(MediaStore.Images.Media.DISPLAY_NAME, name);
        values.put(MediaStore.Images.Media.MIME_TYPE, "image/png");
        // Public Pictures survives the instrumentation runner's app-data cleanup.
        values.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/PandoraOTATests");
        values.put(MediaStore.Images.Media.IS_PENDING, 1);
        Uri target = activity.getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values);
        assertNotNull(target);
        try (OutputStream output = activity.getContentResolver().openOutputStream(target)) {
            assertNotNull(output);
            assertTrue(screenshot.compress(Bitmap.CompressFormat.PNG, 95, output));
        } finally {
            screenshot.recycle();
        }
        values.clear();
        values.put(MediaStore.Images.Media.IS_PENDING, 0);
        assertEquals(1, activity.getContentResolver().update(target, values, null, null));
        try (ParcelFileDescriptor file = activity.getContentResolver().openFileDescriptor(target, "r")) {
            assertNotNull(file);
            assertTrue(file.getStatSize() > 30000);
        }
    }
}
