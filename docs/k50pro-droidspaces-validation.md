# K50 Pro DroidSpaces 隔离实验

范围：Android 12 / 5.10，仅 experiment/k50pro-droidspaces-full，必须启用 DroidSpaces；不修改上游共用工作流，不自动晋升，不发布 Release。

当前阶段：joint-probe。第五轮 Run 46343600493 完成，CFS sidecar 已消除 54 个 CRC 差异，7171 个导出全部一致。

模式文件 k50pro-droidspaces-mode：
- baseline：不增加配置，保存真实配置和 Module.symvers。
- macvlan：仅增加 CONFIG_MACVLAN=y。
- pids-probe / cpu-probe / full-probe：直接配置实验，仅编译取证，上传证据后阻止打包；不是可刷机方案，也不是 OS4 KMI 槽位移植。
  
对比相同源码及组件版本的 baseline / probe 的导出符号 CRC、原厂模块依赖及结构布局，再决定是否移植 net_prio 槽位方案或处理 CPU 调度器布局。必须核查 net_prio 实际使用情况。不能以 /proc/config.gz（现有工作流存在 stock config 伪装）代替实际构建配置。保留 K50 Pro 既有稳定包，最后实机验证三项运行能力及 Wi-Fi、通信、Root。

现阶段未验证厂商模块 ABI、未解决 PIDs 和 CPU KMI 兼容、未合并 dev。

## 自动实验入口

仅实验分支上的 push 触发 K50 Pro / DroidSpaces 隔离实验，先运行回归测试再调用原有隔离构建工作流，沿用 5.10.209 / 2024-05 / BakaSU / 678 参数。无自动 Release 或合并。证据包中增加真实配置、源码版本及已跟踪差异摘要。

下载 baseline 和候选的实验证据后，运行 `python3 scripts/generic-custom/compare-k50pro-abi.py baseline_dir candidate_dir`。返回 0 仅表示未观察到已有导出变化，1 表示存在导出回归，2 表示证据无效或输入不一致。未跟踪文件、OEM 模块和运行时结构布局仍需单独验证。

## 第二轮：基线与源码取证

以相同构建参数、不新增三个可选配置构建对照组。自动下载第一轮证据，比较真实配置和导出 CRC。输入不一致则报告不可对照，不得宣称兼容。额外保存 5.10 实际构建树的 cgroup 与调度器源码及定位日志，为 PIDs 槽位方案和 CPU 带宽限制提供精确补丁锚点。未修改 PIDs/CFS 源码；本轮不要求刷机。

## 第三轮：PIDs 槽位复用探针

基于第二轮实际日志及 AOSP 5.10 对应源码核对，移植 OS4 已验证的 net_prio KMI 身份复用思路：保留 CONFIG_CGROUP_NET_PRIO=y、CGROUP_PIDS=n 与原有子系统枚举和静态键，替换构建对象并在早期初始化时将运行时名称设为 pids。明确牺牲 net_prio 控制器原功能；须确认 OEM 不依赖。实际配置与源码断言、导出 CRC 对照、补丁锚点测试均是门禁。第三轮仅供编译取证，打包门禁预期将 build 标记失败，compare-pids 仍运行。CPU limit 另行处理。无真机兼容承诺。

## 第四轮：CPU limit 独立探针

仅启用 MACVLAN 与 CFS_BANDWIDTH，不叠加 PIDs 槽位改造，以隔离 CPU 配置影响；使用第二轮基线做 CRC 对照。AOSP 5.10 的 cfs_bandwidth、task_group、cfs_rq 存在配置相关布局变化，CRC 一致也不能视为 OEM ABI 安全。若环境具备 pahole 和 vmlinux 则保存类型布局证据。探针正常跳过全部 Boot/AnyKernel3 生成及上传步骤，不再故意制造失败；未知模式仍失败关闭。尚不授权刷机。

## 第五轮：CFS 带宽独立状态实验

保持 5.10 原有空 cfs_bandwidth 字段、cfs_rq 的原有布局，使用 task_group 的 Android KABI reserve 存储指针。新增带宽状态和每 CPU 队列状态独立分配，不占用 vendor/OEM 数据，不修改 CRC。保留原有调度、限流和定时器算法，重接访问、队列遍历及分配释放生命周期。仅为编译和 ABI 探针，结构布局、生命周期和真机均未验证，禁止生成刷机包。源码锚点不匹配时停止，不进行宽松替换。

## 第六轮：三项联合与实际结构布局

同一 workflow 并行构建 baseline-layout-probe 和 joint-probe，均为非刷机证据包。联合模式使用 Macvlan、PIDs 槽位、CFS sidecar；检查实际 Kconfig、源码断言和七种结构的 pahole 布局；同轮对比导出符号及结构成员偏移、大小。布局解析保守，证据缺失或不能确认 reserve 对应关系时阻断，需人工复核，不自动放行。CRC 与布局一致仍不能证明 PIDs/net_prio 语义和调度器生命周期在真机正常。

## 第六轮第二次运行专项复核

Run 46347511646 attempt 2 的两组构建均成功，7171 个导出全部一致，七种结构大小一致且已解析成员偏移没有差异；仅 task_group 的 KABI reserve 匹配判定失败。追加只读复核工作流，直接下载原有两个证据包，输出原始 task_group 布局和槽位坐标，不重复构建，不修改内核，不自动放行。待证实后再准备 fastboot boot 专用镜像；不套用 pandora 模板。

专项复核 Run 46357771459 已输出原始 pahole 证据：旧 reserve1 和新指针及 union 均位于 400/8，后续 reserve2/3/4 为 408/416/424，结构总大小 448。工具因 pahole 额外输出无外层坐标的相对偏移复本而拒绝。仅接受紧邻的、声明和嵌套完全相同的无外层坐标复本；第二个实际有位置的 union 仍拒绝。原始日志布局作为回归 fixture。再次专项复核，无内核改动或重编译。

## 临时启动准备

专项复核 Run 46358126005 已成功：64 tests、CRC 7171/7171、LAYOUT_MATCH、两个退出码均为 0。上一轮未保存内核 Image；新增联合构建 raw Image/原生 LZ4/gzip 导出，校验 ARM64 magic、版本标识、解压后与 raw Image 完全相同和 SHA256，只有同轮 CRC/布局门禁通过后才发布 K50Pro-FASTBOOT-BOOT-ONLY-materials。材料不是 boot.img，不允许 flash，不提供 AnyKernel3。必须先取得 matisse 当前稳定 boot 镜像并核对 header/ramdisk/压缩格式、启动参数、分区尺寸和设备身份，再本地重打包临时启动；禁止把含用户设备 ramdisk 的 boot 上传到公开仓库。厂商模块依赖、net_prio 功能牺牲和 CFS 生命周期需真机验证。

## 临时启动材料恢复

Run 46358599684 两份内核均编译成功，联合证据（artifact 15349863681）包含 raw Image、Image.gz、Image.lz4 和结构布局；失败仅发生在 LZ4 校验。Linux 5.10 cmd_lz4 使用 legacy stream 加 little-endian size_append。严格验证 magic 和尾部原始长度，只从解码输入去除四字节，保留原始 Image.lz4，逐字节与 Image 对照。独立恢复工作流重用同轮两份证据，不重复编译，不改变内核或放宽 ABI 门禁。实机 matisse OS2.0.6.0.ULKCNXM Android 14 当前 slot_b，boot_b；net_prio hierarchy 0，存在 MT6983 厂商 scheduler 等模块。仍需本地验证 boot 模板与临时启动支持。

## 真机测试改用 AnyKernel3

matisse 当前 bootloader unlocked=yes、slot b，fastboot boot 传输成功但 boot 命令返回 unknown command；未执行内核。用户同意改用 AnyKernel3 单槽位持久安装实验。原 boot_b 备份 67108864 字节，SHA256 bac3a4b08c1ad7ec8975c4cddecaf54e7ed241143e1fefd87bc0df506fa46cdd。仅复用此前真机验证的 Run 41239924766 安装器和 Run 46362049254 已验证的 raw Image；不重复构建。安装前强制核验设备、系统版本、活动槽位、分区路径、尺寸和全分区哈希，限制为正常 Android 下安装。仍待实际打包和真机验收；失败时进入 bootloader，确认 matisse 后 fastboot flash boot_b K50Pro-OS2.0.6-boot_b-stable.img，再 fastboot reboot。实验分支不合入 dev。

## AnyKernel3 r2

r1 工作流 46364148389 打包成功，但真机 Android 内核管理器运行时 BOOTMODE 非 true，被额外保护误拦截。尚未进入 split_boot/flash_boot。r2 不依赖启动器传入 BOOTMODE，改用 sys.boot_completed=1、zygote 服务 running、/data/adb 存在及非 postinstall 环境；保留全部设备/系统/槽位/分区/原始备份/候选哈希检查，新增刷写后读回校验。内核不变，复用原始材料，不重编译。新增模拟启动环境回归测试。仍需真机测试。

## 2026-11-30 真机启动与功能检测验收

- AnyKernel3 r2：Run 46364860303 成功，artifact 15351996472；安装后用户确认 DroidSpaces 原来三项红叉（Macvlan、CPU limit、Process limit）全部绿勾。
- 真机 ADB：sys.boot_completed=1，slot=_b，uname=5.10.209-android12-9-gf0826289c516，su uid=0、context=u:r:ksu:s0。
- /proc/cgroups：原 net_prio 已替换为 pids，hierarchy=0、enabled=1；cpuset、cpu、cpuacct、blkio、memory、freezer 仍存在。内核版本号相同不代表未更新，pids 控制器是运行时识别证据。
- 对刷入前后两份完整 /proc/modules 按模块名及大小进行程序化比较：384 对 384，缺失 0、新增 0、大小变化 0。MT6983 scheduler、cpuqos_v3、mtk_core_ctl、cpufreq_sugov_ext、Wi-Fi、蓝牙、GPU、相机、基带模块均已加载。引用计数和模块实际业务功能不等于已完整验证。
- 当前结论：真机持久安装后启动、Root、控制器注册、DroidSpaces 能力检测与已加载模块清单验收通过。尚需实际容器 CPU 配额、PIDs 限制和 Macvlan 通信行为、SUSFS/NoMount/Re-Kernel、系统日常功能及持续运行验证。net_prio 原功能被替代，需在最终用户文档中说明；不得默认影响通用 Android12 GKI 或小米17 Pro。保留原 boot_b 备份、实验分支及关键证据。正式合入前需设计显式 K50 Pro 专用适配入口并复核上游同步兼容，禁止将实验工作流原样合入 dev。

### 最终验收
用户明确确认所有实际功能测试通过：DroidSpaces 容器实际启动正常；Wi-Fi、蓝牙、移动网络、相机正常；日常使用无异常重启、卡顿或异常发热；SUSFS、NoMount、Re-Kernel 正常；容器 CPU 限流及进程数量限制实际生效；Macvlan 网络通信正常。2026-11-30，r2 已真机验收，开始正式工程化。后续构建静态验收不是新的真机验收。

## 正式版工程化验收

- 正式内核构建 Run 46367753883：基线与联合候选均完整编译成功；7171 个导出符号及七种关键结构布局一致。末尾日志下载被 GitHub CLI ANSI 控制字符保护拒绝，而非内核、ABI 或实际日志证据失败。
- 修复提交 639deb93e51642021d44f789473557189983a918，正式包恢复验证 Run 46374174446 成功；直接复用上述两份证据，核对构建相关文件未变化，66 项回归测试、完整日志、CRC 与结构布局、Image 压缩及哈希、AnyKernel3 打包全部通过。正式包 artifact 15355194071，内层 ZIP SHA256 a96a05b533962e0a2655f7d1eb33ab0f6d0dd2d4db94ec7c1feab7d6ad79a43a。
- 正式安装门禁动态识别 A/B 活动槽与 boot 分区，保留设备 matisse、5.10.209-android12-9 基线、分区目标一致性、镜像/备份 dump 哈希与写后读回；不同 ROM、Android 版本、内核版本后缀仅提示风险，不能视为新固件已经真机验证。安装前保留活动槽的可恢复 boot 备份。用户已验收的 r2 与新正式包的运行验收不可混为一谈，暂不要求再次刷机。
- 恢复专用工作流仅用于一次性验收，从正式合入的文件树移除；保留上述实际运行证据。正式构建只通过原有隔离入口专用选项调用，不因普通 push 反复编译。
