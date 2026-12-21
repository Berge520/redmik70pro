# -*- coding: utf-8 -*-
"""设备状态页的数据整理层：把检测结果翻译成表格行与日志行。

`mode_status` 只负责调度命令与渲染；「数据 → 行」的映射集中在这里，
全部是纯函数（不起进程、不碰 Tk），因此可以被单测直接覆盖，
也避免为了验证判定逻辑而构造整个界面。
"""

import core

# 状态表每行的列：(检测项, 结果, 说明, 颜色标签)

# 探测明细行的前缀：全角空格保证子项在表格里呈现缩进层级，
# 复制成文本时（见 summary_lines）会被识别并转成两个半角空格。
DETAIL_ITEM = '　└ 探测方式：%s'

FASTBOOT_FIELDS = (
    ('product', '产品型号'),
    ('unlocked', '解锁状态'),
    ('current-slot', '当前槽位'),
    ('secure', '安全启动'),
)


# ---------------------------------------------------------------
#  Root / KernelSU 探测结果
# ---------------------------------------------------------------
def probe_detail_rows(detail):
    """把 [(方式, 结果描述, 是否命中)] 转成子项行。"""
    return [(DETAIL_ITEM % name,
             '命中' if hit else '未命中',
             result,
             'ok' if hit else '') for name, result, hit in detail]


def probe_detail_logs(detail):
    """子项的日志行：与表格内容一致，但保持一行一条便于 grep。"""
    return ['  [%s] %s：%s' % ('命中' if hit else '未命中', name, result)
            for name, result, hit in detail]


def root_rows(probe):
    """Root 探测（core.probe_root 的返回值）→ 汇总行 + 明细行。"""
    status, method, tag, detail = probe
    return [('Root 状态', status, method, tag)] + probe_detail_rows(detail)


def root_logs(probe):
    status, method, _tag, detail = probe
    return (['---------- Root 状态探测 ----------',
             'Root 状态：%s（%s）' % (status, method)]
            + probe_detail_logs(detail))


def ksu_rows(probe):
    """KernelSU 探测（core.probe_ksu 的返回值）→ 汇总行 + 明细行。"""
    status, method, tag, detail = probe
    return [('KernelSU', status, method, tag)] + probe_detail_rows(detail)


def ksu_logs(probe):
    status, method, _tag, detail = probe
    return (['---------- KernelSU 探测 ----------',
             'KernelSU：%s（%s）' % (status, method)]
            + probe_detail_logs(detail))


# ---------------------------------------------------------------
#  ADB 侧
# ---------------------------------------------------------------
def adb_section(baseline, slot, selinux, adb_ver, fb_ver, root, ksu):
    """ADB 侧状态：返回 (表格行, 日志行)。

    baseline : core.build_baseline() 的返回值
    slot     : ro.boot.slot_suffix（非 A/B 设备为空串）
    selinux  : getenforce 首行
    adb_ver / fb_ver : core.tool_versions() 的返回值
    root / ksu       : core.probe_root() / core.probe_ksu() 的返回值
    """
    model = baseline.get('model', '')
    release = baseline.get('release', '')
    sdk = baseline.get('sdk', '')
    build = baseline.get('build', '')
    patch = baseline.get('patch', '')
    kernel = baseline.get('kernel', '')

    rows = [
        ('设备型号', model or '未知', '', ''),
        ('Android 版本', release or '未知', '', ''),
        ('SDK 版本', sdk or '未知', '', ''),
        ('系统构建号', build or '未知', '', ''),
        ('安全补丁', patch or '未知', '决定 Fastboot 注入是否已被修补', ''),
        ('内核版本', kernel or '未知', '', ''),
    ]

    firmware, firmware_tag = core.firmware_note(baseline)
    rows.append(('固件评估', '需注意' if firmware_tag else '可尝试',
                 firmware, firmware_tag))

    if slot:
        rows.append(('当前活动槽', slot, 'A/B 分区设备的活动槽位', 'ok'))
    else:
        rows.append(('当前活动槽', '非 A/B 设备',
                     '未读取到 ro.boot.slot_suffix', ''))

    if selinux:
        # Permissive 是本方案的临时状态，值得显眼提示；Enforcing 属正常。
        selinux_tag = 'warn' if selinux.lower() == 'permissive' else 'ok'
    else:
        selinux_tag = ''
    rows.append(('SELinux 状态', selinux or '未知',
                 'Permissive 表示宽松模式，Enforcing 为强制模式', selinux_tag))

    rows.append(('adb 版本', adb_ver or '未知', '', ''))
    rows.append(('fastboot 版本', fb_ver or '未知', '', ''))
    rows.extend(root_rows(root))
    rows.extend(ksu_rows(ksu))

    logs = [
        '型号：%s' % (model or '未知'),
        'Android 版本：%s' % (release or '未知'),
        'SDK 版本：%s' % (sdk or '未知'),
        '构建号：%s' % (build or '未知'),
        '安全补丁：%s' % (patch or '未知'),
        '内核版本：%s' % (kernel or '未知'),
        '当前活动槽：%s' % (slot or '（非 A/B 分区设备）'),
        'SELinux：%s' % (selinux or '未知'),
        '[固件评估] %s' % firmware,
    ]
    # 版本号缺失时不写日志，避免刷出一行「未知」噪音（表格里仍有占位）。
    if adb_ver:
        logs.append('adb 版本：%s' % adb_ver)
    if fb_ver:
        logs.append('fastboot 版本：%s' % fb_ver)
    logs.extend(root_logs(root))
    logs.extend(ksu_logs(ksu))
    return rows, logs


def not_ready_section(adb_devices):
    """ADB 不可用时的提示行：区分未连接 / Recovery / 未授权或离线。"""
    if adb_devices:
        states = '、'.join('%s(%s)' % (sn, state) for sn, state in adb_devices)
        # Recovery / sideload 下 adb 虽可用，但读不到系统属性，不能按
        # 「未授权」提示用户去点授权弹窗。
        if all(state.lower() in ('recovery', 'sideload')
               for _sn, state in adb_devices):
            return ([('ADB', 'Recovery 模式',
                      '%s；Recovery 下不读取系统属性，请重启到系统后再检测' % states,
                      'warn')],
                    ['[ADB] 设备处于 Recovery 模式：%s' % states])
        return ([('ADB', '设备未就绪',
                  '%s；请在手机上允许 USB 调试' % states, 'bad')],
                ['[ADB] 检测到设备但未就绪：%s' % states])
    return ([('ADB', '未连接', '请连接手机并开启 USB 调试', 'bad')],
            ['[ADB] 未连接'])


# ---------------------------------------------------------------
#  Fastboot 侧
# ---------------------------------------------------------------
def fastboot_note(key, value):
    """按字段给出结论与颜色标签，返回 (说明, tag)。"""
    low = (value or '').lower()
    if key == 'product':
        if core.match_k70(value):
            return '符合本工具的目标机型', 'ok'
        return '不是红米 K70 Pro（manet），请勿继续', 'warn'
    if key == 'unlocked':
        if low.startswith('yes'):
            return '已解锁 BL：本方案面向未解锁设备，请确认前提', 'warn'
        if low.startswith('no'):
            return '未解锁，符合方案前提', 'ok'
        return '', ''
    if key == 'secure' and low.startswith('yes'):
        return '安全启动开启（K70 Pro 的正常状态）', ''
    return '', ''


def fastboot_section(lines):
    """`fastboot getvar all` 的输出 → (表格行, 日志行)。"""
    found = core.parse_fastboot_fields(
        lines, [key for key, _label in FASTBOOT_FIELDS])
    if not found:
        return ([('Fastboot 信息', '读取失败',
                  '请确认设备处于 Fastboot 模式且驱动正常', 'bad')],
                ['[Fastboot] getvar 未返回预期字段，请检查驱动。'])

    rows, logs = [], []
    for key, label in FASTBOOT_FIELDS:
        value = found.get(key, '')
        if not value:
            continue
        note, tag = fastboot_note(key, value)
        rows.append((label, value, note, tag))
        logs.append('%s：%s%s' % (label, value,
                                  ('（%s）' % note) if note else ''))
    return rows, logs


# ---------------------------------------------------------------
#  导出
# ---------------------------------------------------------------
def summary_lines(rows):
    """把状态表转成纯文本行（供「复制设备信息」使用）。

    子项（探测明细）缩进两个空格，并用「名称: 结果（说明）」的统一格式，
    便于直接贴到 Issue 或聊天窗口里阅读。
    """
    out = []
    for item, value, note, _tag in rows:
        name = (item or '').strip()
        if name.startswith('└'):
            name = '  ' + name
        line = '%s: %s' % (name, value)
        if note:
            line += '（%s）' % note
        out.append(line)
    return out
