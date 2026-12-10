package com.wekingchen.pandoraota;

import android.content.Context;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.DigestInputStream;
import java.security.DigestOutputStream;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.*;
import org.json.*;

final class PreRebootBackup {
    private static final String[] PARTITIONS = {"boot", "init_boot", "vendor_boot", "dtbo"};
    private static final String[] MAGIC = {"ANDROID!", "ANDROID!", "VNDRBOOT", "\u00d7\u00b7\u00ab\u001e"};
    private static final long MAX_IMAGE = 512L * 1024 * 1024;
    private static final ScheduledExecutorService DEADLINES =
            Executors.newSingleThreadScheduledExecutor(task -> {
                Thread thread = new Thread(task, "backup-root-timeout");
                thread.setDaemon(true);
                return thread;
            });

    interface Progress { void update(int completed, String detail); }

    static final class Slots {
        final String running, target;
        final boolean verified;

        Slots(String running, String target, boolean verified) {
            this.running = running;
            this.target = target;
            this.verified = verified;
        }
    }

    static final class Record {
        final File directory;
        final String runningBuild, build, target;
        final JSONArray images;

        Record(File directory, String runningBuild, String build, String target, JSONArray images) {
            this.directory = directory;
            this.runningBuild = runningBuild;
            this.build = build;
            this.target = target;
            this.images = images;
        }

        String exportName() { return directory.getName() + ".zip"; }
    }

    private PreRebootBackup() {}

    // Exact model allowlist; never enable local backup merely by brand.
    static boolean isAce3ProModel(String model, String device, String product) {
        return "PJX110".equalsIgnoreCase(model) || "PJX110".equalsIgnoreCase(device)
                || "PJX110".equalsIgnoreCase(product);
    }

    static boolean isAce3Pro() {
        return !RootCollector.isPandora() && isAce3ProModel(android.os.Build.MODEL,
                android.os.Build.DEVICE, android.os.Build.PRODUCT);
    }

    private static String deviceId() { return isAce3Pro() ? "PJX110" : "pandora"; }
    private static String prefix() { return isAce3Pro() ? "pjx110-original-" : "pandora-original-"; }
    private static String schema() { return isAce3Pro() ? "pjx110-pre-reboot-v1" : "pandora-pre-reboot-v1"; }

    static String runningBuild() {
        return isAce3Pro() ? aceRunningBuild(RootCollector.readProperty("ro.build.display.id.show"),
                RootCollector.readProperty("ro.build.display.id")) : RootCollector.currentOsVersion();
    }

    static String aceRunningBuild(String show, String display) {
        if (isFullAceBuild(show)) return show;
        if (isFullAceBuild(display)) return display;
        return "未知版本";
    }

    static boolean isFullAceBuild(String value) {
        return value != null && value.matches("PJX110_[0-9]+(?:[.][0-9]+){3}[(][A-Z0-9]+[)]");
    }

    static boolean validAceBuild(String value) {
        return value != null && value.matches("[A-Za-z0-9][A-Za-z0-9._()+-]{0,95}");
    }

    private static final String UNKNOWN_TARGET = "unknown";

    static String aceTargetBuild(String input, String current) {
        String value = input == null ? "" : input.trim();
        if (!isFullAceBuild(current))
            throw new IllegalArgumentException("无法核实当前 ColorOS 完整版本，暂不备份。");
        if (value.isEmpty() || UNKNOWN_TARGET.equals(value)) return UNKNOWN_TARGET;
        if (!(isFullAceBuild(value) || value.matches("[0-9]+(?:[.][0-9]+){1,3}")) || value.length() > 96)
            throw new IllegalArgumentException("目标版本可留空，也可填写更新页显示的简称（如 16.0.5）。");
        if (value.equalsIgnoreCase(current))
            throw new IllegalArgumentException("填写的完整目标版本与当前系统相同，请核对更新页。");
        return value;
    }

    static String aceTargetLabel(String value) {
        return UNKNOWN_TARGET.equals(value) ? "目标版本未获取" : value + "（手动备注，未核实）";
    }

    static String targetBuildForDevice(String input, String current) {
        return isAce3Pro() ? aceTargetBuild(input, current) : targetBuild(input, current);
    }

    // Accept only the fresh callback's exact state name AND numeric code.
    static String aceFollowStatus(String output) {
        String state = "";
        java.util.regex.Pattern callback = java.util.regex.Pattern.compile(
                "onStatusUpdate[(]([A-Z_]+) [(]([0-9]+)[)], [^)]*[)]");
        for (String line : output.split("\\R")) {
            java.util.regex.Matcher m = callback.matcher(line);
            if (m.find()) {
                String name = m.group(1);
                String code = m.group(2);
                state = ("6".equals(code) && ("UPDATED_NEED_REBOOT".equals(name)
                        || "UPDATE_STATUS_UPDATED_NEED_REBOOT".equals(name)))
                        ? "CURRENT_OP=UPDATED_NEED_REBOOT"
                        : "CURRENT_OP=NOT_READY";
            }
        }
        return state;
    }

    static Slots resolveAceSlots(String running, String reported, String status) throws IOException {
        Slots slots = resolveSlots(running, reported);
        // An unavailable status command is not evidence of completion. Require
        // a verified next slot AND the user checkbox, or explicit update-engine completion.
        boolean completed = false;
        for (String line : status.split("\\R")) {
            if (line.startsWith("CURRENT_OP=")) {
                if (!line.equals("CURRENT_OP=UPDATED_NEED_REBOOT")
                        && !line.equals("CURRENT_OP=UPDATE_STATUS_UPDATED_NEED_REBOOT"))
                    throw new IOException("OTA 尚未确认安装完成。请在系统更新页显示等待重启后再检查。");
                completed = true;
            }
        }
        if (!slots.verified && !completed)
            throw new IOException("无法读取目标槽及 OTA 状态（当前系统可能不支持相关查询）。为避免备份错误槽位，暂不备份。");
        return slots;
    }

    static String targetBuild(String input, String current) {
        String build = input.trim().toUpperCase(Locale.ROOT);
        if (!build.startsWith("OS")) build = "OS" + build;
        if (!RootCollector.isValidHyperOsBuild(build) || build.matches(".*\\.D[0-9]{2}$")
                || build.equals(current))
            throw new IllegalArgumentException("请输入更新页的新系统完整版本，例如 OS4.0.8.0.XBLCNXM。Dxx 软件修订请走常规采集。");
        return build;
    }

    static Slots resolveSlots(String running, String reported) throws IOException {
        if (!"A".equals(running) && !"B".equals(running))
            throw new IOException("无法确定当前运行槽，请停在当前系统并检查设备状态。");
        String opposite = "A".equals(running) ? "B" : "A";
        if (reported.isEmpty()) return new Slots(running, opposite, false);
        if (!opposite.equals(reported))
            throw new IOException("下次启动槽与当前运行槽相同，或槽位信息冲突。请检查 OTA 是否安装完成。");
        return new Slots(running, reported, true);
    }

    static Slots inspectSlots() throws Exception {
        if (!RootCollector.isPandora() && !isAce3Pro()) throw new IOException("不支持当前设备。");
        RootCollector.checkRoot();
        String running = RootCollector.currentSlotLabel();
        String next = rootQuery("bootctl get-active-boot-slot");
        String reported = "0".equals(next) ? "A" : "1".equals(next) ? "B" : next;
        String status = rootQuery("update_engine_client --status");
        if (isAce3Pro()) {
            // Android's client may expose only a live callback, not the ChromeOS --status flag.
            if (status.isEmpty()) status = aceFollowStatus(rootQuery(
                    "timeout 4 update_engine_client --follow 2>&1; rc=$?; "
                    + "case \"$rc\" in 0|124|143) exit 0;; *) exit \"$rc\";; esac"));
            return resolveAceSlots(running, reported, status);
        }
        for (String line : status.split("\\R")) {
            if (line.startsWith("CURRENT_OP=") && !line.contains("UPDATED_NEED_REBOOT"))
                throw new IOException("更新服务尚未确认等待重启。请返回更新器检查安装状态。");
        }
        return resolveSlots(running, reported);
    }

    static synchronized Record save(Context context, String sourceBuild, String newBuild, Slots confirmed,
                                    Progress progress) throws Exception {
        String current = runningBuild();
        if (!(isAce3Pro() ? isFullAceBuild(current) : RootCollector.isValidHyperOsBuild(current)) || !sourceBuild.equals(current))
            throw new IOException("当前系统版本未核实或已改变，请重新检查。");
        String build = targetBuildForDevice(newBuild, current);
        Slots slots = inspectSlots();
        if (!slots.running.equals(confirmed.running) || !slots.target.equals(confirmed.target)
                || confirmed.verified && !slots.verified)
            throw new IOException("槽位状态有变化，请返回重新核对。");
        File root = directory(context);
        purgeIncomplete(root);
        long[] sizes = new long[PARTITIONS.length];
        long total = 16 * 1024 * 1024L;
        for (int i = 0; i < sizes.length; i++) {
            sizes[i] = partitionSize(PARTITIONS[i], slots.target);
            if (sizes[i] < 4096 || sizes[i] > MAX_IMAGE) throw new IOException("分区大小异常：" + PARTITIONS[i]);
            total += sizes[i];
        }
        if (root.getUsableSpace() < total) throw new IOException("可用空间不足，请释放空间后再备份。");
        String id = UUID.randomUUID().toString();
        File temporary = new File(root, ".pending-" + id);
        if (!temporary.mkdir()) throw new IOException("无法创建本地备份目录。");
        boolean success = false;
        try {
            JSONArray images = new JSONArray();
            StringBuilder checksums = new StringBuilder();
            for (int i = 0; i < PARTITIONS.length; i++) {
                String partition = PARTITIONS[i];
                File image = new File(temporary, fileName(partition, slots.target));
                progress.update(i, "正在读取并校验 " + image.getName());
                String hash = copyPartition(device(partition, slots.target), image, sizes[i], MAGIC[i]);
                images.put(new JSONObject().put("name", image.getName()).put("bytes", sizes[i]).put("sha256", hash));
                checksums.append(hash).append("  ").append(image.getName()).append('\n');
            }
            File checksumFile = new File(temporary, "SHA256SUMS.txt");
            writeText(checksumFile, checksums.toString());
            JSONObject manifest = new JSONObject().put("schema", schema()).put("device", deviceId())
                    .put("running_build", current)
                    .put("running_slot", slots.running).put("target_slot", slots.target)
                    .put("target_slot_source", slots.verified ? "BOOT_CONTROL" : "OPPOSITE_SLOT_USER_CONFIRMED")
                    .put("images", images).put("sha256sums_sha256", GitHubUploader.sha256(checksumFile));
            if (isAce3Pro()) {
                manifest.put("target_build_label", UNKNOWN_TARGET.equals(build) ? "" : build)
                        .put("target_build_source", UNKNOWN_TARGET.equals(build) ? "UNAVAILABLE" : "USER_LABEL_UNVERIFIED");
                if (!UNKNOWN_TARGET.equals(build)) manifest.put("target_build_user_confirmed", build);
                manifest.put("target_slot_source", slots.verified ? "BOOT_CONTROL" : "UPDATE_ENGINE_COMPLETED_OPPOSITE_SLOT");
            } else manifest.put("target_build_user_confirmed", build);
            writeText(new File(temporary, "manifest.json"), manifest.toString(2) + "\n");
            if (!RootCollector.currentSlotLabel().equals(slots.running)
                    || !runningBuild().equals(current))
                throw new IOException("备份期间运行的系统或槽位已变化。");
            if (isAce3Pro()) {
                Slots after = inspectSlots();
                if (!after.running.equals(slots.running) || !after.target.equals(slots.target)
                        || slots.verified && !after.verified)
                    throw new IOException("备份期间 OTA 槽位状态已变化。");
            }
            File destination = new File(root, prefix() + build + "-" + slots.target
                    + "-" + System.currentTimeMillis() + "-" + id.substring(0, 8));
            if (!temporary.renameTo(destination)) throw new IOException("无法提交本地备份。");
            success = true;
            progress.update(4, "4/4 已校验");
            return new Record(destination, current, build, slots.target, images);
        } finally {
            if (!success) removePending(temporary);
        }
    }

    private static long partitionSize(String part, String slot) throws Exception {
        String device = device(part, slot);
        String bytes = rootQuery("blockdev --getsize64 " + device);
        if (bytes.matches("[0-9]{1,10}")) return Long.parseLong(bytes);
        String sectors = rootQuery("set -e; test -b " + device + "; "
                + "node=$(readlink -f " + device + "); cat /sys/class/block/${node##*/}/size");
        if (!sectors.matches("[0-9]{1,10}")) throw new IOException("无法读取分区大小：" + part);
        return Long.parseLong(sectors) * 512;
    }

    private static String copyPartition(String device, File image, long expected, String magic) throws Exception {
        Process process = rootProcess("test -b " + device + " && cat " + device);
        ScheduledFuture<?> deadline = DEADLINES.schedule(process::destroyForcibly, 120, TimeUnit.SECONDS);
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try {
            try (DigestInputStream input = new DigestInputStream(process.getInputStream(), digest);
                 FileOutputStream output = new FileOutputStream(image)) {
                byte[] header = readAtMost(input, magic.length());
                if (!magic.equals(new String(header, StandardCharsets.ISO_8859_1)))
                    throw new IOException("镜像头无效：" + image.getName());
                output.write(header);
                copyExactly(input, output, expected - header.length);
                output.getFD().sync();
            }
            if (process.waitFor() != 0 || image.length() != expected)
                throw new IOException("分区读取未完整结束：" + image.getName());
            String hash = hex(digest.digest());
            if (!hash.equals(GitHubUploader.sha256(image)))
                throw new IOException("镜像落盘校验失败：" + image.getName());
            return hash;
        } finally {
            deadline.cancel(false);
            process.destroyForcibly();
        }
    }

    static synchronized Record latest(Context context) throws Exception {
        File[] records = directories(context);
        return records.length == 0 ? null : read(records[0]);
    }

    private static File[] directories(Context context) throws IOException {
        File[] records = directory(context).listFiles(file -> file.isDirectory()
                && file.getName().startsWith(prefix()));
        if (records == null) return new File[0];
        Arrays.sort(records, Comparator.comparingLong(File::lastModified).reversed());
        return records;
    }

    enum Resume { EXPORT, RESTART, READY, PAUSED }

    static Resume resume(Context context, SecretStore.OtaTask task, Record backup,
                         String build, String slot) {
        if (task.matches(build, slot)) return Resume.READY;
        if (!task.waitingForReboot || backup == null || !backup.directory.getName().equals(task.backup)
                || !backup.build.equals(task.build) || !backup.target.equals(task.slot)
                || !backup.runningBuild.equals(build) || slot.equals(task.slot)
                || !("A".equals(slot) || "B".equals(slot))) return Resume.PAUSED;
        return wasExported(context, backup) ? Resume.RESTART : Resume.EXPORT;
    }

    static boolean usedByCurrentTask(Context context, Record record) {
        if (isAce3Pro()) return false;
        SecretStore.OtaTask task = new SecretStore(context).otaTask();
        return task != null && task.backup.equals(record.directory.getName());
    }

    static synchronized void deleteExported(Context context, String name) throws Exception {
        Record record = find(context, name);
        if (record == null) throw new IOException("这份备份已不可读取。");
        if (usedByCurrentTask(context, record)) throw new IOException("这份备份仍用于当前任务。");
        if (!wasExported(context, record)) throw new IOException("请先导出 ZIP 并完成回读校验。");
        File root = directory(context).getCanonicalFile();
        File source = new File(root, name);
        File removed = new File(root, ".deleted-" + name);
        File[] files = source.listFiles();
        if (!source.equals(source.getCanonicalFile()) || files == null || files.length != PARTITIONS.length + 2
                || removed.exists()) throw new IOException("备份目录与清单不符，无法删除。");
        Set<String> expected = new HashSet<>(Arrays.asList("manifest.json", "SHA256SUMS.txt"));
        for (String part : PARTITIONS) expected.add(fileName(part, record.target));
        for (File file : files) {
            if (!expected.remove(file.getName()) || !file.isFile() || !file.equals(file.getCanonicalFile()))
                throw new IOException("备份目录含有未识别的文件，无法删除。");
        }
        if (!source.renameTo(removed)) throw new IOException("无法删除这份备份，请重试。");
        backupExports(context).edit().remove(name).apply();
        if (!cleanDeletedDirectory(removed))
            throw new IOException("备份已移出记录，剩余文件将在下次打开助手时重试清理。");
    }

    private static boolean cleanDeletedDirectory(File folder) throws IOException {
        if (!folder.equals(folder.getCanonicalFile())) return false;
        File[] files = folder.listFiles();
        if (files == null) return false;
        for (File file : files) {
            if (file.getName().matches("(boot|init_boot|vendor_boot|dtbo)_[ab]\\.img|manifest\\.json|SHA256SUMS\\.txt"))
                file.delete();
        }
        return folder.delete();
    }

    static synchronized List<Record> list(Context context) {
        List<Record> records = new ArrayList<>();
        try {
            File root = directory(context).getCanonicalFile();
            File[] removed = root.listFiles(file -> file.getName().startsWith(".deleted-" + prefix()));
            if (removed != null) {
                for (File folder : removed) {
                    try { cleanDeletedDirectory(folder); }
                    catch (IOException ignored) { /* Retry when records are opened again. */ }
                }
            }
            for (File entry : directories(context)) {
                try { records.add(read(entry)); }
                catch (Exception ignored) { /* Skip incomplete or damaged local backups. */ }
            }
        } catch (IOException ignored) { /* Local storage is unavailable. */ }
        return records;
    }

    static synchronized Record find(Context context, String name) throws Exception {
        for (File entry : directories(context)) {
            if (entry.getName().equals(name)) return read(entry);
        }
        return null;
    }

    private static Record read(File directory) throws Exception {
        JSONObject manifest;
        try (InputStream input = new FileInputStream(new File(directory, "manifest.json"))) {
            manifest = new JSONObject(new String(readAtMost(input, 8193), StandardCharsets.UTF_8));
        }
        String build = manifest.has("target_build_label") && isAce3Pro()
                ? manifest.getString("target_build_label") : manifest.getString("target_build_user_confirmed");
        if (isAce3Pro() && build.isEmpty() && "UNAVAILABLE".equals(manifest.optString("target_build_source")))
            build = UNKNOWN_TARGET;
        String slot = manifest.getString("target_slot");
        JSONArray images = manifest.getJSONArray("images");
        if (!schema().equals(manifest.optString("schema")) || !deviceId().equals(manifest.optString("device"))
                || !(isAce3Pro() ? validAceBuild(build) : RootCollector.isValidHyperOsBuild(build)) || (!"A".equals(slot) && !"B".equals(slot))
                || images.length() != PARTITIONS.length) throw new IOException("本地备份清单无效。");
        for (int i = 0; i < PARTITIONS.length; i++) {
            JSONObject entry = images.getJSONObject(i);
            String name = fileName(PARTITIONS[i], slot);
            File image = new File(directory, name);
            if (!name.equals(entry.getString("name")) || !entry.getString("sha256").matches("[a-f0-9]{64}")
                    || !image.isFile() || image.length() < 4096 || image.length() > MAX_IMAGE
                    || image.length() != entry.getLong("bytes"))
                throw new IOException("本地备份缺失或大小变化：" + name);
        }
        File sums = new File(directory, "SHA256SUMS.txt");
        if (sums.length() == 0 || sums.length() > 4096
                || !GitHubUploader.sha256(sums).equals(manifest.getString("sha256sums_sha256")))
            throw new IOException("本地校验清单缺失或变化。");
        return new Record(directory, manifest.getString("running_build"), build, slot, images);
    }

    private static android.content.SharedPreferences backupExports(Context context) {
        return context.getSharedPreferences(isAce3Pro() ? "pjx110_pre_reboot_backups" : "pre_reboot_backups", Context.MODE_PRIVATE);
    }

    static boolean wasExported(Context context, Record record) {
        return backupExports(context).getBoolean(record.directory.getName(), false);
    }

    static void confirmExport(Context context, Record record, InputStream input, String sha) throws Exception {
        verifyExport(input, sha);
        backupExports(context).edit().putBoolean(record.directory.getName(), true).apply();
    }

    static String export(Record record, OutputStream output) throws Exception {
        MessageDigest archiveDigest = MessageDigest.getInstance("SHA-256");
        try (ZipOutputStream zip = new ZipOutputStream(
                new BufferedOutputStream(new DigestOutputStream(output, archiveDigest)))) {
            zip.setLevel(java.util.zip.Deflater.NO_COMPRESSION);
            for (int i = 0; i < record.images.length(); i++) {
                JSONObject entry = record.images.getJSONObject(i);
                String name = entry.getString("name");
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                try (DigestInputStream input = new DigestInputStream(
                        new FileInputStream(new File(record.directory, name)), digest)) {
                    zip.putNextEntry(new ZipEntry(name));
                    copyExactly(input, zip, entry.getLong("bytes"));
                    zip.closeEntry();
                }
                if (!hex(digest.digest()).equals(entry.getString("sha256")))
                    throw new IOException("镜像 SHA-256 已变化，导出失败：" + name);
            }
            for (String name : new String[]{"manifest.json", "SHA256SUMS.txt"}) {
                zip.putNextEntry(new ZipEntry(name));
                File file = new File(record.directory, name);
                try (InputStream input = new FileInputStream(file)) {
                    copyExactly(input, zip, file.length());
                }
                zip.closeEntry();
            }
        }
        return hex(archiveDigest.digest());
    }

    static void verifyExport(InputStream input, String expectedSha) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] buffer = new byte[256 * 1024];
        int count;
        while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        if (!hex(digest.digest()).equals(expectedSha)) throw new IOException("导出 ZIP 回读校验不一致。");
    }

    private static void copyExactly(InputStream input, OutputStream output, long remaining) throws IOException {
        byte[] buffer = new byte[256 * 1024];
        while (remaining > 0) {
            int n = input.read(buffer, 0, (int) Math.min(buffer.length, remaining));
            if (n < 0) throw new EOFException("镜像提前结束，文件不完整。");
            output.write(buffer, 0, n);
            remaining -= n;
        }
        if (input.read() != -1) throw new IOException("镜像数据多于分区声明大小。");
    }

    private static byte[] readAtMost(InputStream input, int limit) throws IOException {
        byte[] bytes = new byte[limit];
        int offset = 0;
        while (offset < bytes.length) {
            int n = input.read(bytes, offset, bytes.length - offset);
            if (n < 0) break;
            offset += n;
        }
        return Arrays.copyOf(bytes, offset);
    }

    private static String rootQuery(String command) throws Exception {
        Process process = rootProcess(command);
        ScheduledFuture<?> deadline = DEADLINES.schedule(process::destroyForcibly, 8, TimeUnit.SECONDS);
        try (InputStream input = process.getInputStream()) {
            byte[] bytes = readAtMost(input, 2049);
            if (bytes.length > 2048 || process.waitFor() != 0) return "";
            return new String(bytes, StandardCharsets.UTF_8).trim();
        } finally {
            deadline.cancel(false);
            process.destroyForcibly();
        }
    }

    private static Process rootProcess(String command) throws IOException {
        return new ProcessBuilder("su", "-c", command).redirectError(new File("/dev/null")).start();
    }

    private static String device(String part, String slot) {
        return "/dev/block/by-name/" + part + "_" + slot.toLowerCase(Locale.ROOT);
    }

    private static String fileName(String part, String slot) { return part + "_" + slot.toLowerCase(Locale.ROOT) + ".img"; }

    private static File directory(Context context) throws IOException {
        File directory = new File(context.getFilesDir(), isAce3Pro() ? "pjx110-pre-reboot-backups" : "pre-reboot-backups");
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("无法打开本地备份目录。");
        return directory;
    }

    private static void purgeIncomplete(File root) {
        File[] incomplete = root.listFiles(file -> file.getName().startsWith(".pending-"));
        if (incomplete != null) for (File directory : incomplete) removePending(directory);
    }

    private static void removePending(File directory) {
        File[] files = directory.listFiles();
        if (files != null) for (File file : files) file.delete();
        directory.delete();
    }

    private static void writeText(File file, String value) throws IOException {
        try (FileOutputStream output = new FileOutputStream(file)) {
            output.write(value.getBytes(StandardCharsets.UTF_8));
            output.getFD().sync();
        }
    }

    private static String hex(byte[] bytes) {
        StringBuilder hex = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) hex.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return hex.toString();
    }
}
