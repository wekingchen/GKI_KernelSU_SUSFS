package com.wekingchen.pandoraota;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/** Backend receipt parsing never treats upload/dispatch alone as accepted OTA input. */
@RunWith(AndroidJUnit4.class)
public class IntakeReceiptEmulatorTest {
    private static final String SHA = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    private JSONObject draft(String body) throws Exception {
        JSONObject release = new JSONObject();
        release.put("draft", true);
        release.put("tag_name", "pandora-ota-capture-1730000000000");
        release.put("body", body);
        return release;
    }

    @Test
    public void currentTaskResumesIndependentlyOfRecordSelection() throws Exception {
        android.content.Context context = androidx.test.core.app.ApplicationProvider.getApplicationContext();
        SecretStore store = new SecretStore(context);
        String original = store.lastArchive();
        SecretStore.OtaTask priorTask = store.otaTask();
        String build = "OS4.0.8.0.XBLCNXM";
        try {
            store.saveOtaTask(new SecretStore.OtaTask(build, "B", "", "original-B", "", true));
            store.saveArchive("/history/older.zip");
            SecretStore restored = new SecretStore(context);
            SecretStore.OtaTask task = restored.otaTask();
            assertTrue(task.waitingForReboot);
            assertEquals("original-B", task.backup);
            assertFalse(task.matches(build, "A"));
            assertTrue(task.matches(build, "B"));

            restored.saveOtaTask(task.withArchive("/current/capture-B.zip"));
            restored.saveArchive("/history/another.zip");
            SecretStore.OtaTask resumed = new SecretStore(context).otaTask();
            assertEquals("/current/capture-B.zip", resumed.archive);
            assertEquals("original-B", resumed.backup);
            assertFalse(resumed.waitingForReboot);
        } finally {
            if (priorTask == null) store.clearOtaTask();
            else store.saveOtaTask(priorTask);
            store.saveArchive(original);
        }
    }

    @Test
    public void noServerReportIsPending() throws Exception {
        assertEquals("PENDING", GitHubUploader.parseIntakeReceipt(
                draft("Unverified read-only mobile snapshot"), 567, SHA));
    }

    @Test
    public void acceptedServerReportRequiresMatchingAssetAndHash() throws Exception {
        String body = "MOBILE_OTA_INTAKE=ACCEPTED\n"
                + "MOBILE_ASSET_ID=567\nMOBILE_SOURCE_SHA256=" + SHA + "\n";
        assertEquals("ACCEPTED", GitHubUploader.parseIntakeReceipt(draft(body), 567, SHA));
        try {
            GitHubUploader.parseIntakeReceipt(draft(body), 568, SHA);
            fail("mismatched asset cannot be accepted");
        } catch (SecurityException expected) { }
        try {
            GitHubUploader.parseIntakeReceipt(draft(body), 567,
                    "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
            fail("mismatched source SHA cannot be accepted");
        } catch (SecurityException expected) { }
    }

    @Test
    public void rejectedIsNotSilentlyTreatedAsSuccessful() throws Exception {
        String body = "MOBILE_OTA_INTAKE=REJECTED\n"
                + "MOBILE_ASSET_ID=567\nMOBILE_SOURCE_SHA256=" + SHA + "\n";
        assertEquals("REJECTED", GitHubUploader.parseIntakeReceipt(draft(body), 567, SHA));
    }

    @Test
    public void d02ReviewReceiptRequiresExactSourceIdentity() throws Exception {
        String body = "MOBILE_OTA_INTAKE=REVIEW_REQUIRED\n"
                + "MOBILE_ASSET_ID=567\nMOBILE_SOURCE_SHA256=" + SHA + "\n";
        assertEquals("REVIEW_REQUIRED", GitHubUploader.parseIntakeReceipt(draft(body), 567, SHA));
        try {
            GitHubUploader.parseIntakeReceipt(draft(body), 568, SHA);
            fail("different asset must not be classified as review");
        } catch (SecurityException expected) { }
    }

    @Test
    public void neverTrustNonDraftAsIntakeReceipt() throws Exception {
        JSONObject release = draft("MOBILE_OTA_INTAKE=ACCEPTED\n"
                + "MOBILE_ASSET_ID=567\nMOBILE_SOURCE_SHA256=" + SHA + "\n");
        release.put("draft", false);
        try {
            GitHubUploader.parseIntakeReceipt(release, 567, SHA);
            fail("non-draft must not be trusted");
        } catch (SecurityException expected) { }
    }
}
