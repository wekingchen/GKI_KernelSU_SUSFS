package com.wekingchen.pandoraota;

import android.app.*;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.util.*;
import java.util.concurrent.*;

/**
 * A short, optional secondary route reached only after verified ABI_BLOCKED.
 * It does not change the existing 3-tab home, OTA capture, or fastboot feedback.
 */
public final class DiagnosisActivity extends Activity {
    private static final int BG=Color.rgb(247,249,253),INK=Color.rgb(24,34,53);
    private static final int MUTED=Color.rgb(112,124,145),BLUE=Color.rgb(35,105,230);
    private static final int WARNING=Color.rgb(173,86,45),WHITE=Color.WHITE;
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private SecretStore secrets;
    private DiagnosisClient.Task currentTask;
    private JSONObject evidence;
    private DiagnosisUploader.Receipt receipt;
    private TextView taskInfo,readInfo,uploadInfo,scopeInfo,operationStatus;
    private LinearLayout readCard, submitCard, resultCard;
    private Button loadButton,readButton,previewButton,submitButton,retryButton,releaseButton,reviewButton,reviewSourceButton;
    private long reviewRunId;
    private CheckBox reviewed;
    private boolean busy,previewed;
    private boolean foreground, reviewTerminal;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable pollReview = this::refreshReview;
    private long reviewDelay = 5000;
    private String errorText="";

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        secrets=new SecretStore(this);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        LinearLayout shell=column();shell.setBackgroundColor(BG);setContentView(shell);
        if(Build.VERSION.SDK_INT>=35)getWindow().getDecorView().setOnApplyWindowInsetsListener((view,insets)->{
            android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars());
            shell.setPadding(0,bars.top,0,bars.bottom);
            return insets;
        });
        LinearLayout top=new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);top.setPadding(dp(12),dp(8),dp(18),dp(8));
        shell.addView(top,new LinearLayout.LayoutParams(-1,dp(60)));
        Button back=button("返回",false);back.setContentDescription("返回工作台");
        top.addView(back,new LinearLayout.LayoutParams(dp(72),dp(42)));
        back.setOnClickListener(v->finish());
        top.addView(text("兼容性补采",20,INK,true),new LinearLayout.LayoutParams(0,-2,1));

        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);
        shell.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout body=column();body.setPadding(dp(18),dp(8),dp(18),dp(30));scroll.addView(body);
        body.addView(text("仅在 OTA ABI 检查被阻断时使用 · 不刷机、不改系统",12,MUTED,false));
        operationStatus = text("", 13, MUTED, false);
        operationStatus.setVisibility(View.GONE);
        operationStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        body.addView(operationStatus, space(8));

        LinearLayout intro=card(body,"01  为什么需要补采","自动识别当前 OTA 的阻断原因，不再手动找命令");
        taskInfo=text("正在核验当前 GitHub 来源与待补充的证据…",13,INK,false);
        intro.addView(taskInfo,space(12));
        loadButton=button("重新读取补采任务",false);
        intro.addView(loadButton,space(12));loadButton.setOnClickListener(v->loadTask());

        LinearLayout read=readCard=card(body,"02  只读检查手机","仅采集当前任务需要的状态，不读取原始分区镜像");
        scopeInfo=text("需先完成可信任务核验。不会上传内核地址、完整 cmdline 或系统日志。",12,MUTED,false);
        read.addView(scopeInfo,space(12));
        readButton=button("开始只读采集",true);
        read.addView(readButton,space(12));readButton.setOnClickListener(v->collect());
        readInfo=text("尚未采集",12,MUTED,false);
        readInfo.setTextIsSelectable(true);read.addView(readInfo,space(9));
        previewButton=button("预览将提交的内容",true);
        read.addView(previewButton,space(9));previewButton.setOnClickListener(v->showPreview());

        LinearLayout submit=submitCard=card(body,"03  核对后提交","先预览，再决定是否发送到 GitHub");
        submit.addView(text("只发送白名单状态和模块 GNU Note 的 SHA-256，不发送原始内存、内核地址或完整日志。GitHub 草稿只用于核验，提交不会解锁 ABI、刷机或 LKG。",11,MUTED,false),space(12));
        Button reviewPreview = button("重新查看预览", false);
        submit.addView(reviewPreview, space(9));
        reviewPreview.setOnClickListener(v -> { if (!busy) showPreview(); });
        reviewed=new CheckBox(this);reviewed.setText("已检查预览内容，同意将本次只读诊断信息上传到 GitHub 草稿");
        reviewed.setTextSize(12);reviewed.setTextColor(INK);
        reviewed.setButtonTintList(ColorStateList.valueOf(BLUE));
        submit.addView(reviewed,space(12));
        reviewed.setOnCheckedChangeListener((button,yes)->renderControls());
        submitButton=button("核对并上传诊断报告",true);submit.addView(submitButton,space(10));
        submitButton.setOnClickListener(v->confirmUpload());

        LinearLayout result=resultCard=card(body,"提交与审核状态","GitHub 只做证据接收审核，不会自动判定内核兼容");
        uploadInfo=text("尚未提交",12,MUTED,false);
        uploadInfo.setTextIsSelectable(true);result.addView(uploadInfo,space(12));
        retryButton=button("重新通知审核工作流",false);
        result.addView(retryButton,space(9));retryButton.setOnClickListener(v->retryDispatch());
        reviewButton=button("刷新审核状态",false);
        result.addView(reviewButton,space(9));reviewButton.setOnClickListener(v->refreshReview());
        reviewSourceButton=button("查看 GitHub 审核记录",false);
        result.addView(reviewSourceButton,space(9));reviewSourceButton.setOnClickListener(v->openReview());
        releaseButton=button("查看 GitHub 诊断草稿",false);
        result.addView(releaseButton,space(9));releaseButton.setOnClickListener(v->openDraft());

        renderControls();loadTask();
    }
    private String token()throws Exception{return secrets.loadToken();}
    private void loadTask(){
        if(busy)return;
        currentTask=null;evidence=null;receipt=null;reviewRunId=0;previewed=false;reviewTerminal=false;
        reviewed.setChecked(false);
        taskInfo.setText("正在核验当前 GitHub 来源与待补充的证据…");
        taskInfo.setTextColor(INK);
        readInfo.setText("正在读取任务，请先完成来源核验");
        uploadInfo.setText("尚未提交");
        run("正在核验诊断任务…",()->{
            StageClient.State stage=new StageClient(secrets.repo(),token()).latest();
            if(!"ABI_BLOCKED".equals(stage.stage))
                throw new java.io.IOException("当前阶段为「"+stage.title()+"」，不需要再采集 ABI 诊断。只有新 OTA 被阻断时才会出现任务。");
            DiagnosisClient.Task task=new DiagnosisClient(secrets.repo(),token()).load(stage);
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed())return;
                boolean changed=currentTask==null||currentTask.run!=task.run||
                        !currentTask.stockSha.equals(task.stockSha)||!currentTask.head.equals(task.head);
                currentTask=task;
                if(changed){
                    evidence=null;receipt=null;reviewRunId=0;previewed=false;reviewed.setChecked(false);
                    restoreSession(task);
                }
                taskInfo.setText(task.plainSummary()+"\n\n"+task.issuesForHuman()+"\n\n"+
                        "适用版本："+task.build+"\n此次需补充 "+task.checks.size()+" 类只读状态。"+
                        "\n不会重新采集原始 boot 或 OEM 模块，也不会执行 GitHub 下发的命令。");
                scopeInfo.setText(task.checks.contains("binder_runtime")&&task.checks.contains("loaded_module_identity")?
                        "将读取 Binder 活动模式、模块加载名称和 zram/zsmalloc 的 GNU Note 指纹。" :
                        task.checks.contains("binder_runtime")?
                        "仅检查 Binder 活动实现、Rust Binder 模块和相关启动参数是否存在。" :
                        "仅检查已加载模块及其 GNU Note 指纹，保持 vendor/system 来源严格区分。");
                readInfo.setText(evidence==null?"尚未采集":
                        "已恢复本机保存的只读报告；提交前请再次预览。");
                uploadInfo.setText(receipt==null?"尚未提交":receipt.dispatched?
                        "GitHub 已确认附件并收到审核通知。请查看核验记录，仍不代表 ABI 通过。":
                        "GitHub 草稿附件已保存；审核通知尚未确认，点击下方重新通知。");
                renderControls();
                scheduleReview(0);
            });
            return "已核验诊断来源";
        });
    }
    private void collect(){
        if(currentTask==null)return;
        DiagnosisClient.Task task=currentTask;
        run("正在只读采集设备状态…",()->{
            JSONObject data=DiagnosisCollector.capture(task);
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed()||currentTask!=task)return;
                evidence=data;receipt=null;reviewRunId=0;previewed=false;reviewed.setChecked(false);
                saveSession();
                boolean partial="PARTIAL_READ_ONLY".equals(data.optString("status"));
                readInfo.setText(partial?
                        "已取得部分信息；Root/模块指纹可能受限。仍可预览并作为不完整证据提交，但不能判定通过。" :
                        "已完成只读采集。请先预览，再确认是否发送。");
                readInfo.setTextColor(partial?WARNING:INK);
                uploadInfo.setText("尚未提交");renderControls();
            });
            return "只读采集已完成";
        });
    }
    private void showPreview(){
        if(evidence==null)return;
        try{
            JSONObject obs=evidence.getJSONObject("observations");
            StringBuilder summary=new StringBuilder("版本："+evidence.optString("stock_build")+
                    "\n来源 Run #"+evidence.optLong("source_run_id")+
                    "\n采集状态："+("PARTIAL_READ_ONLY".equals(evidence.optString("status"))?"部分信息未取得":"已取得白名单信息"));
            JSONObject identity=obs.optJSONObject("identity");
            if(identity!=null)summary.append("\n\n本机：").append(identity.optString("device"))
                    .append(" / ").append(identity.optString("slot"))
                    .append("\n内核：").append(identity.optString("uname"));
            JSONObject binder=obs.optJSONObject("binder_runtime");
            if(binder!=null)summary.append("\n\nBinder：")
                    .append(binder.optString("impl","UNKNOWN")).append(" / ")
                    .append(binder.optString("active_impl","UNKNOWN"))
                    .append("\nRust Binder 是否加载：").append(humanBool(binder,"rust_binder_loaded"))
                    .append("\nKernelSU LKM 是否加载：").append(humanBool(binder,"kernelsu_lkm_loaded"))
                    .append("\n启动参数是否屏蔽 KernelSU LKM：").append(humanBool(binder,"module_blacklist_kernelsu"))
                    .append("\nEEXIST 兼容参数是否启用：").append(humanBool(binder,"eexist_parameter"));
            JSONObject modules=obs.optJSONObject("loaded_module_identity");
            if(modules!=null)for(String name:new String[]{"node_cache","zram","zsmalloc"}){
                JSONObject item=modules.optJSONObject(name);
                if(item!=null)summary.append("\n").append(name).append("：")
                        .append(item.isNull("loaded")?"未取得":item.optBoolean("loaded")?"已加载":"未加载")
                        .append("；Note ").append(item.isNull("gnu_note_sha256")?"未取得":item.optString("gnu_note_sha256"));
            }
            summary.append("\n\n来源提交：").append(evidence.optString("source_head_sha"))
                    .append("\nOTA 输入 SHA：").append(evidence.optString("stock_input_sha256"))
                    .append("\nGKI 提交：").append(evidence.optString("candidate_commit"))
                    .append("\n采集时间戳：").append(evidence.optLong("captured_at_ms"))
                    .append("\n\n说明：此页未收集完整 cmdline、模块地址或系统日志；上传的字段就是这些结构化状态和来源身份。");
            new AlertDialog.Builder(this).setTitle("只读报告预览")
                    .setMessage(summary.toString())
                    .setNegativeButton("继续检查",null)
                    .setPositiveButton("已阅读报告",(dialog,button)->{
                        previewed=true;renderControls();
                    }).show();
        }catch(Exception e){readInfo.setText("无法预览：请重新只读采集");}
    }
    private String humanBool(JSONObject source,String key){
        return source.isNull(key)||!source.has(key)?"未取得":source.optBoolean(key)?"是":"否";
    }
    private void confirmUpload(){
        if(currentTask==null||evidence==null||!reviewed.isChecked()||receipt!=null||busy)return;
        new AlertDialog.Builder(this).setTitle("提交当前诊断信息？")
                .setMessage("只上传本次预览过的白名单状态。GitHub 会先保存为 Draft，再运行只读核验；不会修改手机、解锁 ABI 或晋升 LKG。")
                .setNegativeButton("返回检查",null)
                .setPositiveButton("确认上传",(d,w)->upload()).show();
    }
    private void upload(){
        if(currentTask==null||evidence==null||receipt!=null)return;
        DiagnosisClient.Task selected=currentTask;
        JSONObject data=evidence;
        run("正在验证当前 OTA 并上传草稿…",()->{
            String pat=token();
            StageClient.State stage=new StageClient(secrets.repo(),pat).latest();
            DiagnosisClient.Task fresh=new DiagnosisClient(secrets.repo(),pat).load(stage);
            if(selected.run!=fresh.run||!selected.stockSha.equals(fresh.stockSha)
                    ||!selected.head.equals(fresh.head)||!selected.checks.equals(fresh.checks))
                throw new java.io.IOException("补采任务已变化，请返回工作台重新获取；没有上传旧版本数据");
            DiagnosisUploader.Receipt r=new DiagnosisUploader(secrets.repo(),pat).upload(data);
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed()||currentTask!=selected)return;
                receipt=r;reviewRunId=0;saveSession();
                uploadInfo.setText(r.dispatched?
                        "诊断证据已上传并通知审核。停留在本页时会自动跟踪。" :
                        "GitHub 已确认草稿附件，但通知审核失败或结果未知。\n请使用下方「重新通知」，不要再次上传。");
                reviewed.setChecked(false);renderControls();
                scheduleReview(0);
            });
            return "已保存到 GitHub 诊断草稿";
        });
    }
    private void retryDispatch(){
        DiagnosisUploader.Receipt r=receipt;
        if(r==null||r.dispatched)return;
        run("正在重新通知审核…",()->{
            new DiagnosisUploader(secrets.repo(),token()).notifyIntake(r);
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed()||receipt!=r)return;
                receipt=new DiagnosisUploader.Receipt(r.releaseId,r.assetId,r.sourceRun,
                        r.sha,r.releaseUrl,r.tag,true);
                saveSession();
                uploadInfo.setText("已通知 GitHub 审核。停留在本页时会自动跟踪。");
                renderControls();
                scheduleReview(0);
            });
            return "已通知只读审核工作流";
        });
    }
    private void scheduleReview(long delay) {
        handler.removeCallbacks(pollReview);
        if (foreground && !reviewTerminal && receipt != null && receipt.dispatched)
            handler.postDelayed(pollReview, delay);
    }

    private void refreshReview(){
        handler.removeCallbacks(pollReview);
        if (busy) {
            scheduleReview(5000);
            return;
        }
        DiagnosisUploader.Receipt current=receipt;
        DiagnosisClient.Task task=currentTask;
        if(current==null||!current.dispatched||task==null)return;
        run("正在核验 GitHub 审核结果…",()->{
            DiagnosisReviewClient.Status status;
            try {
                status = new DiagnosisReviewClient(secrets.repo(), token()).latest(current, task);
            } catch (FeedbackClient.ApiException error) {
                if (error.status == 403) {
                    recordReview(this, current, task, "ACCESS_DENIED");
                    throw new java.io.IOException(
                            "GitHub 拒绝读取审核记录（403）。请在设置核对令牌的 Actions 读取权限及用量限制，再点「刷新审核状态」。原草稿已保留。", error);
                }
                runOnUiThread(() -> scheduleReview(60000));
                throw error;
            } catch (Exception error) {
                runOnUiThread(() -> scheduleReview(60000));
                throw error;
            }
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed()||receipt!=current||currentTask!=task)return;
                reviewRunId=status.runId;
                reviewTerminal = "FAILED".equals(status.state) || "REVIEW_REQUIRED".equals(status.state);
                if (reviewTerminal) {
                    recordReview(this, current, task, status.state);
                }
                uploadInfo.setText("审核状态："+status.description);
                uploadInfo.setTextColor("FAILED".equals(status.state)?WARNING:INK);
                renderControls();
                scheduleReview(reviewDelay);
                reviewDelay = Math.min(60000, reviewDelay * 2);
            });
            return "已读取可信审核状态";
        });
    }
    private static String reviewKey(long run, String stockSha, long asset) {
        return run + ":" + stockSha + ":" + asset;
    }

    private static void recordReview(Context context, DiagnosisUploader.Receipt receipt,
                                     DiagnosisClient.Task task, String state) {
        context.getSharedPreferences("diagnostic_local", MODE_PRIVATE).edit()
                .putString("review_key", reviewKey(receipt.sourceRun, task.stockSha, receipt.assetId))
                .putString("review_state", state).apply();
    }

    private static JSONObject boundReceipt(Context context, StageClient.State stage) throws JSONException {
        android.content.SharedPreferences data = context.getSharedPreferences("diagnostic_local", MODE_PRIVATE);
        JSONObject session = new JSONObject(data.getString("current", ""));
        long run = stage.json.optLong("source_run_id");
        if (session.optLong("run") != run || !stage.build.equals(session.optString("build"))
                || !stage.json.optString("stock_input_sha256").equals(session.optString("stock_sha"))
                || !stage.json.optString("source_head_sha").equals(session.optString("head"))) return null;
        JSONObject receipt = session.optJSONObject("receipt");
        if (receipt == null || receipt.optLong("source_run") != run || receipt.optLong("release_id") <= 0
                || receipt.optLong("asset_id") <= 0 || !receipt.optString("sha").matches("[a-f0-9]{64}")
                || !receipt.optString("tag").matches("pandora-ota-diagnostic-" + run + "-[a-f0-9]{32}"))
            return null;
        return receipt;
    }

    static String savedReview(Context context, StageClient.State stage) {
        try {
            JSONObject receipt = boundReceipt(context, stage);
            if (receipt == null || !receipt.optBoolean("dispatched")) return receipt == null ? "" : "UNNOTIFIED";
            String key = reviewKey(receipt.getLong("source_run"), stage.json.optString("stock_input_sha256"),
                    receipt.getLong("asset_id"));
            android.content.SharedPreferences data = context.getSharedPreferences("diagnostic_local", MODE_PRIVATE);
            return key.equals(data.getString("review_key", "")) ? data.getString("review_state", "PENDING") : "PENDING";
        } catch (JSONException error) {
            return "";
        }
    }

    static void refreshSavedReview(Context context, StageClient.State stage, String repo, String pat)
            throws Exception {
        if (!"PENDING".equals(savedReview(context, stage))) return;
        JSONObject item = boundReceipt(context, stage);
        if (item == null || !item.optBoolean("dispatched")) return;
        DiagnosisClient.Task task = new DiagnosisClient(repo, pat).load(stage);
        DiagnosisUploader.Receipt receipt = new DiagnosisUploader.Receipt(item.getLong("release_id"),
                item.getLong("asset_id"), item.getLong("source_run"), item.getString("sha"),
                "", item.getString("tag"), true);
        try {
            DiagnosisReviewClient.Status review = new DiagnosisReviewClient(repo, pat).latest(receipt, task);
            if ("REVIEW_REQUIRED".equals(review.state) || "FAILED".equals(review.state))
                recordReview(context, receipt, task, review.state);
        } catch (FeedbackClient.ApiException error) {
            if (error.status == 403) recordReview(context, receipt, task, "ACCESS_DENIED");
            else throw error;
        }
    }

    private void openReview(){
        if(reviewRunId<=0)return;
        startActivity(new Intent(Intent.ACTION_VIEW,android.net.Uri.parse(
                "https://github.com/"+DiagnosisUploader.REPO+"/actions/runs/"+reviewRunId)));
    }
    private void openDraft(){
        if(receipt==null)return;
        // GitHub Release editor uses the tag, not the numeric release ID.
        String url="https://github.com/"+DiagnosisUploader.REPO+"/releases/edit/"+receipt.tag;
        startActivity(new Intent(Intent.ACTION_VIEW,android.net.Uri.parse(url)));
    }
    private interface Operation{String perform()throws Exception;}
    private void run(String label,Operation operation){
        if(busy)return;
        busy=true;errorText="";
        operationStatus.setText(label);
        operationStatus.setVisibility(View.VISIBLE);
        renderControls();
        worker.execute(()->{
            String result=null;Exception failed=null;
            try{result=operation.perform();}catch(Exception e){failed=e;}
            final String value=result;final Exception error=failed;
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed())return;
                busy=false;
                operationStatus.setVisibility(View.GONE);
                if(error!=null){
                    errorText=error.getMessage()==null?"操作未完成":error.getMessage();
                    if(errorText.length()>230)errorText=errorText.substring(0,230);
                    if(currentTask==null){
                        taskInfo.setText("补采任务读取失败："+errorText+"\n请点击「重新读取补采任务」。核验成功后才能开始采集。");
                        taskInfo.setTextColor(WARNING);
                        readInfo.setText("任务未核验，暂不能采集");
                    }
                    else uploadInfo.setText("操作未完成："+errorText+
                            (receipt!=null?"\\n草稿仍保留；不要重复上传。":""));
                }
                renderControls();
            });
        });
    }
    private void renderControls(){
        if (readCard == null || submitCard == null || resultCard == null || releaseButton == null) return;
        boolean canCollect = currentTask != null && receipt == null;
        loadButton.setVisibility(currentTask == null ? View.VISIBLE : View.GONE);
        readCard.setVisibility(canCollect ? View.VISIBLE : View.GONE);
        submitCard.setVisibility(canCollect && previewed ? View.VISIBLE : View.GONE);
        resultCard.setVisibility(receipt != null || (previewed && !errorText.isEmpty()) ? View.VISIBLE : View.GONE);
        readButton.setVisibility(evidence == null ? View.VISIBLE : View.GONE);
        previewButton.setVisibility(evidence != null && !previewed ? View.VISIBLE : View.GONE);
        loadButton.setEnabled(!busy);
        loadButton.setText(busy&&currentTask==null?"正在核验补采任务…":"重新读取补采任务");
        readButton.setAlpha(!busy&&currentTask!=null&&receipt==null?1f:0.45f);
        previewButton.setAlpha(!busy&&evidence!=null?1f:0.45f);
        readButton.setEnabled(!busy&&currentTask!=null&&receipt==null);
        previewButton.setEnabled(!busy&&evidence!=null);
        reviewed.setEnabled(!busy&&evidence!=null&&previewed&&receipt==null);
        submitButton.setEnabled(!busy&&currentTask!=null&&evidence!=null&&previewed&&reviewed.isChecked()&&receipt==null);
        submitButton.setAlpha(submitButton.isEnabled() ? 1f : .5f);
        retryButton.setVisibility(receipt!=null&&!receipt.dispatched?View.VISIBLE:View.GONE);
        retryButton.setEnabled(!busy);
        reviewButton.setVisibility(receipt!=null&&receipt.dispatched?View.VISIBLE:View.GONE);
        reviewButton.setEnabled(!busy);
        reviewSourceButton.setVisibility(reviewRunId>0?View.VISIBLE:View.GONE);
        reviewSourceButton.setEnabled(!busy);
        releaseButton.setVisibility(receipt!=null?View.VISIBLE:View.GONE);
        releaseButton.setEnabled(!busy);
    }
    /** Only persist already-redacted evidence. Never save GitHub PAT or raw device logs. */
    private void saveSession(){
        try{
            if(currentTask==null)return;
            JSONObject state=new JSONObject().put("run",currentTask.run).put("build",currentTask.build)
                    .put("head",currentTask.head).put("stock_sha",currentTask.stockSha)
                    .put("evidence",evidence==null?JSONObject.NULL:evidence);
            if(receipt!=null){
                state.put("receipt",new JSONObject().put("release_id",receipt.releaseId)
                        .put("asset_id",receipt.assetId).put("source_run",receipt.sourceRun)
                        .put("sha",receipt.sha).put("tag",receipt.tag)
                        .put("dispatched",receipt.dispatched));
            }
            getSharedPreferences("diagnostic_local",MODE_PRIVATE).edit()
                    .putString("current",state.toString()).apply();
        }catch(Exception ignored){/* Never override a verified task on storage failure. */}
    }
    private void restoreSession(DiagnosisClient.Task task){
        try{
            String raw=getSharedPreferences("diagnostic_local",MODE_PRIVATE).getString("current","");
            if(raw.length()>45000)return;
            JSONObject state=new JSONObject(raw);
            if(state.optLong("run")!=task.run||!task.build.equals(state.optString("build"))
                    ||!task.head.equals(state.optString("head"))
                    ||!task.stockSha.equals(state.optString("stock_sha")))return;
            JSONObject data=state.optJSONObject("evidence");
            if(data!=null&&DiagnosisCollector.SCHEMA.equals(data.optString("schema"))
                    &&data.optLong("source_run_id")==task.run
                    &&task.stockSha.equals(data.optString("stock_input_sha256"))
                    &&task.build.equals(data.optString("stock_build"))
                    &&data.optBoolean("device_write_allowed",true)==false
                    &&data.optBoolean("safe_to_flash",true)==false
                    &&data.optBoolean("lkg_promotion",true)==false
                    &&data.optJSONArray("checks")!=null&&data.getJSONArray("checks").toString()
                            .equals(new JSONArray(task.checks).toString()))evidence=data;
            JSONObject item=state.optJSONObject("receipt");
            if(item!=null&&evidence!=null){
                String tag=item.optString("tag"),sha=item.optString("sha");
                if(item.optLong("source_run")==task.run&&item.optLong("release_id")>0
                        &&item.optLong("asset_id")>0&&sha.matches("[a-f0-9]{64}")
                        &&tag.matches("pandora-ota-diagnostic-"+task.run+"-[a-f0-9]{32}")){
                    receipt=new DiagnosisUploader.Receipt(item.getLong("release_id"),item.getLong("asset_id"),
                            task.run,sha,"",tag,item.optBoolean("dispatched"));
                }
            }
        }catch(Exception ignored){/* Corrupt old drafts cannot become valid task evidence. */}
    }

    private LinearLayout column(){LinearLayout c=new LinearLayout(this);c.setOrientation(LinearLayout.VERTICAL);return c;}
    private LinearLayout card(LinearLayout parent,String title,String sub){
        LinearLayout card=column();card.setPadding(dp(18),dp(17),dp(18),dp(18));
        card.setBackground(round(WHITE,22));card.setElevation(dp(1));
        parent.addView(card,space(16));card.addView(text(title,17,INK,true));
        card.addView(text(sub,11,MUTED,false),space(5));return card;
    }
    private TextView text(String value,int size,int color,boolean strong){
        TextView t=new TextView(this);t.setText(value);t.setTextColor(color);
        t.setTextSize(size);t.setLineSpacing(dp(3),1);
        if(strong)t.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return t;
    }
    private Button button(String title,boolean primary){
        Button b=new Button(this);b.setText(title);b.setTextSize(13);b.setAllCaps(false);
        b.setMinHeight(dp(46));b.setMinimumHeight(dp(46));b.setTextColor(primary?WHITE:BLUE);
        b.setBackground(round(primary?BLUE:Color.rgb(233,241,255),14));return b;
    }
    private GradientDrawable round(int color,int radius){
        GradientDrawable g=new GradientDrawable();g.setColor(color);g.setCornerRadius(dp(radius));return g;
    }
    private LinearLayout.LayoutParams space(int top){
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(top);return p;
    }
    private int dp(int value){return Math.round(value*getResources().getDisplayMetrics().density);}
    @Override protected void onStart() {
        super.onStart();
        foreground = true;
        reviewDelay = 5000;
        scheduleReview(0);
    }

    @Override protected void onStop() {
        foreground = false;
        handler.removeCallbacks(pollReview);
        super.onStop();
    }

    @Override protected void onDestroy(){worker.shutdownNow();super.onDestroy();}
}
