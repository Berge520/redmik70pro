# 固件兼容性与失效节点（红米 K70 Pro / `manet`）

本文说明「免解 BL 临时 Root」在红米 K70 Pro 上依赖的漏洞面、公开已知的修补节点，
以及出问题时如何用几条命令判断机器处在哪一边。

> 适用机型：Redmi K70 Pro（`manet` / SM8650 / 型号 `23117RK66C`）。
> 其他机型（`vermeer` = K70、`2211133C` = 小米 13）未验证，请勿套用结论。

---

## 一、方案依赖的两段链

| 阶段 | 依赖的漏洞面 | 在方案中的作用 | 被修补后的表现 |
|---|---|---|---|
| **A · Fastboot 启动参数注入** | 高通 ABL 的 `fastboot oem set-gpu-preemption`（CVE-2026-24087，输入校验不当） | 把 `androidboot.selinux=permissive` 拼进内核命令行，让本次开机进入宽松模式 | bootloader 只接受 `0`/`1`，回显 `Set GPU HW Preemption: Invalid Argument, Value must be 1 or 0` |
| **B · MQSAS 服务提权** | MIUI / HyperOS `miui.mqsas.IMQSNative` 接口 21 | 以 uid=0 加载 `ksud`，完成本次开机的 KernelSU `late-load` | `service list` 中不再出现 `miui.mqsas`，或调用直接失败 |

两段是**串联**关系：A 失败就没有宽松模式，B 即使还能调用也无法完成越狱；
B 被修补时，A 成功也只能拿到一份加载失败的日志。

> 与方案无关但常被混淆的第三条链：Qualcomm GBL（CVE-2026-24088）主要用于
> 骁龙 8 Elite / 8 Elite Gen 5 新机的 BL 解锁，公开资料对 K70 Pro 只有「潜在」标注，
> 没有可复现验证；GhostLock（CVE-2026-43499）尚未适配 `manet`，同分支小米 6.1 内核
> 的实机尝试以 kernel panic 告终。两者都不属于本工具的可行路径。

---

## 二、节点表

| 固件 / 补丁状态 | 阶段 A | 阶段 B | 对方案的结论 |
|---|---|---|---|
| 补丁 ≤ 2026-05（约 3.0.303 及更早） | 未修补 | 未修补 | 理论上两段都可用，需按实际包验证 |
| 含 2026-06 高通补丁（约 3.0.304 起） | 可能已修补 | 已修补（国内版 3.0.304.0） | ADB 提权不可用 |
| **OS3.0.305.0.WNMCNXM（补丁 2026-07-01）** | **已修补（实测）** | 已修补 | 两段均不可用 |

说明：

- 阶段 A 的修补随 **bootloader（ABL）固件**下发，具体落在哪个 HyperOS 版本取决于
  机型分支与地区包，不能只看系统版本号；以第三节的实测回显为准。
- 阶段 B 的修补随**系统应用（MQSAS）**更新，国内版公开信息指向 3.0.304.0。
- 上表「理论上可用」不等于成功：还受账号状态、模块版本、驱动等影响。

---

## 三、自检命令与回显对照

图形工具的模式 1（设备状态检测）会直接给出「固件评估」结论，可省去手工比对；
需要贴给他人排查时，请附上构建号、安全补丁、内核版本与下面的原始回显。

在电脑上执行（先装好 platform-tools）：

```sh
# 1) 记录基线
adb shell getprop ro.build.display.id
adb shell getprop ro.build.version.security_patch
adb shell uname -r

# 2) 确认 Fastboot 侧机型
adb reboot bootloader
fastboot getvar product

# 3) 复现阶段 A
fastboot oem set-gpu-preemption 0 androidboot.selinux=permissive
fastboot continue

# 4) 开机后确认结果
adb shell getenforce
adb shell getprop ro.boot.selinux
adb shell service list | grep miui.mqsas
```

| fastboot 回显 | 含义 | 处理 |
|---|---|---|
| `OKAY` / 无报错 | 参数已下发，需 `fastboot continue` 后生效 | 开机看 `getenforce` |
| `Invalid Argument, Value must be 1 or 0` | **阶段 A 已修补（CVE-2026-24087）** | 该固件无法进入宽松模式，停止后续步骤 |
| `unknown command` / `not supported` | 机型或 bootloader 不支持该 OEM 命令 | 确认机型为 `manet` |
| `FAILED (remote: 'Command not allowed')` / 含 `locked` | BL 状态或权限不允许 | 不要继续尝试 |
| `< waiting for any device >` | 未进入 Fastboot / 驱动异常 | 检查驱动、换 USB 口或数据线 |

开机后若 `getenforce` 仍是 `Enforcing`，说明参数没有真正生效（可能被内核或
bootconfig 覆盖）；`service list` 里没有 `miui.mqsas` 则说明阶段 B 也已修补。

---

## 四、已登记的实测记录

| 设备 | 固件 | 内核 | 安全补丁 | 阶段 A | 阶段 B | 来源 |
|---|---|---|---|---|---|---|
| `manet` | OS3.0.305.0.WNMCNXM | `6.1.138-android14-11-g0c3d559bcd85` | 2026-07-01 | 失败（`Invalid Argument`） | 未执行 | Issue #1 |

新版本的实测结果欢迎通过 Issue 补充（请附 `getprop ro.build.display.id`、
`uname -r`、`security_patch` 和第三节的原始回显）。

---

## 五、风险提示

- 不要为了保留漏洞而降级系统、刷写分区或长时间停留在旧安全补丁上：这些操作
  会把其他安全修复一并回退，风险远高于临时 Root 带来的收益。
- 上游随时可能继续收紧或调整命令行为，任何结论都以**本机复现结果**为准。
- 临时 Root 仅在本次开机有效，完整重启后失效属预期行为。

---

## 六、参考

- [Qualcomm June 2026 Security Bulletin](https://docs.qualcomm.com/securitybulletin/june-2026-bulletin.html) — CVE-2026-24087
- [CVE-2026-24087: 高通设备内核中的 Fastboot OEM 命令注入](https://thnuller.github.io/posts/cve-2026-24087/)
- [Preempted: From ADB Service Call to Bootloader Unlock on Xiaomi](https://bestwing.me/preempted-unlocking-xiaomi-via-two-unsanitized-strings.html)
