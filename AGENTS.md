# 本仓开发约定（AI 与人工共同遵守）

先读 [AI 开发交接](docs/ai-development-handoff.md)，再读对应功能文档与最新 dev 源码。当前任务以用户最新指令为准；不要仅凭旧聊天、旧文档或历史 Run 推断状态。

- 本仓 dev 是上游 zzh20188/GKI_KernelSU_SUSFS 的完整原件镜像加独立扩展。先核对上游文件清单；不得修改、删除上游共享路径，包括根 README、README-EN、CODE_OF_CONDUCT、docs/advanced-features* 及上游 Actions。只改本仓新增文件、Runner 临时源码或补丁。详见 [隔离规则](docs/upstream-exact-mirror-policy.md)。
- 区分 pandora（小米 17 Pro，OS4）和 matisse（K50 Pro）；不能互用内核、ABI 门禁、分区镜像、配置或真机证据。
- 编译成功、静态 ABI 通过、临时启动、持久安装、用户实机确认、LKG 归档是不同证据等级。禁止放宽门禁、伪造真机证明、自动刷机、跨 OTA 回退旧内核或未经用户确认晋升。
- 先检查 dev、开放 PR、当前构建、指针及实际证据，再开最小开发分支；针对改动测试，真实 CI 通过后合入；如无权限或未完成，明确说清。不要把未执行任务写成成功。
- 结项时更新交接/指南、核对文档链接与代码；仅清理已合入且不再使用的临时分支和无用 CI，保留正式构建、真机验收、LKG/Release、采集及被引用证据。不得输出 PAT、签名密码或用户设备私密镜像。
- 用户偏好：中文、操作入口少且明确、App 原生一致 UI、保持原有操作习惯；新功能实际完成再报告，未验收单独标记。

当前工作与待验收项目只在 [交接文档](docs/ai-development-handoff.md) 集中维护；机器身份以 .github/config 指针及真实 Release/Actions 为准。
