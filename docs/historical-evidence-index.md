# 历史证据索引（非现行操作说明）

当前状态只看 [开发交接](ai-development-handoff.md) 与 [OS4 入口](pandora-os4-guide.md)。保留以下文档是为了追溯失败、恢复与实机证据，不是要求重做旧实验。旧版本的「当前」「待处理」均以原记录日期为准。

| 主题 | 历史材料 |
| --- | --- |
| OS3 退役与失败回退 | [OS3 历史](xiaomi-sm8850.md) |
| 11 月初合成测试、审计和清理 | [合成验证](xiaomi-17-pro-os4-synthetic-validation-2026-11-01.md)、[三阶段整改](pandora-os4-audit-stages-2026-11-02.md)、[维护](pandora-maintenance-2026-11-02.md)、[0.11 清理](pandora-ota-0.11.0-maintenance-audit.md) |
| OTA App 历史真机 | [11-02 验收](pandora-ota-real-device-verification-2026-11-02.md)、[D02](pandora-ota-d02-real-device-2026-11-15.md)、[V2 第四阶段](pandora-ota-v2-phase4-real-device-smoke-2026-11-23.md)、[V2 最终审计](pandora-ota-v2-final-audit-2026-11-23.md) |
| SUSFS | [优先 UID 兼容](pandora-os4-susfs-priority-uid-compat-2026-11-11.md) |
| OS4.0.6 | [OEM ABI 审计](pandora-os4-406-oem-abi-audit-2026-11-21.md)、[Rust Binder 路线](pandora-os4-406-rust-binder-routes-2026-11-21.md)、[实机模块证据](pandora-os4-406-live-module-evidence-2026-11-21.md)、[全功能运行时](pandora-os4-406-full-feature-runtime-audit-2026-11-22.md)、[真实阻断回放](pandora-ota-v2-real-evidence-replay.md) |
| OS4.0.8 | [兼容基线](pandora-os4-408-compatibility-baseline-2026-11-28.md)、[#43 真机证明](pandora-os4-408-run43-persistent-validation.md)、[结项](pandora-os4-408-closure.md) |
| K50 Pro | [DroidSpaces 验收](k50pro-droidspaces-validation.md)、[隔离构建及失败历史](generic-custom-build-fork.md) |

2026-11-01 的简短全链审计快照已并入本索引和现行指南，原文见 Git 历史。保留其原始 Run 引用：R62 Gen4 来源 41265596768、晋升 41266571030。其关键安全边界仍然有效：活动镜像不自动等于原厂，CRC/vermagic 不是完整兼容证明，用户反馈不是远程硬件证明，未验证包不是 LKG，新 OTA 不静默退回旧 R62，公开前须回检归档资产。历史合成验证不代表真机验证。
