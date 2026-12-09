# 上游原件完整同步与本仓补丁隔离

## 规则

上游 zzh20188/GKI_KernelSU_SUSFS 的 dev 分支为不可修改的来源。
本仓 dev 中，上游已存在文件的相对路径和内容必须一致。不得自行删改任何上游文件，包括原始 GitHub Actions 工作流。
自定义功能只能加在新路径里；修改内核功能须在 Runner 下载源码之后应用补丁。

## 现有独立入口

- 小米 17 Pro OS4：独立的 xiaomi-sm8850-os4-*.yml 和 scripts/xiaomi-os4/**，不会因上游同步自动修改 LKG。
- 红米 K50 Pro：kernel-custom-fork.yml 使用 build-fork-custom.yml 和 get-manager-fork.yml；后者由 sync_fork_manager.py 在上游原件基础上重放私有补丁。
- SUSFS 历史兼容：susfs-compat-overlay.sh 仅修改 Runner 的临时源码树，不改写上游 scripts/susfs_fixes/apply.sh。

## 自动同步机制

K50 Pro 私有构建回归另外追踪实际共享构建输入的 Git 文件快照；即使 `build.yml` 未变，脚本/补丁/配置变化也需重新跑完整 K50 Pro 构建。只有镜像已包含匹配的共享文件才测试，并且测试成功、上游输入未变化才推进私有副本和已验证快照。原件完整镜像仍独立运行，失败不会回退或改写上游原件。

每天北京时间约 10:37，upstream-exact-auto-sync.yml 检查最新上游。若有新增提交，采用正常 Git merge 生成独立候选 PR。
共享路径有本地改写、上游合并冲突、来源提交发生变化时，立即失败关闭，保留当前稳定 dev。
候选通过 GitHub pull_request 事件的真实隔离 CI 后才会自动合并；若上游新增高权限 Actions 工作流则保留 PR 等待人工审阅。
不会自动刷机、生成新的真机已验证结论，也不会晋升 OS4 LKG。

## 必需令牌与验收

2026-11-16 的 K50 Pro 自动同步失败，是因为原 GITHUB_TOKEN 没有修改 .github/workflows 工作流文件的权限。
仓库需要一个 Actions Secret：UPSTREAM_SYNC_PAT。令牌应仅授权本仓，Contents: Read and write、Workflows: Read and write、Pull requests: Read and write、Actions: Read and write。
在 GitHub 仓库 Settings → Secrets and variables → Actions 中设置，不要将令牌贴到聊天、日志或仓库源码里。
缺少凭据时，新的上游自动同步和原 K50 Pro 自动构建更新都应明确失败，不得声称已自动完成。

用户已设置 UPSTREAM_SYNC_PAT；2026-11-30 K50 Pro 自动同步 Run 46374505326 成功。该次调度成功不代表任意未来上游改动均可合入；仍须核对实际候选构建及合入门禁。绝不输出 Secret 值。


### 2026-12-09：K50 Pro 私有自动同步的范围与恢复

#20 与成功的 #19 相比仅 Android 13 / 5.15、Android 16 / 6.12 版本表及候选快照变化；基线 Runner 异常中断、日志 404，joint-probe 成功。没有证据证明源码不兼容或 OOM。排除四个已确认无关的其他内核版本表（Android 13/5.15、14/6.1、15/6.6、16/6.12），保留 Android 12/5.10 以及所有未知新路径、共享脚本/补丁监控。旧快照先校验原始 SHA256 再投影，纯无关变化不触发编译、不更改 dev；下次真正通过完整构建才写入新范围的快照。

仅首次完整构建终止为 failure、固定两项探针恰好一项成功且有效证据存在、失败项编译步骤仍 in_progress 且后续 pending、其他 Job 均为预期成功/跳过、失败日志确实返回空正文的 404，或 GitHub CLI 返回 404 及结构化 BlobNotFound XML 错误正文 时，才尝试 GitHub 单 Job 重试一次；该特征是疑似基础设施中断，不是确证根因。保留同 Run 的成功兄弟 Job，按 Job 名称、Run ID、SHA 和最新 attempt 取证；正常编译错误、取消、超时结论、ABI 失败、缺失或冲突证据、重试再失败均拒绝晋升。不取消人工操作，不重复整轮；总轮询预算不延长，仍须通过原有源输入一致性、7171 导出 CRC、结构布局、两个实际日志和 AnyKernel3 门禁。超时/网络错误导致无法确认候选已结束时保留候选分支供检查，不删除仍运行的分支。GitHub 宿主完全失联仍可能造成日志丢失。跨 attempt 如外部依赖变化导致原有输入一致性门禁不通过，严格拒绝打包。

真实验证：[上游无关更新与 #20 异常预检](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/48220242026)、[历史成功/单失败/双失败门禁回放](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/48254202500) 均通过。#22 正常首次完整构建通过；实际 Runner 中断后自动重试至成功的完整闭环尚待未来实际异常验证。
