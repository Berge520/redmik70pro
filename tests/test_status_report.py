# -*- coding: utf-8 -*-
"""状态页数据整理层（status_report）单测：不依赖真机与 Tk。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'code', 'gui'))

import status_report  # noqa: E402


K70_BASELINE = {
    'model': '23117RK66C', 'device': 'manet', 'release': '15',
    'sdk': '35', 'build': 'OS3.0.4.0.WPMCNXM', 'patch': '2026-07-01',
    'kernel': '6.1.138-android14-11',
}

ROOT_PROBE = ('已获取', 'su/shell 返回 uid=0', 'ok',
              [('su -c id', '返回 uid=0', True),
               ('adb shell id', '未返回 uid=0', False)])

KSU_PROBE = ('未检测到', '未发现管理器包 / 内核模块 / ksud 载荷', 'bad',
             [('管理器包', '未安装', False)])


def make_section(baseline=None, slot='_a', selinux='enforcing',
                 adb_ver='1.0.41', fb_ver='36.0.0', root=None, ksu=None):
    return status_report.adb_section(
        dict(baseline or K70_BASELINE), slot, selinux, adb_ver, fb_ver,
        root or ROOT_PROBE, ksu or KSU_PROBE)


class AdbSectionTest(unittest.TestCase):
    def test_row_order_and_firmware_conclusion(self):
        rows, _logs = make_section()
        names = [row[0] for row in rows]
        self.assertEqual(names[:7], ['设备型号', 'Android 版本', 'SDK 版本',
                                     '系统构建号', '安全补丁', '内核版本', '固件评估'])
        firmware = rows[6]
        self.assertEqual(firmware[1], '需注意')
        self.assertEqual(firmware[3], 'warn')

    def test_old_patch_can_be_attempted(self):
        rows, _logs = make_section(baseline=dict(K70_BASELINE, patch='2026-05-05'))
        firmware = [row for row in rows if row[0] == '固件评估'][0]
        self.assertEqual(firmware[1], '可尝试')
        self.assertEqual(firmware[3], '')

    def test_other_device_is_flagged(self):
        rows, _logs = make_section(
            baseline=dict(K70_BASELINE, device='vermeer', model='', patch=''))
        firmware = [row for row in rows if row[0] == '固件评估'][0]
        self.assertEqual(firmware[3], 'bad')
        self.assertIn('K70 Pro', firmware[2])

    def test_selinux_tags(self):
        cases = (('permissive', 'warn'), ('enforcing', 'ok'))
        for value, tag in cases:
            rows, _logs = make_section(selinux=value)
            row = [r for r in rows if r[0] == 'SELinux 状态'][0]
            self.assertEqual(row[1], value)
            self.assertEqual(row[3], tag)
        # 读不到状态时既不判宽松也不判正常，只显示未知
        rows, _logs = make_section(selinux='')
        row = [r for r in rows if r[0] == 'SELinux 状态'][0]
        self.assertEqual(row[1], '未知')
        self.assertEqual(row[3], '')

    def test_slot(self):
        rows, _logs = make_section(slot='_b')
        row = [r for r in rows if r[0] == '当前活动槽'][0]
        self.assertEqual(row[1], '_b')
        self.assertEqual(row[3], 'ok')

        rows, _logs = make_section(slot='')
        row = [r for r in rows if r[0] == '当前活动槽'][0]
        self.assertEqual(row[1], '非 A/B 设备')
        self.assertEqual(row[3], '')

    def test_probe_details_are_nested_and_tagged(self):
        rows, logs = make_section()
        detail = [r for r in rows if r[0].startswith('　└ ')]
        self.assertEqual(len(detail), 3)
        self.assertEqual(detail[0][0], '　└ 探测方式：su -c id')
        self.assertEqual(detail[0][1], '命中')
        self.assertEqual(detail[0][3], 'ok')
        self.assertEqual(detail[1][1], '未命中')
        self.assertEqual(detail[1][3], '')
        self.assertTrue(any('Root 状态探测' in line for line in logs))
        self.assertTrue(any('KernelSU 探测' in line for line in logs))

    def test_missing_versions_are_not_logged(self):
        rows, logs = make_section(adb_ver='', fb_ver='')
        self.assertFalse(any(line.startswith('adb 版本') for line in logs))
        self.assertFalse(any(line.startswith('fastboot 版本') for line in logs))
        row = [r for r in rows if r[0] == 'adb 版本'][0]
        self.assertEqual(row[1], '未知')

    def test_logs_carry_firmware_and_versions(self):
        _rows, logs = make_section()
        self.assertTrue(any(line.startswith('[固件评估]') for line in logs))
        self.assertIn('adb 版本：1.0.41', logs)
        self.assertIn('fastboot 版本：36.0.0', logs)


class NotReadySectionTest(unittest.TestCase):
    def test_unauthorized_device(self):
        rows, logs = status_report.not_ready_section([('abc123', 'unauthorized')])
        self.assertEqual(rows[0][1], '设备未就绪')
        self.assertIn('abc123(unauthorized)', rows[0][2])
        self.assertEqual(rows[0][3], 'bad')
        self.assertIn('abc123(unauthorized)', logs[0])

    def test_no_device(self):
        rows, logs = status_report.not_ready_section([])
        self.assertEqual(rows[0], ('ADB', '未连接', '请连接手机并开启 USB 调试', 'bad'))
        self.assertEqual(logs, ['[ADB] 未连接'])

    def test_recovery_mode(self):
        rows, logs = status_report.not_ready_section([('abc', 'recovery')])
        self.assertEqual(rows[0][1], 'Recovery 模式')
        self.assertEqual(rows[0][3], 'warn')
        self.assertNotIn('USB 调试', rows[0][2])
        self.assertIn('Recovery', logs[0])


class FastbootSectionTest(unittest.TestCase):
    def test_fields_and_tags(self):
        rows, logs = status_report.fastboot_section([
            '(bootloader) product: manet',
            '(bootloader) unlocked: no',
            '(bootloader) current-slot: _a',
            '(bootloader) secure: yes',
        ])
        values = {row[0]: row for row in rows}
        self.assertEqual(values['产品型号'][1], 'manet')
        self.assertEqual(values['产品型号'][3], 'ok')
        self.assertEqual(values['解锁状态'][1:3], ('no', '未解锁，符合方案前提'))
        self.assertIn('安全启动', values)
        self.assertEqual(values['当前槽位'][1], '_a')
        self.assertTrue(any('产品型号：manet' in line for line in logs))

    def test_unlocked_bootloader_warns(self):
        rows, _logs = status_report.fastboot_section(['unlocked: yes'])
        self.assertEqual(rows[0][3], 'warn')

    def test_other_product_warns(self):
        rows, _logs = status_report.fastboot_section(['product: vermeer'])
        self.assertEqual(rows[0][3], 'warn')

    def test_empty_output(self):
        rows, logs = status_report.fastboot_section([])
        self.assertEqual(rows[0][1], '读取失败')
        self.assertEqual(rows[0][3], 'bad')
        self.assertIn('getvar', logs[0])


class SummaryLinesTest(unittest.TestCase):
    def test_indent_and_note(self):
        lines = status_report.summary_lines([
            ('设备型号', '23117RK66C', '', ''),
            ('　└ 探测方式：su -c id', '命中', '返回 uid=0', 'ok'),
            ('Fastboot', '未连接', '', 'bad'),
        ])
        self.assertEqual(lines[0], '设备型号: 23117RK66C')
        self.assertEqual(lines[1], '  └ 探测方式：su -c id: 命中（返回 uid=0）')
        self.assertEqual(lines[2], 'Fastboot: 未连接')

    def test_empty_rows(self):
        self.assertEqual(status_report.summary_lines([]), [])


if __name__ == '__main__':
    unittest.main()
