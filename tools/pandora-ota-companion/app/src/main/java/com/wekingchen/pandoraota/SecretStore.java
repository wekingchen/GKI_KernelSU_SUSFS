package com.wekingchen.pandoraota;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import org.json.JSONObject;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;
import java.util.Comparator;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Scoped GitHub PAT stored with Android Keystore; upload receipts tracked per archive. */
final class SecretStore {
    private static final String ALIAS = "pandora_ota_github_token_v1";
    private final SharedPreferences prefs;
    private final Context context;

    SecretStore(Context ctx) {
        context = ctx.getApplicationContext();
        prefs = context.getSharedPreferences("private_config", Context.MODE_PRIVATE);
    }

    String repo() {
        return prefs.getString("repo", "wekingchen/GKI_KernelSU_SUSFS");
    }

    void saveRepo(String repo) {
        prefs.edit().putString("repo", repo).apply();
    }

    boolean hasToken() {
        return prefs.contains("token_ciphertext") && prefs.contains("token_iv");
    }

    void saveToken(String token) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] encrypted = cipher.doFinal(token.getBytes(StandardCharsets.UTF_8));
        prefs.edit()
                .putString("token_iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP))
                .putString("token_ciphertext", Base64.encodeToString(encrypted, Base64.NO_WRAP))
                .apply();
    }

    String loadToken() throws Exception {
        String iv = prefs.getString("token_iv", null);
        String ciphertext = prefs.getString("token_ciphertext", null);
        if (iv == null || ciphertext == null) return null;
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(),
                new GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)));
        return new String(cipher.doFinal(
                Base64.decode(ciphertext, Base64.NO_WRAP)), StandardCharsets.UTF_8);
    }

    void clearToken() {
        prefs.edit().remove("token_iv").remove("token_ciphertext").apply();
    }

    String acknowledgedBuild() {
        return prefs.getString("acknowledged_build", "");
    }

    void acknowledgeBuild(String identity) {
        if (identity == null || identity.isEmpty()) return;
        if (!prefs.edit().putString("acknowledged_build", identity).commit())
            throw new IllegalStateException("无法保存系统版本提醒状态");
    }

    String lastArchive() {
        return prefs.getString("last_archive", "");
    }

    void saveArchive(String path) {
        // Select new capture, but keep receipts for earlier archives.
        prefs.edit().putString("last_archive", path).apply();
    }

    static final class OtaTask {
        final String build, slot, revision, backup, archive;
        final boolean waitingForReboot;

        OtaTask(String build, String slot, String revision, String backup, String archive, boolean waitingForReboot) {
            this.build = build;
            this.slot = slot;
            this.revision = revision;
            this.backup = backup;
            this.archive = archive;
            this.waitingForReboot = waitingForReboot;
        }

        boolean matches(String liveBuild, String liveSlot) {
            return build.equals(liveBuild) && slot.equals(liveSlot);
        }

        OtaTask withArchive(String path) {
            return new OtaTask(build, slot, revision, backup, path, false);
        }
    }

    OtaTask otaTask() {
        try {
            JSONObject value = new JSONObject(prefs.getString("ota_task", ""));
            return new OtaTask(value.getString("build"), value.getString("slot"), value.getString("revision"),
                    value.getString("backup"), value.getString("archive"), value.getBoolean("waiting_for_reboot"));
        } catch (Exception ignored) {
            return null;
        }
    }

    void saveOtaTask(OtaTask task) throws Exception {
        JSONObject value = new JSONObject();
        value.put("build", task.build);
        value.put("slot", task.slot);
        value.put("revision", task.revision);
        value.put("backup", task.backup);
        value.put("archive", task.archive);
        value.put("waiting_for_reboot", task.waitingForReboot);
        if (!prefs.edit().putString("ota_task", value.toString()).commit())
            throw new IllegalStateException("无法保存本次 OTA 进度");
    }

    void clearOtaTask() {
        prefs.edit().remove("ota_task").apply();
    }

    File[] archives() {
        File base = new File(context.getExternalFilesDir(null), "captures");
        File[] files = base.listFiles(f ->
                f.isFile() && f.getName().matches("pandora-os4-capture-\\d{8}-\\d{6}(?:-\\d{3})?\\.zip"));
        if (files == null) return new File[0];
        Arrays.sort(files, Comparator.comparingLong(File::lastModified).reversed());
        return files;
    }

    private JSONObject receipts() {
        try {
            return new JSONObject(prefs.getString("upload_receipts", "{}"));
        } catch (Exception ignored) {
            return new JSONObject();
        }
    }

    synchronized void confirmedUpload(String path, long bytes, GitHubUploader.Result result) throws Exception {
        JSONObject all = receipts();
        JSONObject info = new JSONObject();
        info.put("bytes", bytes);
        info.put("repo", repo());
        info.put("sha256", result.sha256);
        info.put("release", result.releaseUrl);
        info.put("release_id", result.releaseId);
        info.put("asset_id", result.assetId);
        info.put("dispatched", result.dispatched);
        info.put("intake", "PENDING");
        all.put(path, info);
        if (!prefs.edit().putString("upload_receipts", all.toString()).commit())
            throw new IllegalStateException("本机上传回执保存失败，请暂勿删除 ZIP");
    }

    boolean isUploaded(FileInfo file) {
        if (file == null) return false;
        JSONObject entry = receipts().optJSONObject(file.path);
        return entry != null && file.size > 0
                && repo().equals(entry.optString("repo", ""))
                && entry.optLong("bytes", -1) == file.size
                && !entry.optString("sha256", "").isEmpty();
    }

    String uploadedSha256(FileInfo file) {
        if (!isUploaded(file)) return "";
        JSONObject entry = receipts().optJSONObject(file.path);
        return entry == null ? "" : entry.optString("sha256", "");
    }

    static final class FileInfo {
        final String path;
        final long size;
        FileInfo(String path, long size) {
            this.path = path;
            this.size = size;
        }
    }

    private JSONObject selectedReceipt() {
        return receipt(lastArchive());
    }

    private JSONObject receipt(String path) {
        JSONObject info = receipts().optJSONObject(path);
        return info != null && repo().equals(info.optString("repo")) ? info : null;
    }

    String lastReleaseUrl() {
        JSONObject info = selectedReceipt();
        return info == null ? "" : info.optString("release", "");
    }

    long lastReleaseId() { return releaseId(lastArchive()); }

    long releaseId(String path) {
        JSONObject info = receipt(path);
        return info == null ? 0 : info.optLong("release_id", 0);
    }

    long lastAssetId() { return assetId(lastArchive()); }

    long assetId(String path) {
        JSONObject info = receipt(path);
        return info == null ? 0 : info.optLong("asset_id", 0);
    }

    void markDispatchSucceeded() throws Exception { markDispatchSucceeded(lastArchive()); }

    synchronized void markDispatchSucceeded(String path) throws Exception {
        JSONObject all = receipts();
        JSONObject info = all.optJSONObject(path);
        if (info == null || !repo().equals(info.optString("repo"))) {
            throw new IllegalStateException("找不到当前采集包的 GitHub 回执");
        }
        info.put("dispatched", true);
        all.put(path, info);
        if (!prefs.edit().putString("upload_receipts", all.toString()).commit()) {
            throw new IllegalStateException("无法保存 GitHub 工作流通知状态");
        }
    }

    String intakeState() { return intakeState(lastArchive()); }

    String intakeState(String path) {
        JSONObject info = receipt(path);
        return info == null ? "PENDING" : info.optString("intake", "PENDING");
    }

    boolean intakeAccepted() {
        String state = intakeState();
        return "ACCEPTED".equals(state) || "ALREADY_CURRENT".equals(state);
    }

    void recordIntake(String state) throws Exception { recordIntake(lastArchive(), state); }

    synchronized void recordIntake(String path, String state) throws Exception {
        if (!("PENDING".equals(state) || "ACCEPTED".equals(state)
                || "ALREADY_CURRENT".equals(state) || "REJECTED".equals(state)
                || "REVIEW_REQUIRED".equals(state))) {
            throw new IllegalArgumentException("未知 OTA 接收状态");
        }
        JSONObject all = receipts();
        JSONObject info = all.optJSONObject(path);
        if (info == null || !repo().equals(info.optString("repo", ""))) {
            throw new SecurityException("无法找到当前 ZIP 对应的服务器上传回执");
        }
        info.put("intake", state);
        all.put(path, info);
        if (!prefs.edit().putString("upload_receipts", all.toString()).commit())
            throw new IllegalStateException("无法保存 OTA 后端接收状态");
    }

    boolean dispatched() { return dispatched(lastArchive()); }

    boolean dispatched(String path) {
        JSONObject info = receipt(path);
        return info != null && info.optBoolean("dispatched", false);
    }

    synchronized void forgetArchive() {
        String removed = lastArchive();
        JSONObject all = receipts();
        all.remove(removed);
        File[] remaining = archives();
        SharedPreferences.Editor edit = prefs.edit()
                .putString("upload_receipts", all.toString());
        if (remaining.length == 0) edit.remove("last_archive");
        else edit.putString("last_archive", remaining[0].getAbsolutePath());
        edit.apply();
    }

    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        SecretKey existing = (SecretKey) store.getKey(ALIAS, null);
        if (existing != null) return existing;
        KeyGenerator generator = KeyGenerator.getInstance(
                KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        KeyGenParameterSpec spec = new KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).build();
        generator.init(spec);
        return generator.generateKey();
    }
}
