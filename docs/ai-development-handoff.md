# AI 开发交接（2026-11-30）

## 先确认现状，不从零开始

仓库 wekingchen/GKI_KernelSU_SUSFS，主开发分支 dev，上游 zzh20188/GKI_KernelSU_SUSFS。读 [AGENTS.md](../AGENTS.md)。本文件是导航和任务交接，不是机器可用性证明；每次接手先查 dev HEAD、开放 PR、正在跑的 Actions、当前指针、最近用户验收。不要把下面的日期快照当成永久状态。

| 子系统 | 已确认状态 | 尚待验证 |
| --- | --- | --- |
| 小米 17 Pro pandora | OS4.0.8.0.XBLCNXM / Gen8；#43 原始包 Run 46160899301，两次持久重启，晋升 #10 Run 46229834123；公开归档 Gen8。uname 6.12.69-android16-6-g43b5ab7e247d-abogki561813157-4k | 任意新构建需独立实机验证 |
| NoMount | PR #167 已合入 9264faca303b5566f61dc60b8116641e3af2262d；真实 Git 历史回归及隔离 CI 通过；临时分支/CI 已清理 | 完整编译和真机检查正确计数；不能要求与 K50 Pro 的 796 一致 |
| K50 Pro matisse | PR #166 正式工程化；r2 真机容器、CPU 限额、PIDs、Macvlan、Root/SUSFS/NoMount/Re-Kernel 与日常功能通过；隔离版为长期默认 | dev 手动构建按输入复用已验证基准，自动同步仍双路编译。待核对首次保存及相同输入下跳过基准编译，见隔离构建指南。新包需独立真机验证 |
| OTA 助手 | 源码 0.16.3-dev / versionCode 40；工作台、四镜像备份、记录/本地删除、诊断补采、可信状态与恢复逻辑已实现；历史基础功能实机验收，最新签名 APK/模拟器证据见项目记录 | 下一次真实 OTA 从重启前备份至 LKG 的端到端验收，实际 ABI_BLOCKED 补采闭环；未完成不得宣称已实机通过 |

## 权威来源（按任务找文件）

- [当前 OTA LKG](../.github/config/ota-lkg-current.json)：稳定身份、来源 Run/SHA、组件、归档和复现指纹；[开发指针](../.github/config/ota-development-current.json)：当前 OTA 兼容开发基线，不能与 LKG 混淆；[旧 R62 指针](../.github/config/pandora-os4-full-parity-lkg.env)：历史兼容，不覆盖当前 Gen8。
- [Gen8 真机证明](pandora-os4-408-run43-persistent-validation.md)、[持久包门禁](pandora-os4-408-gen8-custom-route.md)、[结项记录](pandora-os4-408-closure.md)、[Gen8 正式归档](https://github.com/wekingchen/GKI_KernelSU_SUSFS/releases/tag/pandora-os4-lkg-gen8)。OTA 变化必须独立核验 Build/stock SHA/GKI/ABI/真实加载模块。
- [K50 Pro 路由](../.github/config/generic-custom-route.json)、[隔离构建](generic-custom-build-fork.md)、[真机及实验记录](k50pro-droidspaces-validation.md)。上游 dev 变化才触发隔离同步候选，保留用户确认功能组合；不再自动切回原版。
- [App 当前说明](../tools/pandora-ota-companion/README.md)、[版本源码](../tools/pandora-ota-companion/app/build.gradle)、[MainActivity](../tools/pandora-ota-companion/app/src/main/java/com/wekingchen/pandoraota/MainActivity.java)。页面帮助、版本、签名升级说明必须同步，UI 遵守 README 的尺寸及交互约定。
- [操作总入口](pandora-os4-guide.md)、[工作流分类](pandora-workflows-2026-11-23.md)、[OTA 用户指南](xiaomi-17-pro-os4-firmware-upgrade-stock-input-guide.md)、[ABI 阻断恢复](pandora-ota-v2-recovery-playbook.md)。

## 开发路径与技术边界

| 任务 | 关键入口 |
| --- | --- |
| pandora 功能构建 | .github/workflows/xiaomi-sm8850-os4-custom.yml → scripts/xiaomi-os4/resolve-stable-upstreams.sh、build-r62-features.sh、apply-os4-selected-extras.sh |
| OTA 输入/候选/反馈 | pandora-os4-ota-mobile-intake.yml → xiaomi-sm8850-os4-ota-auto-candidate.yml → xiaomi-sm8850-os4-ota-test-feedback.yml；诊断、阶段状态与恢复是独立通路 |
| LKG 晋升 | xiaomi-sm8850-os4-promote-lkg.yml → scripts/xiaomi-os4/run-cross-ota-lkg.sh、cross-ota-lkg.py；跨 OTA 按原始构建 source_head_sha 复现；旧 R62 按历史模式复现 |
| K50 Pro | kernel-custom-fork.yml → build-fork-custom.yml / k50pro-droidspaces-full.yml / get-manager-fork.yml；scripts/generic-custom/ 保存专用补丁与 ABI/布局/包检查 |
| 上游同步 | upstream-exact-auto-sync.yml 与 generic-custom-auto-sync.yml；UPSTREAM_SYNC_PAT 已设置，不索要或展示值；必须保留上游原件 |
| App | tools/pandora-ota-companion/ 原生 Java、Gradle；固定签名 APK、模拟器与接收契约门禁 |

NoMount：OS4 自定义解析正式 Release，K50 Pro 调上游 dev；上游 Makefile 用 git rev-list --count HEAD，旧浅克隆产生 1。新 OS4 默认完整历史、仍锁 SHA，记录 NOMOUNT_HISTORY_MODE/COUNT；旧 LKG 不静默改变二进制。任何组件更新导致新 Image 都不继承旧真机结论。

DroidSpaces：K50 Pro PIDs 复用 net_prio，CFS sidecar 保持 OEM 布局；不用于其他机型。matisse fastboot boot 实测 unknown command；只能按已审核安装包和活动槽备份恢复，不能照搬 pandora fastboot boot 路线。pandora EEXIST Rust Binder 兼容仅限确切 OTA 和 C Binder 运行时证据，不能一概禁用 Rust 或合并 zsmalloc 双来源。

## 测试与交付

- OS4 改动先运行受影响 Python 单测及 bash -n；NoMount：python3 scripts/xiaomi-os4/test_nomount_history.py -v；以 .github/workflows/pandora-os4-compat-custom-build-route-tests.yml 和 xiaomi-upstream-isolation-guard.yml 的完整实际 CI 为准。
- K50 Pro：python3 -m unittest discover -s scripts/generic-custom -p 'test_*.py' -v；实际构建还须对应 CRC/布局/AnyKernel3 门禁。App：签名 APK、模拟器、手机接收契约、异常路径；设备端真实反馈由用户确认。
- 每次新 OTA：更新器下载完成未重启先备份目标槽四镜像并导出；保留原始 init_boot，修补目标版并启动新槽，再 App 只读采集/上传、候选 ABI/补采、电脑临时启动或经审核的同 OTA 持久路径、功能验证、用户确认晋升。App 不写分区、不执行 fastboot、切槽、重启或自动晋升。
- Windows 用户使用 D:\platform-tools 中 adb/fastboot；尽量给可复制命令，先读实际身份、槽、版本，禁止猜测分区路径。真机验证包括 Root、SUSFS、NoMount、DroidSpaces、Re-Kernel、BBG/模块来源及日常功能；实际使用结果以用户反馈为准。
- 合并前查 PR 差异与全部相关 CI；合并后核对 dev、文档状态，精确清理已合入临时分支及无附件冗余 CI，保留实机证据与稳定归档。无权限时报告阻塞，不伪造执行结果。

## 历史证据如何使用

[历史证据索引](historical-evidence-index.md) 记录旧实验、失败原因与恢复材料。历史文档可包含当时的「当前」「未完成」等字样，只代表其记录日期，不是今天的任务清单。旧 OS3/Gold、R62、Gen5–7、失败的自动切回上游策略不复活。历史原始 Run 与引用哈希不得因文档整理而误删。

## 下一次会话应从哪里继续

用户提出的最新任务优先。若无新任务，NoMount 修复已合入并清理，无需重复修改；等待下一次 OS4 自定义构建核实 build-metadata.txt 中的完整 SHA、history mode 和真实提交计数，确认 ABI 与包门禁后再由用户测试。OTA V2 的后续真实 OTA 验收不是要求用户现在强制升级。每轮有新结论后更新本节与对应指南，不在多个文件复制易变的 Run/版本号。
