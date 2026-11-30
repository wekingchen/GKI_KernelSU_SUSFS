package com.wekingchen.pandoraota;

import android.app.Activity;
import android.content.ContentValues;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.provider.MediaStore;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.InputStream;
import java.io.OutputStream;
import static org.junit.Assert.*;

final class EmulatorPreview {
    private EmulatorPreview() {}

    static void capture(Activity activity, String name) throws Exception {
        Bitmap screenshot = InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
        assertNotNull("Screenshot unavailable", screenshot);
        int width = screenshot.getWidth();
        int height = screenshot.getHeight();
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
        // PNG size depends on the rendered colors and compression, not validity.
        // Decode the actual published file and reject empty/uniform captures.
        try (InputStream input = activity.getContentResolver().openInputStream(target)) {
            assertNotNull("Cannot reopen screenshot " + name, input);
            Bitmap decoded = BitmapFactory.decodeStream(input);
            assertNotNull("Invalid PNG " + name, decoded);
            try {
                validateScreenshot(decoded, width, height, name);
            } finally {
                decoded.recycle();
            }
        }
    }

    static void validateScreenshot(Bitmap decoded, int width, int height, String name) {
        assertEquals("Screenshot width " + name, width, decoded.getWidth());
        assertEquals("Screenshot height " + name, height, decoded.getHeight());
        assertTrue("Screenshot dimensions " + name, width >= 32 && height >= 32);
        // Sample the central 80% so status/navigation bars alone cannot
        // make an otherwise blank page look like a valid UI screenshot.
        int first = decoded.getPixel(width / 10, height / 10);
        boolean varied = false;
        for (int y = 2; y <= 18 && !varied; y++) {
            for (int x = 2; x <= 18; x++) {
                if (decoded.getPixel(width * x / 20, height * y / 20) != first) {
                    varied = true;
                    break;
                }
            }
        }
        assertTrue("Blank screenshot " + name, varied);
    }
}
