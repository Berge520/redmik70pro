# -*- coding: utf-8 -*-
"""核心纯函数单测：不依赖真机与 Tk，可在 CI 直接运行。

运行方式（仓库根目录）：
    python -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_TESTS, '..', 'code', 'gui'))
sys.path.insert(0, _TESTS)

import core  # noqa: E402
from _fakes import FakeRunner  # noqa: E402


class ClassifyFastbootTest(unittest.TestCase):
    def test_patched_bootloader(self):
        text = ("FAILED (remote: 'Set GPU HW Preemption: "
                "Invalid Argument, Value must be 1 or')")
        self.assertEqual(core.classify_fastboot(text), core.FB_PATCHED)

    def test_unknown_command(self):
        self.assertEqual(core.classify_fastboot('FAILED (remote: unknown command)'),
                         core.FB_UNSUPPORTED)

    def test_no_device(self):
        self.assertEqual(core.classify_fastboot('< waiting for any device >'),
                         core.FB_NODEV)

    def test_generic_failure(self):
        self.assertEqual(core.classify_fastboot('something else'), core.FB_FAILED)


class FastbootHelpersTest(unittest.TestCase):
    def test_product_parsed(self):
        runner = FakeRunner(['product: manet', 'finished. total time: 0.002s'])
        self.assertEqual(core.fastboot_product(runner), 'manet')

    def test_product_with_bootloader_prefix(self):
        runner = FakeRunner(['(bootloader) product: manet'])
        self.assertEqual(core.fastboot_product(runner), 'manet')

    def test_product_missing(self):
        self.assertEqual(core.fastboot_product(FakeRunner([])), '')

    def test_set_selinux_ok(self):
        _, kind = core.fastboot_set_selinux(FakeRunner(['OKAY'], 0))
        self.assertEqual(kind, core.FB_OK)

    def test_set_selinux_patched(self):
        runner = FakeRunner(
            ["FAILED (remote: 'Set GPU HW Preemption: "
             "Invalid Argument, Value must be 1 or')"], 1)
        _, kind = core.fastboot_set_selinux(runner)
        self.assertEqual(kind, core.FB_PATCHED)

    def test_set_selinux_no_device(self):
        _, kind = core.fastboot_set_selinux(FakeRunner(['< waiting for any device >'], 1))
        self.assertEqual(kind, core.FB_NODEV)


class DeviceMatchTest(unittest.TestCase):
    def test_k70_pro_is_matched(self):
        self.assertTrue(core.match_k70('manet'))
        self.assertTrue(core.match_k70('23117RK66C'))
        self.assertTrue(core.match_k70('Redmi K70 Pro'))

    def test_other_devices_are_rejected(self):
        # vermeer = 红米 K70，2211133C = 小米 13：都曾被误写进判定表。
        self.assertFalse(core.match_k70('vermeer'))
        self.assertFalse(core.match_k70('2211133C'))

    def test_unknown_is_rejected(self):
        self.assertFalse(core.match_k70('未知机型'))
        self.assertFalse(core.match_k70(''))


class MqsasTest(unittest.TestCase):
    def test_present(self):
        self.assertTrue(core.mqsas_present(FakeRunner(['1 miui.mqsas.IMQSNative: []'])))

    def test_absent(self):
        self.assertFalse(core.mqsas_present(FakeRunner(['0 phone: []'])))


class DecodeTest(unittest.TestCase):
    def test_utf8_preferred(self):
        self.assertEqual(core._decode('中文'.encode('utf-8')), '中文')

    def test_gbk_fallback(self):
        self.assertEqual(core._decode('中文'.encode('gbk')), '中文')

    def test_none(self):
        self.assertEqual(core._decode(None), '')


class FirmwareNoteTest(unittest.TestCase):
    def test_patched_patch_level(self):
        note, tag = core.firmware_note(
            {'device': 'manet', 'model': '23117RK66C', 'patch': '2026-07-01'})
        self.assertEqual(tag, 'warn')
        self.assertIn('2026-06', note)

    def test_old_patch_level(self):
        _, tag = core.firmware_note(
            {'device': 'manet', 'model': '', 'patch': '2026-05-05'})
        self.assertEqual(tag, '')

    def test_missing_patch(self):
        _, tag = core.firmware_note({'device': 'manet', 'model': '', 'patch': ''})
        self.assertEqual(tag, 'warn')

    def test_other_device(self):
        note, tag = core.firmware_note(
            {'device': 'vermeer', 'model': '', 'patch': '2026-07-01'})
        self.assertEqual(tag, 'bad')
        self.assertIn('K70 Pro', note)

    def test_patch_cutoff_compare(self):
        self.assertTrue(core.patch_at_or_after('2026-07-01'))
        self.assertTrue(core.patch_at_or_after('2026-06-01'))
        self.assertFalse(core.patch_at_or_after('2025-10-01'))

    def test_patch_cutoff_unparsable(self):
        # None 表示"读不懂"，与"确认早于切点"的 False 必须区分
        for bad in ('', '2026-6', 'unknown', None):
            self.assertIsNone(core.patch_at_or_after(bad))


class NameWhitelistTest(unittest.TestCase):
    def test_module_names(self):
        self.assertTrue(core.valid_module_name('zygisksu'))
        self.assertFalse(core.valid_module_name('..'))
        self.assertFalse(core.valid_module_name('a b'))

    def test_xposed_ids(self):
        self.assertTrue(core.valid_xposed_id('com.example.module'))
        self.assertFalse(core.valid_xposed_id('.hidden'))
        self.assertFalse(core.valid_xposed_id('a..b'))


class FastbootParseTest(unittest.TestCase):
    def test_bootloader_prefix_is_stripped(self):
        found = core.parse_fastboot_fields(
            ['(bootloader) product: manet', 'unlocked: no', 'junk'],
            ('product', 'unlocked'))
        self.assertEqual(found, {'product': 'manet', 'unlocked': 'no'})

    def test_unknown_keys_are_ignored(self):
        found = core.parse_fastboot_fields(['other: 1'], ('product',))
        self.assertEqual(found, {})


class AdbParseTest(unittest.TestCase):
    def test_parse_devices(self):
        lines = ['List of devices attached', 'a234db9\tdevice', '',
                 'xyz\tunauthorized']
        self.assertEqual(core._parse_adb_devices(lines),
                         [('a234db9', 'device'), ('xyz', 'unauthorized')])

    def test_describe_states(self):
        connected = core.DeviceState()
        connected.adb = True
        self.assertEqual(connected.describe(), 'ADB 已连接')
        pending = core.DeviceState()
        pending.adb_devices = [('x', 'unauthorized')]
        self.assertIn('unauthorized', pending.describe())

    def test_describe_recovery_and_fastboot(self):
        rec = core.DeviceState()
        rec.adb_devices = [('x', 'recovery')]
        rec.adb_recovery = True
        self.assertIn('Recovery', rec.describe())
        self.assertIn('x(recovery)', rec.describe())

        fb = core.DeviceState()
        fb.fastboot_devices = ['abc']
        fb.fastboot = True
        self.assertEqual(fb.describe(), 'Fastboot 已连接')

        both = core.DeviceState()
        both.adb = both.fastboot = True
        self.assertTrue(both.any)
        self.assertEqual(both.describe(), 'ADB 与 Fastboot 均已连接')

    def test_describe_idle(self):
        idle = core.DeviceState()
        self.assertFalse(idle.any)
        self.assertEqual(idle.describe(), '未检测到设备')


class RunnerMissingToolTest(unittest.TestCase):
    def test_missing_binary(self):
        # 找不到可执行文件时应给出结论码 127 与可读提示，而不是抛异常。
        res = core.Runner().run(['definitely-not-a-real-binary-xyz'])
        self.assertEqual(res.code, 127)
        self.assertIn('未找到命令', res.text)


class ModuleStateTest(unittest.TestCase):
    def test_batch_markers(self):
        runner = FakeRunner(routes={
            'ls /data/adb/modules/': (0, ['zygisksu', 'zygisk_vector']),
            'find /data/adb/modules': (0, ['/data/adb/modules/zygisk_vector/disable']),
            'module.prop': (0, ['name=Demo']),
        })
        self.assertEqual(core.list_module_states(runner),
                         [('zygisksu', 'Demo', 'enabled'),
                          ('zygisk_vector', 'Demo', 'disabled')])

    def test_fallback_when_find_unavailable(self):
        runner = FakeRunner(routes={
            'ls /data/adb/modules/': (0, ['zygisksu']),
            'find /data/adb/modules': (1, []),
            'module.prop': (0, ['name=Demo']),
            'test -f': (1, []),
        })
        self.assertEqual(core.list_module_states(runner),
                         [('zygisksu', 'Demo', 'enabled')])

    def test_backup_lines(self):
        lines = core.module_backup_lines([
            ('zygisksu', 'Zygisk Next', 'enabled'),
            ('foo', '', 'removed'),
            ('bar', 'Bar', 'unknown'),
        ])
        self.assertEqual(lines, ['zygisksu\tZygisk Next\t已启用',
                                 'foo\t\t待删除',
                                 'bar\tBar\tunknown'])

    def test_module_names_batch(self):
        runner = FakeRunner(routes={
            'for d in /data/adb/modules': (0, [
                'zygisksu|Zygisk Next',
                'foo|Foo = Bar',          # 名称里带 = 也要完整保留
                'bad name|ignored',       # 非法目录名丢弃
                'empty|',                 # 没有名称：交给逐模块回退
            ]),
        })
        self.assertEqual(core.read_module_names(runner),
                         {'zygisksu': 'Zygisk Next', 'foo': 'Foo = Bar'})

    def test_list_states_uses_batch_names(self):
        runner = FakeRunner(routes={
            'ls /data/adb/modules/': (0, ['zygisksu', 'foo']),
            'for d in /data/adb/modules': (0, ['zygisksu|Zygisk Next', 'foo|Foo']),
            'find /data/adb/modules': (0, []),
        })
        self.assertEqual(core.list_module_states(runner),
                         [('zygisksu', 'Zygisk Next', 'enabled'),
                          ('foo', 'Foo', 'enabled')])
        # 批量读到名称后不再逐模块 cat module.prop
        self.assertEqual(runner.count('cat /data/adb/modules/'), 0)

    def test_list_names_falls_back_when_batch_unavailable(self):
        runner = FakeRunner(routes={
            'ls /data/adb/modules/': (0, ['foo']),
            'for d in /data/adb/modules': (1, []),
            'cat /data/adb/modules/foo/module.prop': (0, ['name=Bar']),
        })
        self.assertEqual(core.list_module_names(runner), [('foo', 'Bar')])


class PropMapTest(unittest.TestCase):
    def test_parse_dump(self):
        runner = FakeRunner(['[ro.product.device]: [manet]',
                             '[ro.build.version.security_patch]: [2026-07-01]'])
        props = core.getprop_map(runner)
        self.assertEqual(props['ro.product.device'], 'manet')
        self.assertEqual(props['ro.build.version.security_patch'], '2026-07-01')

    def test_baseline_uses_dump(self):
        runner = FakeRunner(routes={
            'uname -r': (0, ['6.1.138-android14-11']),
            'getprop': (0, ['[ro.product.model]: [23117RK66C]',
                            '[ro.product.device]: [manet]',
                            '[ro.boot.slot_suffix]: [_a]',
                            '[ro.build.version.security_patch]: [2026-07-01]']),
        })
        base = core.build_baseline(runner)
        self.assertEqual(base['device'], 'manet')
        self.assertEqual(base['patch'], '2026-07-01')
        self.assertEqual(base['kernel'], '6.1.138-android14-11')
        self.assertEqual(base['model'], '23117RK66C')
        self.assertEqual(base['slot'], '_a')

    def test_k70_adapter_uses_dump(self):
        runner = FakeRunner(['[ro.product.device]: [manet]',
                             '[ro.product.model]: [23117RK66C]'])
        matched, desc = core.k70_adapter(runner)
        self.assertTrue(matched)
        self.assertIn('manet', desc)

    def test_baseline_falls_back_when_dump_unavailable(self):
        # getprop 无参转储失败/为空时，逐项回退读取，老系统也能拿到型号
        runner = FakeRunner(routes={
            'getprop ro.product.model': (0, ['23117RK66C']),
            'getprop ro.product.device': (0, ['manet']),
            'uname -r': (0, ['6.1.1-android14']),
            'getprop': (0, []),
        })
        base = core.build_baseline(runner)
        self.assertEqual(base['model'], '23117RK66C')
        self.assertEqual(base['device'], 'manet')
        self.assertEqual(base['kernel'], '6.1.1-android14')
        self.assertEqual(base['release'], '')
        self.assertEqual(base['slot'], '')
        # 确实走了逐项读取，而不是只有一次转储
        self.assertIn('shell getprop ro.product.model', runner.commands())


class FindToolCacheTest(unittest.TestCase):
    def test_lookup_is_cached(self):
        core.find_tool.cache_clear()
        try:
            first = core.find_tool('adb')
            second = core.find_tool('adb')
            self.assertEqual(first, second)
            info = core.find_tool.cache_info()
            self.assertEqual(info.misses, 1)
            self.assertEqual(info.hits, 1)
        finally:
            core.find_tool.cache_clear()


class ZygotePidTest(unittest.TestCase):
    def test_numeric_only(self):
        self.assertEqual(core.zygote64_pid(FakeRunner(['1234', 'not-a-pid'])), '1234')

    def test_non_numeric_rejected(self):
        self.assertEqual(core.zygote64_pid(FakeRunner(['nope'])), '')


class UiStateTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            core.save_ui_state({'geometry': '1280x800+10+10', 'mode': 'status'},
                               directory=tmp)
            self.assertEqual(core.load_ui_state(directory=tmp)['mode'], 'status')

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(core.load_ui_state(directory=tmp), {})

    def test_corrupted_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = core.ui_state_path(tmp)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write('{not json')
            self.assertEqual(core.load_ui_state(directory=tmp), {})


class GeometryTest(unittest.TestCase):
    SCREEN = (1920, 1080)

    def test_valid_geometry_is_kept(self):
        self.assertEqual(core.sanitize_geometry('1280x800+120+80', *self.SCREEN),
                         '1280x800+120+80')

    def test_oversized_is_clamped_to_screen(self):
        self.assertEqual(core.sanitize_geometry('3000x2000+100+50', *self.SCREEN),
                         '1920x1080+100+50')

    def test_tiny_is_raised_to_minimum(self):
        self.assertEqual(core.sanitize_geometry('200x100+100+50', *self.SCREEN),
                         '900x620+100+50')

    def test_offscreen_position_is_reset(self):
        # 换显示器/拔掉外接屏后，旧坐标可能落在屏幕外
        self.assertEqual(core.sanitize_geometry('1080x720+5000+50', *self.SCREEN),
                         '1080x720+40+40')

    def test_small_screen_never_exceeds_it(self):
        # 远程桌面 / 小屏：窗口不得比屏幕还大
        self.assertEqual(core.sanitize_geometry('1280x800+10+10', 800, 600),
                         '800x600+10+10')

    def test_unparsable_or_missing(self):
        self.assertEqual(core.sanitize_geometry('', *self.SCREEN), '')
        self.assertEqual(core.sanitize_geometry(None, *self.SCREEN), '')
        self.assertEqual(core.sanitize_geometry('fullscreen', *self.SCREEN), '')


class PruneLogsTest(unittest.TestCase):
    def test_keeps_newest_and_leaves_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            for day in range(1, 6):
                name = 'root_2026010%d_000000.log' % day
                with open(os.path.join(tmp, name), 'w', encoding='utf-8'):
                    pass
            with open(os.path.join(tmp, 'notes.log'), 'w', encoding='utf-8'):
                pass
            core.prune_logs(keep=2, log_dir=tmp)
            remaining = sorted(name for name in os.listdir(tmp)
                               if name.startswith('root_'))
            self.assertEqual(remaining, ['root_20260104_000000.log',
                                         'root_20260105_000000.log'])
            self.assertTrue(os.path.exists(os.path.join(tmp, 'notes.log')))

    def test_missing_directory_is_silent(self):
        core.prune_logs(keep=1, log_dir=os.path.join('no', 'such', 'dir'))


class PermissiveReportTest(unittest.TestCase):
    def test_ok(self):
        ok, lines = core.permissive_report(core.FB_OK)
        self.assertTrue(ok)
        self.assertIn('成功', lines[0])

    def test_patched(self):
        ok, lines = core.permissive_report(core.FB_PATCHED)
        self.assertFalse(ok)
        self.assertIn('CVE-2026-24087', lines[0])

    def test_failed_with_output(self):
        ok, lines = core.permissive_report(core.FB_FAILED, 'boom')
        self.assertFalse(ok)
        self.assertIn('boom', lines[0])

    def test_failed_without_output(self):
        _, lines = core.permissive_report(core.FB_FAILED, '')
        self.assertIn('无输出', lines[0])


class ToolVersionsTest(unittest.TestCase):
    def test_versions(self):
        runner = FakeRunner(routes={
            'adb version': (0, ['Android Debug Bridge version 1.0.41']),
            'fastboot --version': (0, ['fastboot version 36.0.0-123']),
        })
        adb, fastboot = core.tool_versions(runner)
        self.assertIn('1.0.41', adb)
        self.assertIn('36.0.0', fastboot)


class RebootEdlTest(unittest.TestCase):
    def test_no_sysfs_fallback(self):
        """写 /sys/kernel/reboot/reason 不是 EDL 入口，失败时不再兜底。"""
        runner = FakeRunner(code=1, lines=['error: closed'])
        self.assertFalse(core.reboot_edl(runner))
        self.assertFalse(any('reboot/reason' in cmd for cmd in runner.commands()))

    def test_command_accepted(self):
        runner = FakeRunner()
        self.assertTrue(core.reboot_edl(runner))
        self.assertIn('adb reboot edl', runner.commands())


class EdlVerdictTest(unittest.TestCase):
    """EDL 下发后的去向判定：adb reboot edl 返回 0 不代表真进了 9008。"""

    class _SeqRunner:
        def __init__(self, states):
            self.states = list(states)
            self.probes = 0

        def run(self, args, **kwargs):
            self.probes += 1
            ok = self.states.pop(0) if self.states else True
            return core.CmdResult(0 if ok else 1, [])

    def _verdict(self, states):
        return core.edl_verdict(self._SeqRunner(states),
                                sleep=lambda _ctl, _s: False)

    def test_ignored_when_device_comes_back(self):
        # 在线 → 掉线 → 又以 adb 回来 = 指令被 bootloader 忽略
        self.assertEqual(self._verdict([True, False, False, True]),
                         core.EDL_IGNORED)

    def test_offline_when_never_returns(self):
        self.assertEqual(self._verdict([True, False] + [False] * 20),
                         core.EDL_OFFLINE)

    def test_still_online(self):
        self.assertEqual(self._verdict([True] * 20), core.EDL_STILL_ONLINE)

    def test_cancelled(self):
        self.assertEqual(
            core.edl_verdict(self._SeqRunner([True]),
                             sleep=lambda _ctl, _s: True),
            core.EDL_CANCELLED)


class TaskTest(unittest.TestCase):
    def test_error_is_recorded_without_handler(self):
        def boom(_ctl):
            raise RuntimeError('boom')

        task = core.Task(boom)
        task.start()
        task.thread.join(2)
        self.assertIsInstance(task.error, RuntimeError)

    def test_on_error_is_called(self):
        seen = []
        task = core.Task(lambda _ctl: 1 / 0, on_error=seen.append)
        task.start()
        task.thread.join(2)
        self.assertEqual(len(seen), 1)
        self.assertIsInstance(seen[0], ZeroDivisionError)

    def test_cancel_sets_flag(self):
        task = core.Task(lambda _ctl: None)
        self.assertFalse(task.cancelled)
        task.cancel()
        self.assertTrue(task.cancelled)


class SleepCancellableTest(unittest.TestCase):
    def test_none_ctl_sleeps_and_returns_false(self):
        self.assertFalse(core.sleep_cancellable(None, 0.01))

    def test_cancelled_returns_immediately(self):
        class Ctl:
            cancelled = True

        self.assertTrue(core.sleep_cancellable(Ctl(), 5))


class CmdResultTest(unittest.TestCase):
    def test_ok_first_and_text(self):
        res = core.CmdResult(0, ['  value  ', 'second'])
        self.assertTrue(res.ok)
        self.assertEqual(res.first(), 'value')
        self.assertEqual(res.text, '  value  \nsecond')

    def test_empty(self):
        res = core.CmdResult(1, [])
        self.assertFalse(res.ok)
        self.assertEqual(res.first(), '')
        self.assertEqual(res.text, '')


class LoggerTest(unittest.TestCase):
    def test_write_and_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = core.Logger(log_dir=tmp)
            log.write('hello')
            log.close()
            with open(log.path, encoding='utf-8') as handle:
                self.assertIn('hello', handle.read())
            log.close()  # 重复关闭应安全


if __name__ == '__main__':
    unittest.main()
