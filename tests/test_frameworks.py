# -*- coding: utf-8 -*-
"""Zygisk / Xposed 后端（zygisk_core / xposed_core）纯逻辑单测。

全部通过 Runner 替身驱动，不需要真机，也不依赖 tkinter。
"""

import os
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_TESTS, '..', 'code', 'gui'))
sys.path.insert(0, _TESTS)

import core  # noqa: E402
from _fakes import FakeRunner  # noqa: E402


class ZygiskDetectTest(unittest.TestCase):
    def test_neozygisk_by_entry_binary(self):
        runner = FakeRunner(routes={
            'test -x ' + core.ZYGISK_NEO_BIN: (0, []),
        })
        self.assertEqual(core.detect_zygisk(runner), core.ZY_NEO)

    def test_zygisk_next_by_binary_layout(self):
        runner = FakeRunner(routes={
            'test -x ' + core.ZYGISK_NEO_BIN: (1, []),
            'ls ' + core.ZYGISK_MODULE_DIR + '/bin/': (0, [
                core.ZYGISK_MODULE_DIR + '/bin/arm64/zygiskd']),
        })
        self.assertEqual(core.detect_zygisk(runner), core.ZY_NEXT)

    def test_none_installed(self):
        # code=1：所有 test/pgrep 失败、ls 无输出 → 未安装任何框架
        self.assertEqual(core.detect_zygisk(FakeRunner(code=1)), core.ZY_NONE)


class PgrepPatternTest(unittest.TestCase):
    """探测进程时必须用括号写法，避免命中执行它的 sh 自身命令行。"""

    def test_bracketed_process_name(self):
        self.assertEqual(core.pgrep_self_safe('zygisk-ptrace64'),
                         '[z]ygisk-ptrace64')
        self.assertEqual(core.pgrep_self_safe('zn-nsdaemon-zygote'),
                         '[z]n-nsdaemon-zygote')

    def test_vectord_pattern(self):
        self.assertEqual(core.VECTORD_PATTERN, '[v]ectord')


class ZygiskStatusTest(unittest.TestCase):
    def test_read_prop(self):
        runner = FakeRunner(routes={
            'cat ' + core.ZYGISK_NEO_PROP: (0, [
                'monitor: 😋 tracing',
                'zygote64: 😋 injected',
                'daemon64: 😋 running',
            ]),
        })
        info = core.zygisk_read_prop(runner)
        self.assertEqual(info['monitor'], '😋 tracing')
        self.assertEqual(info['zygote64'], '😋 injected')
        # 只有 zygote64 的值为 injected，故接管数为 1
        self.assertEqual(core.zygisk_zygote_count(runner, core.ZY_NEO), 1)

    def test_next_zygote_states(self):
        runner = FakeRunner(routes={'zygiskd status': (0, ['zygote_states: 2'])})
        self.assertEqual(core.zygisk_zygote_count(runner, core.ZY_NEXT), 2)
        self.assertIs(core.zygote_injected(runner, core.ZY_NEXT), True)

    def test_next_status_without_field(self):
        runner = FakeRunner(routes={'zygiskd status': (0, ['unexpected output'])})
        self.assertEqual(core.zygisk_zygote_count(runner, core.ZY_NEXT), -1)
        # 无法判定时返回 None，而不是谎报未注入
        self.assertIsNone(core.zygote_injected(runner, core.ZY_NEXT))

    def test_zygote_pid_numeric_only(self):
        runner = FakeRunner(routes={'pidof zygote64': (0, ['1234', 'not-a-pid'])})
        self.assertEqual(core.zygote64_pid(runner), '1234')


class RestartZygoteTest(unittest.TestCase):
    def test_cancel_stops_before_waiting(self):
        runner = FakeRunner(routes={
            'pidof zygote64': (0, ['111']),
            'pidof zygote': (0, ['222']),
            'kill -9': (0, []),
        })
        self.assertFalse(core.restart_zygote(runner, should_stop=lambda: True))
        # 两个 zygote 都按 PID 精确 kill（不用 pkill -f，避免杀掉 su 自身）
        self.assertEqual(runner.count('kill -9'), 1)


class XposedDetectTest(unittest.TestCase):
    def test_vector_by_bundled_cli(self):
        runner = FakeRunner(routes={
            'test -x /data/adb/modules/zygisk_vector/cli': (0, []),
        })
        self.assertEqual(core.detect_xposed(runner),
                         (core.XP_VECTOR, '/data/adb/modules/zygisk_vector/cli'))

    def test_lsposed_by_cli(self):
        runner = FakeRunner(routes={
            'test -x /data/adb/modules/zygisk_vector/cli': (1, []),
            'test -x /data/adb/vector/bin/cli': (1, []),
            'test -x /data/adb/lspd/bin/cli': (0, []),
        })
        self.assertEqual(core.detect_xposed(runner),
                         (core.XP_LSPOSED, '/data/adb/lspd/bin/cli'))

    def test_original_installed_without_module_list(self):
        runner = FakeRunner(routes={
            'test -x': (1, []),
            'test -f': (1, []),
            'pm list packages': (0, ['package:de.robv.android.xposed.installer']),
        })
        self.assertEqual(core.detect_xposed(runner), (core.XP_ORIGINAL_INSTALLED, ''))

    def test_none_installed(self):
        self.assertEqual(core.detect_xposed(FakeRunner(code=1)),
                         (core.XP_NONE, ''))


class XposedScopeGuardTest(unittest.TestCase):
    def test_add_rejects_invalid_target_without_running(self):
        runner = FakeRunner()
        ok, msg = core.xposed_scope_add(
            runner, '/cli', 'com.mod', 'com.app/0; rm -rf /')
        self.assertFalse(ok)
        self.assertIn('拒绝', msg)
        self.assertEqual(runner.calls, [])

    def test_remove_rejects_invalid_target_without_running(self):
        runner = FakeRunner()
        ok, _msg = core.xposed_scope_remove(runner, '/cli', 'com.mod', 'bad')
        self.assertFalse(ok)
        self.assertEqual(runner.calls, [])

    def test_add_runs_cli_for_valid_target(self):
        runner = FakeRunner(routes={'scope add': (0, ['ok'])})
        ok, out = core.xposed_scope_add(runner, '/cli', 'com.mod', 'com.app/0')
        self.assertTrue(ok)
        self.assertEqual(out, 'ok')
        self.assertEqual(runner.count('scope add com.mod com.app/0'), 1)


class XposedCoreTest(unittest.TestCase):
    def test_scope_target_whitelist(self):
        self.assertTrue(core.valid_scope_target('com.example.app/0'))
        self.assertTrue(core.valid_scope_target('com.example.app/999'))
        self.assertFalse(core.valid_scope_target('com.example.app'))
        self.assertFalse(core.valid_scope_target('com.example.app/-1'))
        self.assertFalse(core.valid_scope_target('com.example.app/0; rm -rf /'))
        self.assertFalse(core.valid_scope_target('a b/0'))

    def test_module_list_parsing(self):
        runner = FakeRunner(routes={'modules ls': (0, [
            'PACKAGE  UID  STATUS',
            'com.example.mod  10688  enabled',
            'bad/token!!',
        ])})
        self.assertEqual(
            core.xposed_module_list(runner, '/data/adb/vector/bin/cli'),
            [('com.example.mod', 'enabled')])

    def test_hook_evidence_counts_tags(self):
        runner = FakeRunner(routes={'log cat': (0, [
            '[ 1 2:3:4 I/VectorLegacyBridge ] [VoiceAssistHook] process=com.x',
            '[ 1 2:3:4 I/VectorLegacyBridge ] [VoiceAssistHook] process=com.y',
            '[ 1 2:3:4 I/VectorLegacyBridge ] [HyperCeiler] process=com.z',
        ])})
        self.assertEqual(core.xposed_hook_evidence(runner, '/cli'),
                         [('VoiceAssistHook', 2), ('HyperCeiler', 1)])

    def test_scope_json_parsing(self):
        runner = FakeRunner(routes={'scope ls --json': (0, [
            '{"data":[{"APP_PACKAGE":"com.a","USER_ID":0},'
            '{"APP_PACKAGE":"com.b","USER_ID":10}],"success":true}'])})
        self.assertEqual(core.xposed_scope_list(runner, '/cli', 'com.mod'),
                         [('com.a', 0), ('com.b', 10)])

    def test_original_lists_filter_invalid_tokens(self):
        conf = core.XP_ORIG_CONF
        runner = FakeRunner(routes={
            'cat ' + core.XP_ORIG_LIST: (0, ['com.a', 'com.b', '../bad', '']),
            'cat ' + core.XP_ORIG_DISABLED: (0, ['com.b']),
        })
        enabled, disabled = core.xposed_original_lists(runner)
        self.assertEqual(enabled, {'com.a', 'com.b'})
        self.assertEqual(disabled, {'com.b'})
        self.assertIn(conf, core.XP_ORIG_LIST)


if __name__ == '__main__':
    unittest.main()
