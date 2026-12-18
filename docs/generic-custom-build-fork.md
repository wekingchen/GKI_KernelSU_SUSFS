## K50 Pro 按需编译基准内核

在 dev 手动运行原入口并选择 678-k50pro-full。矩阵仍显示两个任务。基准任务先准备源码、应用补丁并核对实际输入。命中时摘要显示来源 Run，跳过基准编译和链接。功能版每次都编译，只有本轮候选 Image 能打包。

首次或输入变化时双路编译。只有通过日志、7171 个导出、七种结构布局、候选校验和打包的全新基准才可供后续使用。证据附件 K50Pro-verified- 加输入摘要，保留 30 天，复用不会续期。请保留来源运行及日志。源码、工具链、配置、构建脚本等参与匹配，恢复时校验附件摘要并重查原编译日志。查找失败或附件过期就重编。最终核验时原日志失效会阻止出包。自动同步候选分支继续双路实编。小米 17 Pro 使用独立工作流。

## 2026-12-16 · K50 Pro 编译缓存

沿用原入口和 678-k50pro-full 选项。#25 两路恢复同一份缓存，功能版保存时与基线冲突。新版按架构、Android、内核、安全补丁和模式拆分，每路最多 2G。同一提交优先精确恢复，其他提交只回退到同模式缓存。首次运行需分别预热。GitHub 精确命中后不覆盖已有缓存。

在 Actions 摘要查看每路缓存恢复情况和本次 ccache 命中率。缓存包恢复成功不代表所有源文件都命中。Full LTO、资源限制和联合 ABI 检查保持原样，不缓存 Image 或跳过链接。小米 17 Pro 继续使用独立 OTA 缓存。

## 2026-12-09：FULL LTO 独立资源控制（#22 真实编译通过）

#21 双探针异常中断（基线 failure、候选 cancelled，两个日志 404），均未到 ABI。#20 成功候选 ld.lld RSS 采样达到约 14.2 GiB。不能确认 #21 根因；不扩大 Swap、不改变 FULL LTO/优化级别。真实 ubuntu-24.04 预检已验证 systemd cgroup v2 scope 可用并能保留原 uid/gid。仅 K50 Pro 专用编译进程进入独立 scope；按 MemTotal 为宿主保留至少 2.5 GiB 物理内存，MemoryHigh 比 MemoryMax 低 1 GiB，按 SwapFree 为宿主预留至少 4 GiB，scope swap 上限 28 GiB；实际资源不足、scope 未创建或身份/限制不匹配均拒绝继续。编译仍使用原 build.sh、ccache、全部配置和门禁。48 分钟独立进程超时，外层 55 分钟、Job 90 分钟不变；读取实际 scope 的 memory.current/peak/events/swap，保留宿主观测。不是已证实的根因修复，仍无法保证 GitHub Runner 永不失联。

[隔离版 #22](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/48255296152) 使用提交 `90247ed` 首次完整构建通过，总耗时 23 分 57 秒；两个 scope 实际 MemoryHigh=11 GiB、MemoryMax=12 GiB、MemorySwapMax=28 GiB，峰值内存约 11 GiB，宿主最低可用内存约 2.64/2.76 GiB，OOM Kill=0；保留 FULL LTO，7171 导出 CRC 与结构布局门禁通过，生成专用 AnyKernel3。该结果是编译及兼容门禁验收，并非新版真机刷入记录。

## 2026-12-09：精准依赖与有限故障恢复（预检及历史回放通过）

#20 与成功的 #19 相比仅 Android 13 / 5.15、Android 16 / 6.12 版本表及候选快照变化；基线 Runner 异常中断、日志 404，joint-probe 成功。没有证据证明源码不兼容或 OOM。排除四个已确认无关的其他内核版本表（Android 13/5.15、14/6.1、15/6.6、16/6.12），保留 Android 12/5.10 以及所有未知新路径、共享脚本/补丁监控。旧快照先校验原始 SHA256 再投影，纯无关变化不触发编译、不更改 dev；下次真正通过完整构建才写入新范围的快照。

仅首次完整构建终止为 failure、固定两项探针恰好一项成功且有效证据存在、失败项编译步骤仍 in_progress 且后续 pending、其他 Job 均为预期成功/跳过、失败日志确实返回空正文的 404，或 GitHub CLI 返回 404 及结构化 BlobNotFound XML 错误正文 时，才尝试 GitHub 单 Job 重试一次；该特征是疑似基础设施中断，不是确证根因。保留同 Run 的成功兄弟 Job，按 Job 名称、Run ID、SHA 和最新 attempt 取证；正常编译错误、取消、超时结论、ABI 失败、缺失或冲突证据、重试再失败均拒绝晋升。不取消人工操作，不重复整轮；总轮询预算不延长，仍须通过原有源输入一致性、7171 导出 CRC、结构布局、两个实际日志和 AnyKernel3 门禁。超时/网络错误导致无法确认候选已结束时保留候选分支供检查，不删除仍运行的分支。GitHub 宿主完全失联仍可能造成日志丢失。跨 attempt 如外部依赖变化导致原有输入一致性门禁不通过，严格拒绝打包。

真实验证：[上游无关更新与 #20 异常预检](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/48220242026)、[历史成功/单失败/双失败门禁回放](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/48254202500) 均通过。#22 正常首次完整构建通过；实际 Runner 中断后自动重试至成功的完整闭环尚待未来实际异常验证。

# 红米 K50 Pro：为什么保留自己的内核编译入口

**平时要编译 K50 Pro，就用 [「Android 内核构建-自定义（本仓隔离修复版）」](../.github/workflows/kernel-custom-fork.yml)，不要改用上游原版。** 之前已经有 K50 Pro 真机验证成功的记录，我们自己的流程补上了原版构建缺少的兼容处理。上游更新会自动检查并同步到隔离版，前提是新代码能通过测试；出问题就保留原来可用的配置，不会自动刷手机。

这套流程**不用于小米 17 Pro**；小米 17 Pro 请看 [OS4 工作流说明](pandora-workflows-2026-11-23.md)。下文保留的是 K50 Pro 的具体修复原因、已验证结果和历史失败证据，日常不需要逐条操作。


## 2026-12-07：K50 Pro 构建稳定性专项（历史：#18 已验收）

隔离版 #16 成功，#17 同一仓库 SHA 的 joint-probe 首次异常结束、日志返回 BlobNotFound；重试逾 90 分钟未结束后用户取消。成功运行的 FULL LTO 曾将宿主可用内存降至约 200 MiB，不能据此确认 #17 为 OOM。仅 K50 Pro 专用 baseline-layout-probe / joint-probe 调整为单次编译 55 分钟、Job 上限 90 分钟，不再自动重复超时编译。普通构建仍维持原 120 分钟 / 两次 / 360 分钟。磁盘充足时额外 swap 扩至 24/32 GiB，至少预留 40 GiB；不足 24 GiB swap 或 swapon 失败退到单并发。增加 30 秒资源采样、宿主 CPU / PSI / swap 计数及进程名与 RSS，保留 FULL LTO 和所有 ABI/打包门禁。宿主失联时仍可能丢失日志；本方案不声称已确认或修复 #17 的确切根因。

## 2026-12-06：共享构建依赖回归（覆盖下方仅监控 build.yml 的旧说明）

无人值守同步现在比较上游 Git 文件路径、模式和 blob SHA 的完整构建输入快照：包括 `build.yml`、其它构建工作流、`scripts/`、`security_patch/`、`config/`、`data/`、`zram/`、根目录源码与新增的未知构建路径。明显非构建的文档、网页、宣传图片和少量无关工作流排除。仅共享脚本或补丁变化也会触发 K50 Pro 双构建、日志、联合 ABI/布局及 AnyKernel3 门禁；首次迁移没有已验证快照，必须完成一次真实构建，不把当前版本直接标记为已验证。

共享原件仍由独立完整镜像机制同步；若 dev 未包含上游最新共享输入，本任务拒绝构建，不复制或回退共享文件。相关路径合入 dev 后自动触发，定时检查作为兜底。通过真实构建且复核 dev 与上游输入快照未变化后，才推进私有副本（如有变化）和已验证快照；若失败，不推进验证状态，保留既有真机稳定记录，后续重试。**独立原件镜像可能已合入共享更新，失败并不意味着 dev 的共享代码自动回滚或当前手动编译必然成功。**

## 2026-11-21：基础策略（依赖监控以 2026-12-06 更新为准）

- **K50 Pro 始终以本仓隔离修复版为默认构建入口**；绝不因上游原版 CI 编译成功而自动切换、停用补丁或要求手机刷回原版。
- 上游原件 `build.yml`、`kernel-custom.yml` 继续完整同步且禁止写入私有改动；只在 `build-fork-custom.yml` 叠加兼容性补丁。
- 每日调度仅执行 `run_auto_sync.sh`。上游没有更新时不重复构建；发现更新时，候选分支完成构建、AnyKernel3 产物核验和 `verify_fork_build_log.py` 门禁后才能更新 `dev`。
- 真实日志门禁同时要求 Stock Config 已正确装载、BBG SELinux 头文件与 LSM 检查成功、FULL LTO 配置存在，拒绝编译日志中软失败的 host `ld`/genheaders。**Stock Config 是配置呈现层的兼容措施，不证明底层内核配置完全匹配设备。**
- 上游原版的旧自动回归脚本 `try_native_upstream.sh` 已强制停用并保留作历史参考。此前用户确认的自动功能组合、真机 LKG 记录均不变；无需再次刷机。


当前适用的是上游通用自定义 GKI 工作流。**不是小米 17 Pro OS4 的 6.12.69 专用内核编译入口。** 小米 OS4 仍应通过 `xiaomi-sm8850-os4-custom.yml` 编译。

## 失败记录和判断

- 最初排查的失败（历史）：[`kernel-custom.yml` Run #40112987860](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/40112987860)，2026-10-25 北京时间，Android 12 / 5.10.209 / 2024-05 / BakaSU。宿主 Runner 在 LTO `vmlinux.o` 链接期间收到 shutdown signal，**没有编译器给出的致命链接错误可以直接归因**；这可能是 Runner 中断、资源压力或其它宿主事件，无法凭日志确认 OOM。
- 另一个已知问题：BBG `genheaders` 在 Android `build/build.sh` 提前收缩的 `PATH` 中用 clang-12 编译 host 工具时报 `Executable "ld" doesn't exist`，其后生成 `flask.h` 失败。
- 更早的 [Run #38128504763](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/38128504763) 是 BakaSU 与 SUSFS 的独立兼容性门禁拒绝：`susfs_compat.mk: Please wait susfs update`。最新 Run 已跨过该阻断点。**绝对不应删除兼容门禁或伪造 SUSFS 能力来换取“成功”。**

## 为什么不直接改原工作流

`.github/workflows/kernel-custom.yml` 与 `zzh20188/GKI_KernelSU_SUSFS` 上游 dev 的文件哈希完全相同；`.github/workflows/build.yml` 也属于上游共用路径。本项目上游隔离策略要求这两条路径随上游同步，因此不能直接在里面加入私有补丁。

本修复新增两条**本仓自有、非上游同名路径**的独立工作流：

- [`kernel-custom-fork.yml`](../.github/workflows/kernel-custom-fork.yml)：**Android 内核构建-自定义（本仓隔离修复版）**。原来的构建选项、自动版本解析、Manager 构建入口都保留，但调用本仓自己的 `build-fork-custom.yml`。
- [`build-fork-custom.yml`](../.github/workflows/build-fork-custom.yml)：由同一时间的原 `build.yml` 快照复制，只追加有限资源与 BBG host 工具修补。该副本由下文的每日自动同步与真实构建门禁维护；上游未更新时不重复编译，冲突时保留已验证版本。

## 改动及安全范围

| 补丁 | 具体行为 |
|---|---|
| 修复 BBG clang-12 找不到 `ld` | 在 **Runner 内下载的 Android 源码树** `build/build-tools/path/linux-x86` 中，仅当原本不存在可用 `ld` 时建立指向 `/usr/bin/ld` 的链接；不会写仓库跟上游同步的文件；已有有效 linker 原样保留，坏链接/缺 host ld 直接失败 |
| 降低资源峰值 | `JOBS=2`、`MAKEFLAGS=-j2 -l2`、`NINJAFLAGS=-j2`；普通构建按磁盘余量选择 0/8/12/16 GiB；K50 Pro 专用构建最高 32 GiB，编译 scope 资源不足则拒绝继续（详见上方最新策略） |
| 延长运行边界 | 普通构建 Job 上限 360 分钟、单次 120 分钟、最多两次尝试；K50 Pro 专用为 Job 90 分钟、外层 55 分钟、独立编译进程 48 分钟，单次执行；仅自动同步严格匹配异常时允许定向重试一次 |
| 保持可刷内核特性 | 不关闭 SUSFS、BBG 或 LTO，不跳过 KMI/ABI、编译器、Image 的原有门禁，也不修改任何用户的设备 |

## 操作和验证

进入 [**Android 内核构建-自定义（本仓隔离修复版）**](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/workflows/kernel-custom-fork.yml)，在 `dev` 上按设备需要选择功能。历史验证组合为 5.10 / 2024-05 / BakaSU，Run 41239924766 已完成编译和产物上传，用户已确认红米 K50 Pro 刷入成功，无需重复最初失败排查。

`generic-custom-fork-guard.yml` 会持续检查 YAML、Shell、host linker 的缺失/坏链接/可执行权限，以及新旧 workflow 选择项一致性，并拒绝改动上游共用路径。它**不是真实完整内核编译**。

**关键边界：**10 月 25 日的 Runner shutdown 不是可复现的 kernel C 编译错误，资源修复能减少常见的内存/时间风险，但不能保证不会再次遭遇 GitHub 的基础设施中断；最终只能以新入口对应真实编译 Run `conclusion=success`、Image/ZIP 有效和上传成功为准。隔离版后续已由 Run 41239924766 完成真实编译，用户已确认红米 K50 Pro 真机刷入成功；该结果不能推及所有其它设备。

## 2026-11-16：原版 #112 / 隔离版 #4 回归排查

- [上游原版 #112](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43882343458)：BBG 宿主编译曾输出 `clang-12: error: Executable "ld" doesn't exist!`，但后续内核仍进入 `LTO vmlinux.o`，最终 GitHub 报 Runner 收到 shutdown signal。不能把它误诊为普通内核 C 编译错误。
- [隔离版 #4](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43885825971)：已通过依赖同步、补丁集成和 host ld 准备，进入 `编译内核` 后运行异常结束；GitHub Job 的日志端点当时返回 `BlobNotFound`，且步骤状态没有正常结束回执。因此没有足够日志证明是 OOM、LTO 代码报错或 GitHub 底层宿主故障。
- **对照**：[隔离版 #3](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43014413241) 在 2026-11-11 编译成功，最终配置真实包含 `CONFIG_LTO_CLANG_FULL=y`，并在编译前成功启用 8 GiB swap。这证明我们不能为通过新编译而擅自切换 Thin LTO / LTO_NONE。
- 对比 #3 与 #4 的隔离版主工作流，主要变化是增加 fork 专属 SUSFS 兼容处理，不能仅据此认定 LTO 或内核源码回归。

### 本仓限定的增强

1. `prepare-lto-resources.sh` 普通构建按磁盘余量选择 0/8/12/16 GiB swap，K50 Pro 专用构建选择 0/8/16/24/32 GiB；只有 `swapon` 成功才报告启用。专用构建还必须通过 `run-k50pro-isolated-build.sh` 的独立 scope 容量及身份门禁，不能仅靠降低 JOBS 继续。详见顶部 2026-12-09 当前策略。
2. `monitor-lto-build.sh` 在编译期间持续采集内存、交换空间和磁盘余量：优先读取 cgroup v2，其次 cgroup v1；两者均不可用时明确标记 `memory_source=host_proc_only`，以 `/proc/meminfo`、`/proc/vmstat` 提供**宿主级趋势信息（不是单个 Job 的 OOM 证据）**。结果同时写入 Job 日志和 `build-logs/resource-samples.log`。
3. 资源步骤和监控注入同时固化在 `sync_fork_build.py` 的可逆叠加规则中；后续自动跟进上游时不会丢失，更不修改任何上游原文件。
4. **验证范围**：单元测试和隔离门禁通过只代表脚本安全；内核编译、构建产物、真机启动仍需新的真实 Run 单独验收。Runner 若在编译中直接被强制销毁，Job 后续的 Artifact 上传仍可能无法运行，不能宣称完全解决底层宿主故障。

## 2026-11-17：#5 完整构建验收与收尾结论

- **CI 已验证成功：**[Android 内核构建-自定义（本仓隔离修复版）#5](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43904918314)，运行提交 `e0df6147da6a93b91fcd28eac1d055f057255cda`，三个 Job 全部成功；Android 12 / 5.10.209 / BakaSU 完成内核编译、链接、Image 及 AnyKernel3 上传，另有 BakaSU Manager 和 SUSFS 模块产物。
- **编译一致性：**日志真实显示 `CONFIG_LTO_CLANG_FULL=y`，进入并通过 `LTO vmlinux.o`；启用 16 GiB swap，`JOBS=2`，磁盘剩余充足。新增修复保留既有 LTO 模式，不依赖禁用 Root、SUSFS 或 BBG 来规避编译失败。
- **未宣称的验收：**#5 是**编译验证成功**，并没有 #5 对应的新真机刷入记录。仓库 `generic-custom-route.json` 中的 `validated_kernel_run_id=41239924766` 仍指向此前已通过红米 K50 Pro 真机验证的版本；不因 #5 的 CI 成功而覆盖。
- **监控兼容性：**#5 宿主未暴露预期的 cgroup v2 `memory.current` 等文件，旧版监控因此留下 `unknown`。收尾补丁改为识别 v1/v2 并在不可用时使用**标注来源的宿主级 /proc 数据**，不会把宿主内存信息冒充为 Job 内存峰值；该改动仅增强诊断，不触及 kernel/编译输入。
- **历史权限故障（已解决）：**[上游自动同步 #23](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43904050708) 曾因缺少 `UPSTREAM_SYNC_PAT` 失败；2026-11-17 已通过真实写入和工作流触发权限验证。

## 2026-11-17：K50 Pro 自动构建功能组合已由用户确认

以下**仅针对红米 K50 Pro 的 Android 12 / 5.10.209**。用户确认自动构建当前固定勾选组合合适，后续自动跟进上游继续沿用这一组，不再擅自添加、关闭或更换功能。它与手动「Android 内核构建-自定义（本仓隔离修复版）」页面的默认选项不同，**不改手动入口的默认勾选**。

| 参数 | 已确认的自动构建值 |
| --- | --- |
| 内核 | `5.10`（Android 12，5.10.209） |
| 安全补丁级别 | `2024-05` |
| Root 变体 | `BakaSU` |
| KernelSU / SUSFS 模式 | `关闭`：表示不选「禁用SUSFS / 禁用KSU」，因此 Root 和 SUSFS 均开启 |
| KPM | `disabled (关闭)` |
| ZRAM 增强 | `true` |
| BBG 防格机 | `true` |
| Re-Kernel | `true` |
| NoMount | `true` |
| 网络增强 | `true` |
| CVE-2026-43499 修复 | `true` |
| DroidSpaces 补丁槽位 | `678` |
| DroidSpaces NTSync | `false` |
| 一加 8E `supp_op` | `false` |
| 上传模式 | `仅上传 AnyKernel3.zip`（Manager、SUSFS 仍按独立构建流程上传） |

**代码中的实际来源：**`scripts/generic-custom/run_auto_sync.sh` 与 `scripts/generic-custom/try_native_upstream.sh` 中固定传递的 `gh workflow run ... -f` 参数。两条路径均使用同一组用户认可的选项；以后若明确提出调整，必须保持两处一致并同步本文，**不得仅凭页面默认值推断或擅自变更用户的编译配置**。

**验收边界：**[隔离版 #6](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43923661383) 已于 2026-11-17 完整编译成功并产出 AnyKernel3，但它对应的 [自动同步 #24](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43923602520) 因编译期间上游 `build.yml` 再次更新，严格版本门禁拒绝将候选晋升至 `dev`；临时候选分支已自动删除。这属于安全门禁正确发挥作用，不是功能勾选导致的编译失败。**#6 仅证明编译成功，不代表真机刷入验证**；真机验证记录仍为 `41239924766`。

**PAT 验收：**[权限验证 Run #43923547837](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43923547837) 已证实 `UPSTREAM_SYNC_PAT` 能访问仓库、向临时分支写入工作流并触发 Actions；[上游原件同步 #1](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43923597156) 已成功。后续只需在令牌过期时轮换，不需要每次编译重新设置。

## 自动跟进上游（首次必须授权，之后无人值守）

**历史权限说明（2026-11-16，2026-11-17 已完成配置）：**此前 [K50 Pro 自动同步 Run #43882595245](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/43882595245) 因 GitHub 默认令牌缺少 Workflows 写入权限，无法推送私有 `build-fork-custom.yml`。完整上游自动同步由 `upstream-exact-auto-sync.yml` 实现，本仓共享文件仍由逐字节门禁保护。

请先在本仓仓库 GitHub **Settings → Secrets and variables → Actions → New repository secret** 配置 **`UPSTREAM_SYNC_PAT`**。建议创建一个 **Fine-grained personal access token**，仅授权 `wekingchen/GKI_KernelSU_SUSFS`，权限要求：

- **Contents**：Read and write（创建和合并上游同步提交）
- **Workflows**：Read and write（修改私有 Actions 工作流文件）
- **Actions**：Read and write（调用 workflow_dispatch 并读取构建结果）
- **Pull requests**：Read and write（自动创建同步 PR）

使用最短合理有效期，并在到期前轮换；不要把 Token 粘贴到聊天、代码或 Action 日志。授权后分别从工作流页面手动运行一次验证。**未配置或授权不完整时自动同步会明确失败，不会修改已验证的 OS4 LKG 或已部署的内核。**



已新增 [`红米 K50 Pro / 上游构建依赖无人值守同步`](../.github/workflows/generic-custom-auto-sync.yml)，在仓库默认分支 `dev` 上**每天自动检查一次**（UTC 03:17；北京时间 11:17），也支持手动检查，但完成首次授权后常规操作不需要人工启动。上游未变更时立即结束，不会浪费约 40 分钟重新编译。

具体机制：

1. 从 `zzh20188/GKI_KernelSU_SUSFS` 的 `dev` 抓取最新 `.github/workflows/build.yml`，与上次记录的**精确 Git blob SHA** 对比，获取上次原文件作为三方合并基线。
2. 从当前 `build-fork-custom.yml` **可逆还原**本仓之前的定制基线，对上游差异进行真正的三方合并，然后按固定规则重放 BBG host `ld`、JOBS、swap、超时等已验证补丁，不简单覆盖、不删除本仓既有定制。
3. 对生成版本执行 YAML、shell、补丁可逆性、上游隔离和恶意/冲突数据自动测试。遇到冲突、失去补丁锚点、版本来源不一致或安全门禁被移除，立即失败，**继续使用旧的稳定 `dev`**。
4. 只在候选临时分支发起与 [成功 Run #41239924766](https://github.com/wekingchen/GKI_KernelSU_SUSFS/actions/runs/41239924766) **相同功能组合**的 Android 12 / 5.10.209 / BakaSU 完整内核构建（包括 SUSFS、BBG、NoMount、Re-Kernel、DroidSpaces、网络增强、CVE）。
5. GitHub 实际构建结果为 `success`，且目标构建 Job 与 AnyKernel3 Artifact 均成功后，再次验证 `dev` 和上游 SHA 未在运行期间变动。只有全部通过才把**生成的隔离版**与 SHA 元数据快速推进到 `dev`，不改上游共用 `build.yml`、`kernel-custom.yml` 或其它共享路径。
6. 任务结束自动核验并清理临时候选分支。失败只保留 GitHub Actions 日志与失败结果，以备追查；下一轮可自动重新尝试，无须你手动合并 PR。

**边界：**这套机制可以对安全可合并且能通过实际构建的上游更新实现无人值守自动跟进；**不能**安全地承诺无论上游怎样不兼容都自动修好并刷机。冲突、新版本编译失败、GitHub Runner 故障、GitHub 仓库策略阻止写入、或未来上游彻底改写工作流时，系统会拒绝发布有问题的版本，保留旧版稳定构建入口并输出失败原因。它永远不会自动把编译产物刷入红米 K50 Pro，真机长期可靠性仍需与编译成功区分。

版本来源与本仓私有基线的 Git blob SHA 记录在 `.github/config/generic-custom-upstream-sync.json`，同步脚本和回归测试在 `scripts/generic-custom/`，不会成为上游仓库的同名脚本。私有构建工作流更新后仍保留你现在使用的单独入口 `kernel-custom-fork.yml`。

## 已废弃方案（仅记录决策，不再执行）

2026-11-21 明确取消「上游构建恢复后自动停用隔离版」策略。旧 `try_native_upstream.sh` 不再承担自动切换；不要复活旧方案。历史过程可查 Git 历史，保留用户确认过的来源 Run `41239924766`。

## 2026-11-30：K50 Pro DroidSpaces 全功能专用模式

**新增选项：**原隔离版入口的 DroidSpaces 选择 `678-k50pro-full`。普通 off/678/123/345 和默认选项不变。仅用于 matisse 的 android12 5.10.209、2024-05 内核基线（实际验收 ROM 为 OS2.0.6.0.ULKCNXM / Android 14）；完整参数仍使用上表（将 DroidSpaces 选项改成新专用值），默认构建时间、空自定义版本。其他组合明确拒绝，而不是静默改变用户选择。上游自动同步改用此真机已验收组合；基准（可复用）和候选均通过构建日志检查、7171 个导出 CRC 及七种结构布局门禁才生成专用 AnyKernel3。普通构建路径、上游原件和小米17 Pro OS4 不受影响。

用户 2026-11-30 确认 r2 安装后持久启动、Root、SUSFS、NoMount、Re-Kernel、容器启动、真实 CPU/进程限额及 Macvlan 通信、Wi-Fi/蓝牙/移动网络/相机和日常使用均正常。net_prio 槽位被 PIDs 取代，不能用于依赖 net_prio 的设备。参考 [验收记录](k50pro-droidspaces-validation.md)。

正式输出仅在门禁通过后提供 `K50Pro-DroidSpaces-Full-AnyKernel3.zip`；安装器仅允许 matisse 与 5.10.209-android12-9 内核基线、已启动 Android 环境及明确的当前 A/B 活动 boot 分区；目标必须匹配活动槽，校验候选 Image、当次分区与完整 dump、写后读回。不固定 ROM 版本、Android 版本、块设备节点、分区大小或某次 boot 哈希；ROM/版本后缀不同于真机验证组合只提醒风险，不保证新固件 OEM 模块兼容。安装前请备份当前活动 boot 分区并校验哈希。任何新构建都应保留备份，不能仅凭静态检查宣称新二进制已真机验证。fastboot boot 在本机返回 unknown command；恢复使用对应活动槽的已核验 boot 备份，不随意切换槽位。
