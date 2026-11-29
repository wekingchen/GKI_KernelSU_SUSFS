package com.wekingchen.pandoraota;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.zip.*;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class StageEmulatorTest {
    static final String SHA="a".repeat(64),HEAD="b".repeat(40),BUILD="OS4.0.6.0.XBLCNXM";
    JSONObject run()throws Exception{return new JSONObject().put("id",55).put("head_branch","dev").put("head_sha",HEAD)
        .put("event","workflow_dispatch").put("path",".github/workflows/"+StageClient.WORKFLOW).put("status","completed").put("conclusion","success");}
    JSONObject fixed()throws Exception{return new JSONObject().put("tag_name","pandora-os4-stock-input").put("draft",false)
        .put("assets",new JSONArray().put(new JSONObject().put("id",77).put("name","xm.zip").put("digest","sha256:"+SHA)));}
    JSONObject stage(String name)throws Exception{return new JSONObject().put("schema","pandora-os4-stage-v1")
        .put("repository",StageClient.REPO).put("device","pandora").put("producer_run_id",55).put("producer_head_sha",HEAD)
        .put("build",BUILD).put("stock_asset_id",77).put("stock_input_sha256",SHA).put("stage",name).put("safe_to_flash",false)
        .put("source_run_id",12).put("source_head_sha",HEAD).put("release_assets",new JSONArray());}
    @Test public void currentArchivedOrIdleBuildHasNoPrimaryOtaAction() throws Exception {
        for (String name : new String[]{"LKG_ARCHIVED", "NO_NEW_OTA"}) {
            StageClient.State current = new StageClient.State(stage(name));
            assertTrue(MainActivity.noOtaAction(current, BUILD));
            assertFalse(MainActivity.noOtaAction(current, "OS4.0.8.0.XBLCNXM"));
        }
        assertFalse(MainActivity.noOtaAction(null, BUILD));
        assertFalse(MainActivity.noOtaAction(new StageClient.State(stage("ABI_BLOCKED")), BUILD));
    }

    @Test public void allStageTitlesAndNextActionsRemainExplicit()throws Exception{
        Set<String> titles=new HashSet<>();
        for(String name:StageClient.STAGES){StageClient.State s=new StageClient.State(stage(name));assertFalse(s.title().isEmpty());assertFalse(s.next().isEmpty());titles.add(s.title());}
        assertEquals(8,titles.size());
        assertTrue(new StageClient.State(stage("WAITING_HUMAN")).next().contains("电脑"));
        assertTrue(new StageClient.State(stage("CUSTOM_UNVERIFIED")).title().contains("待验证"));
    }
    @Test public void verifiedLkgGenerationAndSnapshotTimeArePresentedWithoutTechnicalIds()throws Exception{
        JSONObject lkg=stage("LKG_ARCHIVED");
        lkg.put("detail","本次 OTA 检测可能仅为 NOOP");
        for(int i=0;i<3;i++)lkg.getJSONArray("release_assets").put(
                new JSONObject().put("tag","pandora-os4-lkg-gen4").put("id",100+i));
        StageClient.State current=new StageClient.State(lkg,"2026-11-02T03:59:10Z");
        assertEquals("已归档稳定内核 · Gen 4",current.title());
        assertEquals("Gen 4",current.lkgGeneration());
        assertFalse(current.friendlyDetail().contains("NOOP"));
        assertTrue(current.friendlyDetail().contains("不代表"));
        assertTrue(current.verifiedAt.matches("[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}"));
        assertFalse(current.title().contains("100"));
        assertTrue(current.technicalDetails().contains("输入 Asset #77"));
        JSONObject different=stage("LKG_ARCHIVED");
        assertEquals("稳定 LKG 已长期归档",new StageClient.State(different).title());
        assertEquals("未取得",new StageClient.State(different,"not-a-time").verifiedAt);
        JSONObject noop=stage("NO_NEW_OTA").put("detail","仅为 NOOP");
        assertTrue(new StageClient.State(noop).friendlyDetail().contains("无需重复处理"));
    }
    @Test public void diagnosisShortcutRequiresAbiBlockedTaskFlag()throws Exception{
        JSONObject noop=stage("NO_NEW_OTA").put("diagnostic_task_available",true);
        reject(noop,run(),fixed());
        StageClient.State abiWithoutTask=new StageClient.State(stage("ABI_BLOCKED"));
        assertTrue(abiWithoutTask.next().contains("没有可信"));
        StageClient.State abiWithTask=new StageClient.State(
                stage("ABI_BLOCKED").put("diagnostic_task_available",true));
        assertTrue(abiWithTask.next().contains("只读补采"));
    }
    @Test public void noopEnvelopeCannotClaimAnyOtherStageWithoutEvidence()throws Exception{
        StageClient.validateEnvelope(stage("NO_NEW_OTA"),run(),fixed());
        for(String name:StageClient.STAGES){if(name.equals("NO_NEW_OTA"))continue;reject(stage(name),run(),fixed());}
    }
    void reject(JSONObject j,JSONObject r,JSONObject f)throws Exception{
        try{StageClient.validateEnvelope(j,r,f);fail("invalid snapshot accepted");}catch(IOException expected){}
    }
    @Test public void mismatchedProducerCommitRepositoryBuildOrUnknownStageIsRejected()throws Exception{
        for(String[] mutation:new String[][]{{"repository","other/repo"},{"producer_head_sha","c".repeat(40)},
                {"producer_run_id","56"},{"stock_asset_id","78"},{"stock_input_sha256","d".repeat(64)},
                {"stage","SUCCESS"},{"build","wrong"},{"device","other"},{"safe_to_flash","true"}}){
            JSONObject j=stage("NO_NEW_OTA");j.put(mutation[0],mutation[1]);reject(j,run(),fixed());
        }
    }
    @Test public void doubleInputMissingDigestAndStaleInputFailClosed()throws Exception{
        JSONObject f=fixed();f.getJSONArray("assets").put(new JSONObject().put("id",78).put("name","new-xm.zip").put("digest","sha256:"+SHA));reject(stage("NO_NEW_OTA"),run(),f);
        f=fixed();f.getJSONArray("assets").getJSONObject(0).remove("digest");reject(stage("NO_NEW_OTA"),run(),f);
        f=fixed();f.getJSONArray("assets").getJSONObject(0).put("digest","sha256:"+"f".repeat(64));reject(stage("NO_NEW_OTA"),run(),f);
    }
    @Test public void successOnWrongWorkflowBranchOrUnfinishedRunIsRejected()throws Exception{
        for(String[] mutation:new String[][]{{"head_branch","fix/test"},{"path",".github/workflows/other.yml"},{"status","in_progress"},{"event","pull_request"},{"conclusion","failure"}}){
            JSONObject r=run();r.put(mutation[0],mutation[1]);reject(stage("NO_NEW_OTA"),r,fixed());
        }
    }
    @Test public void exactGen8PushSourceRequiresMatchingStableArchive()throws Exception{
        JSONObject source=run().put("id",46160899301L).put("event","push")
            .put("path",".github/workflows/xiaomi-sm8850-os4-custom.yml")
            .put("head_sha","f546cea33fe21052d68ca4f53608616c189c0468")
            .put("repository",new JSONObject().put("full_name",StageClient.REPO));
        JSONObject j=stage("LKG_ARCHIVED").put("build","OS4.0.8.0.XBLCNXM")
            .put("source_run_id",46160899301L).put("source_head_sha",source.getString("head_sha"))
            .put("stock_asset_id",804619319L)
            .put("stock_input_sha256","957ea67209374ce18465859bd5088bcb382b7518fd809cb30cfdfb3b636541a9");
        JSONArray proofs=j.getJSONArray("release_assets");
        String[][] rows={
            {"OS4.0.8.0.XBLCNXM-Gen8-ORIGINAL-USER-ATTESTED-boot.img","05d143ebf7808ba24accdbc2a16e52756dedc1c13673d0b5d610260326e901b5"},
            {"OS4.0.8.0.XBLCNXM-Gen8-ORIGINAL-USER-ATTESTED-AnyKernel3.zip","87fb098ff55232001c3f0f62c7ede21a91e89d3f7dc6d82b0b37fd61f1f59703"},
            {"ota-lkg-promotion-record.json","801f21137422801ade365a94b4bda5f996da832797d68d2831764aceea6f5a44"}};
        for(String[] row:rows)proofs.put(new JSONObject().put("tag","pandora-os4-lkg-gen8")
            .put("name",row[0]).put("sha256",row[1]));
        assertTrue(StageClient.trustedLkgSource(source,j));
        for(String[] mutation:new String[][]{{"stage","ABI_BLOCKED"},{"build","OS4.0.9.0.XBLCNXM"},
            {"source_head_sha",HEAD},{"stock_input_sha256",SHA},{"stock_asset_id","99"}}){
            JSONObject bad=new JSONObject(j.toString()).put(mutation[0],mutation[1]);
            assertFalse(StageClient.trustedLkgSource(source,bad));
        }
        JSONObject wrong=new JSONObject(source.toString()).put("id",123);
        assertFalse(StageClient.trustedLkgSource(wrong,j));
        proofs.getJSONObject(1).put("sha256",SHA);
        assertFalse(StageClient.trustedLkgSource(source,j));
    }

    static class Connection extends HttpURLConnection {
        final byte[] bytes;Connection(URL url,byte[] bytes){super(url);this.bytes=bytes;}
        public void connect(){}public void disconnect(){}public boolean usingProxy(){return false;}
        public int getResponseCode(){return 200;}public InputStream getInputStream(){return new ByteArrayInputStream(bytes);}
    }
    byte[] zip(JSONObject j)throws Exception{
        ByteArrayOutputStream b=new ByteArrayOutputStream();try(ZipOutputStream z=new ZipOutputStream(b)){z.putNextEntry(new ZipEntry("os4-stage.json"));z.write(j.toString().getBytes(StandardCharsets.UTF_8));z.closeEntry();}return b.toByteArray();
    }
    @Test public void liveStatusFetchIsReadOnlyAndValidatesSourceRun()throws Exception{
        Map<String,byte[]> responses=new HashMap<>();
        responses.put("actions/workflows/"+StageClient.WORKFLOW+"/runs?branch=dev&per_page=1",new JSONObject().put("workflow_runs",new JSONArray().put(run())).toString().getBytes(StandardCharsets.UTF_8));
        responses.put("actions/runs/55/artifacts?per_page=100",new JSONObject().put("artifacts",new JSONArray().put(new JSONObject().put("id",88).put("name","pandora-OTA-STAGE-55").put("expired",false))).toString().getBytes(StandardCharsets.UTF_8));
        responses.put("actions/artifacts/88/zip",zip(stage("NO_NEW_OTA")));
        responses.put("releases/tags/pandora-os4-stock-input",fixed().toString().getBytes(StandardCharsets.UTF_8));
        JSONObject source=run().put("id",12).put("path",".github/workflows/"+FeedbackClient.SOURCE);
        responses.put("actions/runs/12",source.toString().getBytes(StandardCharsets.UTF_8));
        List<Connection> connections=new ArrayList<>();
        StageClient client=new StageClient(StageClient.REPO,"test-token",url->{
            String path=url.toString().substring((StageClient.API+"/").length());
            byte[] bytes=responses.get(path);if(bytes==null)throw new IOException("unexpected endpoint "+path);
            Connection c=new Connection(url,bytes);connections.add(c);return c;
        });
        assertEquals("NO_NEW_OTA",client.latest().stage);
        for(Connection c:connections)assertEquals("GET",c.getRequestMethod());
        source.put("head_branch","experiment");responses.put("actions/runs/12",source.toString().getBytes(StandardCharsets.UTF_8));
        try{client.latest();fail();}catch(IOException expected){assertTrue(expected.getMessage().contains("来源"));}
    }
}
