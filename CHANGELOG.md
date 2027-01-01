# 更新记录

本文件记录本项目的重要变更。版本号规范：`v主版本.次版本.修订号`。

---

## v0.0.7

本轮修复 `adb tcpip` / `adb connect` 产生的 `ip:port` 条目被误判为第二台真机的问题
（同一台手机 USB + tcpip + 无线调试三条 transport 并存时拒绝操作）；单测 184 例。

### 修复

- **`ip:port` 形式的网络 transport 被当成第二台真机**：`adb tcpip` / `adb connect`
  产生的 `ip:port` 条目既不是 USB 序列号也不带 mDNS 后缀，`pick_adb_serial` 会把它
  算作第二台设备，导致同一台手机（USB + tcpip + 无线调试三条并存）被误判为「多台设备」
  而拒绝操作。现把 `ip:port` 也归为网络条目：USB 唯一时仍选 USB；只有网络条目时
  同 IP 多条取第一条，多 IP 才判多台。

---

## v0.0.6

本轮聚焦多设备与机型安全：修复同一台手机 USB + 无线调试并存时 adb 报
`more than one device/emulator` 导致重启 / 操作全部失败的问题；为模式 11
「进入 Fastboot」补上去向判定与可调超时；为模式 3 旧版 KernelSU 流程补机型标注
与单步二次确认；修复 `su -c` 复合命令被设备端 shell 拆坏与安全模式标记检查权限不足；
同步 README 说明。单测增至 181 例。

### 修复

- **多设备下 adb 全部失败**：同一台手机同时开 USB 调试与无线调试时，adb 会列出两条
  transport，任何不带 `-s` 的命令都会报 `more than one device/emulator`（模式 11
  「进入 Fastboot」实测三次全失败）。`Runner` 新增 `serial`，设备级命令自动注入 `-s`
  （host 级子命令如 `devices` / `start-server` 不注入）；`pick_adb_serial()` 对同一台
  手机的 USB + 无线条目去重，检测到两台及以上真机时返回空并由前置检查提示。
- **adb server 启动提示被当成设备**：`_parse_adb_devices` 会把 `* daemon not running...`
  解析成 `('*', 'daemon')` 设备条目，导致无设备时误报「检测到设备但未就绪」；现跳过 `*` 开头的行。
- **重启指令失败原因被吞**：`_reboot_cmd` 失败时原始回显（`more than one device` /
  `unauthorized`）只进会话日志；现把首行透出到界面。
- **模式 3 旧版流程缺少机型标注**：旧版 KernelSU 流程（步骤 4~7）依赖 MIUI / HyperOS 的
  `miui.mqsas` 服务漏洞，仅在红米 K70 Pro 验证，但折叠区没有任何机型提示；现补
  「仅红米 K70 Pro」横幅与说明，步骤 2 / 5 / 6 对非 K70 与读不到机型都先二次确认，
  步骤 6 区分「非小米 / 红米机型」与「固件已修补」。
- **无设备时错误文本被当成机型**：`k70_adapter` 在无设备时会把
  `error: no devices/emulators found` 当机型描述；现按退出码过滤，读不到统一回落「未知机型」。
- **`su -c` 复合命令被设备端 shell 拆坏**：`Runner.su` 直接把命令作为 `su -c`
  的独立参数传给 `adb shell`，设备端 shell 会按 `;` 拆分，模块名批量读取的
  `for ... do ... done` 报 `syntax error: unexpected 'do'`、`cat module.prop` 丢参数无输出；
  现统一用单引号包裹并转义内部单引号，整体作为一个参数交给 `su`。
- **安全模式标记检查权限不足**：`check_marker` / 写入验证 / 退出检查用 `shell` 用户
  执行 `test -f /data/adb/...`，而 `/data/adb` 为 root 700，恒判「不存在」；
  现改用 `su` 执行，与写入 / 删除保持同一权限。
- **安全模式检查未 Root 时误报「不存在」**：`check_marker` 先确认 Root，未获取时
  明确提示「需要 Root 才能检查」并给出提权引导，不再显示「标记不存在」。
- **Fastboot / EDL 判定后刷新延迟**：去向判定完成（`FASTBOOT_ENTERED` 等）后
  立即 `refresh_devices()`，不再等 `_refresh_after` 的固定 2.5 秒；取消时仍延迟刷新。

### 新增

- **模式 11「进入 Fastboot」去向判定**：下发 `adb reboot bootloader` 后轮询
  `fastboot devices` 确认是否真的进入 Fastboot（`FASTBOOT_ENTERED` /
  `BACK_TO_ADB` / `NOT_ENTERED` / `CANCELLED`）；设备回到系统立即判定，不必等满超时。
- **判定超时可调**：模式 11 底部「Fastboot 去向判定超时」Spinbox（5~60 秒，默认 20），
  持久化到 `ui-state.json` 的 `fastboot_timeout`；`core.clamp_fastboot_timeout` 校验非法值。
- **多台真机全局提示**：`DeviceState.describe()` 与顶部 ADB 指示灯显示「多台设备」，
  状态变化时日志提示一次；`core.adb_multi()` 判定。
- **`core.model_probe()`**：一次探测拿全机型 / MIUI / mqsas，供模式 3 单步防护使用。

### 文档

- `code/README.md` 新增 6.8「重启控制与 Fastboot 去向判定（模式 11）」；6.3 补旧版流程
  仅红米 K70 Pro 的说明；根 README FAQ 补 Fastboot 判定超时条目。

---

## v0.0.5

本轮聚焦正确性、可维护性与工程化：修复机型判定、任务取消、设备缓存、窗口恢复、
Recovery / SELinux 分支等问题；抽出状态页数据层与推送/提权/日志共享助手；
日志批量写入与上限、探测去重、模块名批量读取；新增窗口几何校验与 DPI 感知；
构建脚本改为按数值选择 SDK 版本，CI 覆盖桌面端改动；统一「参数提权 / 宽松模式」等
术语，并补齐探测自匹配、空备份覆盖等健壮性问题；单测增至 141 例。

### 修复

- **机型判定误放行**：`K70_PRO_MARKERS` 中的 `vermeer`（红米 K70）与 `2211133C`
  （小米 13）会被判定为「已识别为红米 K70 Pro」。现改为 `manet` / `23117RK66C` /
  `K70 Pro`，避免对非目标机型放行危险操作。
- **取消任务后设备检测失效**：任务结束未清理 `runner.cancel_check`，取消过一次后
  后续设备刷新、SDK 读取等后台命令会被直接杀掉（表现为「设备突然检测不到」）。
- **等待循环计时失真**：`_wait_fastboot` / `_wait_boot` 按循环次数而非时间计时，
  fastboot/adb 阻塞时「45 秒 / 180 秒」会膨胀成数分钟甚至半小时；改为墙上时钟。
- **换机后缓存不失效**：设备变化签名只含布尔状态，换一台同样处于 ADB 状态的手机
  仍显示上一台的型号与模块列表；签名改为包含序列号。
- **设备检测异常卡住状态页**：`refresh_devices` 缺少 `on_error`，线程异常后
  `_dev_scanning` 永远为真，状态页停留在「正在检测设备」。
- **主线程阻塞**：Recovery 检测与软重启的 Root 探测原本在 UI 线程执行 `su`/`adb`，
  最长可冻结窗口数十秒；现改为短超时探测 + 后台任务。
- **日志预览卡顿**：查看超大日志会一次性读入内存；现只读取末尾 512 KB 并提示截断。
- **APK 外部脚本投毒面**：`/data/local/tmp/fix.sh` 以 root 执行但未校验属主与权限；
  现只接受 root/shell 所有、组/其他用户不可写的文件，并在日志中记录 SHA-256 前缀。
- **APK 无效候选**：移除 `/sdcard/Download/fix.sh` 候选（属主为 media_rw 且无存储权限，
  只会产生误导日志）。
- **启动瞬间误报无设备**：首次设备扫描原先晚于模式渲染，状态页在扫描开始前就
  按空快照给出「未检测到设备」；现在先发起扫描再渲染模式，改为提示「正在检测」。
- **一键流程按钮卡死**：已有任务执行时点「一键完整流程」，入口先被禁用而任务被
  `run_task` 拒绝，之后按钮永久停在禁用状态；改为受理成功后再禁用，并补
  `on_error` 恢复路径。
- **模式 2 重复读取机型**：设备状态连续变化（反复插拔/授权）会排队多组
  `getprop` 读取；加「读取中」闩锁，且失败时复位，SDK 行不再长时间停在「检测中」。
- **自动检测打断操作**：设备状态变化时，若正有任务在执行（提权、一键流程等），
  各模式仍会自动发起检测，`run_task` 拒绝后弹出「已有任务正在执行」，把用户从
  当前流程里打断；现在设备变化触发的自动检测一律让路（手动按钮不受影响）。
- **原始 Xposed 停用误报**：停用列表里最后一个模块时 `grep -v` 退出码为 1
  （没有剩余行），旧逻辑判为失败；现按 0/1 都算成功处理。
- **Zygisk 一键修复白等**：未预检 `miui.mqsas`，已被修补的固件仍会推载荷并等 3 秒；
  现与模式 2 / 一键流程一致，直接给出结论并建议改用 Fastboot 流程。
- **无线调试向导缺少连接步骤**：`Connector.cmd` 只执行 `adb pair` 就检查
  `adb devices`，而配对端口与连接端口并非同一个，配对成功也不会连接，
  必然显示「连接失败」。现改为「配对 → `adb connect` → 打印设备列表」，
  输入提示区分两种端口，并优先使用仓库自带的 `code/tools/adb.exe`。
- **换显示器后窗口不可见**：恢复窗口几何前未做校验，上次保存在外接屏上的
  坐标会让主窗口出现在当前屏幕之外（表现为"启动了但看不到窗口"）；现在
  尺寸收敛到屏幕内、位置越界时回到左上角。
- **启动自检弹窗被挡住**：自检失败会弹模态框，但它在主窗口渲染前弹出，
  容易被压在后面；改为窗口出来后（300ms）再执行自检与提示。
- **构建脚本选错 SDK 版本**：`build.cmd` 原先用 `dir /o-n` 的字典序取"最高版本"，
  装了 `android-9` / `9.0.0` 的机器会选中旧版本，导致 javac/aapt2 直接失败；
  现按版本号首段做数值比较，并跳过 `37.0.0-rc1` 这类预览目录；`build.sh`
  同步跳过 `android-Baklava` 等预览平台。构建时会打印实际选中的组件。
- **重启前检查冻结界面**：模式 11 的连接检查（`adb get-state` + 失败后的完整检测
  + Recovery 的 shell 探测）原先在主线程同步执行，最坏冻结十余秒；改为后台任务
  + 主线程回调，点击后界面立即可响应；程序退出过程中也不再排期刷新回调。
- **单实例句柄泄漏与双实例窗口**：`acquire_mutex` 在"互斥体已存在"时没有关闭
  `CreateMutexW` 返回的句柄，`wait_for_release` 反复重试会累积泄漏（并可能因
  64 位下未声明 `CloseHandle` 参数类型而关闭失败）；现立即关闭句柄，且关闭旧
  实例后最多等 3 秒再抢占互斥体，减少旧实例收尾期间新实例已启动的双实例窗口。
- **极小屏幕窗口超界**：窗口几何校验改为「先抬到最小尺寸、再压回屏幕」，
  远程桌面或小屏下不会再恢复出比屏幕还大的窗口。
- **单实例进程存活判断的 64 位句柄**：`OpenProcess` / `WaitForSingleObject` /
  `CloseHandle` 未声明参数与返回类型，64 位下句柄可能被截断，导致"旧实例
  明明已退出却被判为存活"或关闭错对象；现补齐 ctypes 签名。
- **Recovery 下 SELinux 切换走错分支**：设备处于 Recovery 时 `st.any` 为真但
  `st.adb` 为假，模式 4 会落入 Fastboot 分支去下发 `oem` 命令（必然失败）；
  现按 `adb_usable` 走 ADB 分支，两者都不可用时直接提示。状态页、模式 2 / 模式 3
  的提示文案也同步区分 Recovery，不再误报「未授权 USB 调试」或「未检测到设备」。
- **专用版误判 Zygisk Next（真机验证发现）**：NeoZygisk 自带 `bin/zygiskd64`
  （monitor fork 出的注入守护进程），原判据把它当成 Zygisk Next 的证据，装错
  专用版时不会被拦住，还会继续执行并重启 zygote。现只认 `bin/zygiskd`
  （或 `bin/<abi>/zygiskd`）；专用版先与自动探测结果交叉校验，不一致立即中止、
  不做任何修改；`next` 分支同时支持 ABI 子目录布局的 `zygiskd`。
- **EDL 误报「已进入 9008」（真机验证发现）**：`adb reboot edl` 返回 0 只代表
  adbd 接受了指令，锁 bootloader / 未获 EDL 授权的机型会直接忽略并改成普通重启。
  实测红米 K70 Pro（`解锁 no`）即如此：命令成功、PnP 里查不到 `9008`。现在下发后
  按「等掉线 → 看是否回连」判定（`core.edl_verdict`），日志区分「已进入 /
  本机忽略 / 未生效」，不再只报一句「指令已下发」。
- **EDL 无效兜底**：`reboot_edl` 失败后会写 `/sys/kernel/reboot/reason`，
  该节点只记录重启原因、并不是 9008 入口（真机验证为无效动作），已移除；
  失败即返回 False，设备去向统一由 `core.edl_verdict` 判定。
- **进程探测自匹配**：`pgrep -f vectord` / `pgrep -f zygisk-ptrace64` 经 `sh -c`
  执行时，父 shell 的命令行同样命中，会把「未运行」判成「运行中」；现统一用
  `[v]ectord` / `[z]ygisk-ptrace64` 括号写法（`core.pgrep_self_safe`）。
- **空备份覆盖有效备份**：模块列表读取失败时 `list_module_states` 也返回 `[]`，
  旧逻辑仍会写入空备份并覆盖上一份；现在先确认 `/data/adb/modules` 可读，
  读不到就取消写入。
- **日志页误列外部日志**：日志列表原用 `*.log` 收集，会把目录里其他工具的日志
  一并列出；现与 `prune_logs` 口径一致，只列 `root_*.log`。
- **单实例误判**：`CreateMutexW` 前未清 `LastError`，上一次调用残留的 183 会让
  新建成功被当成「已有实例」；现显式 `SetLastError(0)`。
- **脚本命令被截断**：`activate_remote.sh` 的 `run sh -c "多词命令"` 会被拼成
  `su -c "sh -c 只取第一段"`，命令丢失；现把 `-c` 之后的整段原样交给 `su -c`。

### 改进

- **固件评估**：状态页与 ADB 模式显示构建号、安全补丁、内核版本，并按
  `manet` + 2026-06 补丁分界给出「可尝试 / 需注意」结论。
- **Fastboot 错误分类**：步骤 2 失败可区分「ABL 已打补丁（CVE-2026-24087）」、
  「命令不支持」、「BL 受限」、「未连接」，并中止一键流程，不再误报成功。
- **已修补固件二次确认**：模式 3 进入 Fastboot 前先读安全补丁，日期 ≥ 2026-06 时
  弹窗提示「大概率已修补」并可直接取消（`core.patch_at_or_after`，无法解析时区分
  于「确认未修补」）；已在 Fastboot 内读不到补丁，仍由步骤 2 的现场回显判定。
- **术语统一**：「Fastboot 分区提权」改为「Fastboot 参数提权」（只下发启动参数、
  不碰分区），「SELinux 宽容模式」统一为「宽松模式」，「KernelSU Manager」统一为
  「KernelSU 管理器」；界面、README、脚本说明同步。
- **MQSAS 预检**：模式 2、一键流程与步骤 6 先检查 `miui.mqsas` 是否仍存在，
  已被修补时直接给出结论，不再白推载荷、白等超时。
- **自动检测设备**：空闲时每 5 秒刷新一次连接状态，先开程序后插手机也能识别；
  任务执行期间与已有扫描时自动跳过，避免与 adb/fastboot 流程抢占。
- **界面状态记忆**：退出时保存窗口尺寸与当前模式（`ui-state.json`），下次启动直接恢复。
- **排查信息一键复制**：状态页新增「复制设备信息」，日志页新增「复制当前日志」「另存日志」，
  方便把型号、补丁、内核与运行日志直接贴到 Issue。
- **环境信息**：状态页显示 adb / fastboot 版本；Fastboot 下发结论统一由
  `core.permissive_report()` 生成，模式 3 与模式 4 文案一致。
- **脚本清理**：补齐 `fix.sh` shebang、移除未使用变量，CI 增加
  `shellcheck -S warning`（本地已验证 8 个脚本零告警）。
- **固件脚本单一实现**：`fix_neozygisk.sh` / `fix_zygisknext.sh` / `fix_lspd.sh`
  改为由 `tools/fix_zygisk.sh` 生成（文件头固定 `FORCE_KIND`，跳过自动探测），
  命令、清理顺序与 zygote 重建逻辑不再三处各写一份；新增
  `tools/gen_fix_variants.py`（含 `--check`）与 `tests/test_scripts.py`，
  手工改专用版会被单测判红。专用版验证判据统一为通用版的实证口径
  （zygote 的 libzygisk 映射 / `zygote_states`），不再单独采信
  `module.prop` 的 injected 自报。
- **代码结构**：`main.py` 拆分出 `ui_theme.py`（配色 / 字体）与 `ui_widgets.py`
  （控件工厂），`import main as ui` 的调用点保持不变；新增 `tests/_gui_smoke.py`
  隐藏窗口冒烟脚本（需图形环境，不进 CI）。
- **状态页数据层**：状态表与复制文本的构造抽到纯函数模块 `status_report.py`
  （`adb_section` / `fastboot_section` / `not_ready_section` / `summary_lines`），
  `mode_status.py` 只负责调度命令与渲染；判定逻辑（固件结论、SELinux 标签、
  槽位、BL 解锁状态、探测明细缩进）现在全部有单测覆盖。
- **日志渲染**：日志按批次一次性写入，长任务不再逐行触发界面重排；控件超过
  5000 行时自动裁剪最旧内容（磁盘日志完整保留）；用户向上翻看历史时不会被
  新日志强行拽回末尾。
- **工程配置**：新增 `.editorconfig`；`.gitattributes` 将源码与文档统一为 LF；
  单测新增文档相对链接检查。
- **模块备份**：备份文本新增「状态」列（已启用 / 已禁用 / 待删除），
  与模块页共用同一套状态文案，故障后可对照当时哪些模块被禁用。
- **取消更彻底**：Zygisk 一键激活里「等待 zygote 重建」最长 30 秒，原先点
  「取消」也要等轮询结束；现在每轮检查取消标记，立即返回。
- **启动器**：打包运行时不再把工作目录切到临时解包目录的上一级（%TEMP%），
  只在源码运行时固定到 `code/`。
- **状态探测少跑两条命令**：Root 与 KernelSU 探测共用 `core.ProbeFacts`
  （按需读取、读一次缓存），`ls /sys/module/`、`test -x /data/adb/ksud`
  不再各跑两遍；探测命中决定性证据后仍会短路，不读多余项。
- **工具查找缓存**：`find_tool` 的结果按进程缓存，状态检测连续执行十几条
  命令时不再每条都重扫 `tools/` 与 `PATH`（运行期间新放入二进制需重启程序，
  启动自检本来就会这样提示）。
- **状态页再省两条命令**：活动槽并入 `build_baseline` 的同一次 `getprop`
  转储；`getenforce` 通过 `ProbeFacts` 与 Root 探测共用，不再重复读取。
- **模块列表加载更快**：模块显示名改为一条 shell 循环批量读取（原本每个模块
  一次 `cat module.prop` 的 adb 往返），模块页 / 备份 / Zygisk 扫描共用；
  批量命令失败或缺 grep/cut 时自动逐模块回退。
- **仓库卫生**：`.gitignore` 忽略源码运行产生的 `ui-state.json`（窗口尺寸 /
  上次模式），避免本地状态污染工作区；清理各模式模块里未使用的
  `ttk` / `messagebox` 导入；移除已无调用方的 `core.get_sdk`、
  `ui_widgets.dot`、`ui_widgets.require_root`；模块备份另存改用
  `shutil.copyfile`，不再整文件读入内存。
- **高分屏适配**：创建 Tk 窗口前声明进程 DPI 感知（`core.enable_dpi_awareness`，
  启动器在单实例询问前、`App` 在 `Tk()` 之前各调用一次），125% / 150% 缩放下
  界面不再被系统位图拉伸而发虚；非 Windows 或调用失败时静默忽略。
- **推送 / 提权 / ksulog 共用助手**：`core.push_ksud`、`core.run_exploit`、
  `core.ksulog_tail`、`core.log_ksulog` 统一模式 2 / 模式 3（分步与一键）/
  模式 6 的 ksud 推送、`chmod`、漏洞命令与日志输出，路径与文案不再各处漂移；
  Zygisk 一键修复未拿到 Root 时也会输出 `/sdcard/ksulog.txt` 末尾内容。
- **原始 Xposed 模块状态**：读取模块列表时同时解析 `modules.list` 与 `disabled`，
  已停用模块不再被误显示为「启用」；启用/停用会双向维护两个清单
  （启用先解除 disabled 标记，停用写入 disabled 以保留记录）。
- **测试覆盖**：新增 `tests/test_probes.py`、`tests/test_frameworks.py`、
  `tests/test_flashing.py`
  （Zygisk / Xposed 后端解析、ProbeFacts 去重、zygote 重建取消、ksud 推送与
  ksulog 助手），Runner 替身抽到 `tests/_fakes.py` 共用；补充窗口几何校验、日志清理、
  工具查找缓存、基线逐项回退、模块名批量读取与回退、Xposed 作用域白名单
  拒绝路径、框架检测分支、Recovery 状态页文案等用例；文档测试新增
  「目录树必须列出 `gui/` 下全部源码」的对齐检查。
- **后台异常可追溯**：`core.Task` 现在把异常记录到 `task.error`，
  即使调用方没传 `on_error` 也不会"凭空消失"，便于调试与单测断言。
- **构建工具链自动探测**：`build.cmd` / `build.sh` 不再写死 build-tools 与 platform 版本。
- **exe 版本资源**：Windows 文件属性显示版本、产品名、描述与版权。
- **性能**：`getprop` 一次转储替代多次调用；模块状态用一条 `find` 批量读取；
  日志句柄按会话复用；命令轮询切片自适应（0.1→0.5 秒）。
- **CI**：PR 与 tag 构建执行单元测试；PR 增加 shell 语法检查；
  tag 构建断言 `tag == APP_VERSION`。PR 触发路径扩充到
  `code/gui/**`、`code/packaging/**`、`tests/**`，Windows 构建前的
  `compileall` 覆盖 `tests/`，桌面端改动也能在 PR 阶段被验证。
- **启动自检**：`ksud` 为空或不可读时在启动阶段提示。
- **文档**：新增 [固件兼容性与失效节点](docs/firmware-compatibility.md)，
  更新 README / code README 的排查流程与测试说明。

---

## v0.0.4

修正文档与 APK 内关于 KernelSU root 授权的错误说明。

### 修复

- **授权说明纠正**：KernelSU（尤其隐藏模式）不响应 App 自发的 `su` 请求，
  **不会出现授权弹窗**。README、Release 说明与 App 内提示原先写成「会请求 / 触发授权弹窗」，
  与 [KernelSU 授权与激活实录](docs/kernelsu-auth-and-activation.md) 的结论矛盾。
  现已统一为：到 KernelSU 管理器「超级用户」里手动为「Zygisk 修复」打开授权开关，
  再回 App 点「仅检测」确认第一行为 `[App] 使用 su`。
- **`ZygiskFix.apk` 升至 v1.2.9（10209）**：失败提示改为引导手动授权，
  并说明 KernelSU 不会自动弹出授权窗口。

---

## v0.0.3

新增手机端一键激活 APK `ZygiskFix`，图形工具补充机型适配提示。

### 新增：手机端 App（`code/apk/`）

- **`ZygiskFix.apk`（v1.2.8）**：安装到手机后点「一键激活」，即可修复临时 Root
  重新越狱后 Zygisk / Vector / LSPosed 显示「未激活」的问题。
  内置 `fix.sh` 与 `code/tools/activate_remote.sh` 逻辑一致，只是去掉交互；
  另有「仅检测」入口用于只读排查。**KernelSU 不会弹出授权窗口**，需到管理器
  「超级用户」里手动为「Zygisk 修复」打开授权开关（隐藏模式下 App 自发 `su` 会被拒，
  见新增文档）。
- **免 Gradle 构建**：`build.cmd`（Windows）/ `build.sh`（Linux、macOS）直接用
  aapt2 + javac + d8 + zipalign + apksigner 打包；缺 `debug.keystore` 时自动生成。
  版本号唯一维护点是 `AndroidManifest.xml` 的 `versionName` / `versionCode`。

### 新增：图形工具机型适配提示

- **`ui.adapt_note()` 横幅**（`gui/main.py`）：橙色边框标注「仅适配红米 K70 Pro」，
  已挂到 ADB 提权、Fastboot 提权、SELinux、Zygisk/Xposed 激活四个危险模式页。
- **`core.k70_adapter()`**（`gui/core.py`）：读 `ro.product.model` 等属性判断机型，
  ADB 模式加载时在日志区给出「已识别 / 非 K70 Pro 请勿执行」提示。

### 修复

- **模块列表刷新后按钮状态调用失败**（`gui/mode_modules.py`）：
  刷新列表时仍按旧接口传三个位置参数调用 `_set_ops(False, False, False)`，
  而该控制器已被重构为仅接受关键字参数（`plain` / `danger`），调用会抛错；
  改为无参调用 `_set_ops()`，与「未选中时全部禁用」的语义一致。

### 构建与持续集成

- **`build.yml` 同时产出发行包**：Windows job 追加 APK 构建、`apksigner` 签名校验、
  artifact 上传，并在 tag 触发时把 `ZygiskFix.apk` 一并挂到 Release。
- **新增 PR 校验 job**：改动 `code/apk/**` 或 workflow 的 PR 只跑 Linux 侧 APK 构建
  与签名校验（显式安装 build-tools 36 / platform 37），不碰 exe 与 Release。
- **`.gitignore`**：忽略 APK 构建产物（`code/apk/build/`、`code/apk/dist/`）、
  本地 `debug.keystore` 与仓库根目录的 `ZygiskFix.apk`，并新增 `.tmp/` 排查临时目录。

### 文档

- **新增 `docs/kernelsu-auth-and-activation.md`**：KernelSU 隐藏模式手动授权、
  一键激活时间线、激活后复检与操作坑位（含「先装 APK 再激活」铁律）。
- **新增 `code/tools/activate_remote.sh`**：PC 侧 adb 远程版激活脚本（交互式）。
- `docs/maintenance.md` 补「先装 APK → 再激活 → 激活后不装」的警告；
  `docs/troubleshooting.md` 补新文档入口。
- 版本号由 `v0.0.2` 升为 `v0.0.3`。

---

## v0.0.2

代码结构优化与启动链路修复。**本版为纯内部重构 + 缺陷修复，界面功能与操作方式相对
`v0.0.1` 无变化**，升级后使用体验一致（升级可直接替换 `RootTool.exe`）。

### 修复

- **提权重启单实例互杀**（`gui/roottool.pyw` / `gui/single_instance.py`）：
  以管理员身份提权重启时，新实例与尚未退出的旧实例会互相争抢单实例锁，
  导致新窗口起不来或旧窗口被误关。现在带 `--elevated` 标记启动的实例会
  跳过单实例询问，并等待旧实例释放锁后再接管，二者不再互相打断；
  同时把 pid 与提权状态登记进注册表，便于准确识别真实在跑的实例。
- **打包版退出时临时目录占用告警**（`packaging/RootTool.spec`）：
  PyInstaller 单文件模式退出时偶发“临时目录无法删除”提示，现支持固定
  `runtime_tmpdir`，规避该告警。

### 代码结构优化：公共 helper、逐模式去重与大文件拆分

对图形工具代码做一轮系统性整理。**行为零改动**（静态检查 + 真机只读回归均通过）：

- **`code/gui/main.py` 抽取公共 UI helper**：新增 `tree3`（三列 Treeview 外框 +
  列表，统一列宽/对齐/标题）、`ops`（操作按钮栏，返回 `set_enabled` 控制器）、
  `dark_text` / `set_dark_text`（深色预览框 + 写入）、`confirm`（统一的二次确认框）；
  新增 `Danger.TButton` 样式；修正 `require_root()` 未使用的参数。
- **逐模式去重**：`mode_backup / mode_logs / mode_modules / mode_status /
  mode_selinux / mode_safemode / mode_fastboot / mode_adb / mode_reboot /
  mode_links / mode_zygisk / mode_xposed` 统一改用上述 helper，消除重复的
  深色预览、Treeview、按钮栏与确认框实现；统一命名；清理空 `on_device_change`
  与重复定义的 `_sleep_cancellable`。
- **大文件拆分**（被拆出代码落到同目录新模块，原文件保留兼容转发/继承，外部零改动）：
  - `core.py` 的 Zygisk 段拆至 **`zygisk_core.py`**、Xposed 段拆至 **`xposed_core.py`**
    （并一并迁移其依赖的 `valid_xposed_id`），`core.py` 通过 re-export 转发，
    使既有 `core.xxx` 调用不变；
  - `mode_zygisk.py` 的激活能力块拆至 **`mode_zygisk_activation.py`**
    （`ZygiskActivationMixin`，由 `ZygiskFrame` 继承）；
  - `mode_xposed.py` 的作用域编辑面板拆至 **`mode_xposed_scope.py`**
    （`XposedScopeMixin`，由 `XposedFrame` 继承）；
  - `mode_fastboot.py` 的「旧版 KernelSU 流程」折叠区构建抽为 `_build_legacy_steps()`。
- **显式公开边界**：为 `zygisk_core` / `xposed_core` 补 `__all__`，限定
  `from ... import *` 的导出范围，避免 `re` / `time` 等模块级名字泄漏到 `core`
  命名空间；清单与 `core.py` 的显式转发 import 严格对齐（纯声明性改动）。

### 文档

- **`code/README.md`**：更新仓库结构树（补 `zygisk_core.py` / `xposed_core.py` /
  `mode_zygisk_activation.py` / `mode_xposed_scope.py` 四个新模块及转发/继承关系）；
  新增「Xposed 模块作用域编辑」操作说明；危险操作确认清单补「作用域移除」。
- **`README.md`** / **`docs/maintenance.md`**：模式 10 说明补「模块作用域编辑」。
- **`CHANGELOG.md`**：新增本版记录。
- 版本号由 `v0.0.1` 升为 `v0.0.2`。

---

## v0.0.1

初版。在原命令行方案基础上补齐 GUI 工具与文档。

### 图形工具（`code/`）

**修复**

- **Root 状态误判**：`is_root()` 原先会把 `test -x /data/adb/ksud`、
  `/sys/module` 存在等"旁证"当作已获 Root，导致"仅推送了 ksud 但提权
  失败"被误判为成功。现改为只认 `su -c id` 输出的真实 `uid=0`。
- **源码运行找不到二进制**：`find_tool()` / `find_ksud()` 现会自动探测
  `tools/` 子目录与程序根目录，源码直接运行无需再手工移动 adb / ksud。
- **取消按钮失效**：`Runner.run()` 改为轮询并支持 `proc.kill()`，
  长任务（如 `adb push`）现在可被真正中断。
- **单实例检测脆弱**：改用命名互斥体（`CreateMutexW`）作权威判据，
  窗口标题匹配仅用于定位旧窗口，不再受标题变化 / 字体缩放影响。
- **危险操作防护不足**：模式 2 的"执行自定义 Shell 命令"新增二次确认。
- **日志无限增长**：启动时自动仅保留最近 30 份日志。

**变更**

- 版本号统一为 `v0.0.1`（本项目起始版本）。
- 版本号集中定义于 `gui/core.py`，主窗口与单实例检测统一引用，避免漂移。

**新增**

- **模式 12「相关链接」**（`gui/mode_links.py`）：集中本项目、KernelSU、
  Zygisk Next、Vector 等依赖仓库的 GitHub 链接，支持一键打开。
- **应用图标**（`gui/branding.py`）：纯标准库按 BMP/PNG + ICONDIR 结构
  生成多尺寸（16~256）`brand.ico`，经 3× 超采样抗锯齿渲染；
  同一份图标既供 PyInstaller 内嵌进 exe，又在运行时注入窗口标题栏。
- `packaging/RootTool.spec`：PyInstaller 打包配置，可生成免安装单文件 exe；
  内嵌 adb / fastboot / ksud 等二进制，在未安装 Python 的电脑上可直接运行。

**界面美化**

- **macOS 桌面风格重构**：整体改为苹果浅色观感 —— 浅灰窗口底
  `#ececee` + 毛玻璃灰侧栏 `#e7e7ea` + 纯白大卡片，强调色统一为
  系统蓝 `#007aff`（状态色对齐系统绿/橙/红 `#34c759` / `#ff9f0a` / `#ff3b30`）。
- **主窗口**（`main.py`）：新增共享 UI 组件 `section / badge / dot /
  card / stat`，供各模式复用；顶栏浅色化并加底部分隔线、状态胶囊带描边、
  「刷新设备」按钮带悬停态；侧栏导航改为「序号徽章 + 标题」，选中项为
  系统蓝整块高亮，新增品牌区（Logo + 版本号）；日志区改为 macOS 终端风
  深灰底 `#1c1c1e`，按钮与滚动条细节统一。
- **表格与按钮**：Treeview 选中态改为蓝底白字；按钮统一为白底细描边 +
  悬停泛蓝，主按钮为系统蓝实心。
- **各模式页面**：`selinux` / `reboot / links / adb / backup / fastboot /
  safemode / zygisk / xposed / logs / status / modules` 全部改用新组件，
  信息卡、状态卡、分区标题与字体风格统一，消除重复的硬编码颜色。
- **应用图标**：`branding.py` 主色由品牌橙改为系统蓝渐层，与界面同源。
- **`code/启动GUI.bat`**：修复中文乱码（改以 GBK 编码保存），
  重排启动提示输出。

### 文档

- **`code/README.md`**：
  - 重写"目录布局"一节，与自动探测逻辑保持一致（删除已过时的
    `Move-Item tools\* .` 操作指引）；
  - 新增"界面说明与操作指引"：界面构成、首次使用流程、
    两种提权路径选择、常用按钮、任务与取消、危险操作确认；
  - 补全 `tools/` / `packaging/` 目录树说明；
  - 新增无线调试配对（`scripts/Connector.cmd`）使用说明。
- **`README.md`**（主文档）：
  - 重排为**图形工具优先**：新增「快速开始」四步流程（准备设备 → 获取工具 →
    一键提权 → 验证），把纯命令行方案**折叠**进
    `命令行方案（旧 · 折叠）`，日常使用无需展开；
  - **更正提权主流程**：新版 KernelSU 只需「Fastboot 下发临时 permissive →
    `continue` 启动 → 在 KernelSU 管理器点**「越狱」**」，不再把手动推送
    `ksud` / `service call` 当作主步骤；该手动链已明确归入**旧版 KernelSU**
    的折叠流程与排障条目；
  - 新增「功能模式一览」「附件说明」两节，修正已过期的模块清单
    （LSPosed → 推荐 **Vector**，并说明两者同源）；
  - 补全 `late-load` 下 Zygisk 不自启、需模式 6 一键激活的说明；
  - 精简原「测试环境 / 重要警告」等重复段落，合并进顶部信息表与免责声明。
- **`code/README.md`**：
  - 「首次使用推荐流程」补入「开机后在 KernelSU 管理器点『越狱』」一步，
    并说明新版仅需执行到模式 3 的 `[3]`、旧版才需展开手动流程。
- **`code/scripts/readme.txt`**：整理为规范的手动命令速查，去除重复命令、
  修正失效的个人路径引用、补全参数说明与排障。

### 代码结构优化：公共 helper、逐模式去重与大文件拆分

对图形工具代码做一轮系统性整理，**行为零改动**（静态检查 + 真机只读回归均通过）：

- **`code/gui/main.py` 抽取公共 UI helper**：新增 `tree3`（三列 Treeview 外框 +
  列表，统一列宽/对齐/标题）、`ops`（操作按钮栏，返回 `set_enabled` 控制器）、
  `dark_text` / `set_dark_text`（深色预览框 + 写入）、`confirm`（统一的二次确认框）；
  新增 `Danger.TButton` 样式；修正 `require_root()` 未使用的参数。
- **逐模式去重**：`mode_backup / mode_logs / mode_modules / mode_status /
  mode_selinux / mode_safemode / mode_fastboot / mode_adb / mode_reboot /
  mode_links / mode_zygisk / mode_xposed` 统一改用上述 helper，消除重复的
  深色预览、Treeview、按钮栏与确认框实现；统一命名；清理空 `on_device_change`
  与重复定义的 `_sleep_cancellable`。
- **大文件拆分**（被拆出代码落到同目录新模块，原文件保留兼容转发/继承，外部零改动）：
  - `core.py` 的 Zygisk 段拆至 **`zygisk_core.py`**、Xposed 段拆至 **`xposed_core.py`**
    （并一并迁移其依赖的 `valid_xposed_id`），`core.py` 通过 re-export 转发，
    使既有 `core.xxx` 调用不变；
  - `mode_zygisk.py` 的激活能力块拆至 **`mode_zygisk_activation.py`**
    （`ZygiskActivationMixin`，由 `ZygiskFrame` 继承）；
  - `mode_xposed.py` 的作用域编辑面板拆至 **`mode_xposed_scope.py`**
    （`XposedScopeMixin`，由 `XposedFrame` 继承）；
  - `mode_fastboot.py` 的「旧版 KernelSU 流程」折叠区构建抽为 `_build_legacy_steps()`。
- **文档同步**：`code/README.md` 更新仓库结构树（补 4 个新模块）、新增
  「Xposed 模块作用域编辑」小节与危险操作确认条目；`README.md`、
  `docs/maintenance.md` 的模式 10 说明补「模块作用域编辑」。

---

## 说明

- 工具在**本次开机内**提供临时 Root，重启后失效；不修改任何系统分区。
- 核心提权链中的 `fastboot oem set-gpu-preemption 0
  androidboot.selinux=permissive` 取自原方案，**正确性需按机型实测**，
  未在本项目中做额外验证。

### 文档修正（v0.0.1 之后）

- **`README.md`**：更正「获取工具」下载说明 —— 图形工具为**单文件 exe**
  （已内嵌 adb / fastboot / ksud），无需解压包、无需与工具文件同目录；
  下载方式指向 **Releases**，移除已不存在的
  `小米红米临时Root专业工具_*.zip` 死链。
- **明确附件包（Release 文件名 `fujian.zip`）的定位**：附件包是**旧方案（命令行）的必需载荷**，
  其中 `ksud` 为本方案**专用版本**（旧流程的 `service call late-load` 依赖它，
  换官方最新版可能注入失败），故**保留并要求旧方案使用**；原「附件说明」一节
  更名为**「获取所需文件」**，并列清两类文件（`RootTool.exe` 对应新方案、
  附件包对应旧方案）及各自获取方式；同时给出"想用最新版组件"时的官方仓库链接作为补充。
- **`docs/maintenance.md`**（原 `更新Kernel-Zygisk-Vector.md`）：补入**步骤 ⑪「一键激活」**
  （补启动 Zygisk + 重启双 zygote）—— 此前该文档讲完全流程却漏掉临时 Root
  下最关键的一步；同步更新流程总览、阶段 D 验证、常见问题与图形工具对照。
- **`docs/troubleshooting.md`**（原 `排查记录-Vector未激活.md`）：新增「九、相关文档」章节，串联 README /
  更新流程 / 新手教程三份文档。
- **`code/README.md`**：删除已不存在的 `Root_Tool.bat` 过时引用，
  小节标题由「与 bat 版的关系」改为「设计要点」。
- **`.gitignore`**：补 `小米红米临时Root专业工具_*.zip` 忽略规则，
  修正注释与规则不符。

### 注入判据与 zygote 重启修正（实测验证）

- **`code/gui/core.py`**：修正 `restart_zygote()` —— 原先用 `pkill -9 -x zygote64`
  在实机**返回 `rc=1` 且不生效**（`ps -o NAME` 会截断进程名，`-x` 精确匹配失效），
  改用 `pkill -9 -f zygote64`（匹配完整命令行），并以「**zygote64 PID 是否变化**」
  作为重启成功判据（不再依赖 pkill 返回码）。
- **注入判据更正**：新增 `zygote_injected()`，以「**`zygote64` 的 `/proc/<pid>/maps`
  是否映射 `libzygisk.so`**」为权威判据，替代 Vector CLI 的 `isFdAttached` ——
  实测该字段反映的是 CLI **短命进程自身视角**，在其报 `false` 时 Vector 实际已正常
  注入 framework（`VectorDeopter` 在大量 app 进程 hook、`IFrameworkService` binder 活跃）。
- **`code/gui/mode_zygisk.py`**：检测 / 激活流程改用上述新判据；框架文案由
  「Zygisk Next」更正为「**NeoZygisk**（框架本体）」。
- **全仓库校正框架名称**：`README.md`（模式 12 文案、附件清单、组件下载与致谢链接）、
  `code/gui/mode_links.py`（模式 12 链接项）、`.github/workflows/build.yml`
  （附件包说明）等处，把「Zygisk-Next / Dr-TSNG/ZygiskNext」统一更正为
  「**NeoZygisk** / JingMatrix/NeoZygisk」（模块 id `zygisksu`）；并移除
  README 中「重启两个 zygote（`zygote` 与 `zygote_mi_secondary`）」的过时描述，
  改为与实机一致的「重启 `zygote64`」。
- **`code/tools/fix_lspd.sh`**：整体重写 —— 旧版是基于 **Zygisk Next + LSPosed**
  的过时逻辑（`zygiskd daemon` / `service-stage` / `zygisk_lsposed` 目录），与实机
  完全不匹配；现改为 NeoZygisk 版：清理旧 monitor/socket → 以 `$MODDIR` 为 CWD
  启动 monitor → `pkill -f` 触发 zygote 重建 → 校验注入并打印结果。
- **`docs/troubleshooting.md`**：
  - `isFdAttached` 由「注入核心标志」**降级为不可靠旁证**，并新增
    「zygote64 映射 `libzygisk.so`」首选判据与 `module.prop` 辅助判据；
  - 「五、最终解决方案」步骤 3/4 改用 `pkill -f` 与新判据，「两条铁律」扩为「三条」；
  - 踩坑表新增 **`pkill -x` 失效**、**误信 isFdAttached** 两条。
- **`docs/maintenance.md`**、**`code/scripts/readme.txt`**：同步 zygote 重启命令
  （`pkill -f`）与注入验证方法（`grep -c libzygisk`）。
- **验证结果**（实机）：`pkill -9 -f zygote64` 后 zygote64 PID 变化并被 monitor 重新
  seize，`grep -c libzygisk /proc/<pid>/maps` = 3，`module.prop` 三行全 😋。


### 构建与分发调整

- **exe 不再入库**：`code/dist/RootTool.exe`（约 19 MB）从 git 追踪中移除
  （`git rm --cached`，本地文件保留），并新增 `code/dist/` 忽略规则。
  二进制入库会使仓库随每次构建持续膨胀；发布包统一由
  [GitHub Actions](.github/workflows/build.yml) 构建后上传到 **Releases**。
- **附件包改为随 Release 分发**：因体积约 23 MB 不宜入库（加入 `.gitignore`），
  改由 **Releases** 页 Assets 提供（上传后文件名显示为 `fujian.zip`），
  且**仅随首个版本（`v0.0.1`）发布一次**
  （附件为固定的第三方组件快照，不随工具版本更新）；旧方案（命令行）继续保留支持，
  README「获取所需文件」附件链接固定指向该 Release。
- **日志忽略规则统一**：原 `code/logs/` + `code/dist/logs/` 合并为无前缀
  `logs/`，可匹配源码运行、exe 运行（仓库根 / `code/dist/`）等各层级日志目录。

### Zygisk / Xposed 通用兼容（NeoZygisk + Zygisk Next · Vector + LSPosed）

把模式 6 由「硬编码 NeoZygisk」改造为**运行时自动识别框架**，同时兼容
NeoZygisk / Zygisk Next 与 Vector / LSPosed。

- **`code/gui/core.py` 新增框架探测层**：
  - `detect_zygisk()` 返回 `ZY_NEO` / `ZY_NEXT` / `ZY_NONE`。因 **NeoZygisk 与
    Zygisk Next 的模块 id 同为 `zygisksu`**（无法靠目录名区分），改以
    **入口文件**（`bin/zygisk-ptrace64` ↔ `bin/zygiskd`(软链→`zygiskd64`)）为首选判据，
    常驻进程（`zygisk-ptrace64` ↔ `zn-nsdaemon-zygote`，Zygisk Next 侧无法靠 comm 名识别时
    再兜 `/proc/<pid>/exe` 软链含 `zygiskd`）与运行时目录
    （`/data/adb/neozygisk`）为兜底。
    （**注意：Zygisk Next 没有 `zn-daemon` 进程**；`znctl` 只是配置工具，状态入口是
    `./bin/zygiskd status`。）
  - `zygisk_monitor_running()` / `zygisk_status()` / `zygisk_zygote_count()` /
    `start_zygisk_daemon()` 均按探测结果分派：NeoZygisk 走
    `zygisk-ptrace64 monitor`（`cd $MODDIR` + `TMP_PATH`），Zygisk Next 走
    `cd $MODDIR` → `./bin/zygiskd daemon`（等价官方 `post-fs-data.sh` 末行）。
  - **★ 注入判据不可通用**（真机 Zygisk Next 1.5.2 实测**推翻**早期假设）：
    NeoZygisk 把 `libzygisk.so` 常驻映射在 zygote 里，可用
    `grep -c libzygisk /proc/<zygote64>/maps` 判定；但 **Zygisk Next 注入完成后
    会把自身 loader（`libzn_loader.so` 等）从 zygote 的 maps 中 unmap 掉**
    （反检测），**实测该 grep 恒为 0**。故 `zygote_injected()` 改为**按框架分派**：
    Zygisk Next 走 `zygiskd status` 的 `zygote_states: N`。
  - `detect_xposed()` 改为返回 `(类型, CLI 路径)`，按序探测
    Vector（`zygisk_vector/cli` → `/data/adb/vector/bin/cli`）、
    LSPosed（`/data/adb/lspd/bin/cli`）、原版 Xposed；
    新增 `xposed_fd_attached()` 输出 `isFdAttached`（仅作参考）。
- **`code/gui/mode_zygisk.py`**：检测 / 激活页文案与日志改为按探测到的框架
  动态显示（框架名、常驻进程名、激活方式各不相同）；
  `KNOWN_FRAMEWORKS` 补入 Zygisk Next / LSPosed / Riru 等条目。
- **实测验证**（真机，NeoZygisk + Vector 环境）：`detect_zygisk=neo`、
  `monitor_running=True`、`zygote_count=1`、`zygote_injected=True`、
  `detect_xposed=vector (/data/adb/modules/zygisk_vector/cli)` 全部符合预期。
- **实测验证（真机 Zygisk Next 1.5.2）**：部署后跑通完整激活链路 ——
  `detect_zygisk=next`、`monitor_running=True`（`/proc/*/exe` 软链含 `zygiskd64`）、
  `zygiskd daemon` 后台化启动 12.8s 返回、`restart_zygote` 后
  `zygote_states: 0 → 2`、`inject_state:1`、
  `modules64:2,hma_oss_zygisk,zygisk_vector`、`modules_with_issue:0`
  —— **HMA-OSS 与 Vector 两模块共存无冲突**。
  此轮同时实测确认 Zygisk Next 的若干真实特征（已回写代码与文档）：
  · 无 `zn-daemon`，注入后派生 `zn-nsdaemon-zygote` / `zn-nsdaemon-zygote_secondary`；
    zygiskd 管理器进程 comm 名不可见，只能靠 `/proc/<pid>/exe` 识别；
  · 状态命令是 `./bin/zygiskd status`（**不是 `znctl status`**，`znctl` 只做配置）；
  · `post-fs-data.sh` 末行 `./bin/zygiskd daemon` 前台常驻，直接 `sh` 它会让 su 会话
    永久挂起（实测 90s 不返回），必须后台化启动；
  · `bin/` 为 `zygiskd`(软链→`zygiskd64`) / `zygiskd32` / `zygiskd64`，**无** `zygisk-ptrace64`。
- **新增 `code/tools/fix_zygisk.sh`（通用注入修复脚本）**：命令行版的运行时框架
  自动识别，逻辑与 GUI 模式 6 一致 —— 探测 NeoZygisk / Zygisk Next 后分派
  （前者 `cd $MODDIR` 启动 `zygisk-ptrace64 monitor`，后者 `cd $MODDIR` 后台化启动
  `./bin/zygiskd daemon`），再触发 zygote 重建并**按框架分派**校验注入
  （NeoZygisk 查 `libzygisk.so` 映射，Zygisk Next 查 `zygote_states`）。
  **原 `fix_lspd.sh` 保持原样、仅 NeoZygisk 专用**，
  两份脚本并存；`RootTool.spec` 已把新脚本一并打入 exe。
- **全量文档同步**（把本轮实测结论回写到全部 6 份文档，并消除过时/矛盾表述）：
  - `README.md`：附件表补 Zygisk Next 入口/命令并标注「与 NeoZygisk 二选一」、
    `fix_lspd.sh` 标注「仅 NeoZygisk 专用」；模式 6 说明补 Zygisk Next 等价动作；
    新增「软重启可能升级为完整重启」与「越狱后 `getenforce` 回 Enforcing 属正常」提示；
    安装框架步骤与 late-load 手动命令补 Zygisk Next 等价写法。
  - `code/README.md`：`fix_lspd.sh`/`fix_zygisk.sh` 说明加「仅 NeoZygisk / 自动分派」限定。
  - `docs/maintenance.md`：修正 **Zygisk Next 作者归属**（LSPosed Developers，早期源自
    Dr-TSNG，消除同文档内自相矛盾）；「本机使用 NeoZygisk」改为「两框架均已实测跑通」；
    版本对照表新增 Zygisk Next 备选行；步骤 ⑤ 补「切换框架后需重启再判定类型」；
    `grep -c libzygisk` 判据加「**仅 NeoZygisk 适用**」限定，并补 Zygisk Next 等价命令块；
    软重启 CAUTION 补「可能升级为完整重启」与 `getenforce` 正常现象。
  - `docs/zygisk-monitor-multi-instance.md`：修正「`zygiskd64` 无 `status`」条目，
    注明 **Zygisk Next 例外**（`./bin/zygiskd status` 正是权威状态入口）；
    「黄金判据」段补 Zygisk Next 的判据与 `post-fs-data.sh` 挂起警告。
  - `docs/troubleshooting.md`：命令速查清单补 Zygisk Next 命令接口（`zygiskd daemon/status`、
    `zn-nsdaemon-zygote`）、按框架分派的注入判据、按 PID kill zygote 的更稳写法。
  - 同步修正 `code/gui/core.py` 中 `detect_zygisk()` docstring 残留的 `zn-daemon`
    （逻辑早已用 `zn-nsdaemon-zygote`，仅注释陈旧）。
- **修复模式 6 激活路径的三个真机 bug**（复测：杀 monitor 模拟「无注入初始态」后重跑模式 6 发现）：
  1. `start_zygisk_daemon` 里 `pkill -f zygisk-ptrace64` **自匹配自杀** ——
     该命令由 `su -c '...zygisk-ptrace64...'` 执行，`-f` 按完整命令行匹配会命中
     调用者自身，su 会话被 SIGTERM 杀掉（rc=143），后续 `cd`/`nohup` 永不执行，
     monitor 根本起不来（表现为 `ok=False`、`monitor.log` 不生成）。
     改用 `pkill -x zygisk-ptrace64`（精确进程名）。
  2. `restart_zygote` 里 `pkill -f zygote64` **同源自匹配问题**；且实机 zygote64
     的进程名(comm)是 `main`，`-x` 匹配不到、`-x main` 又会误伤一片。
     改为**按 PID 精确 kill**（`pidof zygote64` + `pidof zygote`）。
  3. `start_zygisk_daemon` 命令**必然超时误报失败**：KernelSU 的 `su -c` 会
     wait 全部子进程，只要 monitor 是活的，该命令就永不返回（实测 `sleep 30 &`
     也要等满 30s）。setsid / 子 shell / 重定向均无法规避。改为**不依赖返回码**：
     短超时快速放行，再用「monitor 是否在跑」作真实判据 → `ok=True`。
- **复测结论**（真机 NeoZygisk + Vector）：杀 monitor 后重跑模式 6，
  `ok=True`、`monitor=True`、`injected=True`、zygote PID 变化，`PASS`；
  `fix_zygisk.sh` 亦端到端跑通（`libzygisk.so` 映射 3 次、module.prop 显示
  `injected/running`、双模块加载）。
- **端到端回归**（真机 Zygisk Next 1.5.2）：走 `core.py` 真实代码路径
  `detect_zygisk` → `zygisk_monitor_running` → `zygisk_status` →
  `zygisk_zygote_count` → `zygote_injected` → `start_zygisk_daemon`
  （幂等重启，12.8s 返回）→ `restart_zygote`（3.0s）→ 重新注入稳定为
  `zygote_states=2`，全链路 `PASS`。
- **新增记录 · 越狱后「软重启升级为完整重启」问题**（用户报告，尚在诊断）：
  临时 Root 下点「越狱」触发 soft reboot → 中途异常 → 升级完整 reboot →
  `androidboot.selinux=permissive` 丢失 → 回到 Enforcing 无法越狱 → 须重走漏洞。
  已采集可疑线索：`SELinux: Context u:object_r:zygisk_file:s0 is not valid`（模块
  `sepolicy.rule` 未加载）、`servicemanager: Multiple instances installed?`（ksu 域
  服务重复注册）、切换框架后 NeoZygisk 残留 socket `/data/adb/neozygisk/{cp64.sock,
  init_monitor}` 未清理。**唯一切断点尚未定位**，规避建议（重越狱前清理
  `/data/adb/neozygisk` 与 `/data/adb/zygisksu`）已写入 `docs/troubleshooting.md` 第七章。
- **新增 Vector 模块「生效」验证能力**（此前只能间接推断「Zygisk 注入了 → Vector 应也
  起作用」，无法直接证明某个 Xposed 模块真的 hook 了目标进程；本轮补齐直接证据链）：
  - **新增 `code/tools/verify_vector.sh`**（只读验证脚本，真机全绿）：三层证据链 ——
    L1 `vectord` 守护进程存在、L2/L3 `cli modules ls` 列出已启用模块、
    L4 `cli log cat` 中是否出现模块自己的 `[Tag]` hook 记录（★ 唯一硬判据）、
    L4b 各模块作用域规模（静默模块的间接证据）、L5 可传包名查其注入作用域。
  - **`code/gui/core.py` 新增 4 个函数**：`xposed_module_list`、`xposed_hook_evidence`、
    `xposed_module_scope`、`xposed_vectord_running`。
  - **`code/gui/mode_xposed.py`（模式 10）新增「检测模块生效」按钮**，把上述证据链
    写入模块列表的「状态」列（`已证实 hook ✓` / `生效（作用域 N）` / `无作用域`）。
- **修正模式 10 的真机 bug**：`load_modules` / `_operate` 使用的 CLI 子命令
  `modules list` **不存在**（实机报 `Unmatched argument at index 1: 'list'` 且不返回数据），
  正确子命令是 **`modules ls`**。已改用 `core.xposed_module_list()` 统一解析。
- **本轮实测确认的关键事实**（用于判据取舍）：
  · `isFdAttached` 字段**恒为 false**（模块明明在工作），不可作判据 —— 脚本与 GUI 均已忽略；
  · `kmsg.log` 是 **kernel dmesg**（与模块 hook 无关），`cli log cat` 读的是 `modules_*.log`；
  · 日志**只记录主动打 log 的模块**，静默模块（如 HyperCeiler）无记录属正常，
    故新增「作用域条目数」作为间接判据，并明确标注最终以「打开对应 App 实测」为准。
- **端到端回归**（真机 Vector v2.2 + 6 模块）：走 `core.py` 真实代码路径
  `detect_xposed`→`('vector', /data/adb/modules/zygisk_vector/cli)`、
  `xposed_vectord_running`→`True`、`xposed_module_list`→6 个、
  `xposed_hook_evidence`→`[('VoiceAssistHook', 8)]`、
  `xposed_module_scope`→`1`，与 `verify_vector.sh` 输出一致，全链路 `PASS`。

### Zygisk 修复脚本「1 通用 + 2 专用」结构

把 Zygisk 注入修复的脚本、GUI、文档、README 四层统一为
**「1 通用 + 分别 2 种专用」**，消除此前「一个脚本名（`fix_lspd.sh`）既当通用
又当专用」造成的口径混乱。

- **脚本层**（`code/tools/`）：
  - **通用** `fix_zygisk.sh`（保留）：运行时自动识别 NeoZygisk / Zygisk Next 并分派；
  - **新增专用** `fix_neozygisk.sh`：NeoZygisk 专用，命令硬编码为
    `cd $MODDIR && ./bin/zygisk-ptrace64 monitor`，开头校验框架，不符则报错；
  - **新增专用** `fix_zygisknext.sh`：Zygisk Next 专用，命令硬编码为
    `cd $MODDIR && ./bin/zygiskd daemon`，开头校验框架，不符则报错；
  - `fix_lspd.sh` 明确为 `fix_neozygisk.sh` 的**历史别名**（逻辑等价，保留仅供兼容）。
  - 三个新/改脚本头部均加「三脚本关系」ASCII 框图，互相指向。
- **GUI 层**（`code/gui/mode_zygisk.py`）：模式 6 激活区新增 `_framework_notes()`，
  在通用说明下**并列展示两框架的专用命令与注入判据**（NeoZygisk：`zygisk-ptrace64 monitor`
  + 校验 `libzygisk`；Zygisk Next：`./bin/zygiskd daemon` + 校验 `zygote_states`），
  并标注各自对应的脚本名。
- **打包**（`code/packaging/RootTool.spec`）：`_TOOL_FILES` 加入 `fix_neozygisk.sh`
  与 `fix_zygisknext.sh`。
- **文档层**：`docs/troubleshooting.md` §七、`docs/maintenance.md` 步骤 ⑪ 与图形工具对照，
  均改为「通用做法 + ① NeoZygisk 专用 + ② Zygisk Next 专用」三段式；
  `code/scripts/readme.txt`、`code/README.md`、`README.md` 同步补两专用脚本说明。

### 一致性修复：`fix_lspd.sh` 名实相符 + 清理文档中已废弃的 pkill 写法

复查时发现此前重构遗留的两处名实不符，已修正：

- **`fix_lspd.sh` 名为「`fix_neozygisk.sh` 的历史别名」，实为旧版逻辑**：
  其正文仍用 `pkill -f zygisk-ptrace64`（会自匹配自杀）与 `pkill -9 -f zygote64`
  （会命中命令自身），与 `fix_neozygisk.sh` 声称的「内容等价」不符。
  已把正文完全同步为 `fix_neozygisk.sh` 的写法（`pkill -x` + 按 PID kill +
  分框架判据 + `[0]` 前置校验），经 `diff` 确认二者除文件头（别名说明）与
  多一行 `MON_LOG` 常量外**逐字节一致**。
- **文档命令示例仍教已废弃写法**：以下「怎么做」的示例此前仍用 `pkill -f zygisk-ptrace64`
  或 `pkill -9 -f zygote64`，与本项目已验证的结论（前者自匹配自杀、后者进程名 `main`
  匹配不到）矛盾，已统一改为 `pkill -x zygisk-ptrace64` + `kill -9 $(pidof zygote64) $(pidof zygote)`：
  - `README.md` 步骤 7「late-load 提示」（原先还按框架区分两种 pkill 写法，现统一为按 PID）；
  - `docs/troubleshooting.md` §五「最终解决方案」、步骤 6、速查命令、踩坑记录表
    （原「★ pkill -x 失效 → 改用 pkill -9 -f zygote64」一行结论有误，已改写为
    「pkill 杀 zygote 均不可靠 → 按 PID kill」）；
  - `docs/zygisk-monitor-multi-instance.md` 三处清理命令。
  历史性条目（`CHANGELOG` 中各次修复记录、`troubleshooting` 踩坑表第 1 行）保留原样，
  因其记录的是「当时发生了什么、当时怎么修的」，不属于「当前推荐做法」。

---

