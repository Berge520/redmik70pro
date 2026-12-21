# -*- coding: utf-8 -*-
"""推送 ksud / 下发提权命令 / 读取 ksulog 的共用助手单测。"""

import os
import sys
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_TESTS, '..', 'code', 'gui'))
sys.path.insert(0, _TESTS)

import core  # noqa: E402
from _fakes import FakeRunner  # noqa: E402


class PushKsudTest(unittest.TestCase):
    def test_missing_ksud(self):
        logs = []
        with mock.patch.object(core, 'find_ksud', return_value=None):
            ok, msg = core.push_ksud(FakeRunner(), log=logs.append)
        self.assertFalse(ok)
        self.assertIn('找不到 ksud', msg)
        self.assertTrue(logs[0].startswith('[错误]'))

    def test_push_failure(self):
        runner = FakeRunner(routes={'adb push': (1, [])})
        logs = []
        with mock.patch.object(core, 'find_ksud', return_value='ksud'):
            ok, msg = core.push_ksud(runner, log=logs.append)
        self.assertFalse(ok)
        self.assertIn('adb push', msg)
        # push 失败后不应再执行 chmod
        self.assertEqual(runner.count('chmod 777'), 0)

    def test_chmod_failure_is_fatal_by_default(self):
        runner = FakeRunner(routes={'chmod 777': (1, [])})
        logs = []
        with mock.patch.object(core, 'find_ksud', return_value='ksud'):
            ok, msg = core.push_ksud(runner, log=logs.append)
        self.assertFalse(ok)
        self.assertIn('chmod', msg)
        self.assertTrue(any(line.startswith('[错误]') for line in logs))

    def test_chmod_failure_is_warning_when_not_required(self):
        runner = FakeRunner(routes={'chmod 777': (1, [])})
        logs = []
        with mock.patch.object(core, 'find_ksud', return_value='ksud'):
            ok, msg = core.push_ksud(runner, log=logs.append,
                                     require_chmod=False)
        self.assertTrue(ok)
        self.assertIn('chmod', msg)
        self.assertTrue(any(line.startswith('[警告]') for line in logs))

    def test_success(self):
        runner = FakeRunner()
        logs = []
        with mock.patch.object(core, 'find_ksud', return_value='ksud'):
            ok, msg = core.push_ksud(runner, log=logs.append)
        self.assertTrue(ok)
        self.assertIn('已推送', msg)
        self.assertTrue(logs[-1].startswith('[成功]'))
        self.assertEqual(runner.count('adb push ksud /data/local/tmp/'), 1)
        self.assertEqual(runner.count('chmod 777 ' + core.KSUD_REMOTE), 1)


class RunExploitTest(unittest.TestCase):
    def test_runs_exploit_command(self):
        runner = FakeRunner(routes={'service call': (0, ['result'])})
        res = core.run_exploit(runner)
        self.assertTrue(res.ok)
        self.assertEqual(runner.count(core.EXPLOIT_CMD), 1)


class KsulogTest(unittest.TestCase):
    def test_tail_keeps_last_lines(self):
        runner = FakeRunner(routes={'cat /sdcard/ksulog.txt': (0, [
            'l1', 'l2', 'l3', 'l4'])})
        self.assertEqual(core.ksulog_tail(runner, tail=2), ['l3', 'l4'])

    def test_tail_empty_when_unavailable(self):
        self.assertEqual(core.ksulog_tail(FakeRunner(code=1)), [])

    def test_log_ksulog_writes_banner(self):
        runner = FakeRunner(routes={'cat /sdcard/ksulog.txt': (0, ['line-a'])})
        logs = []
        self.assertTrue(core.log_ksulog(runner, logs.append))
        self.assertTrue(logs[0].startswith('----------'))
        self.assertIn('line-a', logs)
        self.assertTrue(logs[-1].startswith('----'))

    def test_log_ksulog_silent_without_content(self):
        logs = []
        self.assertFalse(core.log_ksulog(FakeRunner(code=1), logs.append))
        self.assertEqual(logs, [])


class DpiAwarenessTest(unittest.TestCase):
    def test_returns_bool_without_raising(self):
        self.assertIsInstance(core.enable_dpi_awareness(), bool)


if __name__ == '__main__':
    unittest.main()
