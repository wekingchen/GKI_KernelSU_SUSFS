package com.wekingchen.pandoraota;

import android.graphics.Rect;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.widget.ListView;
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry;
import androidx.test.runner.lifecycle.Stage;
import java.io.*;
import java.util.function.BooleanSupplier;
import android.widget.ImageView;
import android.os.SystemClock;
import android.text.Layout;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ScrollView;
import android.widget.TextView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class ResponsiveBackupTest {
    @Test public void bothBackupLayoutsRemainReadableAndReachable() throws Exception {
        try (ActivityScenario<BackupActivity> scenario = ActivityScenario.launch(BackupActivity.class)) {
            boolean[] ready = {false};
            long deadline = SystemClock.uptimeMillis() + 10000;
            do {
                scenario.onActivity(a -> ready[0] = field(a, "primary", Button.class).isEnabled());
                if (!ready[0]) SystemClock.sleep(100);
            } while (!ready[0] && SystemClock.uptimeMillis() < deadline);
            assertTrue("Backup initialization did not finish", ready[0]);
            for (boolean ace : new boolean[]{false, true}) {
                String current = ace ? "PJX110_16.0.0.1301(CN01)" : "OS4.0.6.0.XBLCNXM";
                String target = ace ? "PJX110_16.0.0.1401(CN01)_EXAMPLE_LONG_VERSION" : "OS4.0.8.0.XBLCNXM";
                scenario.onActivity(a -> {
                    // Render both presentations only; never request Root or change device authorization.
                    a.buildContent(ace);
                    field(a, "version", EditText.class).setText(target);
                });
                settle();
                scenario.onActivity(a -> {
                    checkPage(a);
                    assertHomeHeader(a, ace);
                    EditText input = field(a, "version", EditText.class);
                    assertEquals(target, input.getText().toString());
                    assertTrue("Version input must permit wrapping", input.getMaxLines() > 1);
                    assertTouch(a, input);
                    assertTouch(a, field(a, "installed", TextView.class));
                    if (ace) assertEquals("Root 授权：尚未检查", field(a, "aceRootState", TextView.class).getText().toString());
                    capture(a, ace, "form");
                    Button action = field(a, "primary", Button.class);
                    action.requestRectangleOnScreen(new Rect(0, 0, action.getWidth(), action.getHeight()), true);
                });
                settle();
                scenario.onActivity(a -> assertFullyVisible(field(a, "primary", Button.class)));
                if (ace) {
                    scenario.onActivity(a -> field(a, "scroll", ScrollView.class).fullScroll(View.FOCUS_DOWN));
                    settle();
                    scenario.onActivity(a -> {
                        Button root = field(a, "aceRoot", Button.class);
                        Button history = field(a, "aceHistory", Button.class);
                        assertTouch(a, root);
                        assertTouch(a, history);
                        assertFullyVisible(root);
                        assertFullyVisible(history);
                        capture(a, true, "actions");
                    });
                }
                scenario.onActivity(a -> {
                    try {
                        a.showReview(current, target, PreRebootBackup.resolveSlots("A", "B"));
                        field(a, "scroll", ScrollView.class).scrollTo(0, 0);
                    } catch (Exception e) {
                        throw new AssertionError(e);
                    }
                });
                settle();
                scenario.onActivity(a -> {
                    checkPage(a);
                    assertHomeHeader(a, ace);
                    assertTrue(field(a, "slots", TextView.class).getText().toString().contains(target));
                    capture(a, ace, "review");
                });
            }
        }
    }

    @Test public void onePlusHistoryRetainsRealBackNavigation() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        File folder = BackupEmulatorTest.backupFixture(context, "OS4.0.6.0.XBLCNXM", "OS4.0.8.0.XBLCNXM");
        File other = BackupEmulatorTest.backupFixture(context, "OS4.0.5.0.XBLCNXM", "OS4.0.6.0.XBLCNXM");
        File exported = File.createTempFile("history-navigation-", ".zip", context.getCacheDir());
        try (ActivityScenario<BackupActivity> scenario = ActivityScenario.launch(BackupActivity.class)) {
            BackupActivity[] home = {null};
            scenario.onActivity(a -> home[0] = a);
            awaitMain("Home initialization", () -> field(home[0], "primary", Button.class).isEnabled());
            // OnePlus presentation only; the emulator's own local store remains unchanged.
            // Crucially, do not mutate ActivityScenario's launch Intent.
            onMain(() -> home[0].buildContent(true));
            settle();
            onMain(() -> assertHomeHeader(home[0], true));
            PreRebootBackup.Record item = PreRebootBackup.find(context, folder.getName());
            assertNotNull(item);
            assertThrows(IOException.class, () -> PreRebootBackup.deleteExported(context, folder.getName()));

            BackupActivity first = openHistory(home[0], folder.getName());
            onMain(() -> {
                assertEquals(View.GONE, field(first, "deleteBackup", View.class).getVisibility());
                assertEquals("导出镜像和校验清单", field(first, "primary", Button.class).getText().toString());
                Button back = field(first, "headerBack", Button.class);
                assertTrue(back.isEnabled());
                assertTrue(back.performClick());
                assertTrue(first.isFinishing());
            });
            awaitHome(home[0], first);

            // Exercise actual export/readback on the fixture; no partition access or SAF provider spoofing.
            String sha = PreRebootBackup.export(item, new FileOutputStream(exported));
            try (InputStream truncated = new ByteArrayInputStream(new byte[]{1, 2, 3})) {
                assertThrows(IOException.class, () -> PreRebootBackup.confirmExport(context, item, truncated, sha));
            }
            assertFalse(PreRebootBackup.wasExported(context, item));
            try (InputStream zip = new FileInputStream(exported)) {
                PreRebootBackup.confirmExport(context, item, zip, sha);
            }
            BackupActivity second = openHistory(home[0], folder.getName());
            onMain(() -> {
                assertEquals("再次导出 ZIP", field(second, "primary", Button.class).getText().toString());
                Button delete = field(second, "deleteBackup", Button.class);
                assertEquals(View.VISIBLE, delete.getVisibility());
                assertTrue(delete.performClick());
                AlertDialog dialog = field(second, "deleteDialog", AlertDialog.class);
                assertNotNull(dialog);
                assertTrue(dialog.getButton(AlertDialog.BUTTON_NEGATIVE).performClick());
            });
            awaitMain("Delete cancel dialog closes", () -> field(second, "deleteDialog", AlertDialog.class) == null);
            assertTrue("Cancel must preserve the local backup", folder.isDirectory());
            onMain(() -> {
                assertTrue(field(second, "deleteBackup", Button.class).performClick());
                AlertDialog dialog = field(second, "deleteDialog", AlertDialog.class);
                assertNotNull(dialog);
                assertTrue(dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick());
            });
            awaitHome(home[0], second);
            assertFalse("Confirmed delete must remove only the selected local record", folder.exists());
            assertNull(PreRebootBackup.find(context, folder.getName()));
            assertTrue("Other OTA backups must remain", other.isDirectory());
            try (InputStream zip = new FileInputStream(exported)) {
                PreRebootBackup.verifyExport(zip, sha);
            }
            onMain(() -> assertTrue(field(home[0], "aceHistory", Button.class).performClick()));
            awaitMain("Refreshed history dialog", () -> field(home[0], "historyDialog", AlertDialog.class) != null);
            onMain(() -> {
                AlertDialog dialog = field(home[0], "historyDialog", AlertDialog.class);
                ListView list = dialog.getListView();
                assertNotNull(list);
                assertEquals(-1, historyPosition(list, folder.getName()));
                assertTrue(historyPosition(list, other.getName()) >= 0);
                dialog.dismiss();
            });
        } finally {
            BackupEmulatorTest.removeFixture(context, folder);
            BackupEmulatorTest.removeFixture(context, other);
            exported.delete();
        }
    }

    private static BackupActivity openHistory(BackupActivity home, String name) {
        onMain(() -> assertTrue(field(home, "aceHistory", Button.class).performClick()));
        awaitMain("History dialog loads", () -> field(home, "historyDialog", AlertDialog.class) != null);
        onMain(() -> {
            ListView list = field(home, "historyDialog", AlertDialog.class).getListView();
            assertNotNull(list);
            int position = historyPosition(list, name);
            assertTrue("Fixture must be listed", position >= 0);
            assertTrue("History item must launch its detail",
                    list.performItemClick(list.getChildAt(position - list.getFirstVisiblePosition()),
                            position, list.getAdapter().getItemId(position)));
        });
        BackupActivity[] child = {null};
        awaitMain("Actual history detail activity is resumed and loaded", () -> {
            for (Activity a : ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED)) {
                if (a instanceof BackupActivity && a != home
                        && name.equals(a.getIntent().getStringExtra(BackupActivity.OPEN_BACKUP))) {
                    BackupActivity detail = (BackupActivity) a;
                    if (field(detail, "saved", View.class).getVisibility() == View.VISIBLE
                            && field(detail, "primary", Button.class).isEnabled()) {
                        child[0] = detail;
                        return true;
                    }
                }
            }
            return false;
        });
        // Test the device-specific header without altering the launched record/Intent/lifecycle.
        onMain(() -> child[0].renderHeader(true));
        settle();
        onMain(() -> {
            Button back = field(child[0], "headerBack", Button.class);
            assertNotNull(back);
            assertEquals("返回历史备份", back.getContentDescription().toString());
            assertEquals("备份详情", field(child[0], "pageTitle", TextView.class).getText().toString());
            assertNull(field(child[0], "headerBrand", ImageView.class));
            assertFullyVisible(back);
            assertTouch(child[0], back);
            assertTextFits(field(child[0], "pageTitle", TextView.class));
        });
        return child[0];
    }

    private static int historyPosition(ListView list, String name) {
        for (int i = 0; i < list.getAdapter().getCount(); i++)
            if (String.valueOf(list.getAdapter().getItem(i)).contains(name)) return i;
        return -1;
    }

    private static void awaitHome(BackupActivity home, BackupActivity child) {
        awaitMain("Detail destroyed and original home resumed", () -> child.isDestroyed()
                && ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).contains(home)
                && field(home, "aceHistory", Button.class).isEnabled());
        onMain(() -> assertHomeHeader(home, true));
    }

    private static void onMain(Runnable action) {
        InstrumentationRegistry.getInstrumentation().runOnMainSync(action);
    }

    private static void awaitMain(String description, BooleanSupplier condition) {
        long deadline = SystemClock.uptimeMillis() + 15000;
        boolean[] ready = {false};
        do {
            onMain(() -> ready[0] = condition.getAsBoolean());
            if (!ready[0]) SystemClock.sleep(100);
        } while (!ready[0] && SystemClock.uptimeMillis() < deadline);
        assertTrue(description, ready[0]);
    }

    private static void assertHomeHeader(BackupActivity a, boolean ace) {
        TextView title = field(a, "pageTitle", TextView.class);
        Button back = field(a, "headerBack", Button.class);
        ImageView brand = field(a, "headerBrand", ImageView.class);
        if (ace) {
            assertEquals("OTA 助手", title.getText().toString());
            assertNull("OnePlus home must not have a redundant back button", back);
            assertNotNull(brand);
            assertFullyVisible(brand);
            checkTree((View) title.getParent().getParent());
        } else {
            assertEquals("重启前备份", title.getText().toString());
            assertNotNull(back);
            assertNull(brand);
            assertFullyVisible(back);
            assertTouch(a, back);
        }
    }

    private static void settle() {
        InstrumentationRegistry.getInstrumentation().waitForIdleSync();
        SystemClock.sleep(300);
    }

    private static void checkPage(BackupActivity a) {
        TextView title = field(a, "pageTitle", TextView.class);
        Button primary = field(a, "primary", Button.class);
        assertTouch(a, primary);
        assertFullyVisible(title);
        assertTextFits(title);
        ViewGroup body = (ViewGroup) field(a, "scroll", ScrollView.class).getChildAt(0);
        checkTree(body);
    }

    private static void checkTree(View view) {
        if (view.getVisibility() != View.VISIBLE) return;
        if (view instanceof TextView && !(view instanceof EditText)) assertTextFits((TextView) view);
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                View child = group.getChildAt(i);
                if (child.getVisibility() != View.VISIBLE) continue;
                assertTrue("Child crosses horizontal bounds: " + child.getClass().getSimpleName(),
                        child.getLeft() >= 0 && child.getRight() <= group.getWidth() + 1);
                checkTree(child);
            }
        }
    }

    private static void assertTextFits(TextView view) {
        if (view.getText().length() == 0) return;
        Layout layout = view.getLayout();
        assertNotNull("No text layout: " + view.getText(), layout);
        for (int i = 0; i < layout.getLineCount(); i++) {
            assertEquals("Ellipsized text: " + view.getText(), 0, layout.getEllipsisCount(i));
            assertTrue("Text wider than available width: " + view.getText(),
                    layout.getLineMax(i) <= layout.getWidth() + 2);
        }
        assertTrue("Text clipped vertically: " + view.getText(),
                layout.getHeight() <= view.getHeight() - view.getCompoundPaddingTop() - view.getCompoundPaddingBottom() + 2);
    }

    private static void assertFullyVisible(View view) {
        Rect visible = new Rect();
        assertTrue("View must be visible: " + view.getClass().getSimpleName(), view.getGlobalVisibleRect(visible));
        assertTrue("View partially clipped", visible.height() >= view.getHeight() - 2 && visible.width() >= view.getWidth() - 2);
    }

    private static void assertTouch(BackupActivity a, View view) {
        assertTrue("Touch height below 48dp", view.getHeight() >= OtaUi.dp(a, OtaUi.TOUCH));
        assertTrue("Touch width below 48dp", view.getWidth() >= OtaUi.dp(a, OtaUi.TOUCH));
    }

    private static void capture(BackupActivity a, boolean ace, String page) {
        android.content.res.Configuration c = a.getResources().getConfiguration();
        String profile = InstrumentationRegistry.getArguments().getString("layoutProfile", "default");
        String name = "responsive-" + profile + "-" + (ace ? "pjx110" : "pandora") + "-" + c.screenWidthDp
                + "dp-font" + Math.round(c.fontScale * 100) + "-" + page + ".png";
        try { EmulatorPreview.capture(a, name); }
        catch (Exception e) { throw new AssertionError(e); }
    }

    private static <T> T field(BackupActivity a, String name, Class<T> type) {
        try {
            java.lang.reflect.Field f = BackupActivity.class.getDeclaredField(name);
            f.setAccessible(true);
            return type.cast(f.get(a));
        } catch (ReflectiveOperationException e) { throw new AssertionError(e); }
    }
}
