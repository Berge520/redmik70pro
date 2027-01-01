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

    def test_daemon_banner_is_skipped(self):
        # adb server 首次启动时会把 * daemon ... 混进输出，不能当成设备条目，
        # 否则"未连接设备"会被误报成"检测到设备但未就绪：*(daemon)"。
        lines = ['* daemon not running; starting now at tcp:5037',
                 '* daemon started successfully',
                 'List of devices attached',
                 'a234db9\tdevice']
        self.assertEqual(core._parse_adb_devices(lines),
                         [('a234db9', 'device')])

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


class InjectSerialTest(unittest.TestCase):
    """多设备（同一台手机 USB + 无线调试并存）时必须带 -s 才能命中目标。"""

    def test_device_command_gets_serial(self):
        self.assertEqual(
            core.inject_serial(['adb', 'shell', 'getprop'], 'a234db9'),
            ['adb', '-s', 'a234db9', 'shell', 'getprop'])
        self.assertEqual(
            core.inject_serial(['adb', 'reboot', 'bootloader'], 'a234db9'),
            ['adb', '-s', 'a234db9', 'reboot', 'bootloader'])
        self.assertEqual(
            core.inject_serial(['fastboot', 'getvar', 'product'], 'a234db9'),
            ['fastboot', '-s', 'a234db9', 'getvar', 'product'])

    def test_host_commands_untouched(self):
        for args in (['adb', 'devices'], ['adb', 'start-server'],
                     ['adb', 'version'], ['adb', 'connect', '1.2.3.4:5555'],
                     ['fastboot', 'devices'], ['fastboot', '--version']):
            self.assertEqual(core.inject_serial(args, 'a234db9'), args)

    def test_existing_serial_or_empty_untouched(self):
        self.assertEqual(
            core.inject_serial(['adb', '-s', 'x', 'shell', 'id'], 'y'),
            ['adb', '-s', 'x', 'shell', 'id'])
        self.assertEqual(core.inject_serial(['adb', 'shell', 'id'], ''),
                         ['adb', 'shell', 'id'])
        self.assertEqual(core.inject_serial(['adb', 'shell', 'id'], None),
                         ['adb', 'shell', 'id'])
        self.assertEqual(core.inject_serial(['adb'], 'x'), ['adb'])

    def test_runner_run_injects_serial(self):
        r = core.Runner()
        r.serial = 'abc'
        seen = []
        r._run_once = lambda args, timeout, quiet, cancel_check: (
            seen.append(args) or core.CmdResult(0, []))
        r.run(['adb', 'shell', 'id'])
        r.run(['adb', 'devices'])
        self.assertEqual(seen[0], ['adb', '-s', 'abc', 'shell', 'id'])
        self.assertEqual(seen[1], ['adb', 'devices'])


class RunnerSuQuoteTest(unittest.TestCase):
    """su -c 的复合命令必须整体作为一个参数，否则设备端 shell 会按 ; 拆坏。"""

    def _capture(self):
        r = core.Runner()
        seen = []
        r._run_once = lambda args, timeout, quiet, cancel_check: (
            seen.append(args) or core.CmdResult(0, []))
        return r, seen

    def test_simple_command_quoted(self):
        r, seen = self._capture()
        r.su('id')
        self.assertEqual(seen[0], ['adb', 'shell', 'su', '-c', "'id'"])

    def test_complex_command_single_arg(self):
        r, seen = self._capture()
        cmd = ("for d in /data/adb/modules/*; do n=$(grep -m1 '^name=' "
               "\"$d/module.prop\"); echo \"$n\"; done")
        r.su(cmd)
        self.assertEqual(seen[0][:4], ['adb', 'shell', 'su', '-c'])
        self.assertEqual(len(seen[0]), 5)
        quoted = seen[0][4]
        self.assertTrue(quoted.startswith("'") and quoted.endswith("'"))
        # 还原 POSIX 单引号转义后应等于原命令
        self.assertEqual(quoted[1:-1].replace("'\\''", "'"), cmd)

    def test_serial_injected_before_shell(self):
        r, seen = self._capture()
        r.serial = 'a234db9'
        r.su('id')
        self.assertEqual(seen[0][:5],
                         ['adb', '-s', 'a234db9', 'shell', 'su'])


class PickAdbSerialTest(unittest.TestCase):
    def _st(self, devices):
        st = core.DeviceState()
        st.adb_devices = list(devices)
        return st

    def test_same_phone_usb_and_wireless_prefers_usb(self):
        st = self._st([('a234db9', 'device'),
                       ('adb-a234db9-Ui3n8o._adb-tls-connect._tcp', 'device')])
        self.assertEqual(core.pick_adb_serial(st), 'a234db9')

    def test_only_wireless_entry_used_when_unique(self):
        st = self._st([('adb-a234db9-Ui3n8o._adb-tls-connect._tcp', 'device')])
        self.assertEqual(core.pick_adb_serial(st),
                         'adb-a234db9-Ui3n8o._adb-tls-connect._tcp')

    def test_two_physical_phones_returns_empty(self):
        st = self._st([('a234db9', 'device'), ('b999xyz', 'device')])
        self.assertEqual(core.pick_adb_serial(st), '')

    def test_unauthorized_ignored(self):
        st = self._st([('a234db9', 'unauthorized')])
        self.assertEqual(core.pick_adb_serial(st), '')

    def test_recovery_state_accepted(self):
        st = self._st([('a234db9', 'recovery')])
        self.assertEqual(core.pick_adb_serial(st), 'a234db9')

    def test_usb_plus_tcpip_plus_mdns_prefers_usb(self):
        # 同一台手机：USB + adb tcpip 的 ip:port + 无线调试 mDNS，三条并存
        st = self._st([('a234db9', 'device'),
                       ('192.168.2.147:5555', 'device'),
                       ('adb-a234db9-Ui3n8o._adb-tls-connect._tcp', 'device')])
        self.assertEqual(core.pick_adb_serial(st), 'a234db9')
        self.assertFalse(core.adb_multi(st))

    def test_only_tcpip_same_host_returns_first(self):
        st = self._st([('192.168.2.147:5555', 'device'),
                       ('192.168.2.147:5556', 'device')])
        self.assertEqual(core.pick_adb_serial(st), '192.168.2.147:5555')

    def test_tcpip_different_hosts_returns_empty(self):
        st = self._st([('192.168.2.147:5555', 'device'),
                       ('192.168.2.99:5555', 'device')])
        self.assertEqual(core.pick_adb_serial(st), '')
        self.assertTrue(core.adb_multi(st))


class AdbMultiTest(unittest.TestCase):
    """多台真机（无法自动去重）要给出明确提示，而不是静默放行。"""

    def _st(self, devices):
        st = core.DeviceState()
        st.adb_devices = list(devices)
        st.adb = any(s == 'device' for _, s in st.adb_devices)
        return st

    def test_same_phone_usb_and_wireless_is_not_multi(self):
        st = self._st([('a234db9', 'device'),
                       ('adb-a234db9-Ui3n8o._adb-tls-connect._tcp', 'device')])
        self.assertFalse(core.adb_multi(st))
        self.assertEqual(st.describe(), 'ADB 已连接')

    def test_two_physical_phones_is_multi(self):
        st = self._st([('a234db9', 'device'), ('b999xyz', 'device')])
        self.assertTrue(core.adb_multi(st))
        self.assertIn('多台', st.describe())
        self.assertIn('a234db9', st.describe())

    def test_single_device_not_multi(self):
        st = self._st([('a234db9', 'device')])
        self.assertFalse(core.adb_multi(st))

    def test_unauthorized_plus_device_not_multi(self):
        st = self._st([('a234db9', 'device'), ('b999xyz', 'unauthorized')])
        self.assertFalse(core.adb_multi(st))


class _FastbootSeqRunner(FakeRunner):
    """按顺序返回 fastboot devices 的结果，其余命令走 routes。"""

    def __init__(self, fb_results, routes=None):
        super().__init__(routes=routes)
        self.fb_results = list(fb_results)

    def run(self, args, **kwargs):
        self.calls.append(list(args))
        if args[:2] == ['fastboot', 'devices']:
            return (self.fb_results.pop(0) if self.fb_results
                    else core.CmdResult(0, []))
        return self._result(' '.join(args))


class FastbootVerdictTest(unittest.TestCase):
    """adb reboot bootloader 返回 0 不代表真进了 fastboot，下发后要确认去向。"""

    def _verdict(self, routes, timeout=3, sleep=None):
        runner = FakeRunner(routes=routes)
        return core.fastboot_verdict(runner, timeout=timeout, interval=1,
                                     sleep=sleep or (lambda _ctl, _s: False))

    def test_entered(self):
        routes = {'fastboot devices': (0, ['a234db9\tfastboot'])}
        self.assertEqual(self._verdict(routes), core.FASTBOOT_ENTERED)

    def test_back_to_adb(self):
        routes = {'fastboot devices': (0, []),
                  'adb get-state': (0, ['device'])}
        self.assertEqual(self._verdict(routes), core.FASTBOOT_BACK_TO_ADB)

    def test_not_entered(self):
        routes = {'fastboot devices': (0, []),
                  'adb get-state': (1, ['error: no devices/emulators found'])}
        self.assertEqual(self._verdict(routes), core.FASTBOOT_NOT_ENTERED)

    def test_cancelled(self):
        routes = {'fastboot devices': (0, [])}
        self.assertEqual(
            self._verdict(routes, sleep=lambda _ctl, _s: True),
            core.FASTBOOT_CANCELLED)

    def test_entered_after_retries_without_adb_probe(self):
        # grace 宽限期内不探测 adb，避免 adbd 尚未退出时误判"回了系统"
        runner = _FastbootSeqRunner(
            [core.CmdResult(0, []), core.CmdResult(0, []),
             core.CmdResult(0, ['a234db9\tfastboot'])],
            routes={'adb get-state': (0, ['device'])})
        verdict = core.fastboot_verdict(runner, timeout=20, interval=1,
                                        sleep=lambda _ctl, _s: False)
        self.assertEqual(verdict, core.FASTBOOT_ENTERED)
        self.assertEqual(runner.count('adb get-state'), 0)

    def test_early_back_to_adb_does_not_wait_full_timeout(self):
        # 设备回到系统后应在 grace 到期即返回，不必等满 20 秒
        runner = _FastbootSeqRunner(
            [core.CmdResult(0, [])] * 30,
            routes={'adb get-state': (0, ['device'])})
        verdict = core.fastboot_verdict(runner, timeout=20, interval=1,
                                        sleep=lambda _ctl, _s: False)
        self.assertEqual(verdict, core.FASTBOOT_BACK_TO_ADB)
        self.assertLessEqual(runner.count('fastboot devices'),
                             core.FASTBOOT_ADB_GRACE)

    def test_timeout_is_short_enough(self):
        self.assertLessEqual(core.FASTBOOT_WAIT_TIMEOUT, 20)

    def test_timeout_constants_in_range(self):
        self.assertLessEqual(core.FASTBOOT_TIMEOUT_MIN,
                             core.FASTBOOT_WAIT_TIMEOUT)
        self.assertLessEqual(core.FASTBOOT_WAIT_TIMEOUT,
                             core.FASTBOOT_TIMEOUT_MAX)


class ClampFastbootTimeoutTest(unittest.TestCase):
    """界面可调超时：非法值回落默认，越界夹到 MIN/MAX。"""

    def test_invalid_falls_back_to_default(self):
        for bad in (None, '', 'abc', [], float('nan'), float('inf')):
            self.assertEqual(core.clamp_fastboot_timeout(bad),
                             core.FASTBOOT_WAIT_TIMEOUT)

    def test_string_and_float_accepted(self):
        self.assertEqual(core.clamp_fastboot_timeout('30'), 30)
        self.assertEqual(core.clamp_fastboot_timeout('20.0'), 20)
        self.assertEqual(core.clamp_fastboot_timeout(25.9), 25)

    def test_out_of_range_is_clamped(self):
        self.assertEqual(core.clamp_fastboot_timeout(3),
                         core.FASTBOOT_TIMEOUT_MIN)
        self.assertEqual(core.clamp_fastboot_timeout(999),
                         core.FASTBOOT_TIMEOUT_MAX)

    def test_ui_state_roundtrip_keeps_other_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            core.save_ui_state({'geometry': '1080x720+0+0', 'mode': 'reboot',
                                'fastboot_timeout': 30}, directory=tmp)
            data = core.load_ui_state(directory=tmp)
            self.assertEqual(data['fastboot_timeout'], 30)
            self.assertEqual(data['mode'], 'reboot')
            self.assertEqual(data['geometry'], '1080x720+0+0')


class RebootFailEmitTest(unittest.TestCase):
    def test_reason_emitted_to_ui(self):
        runner = FakeRunner(code=1,
                            lines=['error: more than one device/emulator'])
        runner.emitted = []
        runner.emit = runner.emitted.append
        self.assertFalse(core.reboot_bootloader(runner))
        self.assertIn('[失败原因] error: more than one device/emulator',
                      runner.emitted)


class IsMiuiTest(unittest.TestCase):
    """旧版流程步骤 6 要区分「已修补」与「根本不是小米系」。"""

    def test_miui_build_detected(self):
        runner = FakeRunner(routes={
            'getprop ro.miui.ui.version.name': (0, ['OS3.0.304.0.WMRCNXM'])})
        self.assertTrue(core.is_miui(runner))

    def test_empty_prop_is_not_miui(self):
        runner = FakeRunner(routes={
            'getprop ro.miui.ui.version.name': (0, [''])})
        self.assertFalse(core.is_miui(runner))

    def test_command_failure_is_not_miui(self):
        runner = FakeRunner(code=1, lines=['error: no devices/emulators found'])
        self.assertFalse(core.is_miui(runner))


class ModelGateTest(unittest.TestCase):
    """读不到机型（未知机型）不能当作匹配放行。"""

    def test_confirmed_k70_is_ok(self):
        self.assertEqual(core.model_gate(True, '23117RK66C / manet / Redmi K70 Pro'),
                         'ok')

    def test_confirmed_other_is_mismatch(self):
        self.assertEqual(core.model_gate(False, '23117RK66C / manet'), 'mismatch')

    def test_unknown_model_needs_confirm(self):
        self.assertEqual(core.model_gate(False, '未知机型'), 'unknown')
        self.assertEqual(core.model_gate(True, '未知机型'), 'unknown')


class ModelProbeTest(unittest.TestCase):
    """一次探测拿全机型 / MIUI / mqsas，无设备时不能被错误文本带偏。"""

    def test_k70_with_mqsas(self):
        dump = ['[ro.product.model]: [23117RK66C]',
                '[ro.product.device]: [manet]',
                '[ro.miui.ui.version.name]: [OS3.0.304.0.WMRCNXM]']
        runner = FakeRunner(routes={
            'service list': (0, ['miui.mqsas.IMQSNative']),
            'getprop': (0, dump),
        })
        probe = core.model_probe(runner)
        self.assertTrue(probe['is_k70'])
        self.assertIn('manet', probe['desc'])
        self.assertTrue(probe['is_miui'])
        self.assertTrue(probe['mqsas'])

    def test_non_miui_without_mqsas(self):
        dump = ['[ro.product.model]: [Pixel 9]',
                '[ro.product.device]: [tokay]']
        runner = FakeRunner(routes={
            'service list': (0, ['android.service.foo']),
            'getprop': (0, dump),
        })
        probe = core.model_probe(runner)
        self.assertFalse(probe['is_k70'])
        self.assertEqual(probe['desc'], 'Pixel 9 / tokay')
        self.assertFalse(probe['is_miui'])
        self.assertFalse(probe['mqsas'])

    def test_no_device_is_unknown(self):
        runner = FakeRunner(code=1, lines=['error: no devices/emulators found'])
        probe = core.model_probe(runner)
        self.assertEqual(probe['desc'], '未知机型')
        self.assertFalse(probe['is_k70'])
        self.assertFalse(probe['is_miui'])
        self.assertFalse(probe['mqsas'])

    def test_k70_adapter_no_device_is_unknown(self):
        runner = FakeRunner(code=1, lines=['error: no devices/emulators found'])
        matched, desc = core.k70_adapter(runner)
        self.assertFalse(matched)
        self.assertEqual(desc, '未知机型')


if __name__ == '__main__':
    unittest.main()
