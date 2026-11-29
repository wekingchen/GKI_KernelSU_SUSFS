# OS4.0.8 #43 真机稳定内核证明

用户两次普通重启后均报告 Android 启动完成、Slot A、内置 Root、C Binder、BBG、vendor 三个内存模块正常；Rust Binder 与 KernelSU LKM 未加载。两次 boot_a 完整 SHA256 均为 `73d6c3ebd9670f338ffa4e95527073b2393b2dc7ff272306f1c47ef2db3ed8b5`，与服务器实际 repack 一致。第二次明确确认 OS4.0.8.0.XBLCNXM，SUSFS、NoMount、DroidSpaces、Re-Kernel 观察正常。首次输出未直接读取 OS build；两次均未重新读取 cmdline 或 GNU Note，不将临时启动证据冒充为持久重启时直接测量。

- 原始功能构建 #43 / Run 46160899301 / Artifact 15270710215 / Image `8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5`。
- 持久安装包 Run 46227830393 / Artifact 15297105301 / ZIP `87fb098ff55232001c3f0f62c7ede21a91e89d3f7dc6d82b0b37fd61f1f59703`。
- 38,531 有效 OEM imports，0 unresolved / CRC mismatch / provider ambiguity / failed modules。
- 原始安装包只接受精确 stock boot_a，不能当作通用升级包，也不允许直接 fastboot flash。
- 用户真机条件已满足；正式 Gen8 必须经过原有独立复现及 Release 下载回检后才更新 LKG 指针。Gen7 保持直到晋升事务成功。原始安装包和 CI 复现产物严格区分。
- 仅对 exact #43 (push, dev, 原 head 和 Artifact digest) 增加晋升例外，正常手动晋升入口不变。
