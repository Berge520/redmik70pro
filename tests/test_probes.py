# -*- coding: utf-8 -*-
"""Root / KernelSU 探测单测：ProbeFacts 缓存与两条探测的结论口径。"""

import os
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_TESTS, '..', 'code', 'gui'))
sys.path.insert(0, _TESTS)

import core  # noqa: E402
from _fakes import FakeRunner  # noqa: E402


def _device_runner():
    """一台「非 root、内核模块已加载、MQSAS 无关」的模拟设备。"""
    return FakeRunner(routes={
        'id': (0, ['uid=2000(shell) gid=2000(shell)']),
        'which su': (0, []),
        'test -x /data/adb/ksud': (1, []),
        'ls /sys/module/': (0, ['kernelsu', 'ext4']),
        'getenforce': (0, ['Enforcing']),
        'pm list packages': (0, []),
    })


class ProbeRootTest(unittest.TestCase):
    def test_uid0_is_authoritative_and_short_circuits(self):
        runner = FakeRunner(routes={'id': (0, ['uid=0(root) gid=0(root)'])})
        status, reason, tag, detail = core.probe_root(runner)
        self.assertEqual(status, '已获取')
        self.assertIn('uid=0', reason)
        self.assertEqual(tag, 'ok')
        # 权威命中后不再跑 su 二进制 / 模块 / SELinux 探测
        self.assertEqual(len(detail), 2)
        self.assertEqual(runner.count('ls /sys/module/'), 0)
        self.assertEqual(runner.count('getenforce'), 0)

    def test_kernel_module_is_only_circumstantial(self):
        status, reason, tag, _detail = core.probe_root(_device_runner())
        self.assertEqual(status, '疑似已获取（未确认）')
        self.assertIn('kernelsu', reason)
        self.assertEqual(tag, 'warn')

    def test_no_evidence(self):
        runner = FakeRunner(code=1)
        status, _reason, tag, _detail = core.probe_root(runner)
        self.assertEqual(status, '未获取')
        self.assertEqual(tag, 'bad')


class ProbeKsuTest(unittest.TestCase):
    def test_manager_package(self):
        runner = FakeRunner(routes={
            'id': (0, ['uid=2000']),
            'pm list packages': (0, ['package:me.weishu.kernelsu']),
        })
        status, _reason, tag, _detail = core.probe_ksu(runner)
        self.assertEqual(status, '已安装（管理器存在）')
        self.assertEqual(tag, 'ok')

    def test_adb_dir_is_weak_evidence(self):
        runner = FakeRunner(routes={
            'test -x /data/adb/ksud': (1, []),
            'test -d /data/adb': (0, []),
        })
        status, _reason, tag, _detail = core.probe_ksu(runner)
        self.assertEqual(status, '疑似已加载（目录存在）')
        self.assertEqual(tag, 'warn')

    def test_not_detected(self):
        status, _reason, tag, _detail = core.probe_ksu(FakeRunner(code=1))
        self.assertEqual(status, '未检测到')
        self.assertEqual(tag, 'bad')


class ProbeFactsSharingTest(unittest.TestCase):
    def test_shared_facts_read_device_once(self):
        runner = _device_runner()
        facts = core.ProbeFacts(runner)
        root = core.probe_root(runner, facts)
        ksu = core.probe_ksu(runner, facts)
        self.assertEqual(root[0], '疑似已获取（未确认）')
        self.assertEqual(ksu[0], '已加载（内核模块）')
        # 两条探测共用同一份事实：模块列表与 ksud 探测各只跑一次
        self.assertEqual(runner.count('ls /sys/module/'), 1)
        self.assertEqual(runner.count('test -x /data/adb/ksud'), 1)
        self.assertEqual(runner.count('getenforce'), 1)

    def test_without_facts_repeats_device_reads(self):
        runner = _device_runner()
        core.probe_root(runner)
        core.probe_ksu(runner)
        # 未共享事实：模块列表被两条探测各读一次
        self.assertEqual(runner.count('ls /sys/module/'), 2)
        # KernelSU 在内核模块处就短路，故 ksud 探测只发生一次
        self.assertEqual(runner.count('test -x /data/adb/ksud'), 1)

    def test_facts_are_lazy(self):
        # 权威命中后不应触发任何旁证读取
        runner = FakeRunner(routes={'id': (0, ['uid=0'])})
        facts = core.ProbeFacts(runner)
        core.probe_root(runner, facts)
        self.assertEqual(runner.count('ls /sys/module/'), 0)
        self.assertEqual(runner.count('pm list packages'), 0)


if __name__ == '__main__':
    unittest.main()
