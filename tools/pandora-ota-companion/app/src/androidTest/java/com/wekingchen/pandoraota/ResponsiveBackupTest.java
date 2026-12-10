package com.wekingchen.pandoraota;

import android.graphics.Rect;
import android.content.Intent;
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

    @Test public void onePlusHistoryRetainsRealBackNavigation() {
        try (ActivityScenario<BackupActivity> scenario = ActivityScenario.launch(BackupActivity.class)) {
            long deadline = SystemClock.uptimeMillis() + 10000;
            boolean[] ready = {false};
            do {
                scenario.onActivity(a -> ready[0] = field(a, "primary", Button.class).isEnabled());
                if (!ready[0]) SystemClock.sleep(100);
            } while (!ready[0] && SystemClock.uptimeMillis() < deadline);
            assertTrue("Backup initialization did not finish", ready[0]);
            scenario.onActivity(a -> {
                // Presentation-only detail route: no filesystem fixture or Root operation.
                a.setIntent(new Intent(a, BackupActivity.class).putExtra(BackupActivity.OPEN_BACKUP, "preview-only"));
                a.buildContent(true);
            });
            settle();
            scenario.onActivity(a -> {
                Button back = field(a, "headerBack", Button.class);
                assertNotNull(back);
                assertEquals("返回历史备份", back.getContentDescription().toString());
                assertEquals("备份详情", field(a, "pageTitle", TextView.class).getText().toString());
                assertNull(field(a, "headerBrand", ImageView.class));
                assertFullyVisible(back);
                assertTouch(a, back);
                assertTextFits(field(a, "pageTitle", TextView.class));
                assertTrue("Detail back must be enabled after initialization", back.isEnabled());
                assertTrue("Detail back must handle the click", back.performClick());
                // finish() requests termination synchronously; destruction itself is asynchronous.
                assertTrue("Detail back must request activity finish", a.isFinishing());
            });
            long finishDeadline = SystemClock.uptimeMillis() + 10000;
            while (scenario.getState() != androidx.lifecycle.Lifecycle.State.DESTROYED
                    && SystemClock.uptimeMillis() < finishDeadline) {
                InstrumentationRegistry.getInstrumentation().waitForIdleSync();
                SystemClock.sleep(100);
            }
            assertEquals("Detail must actually finish within 10 seconds",
                    androidx.lifecycle.Lifecycle.State.DESTROYED, scenario.getState());
        }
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
