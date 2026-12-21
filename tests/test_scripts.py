# -*- coding: utf-8 -*-
"""固件脚本一致性单测：专用版必须由 fix_zygisk.sh 生成，禁止手工分叉。"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / 'code' / 'tools' / 'gen_fix_variants.py'


def load_generator():
    spec = importlib.util.spec_from_file_location('gen_fix_variants', GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FixScriptVariantsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = load_generator()

    def test_variants_are_in_sync_with_generic(self):
        for name in self.gen.VARIANTS:
            expected = self.gen.render(name)
            actual = (self.gen.HERE / name).read_text(encoding='utf-8')
            self.assertEqual(
                actual, expected,
                '%s 与 fix_zygisk.sh 不同步，请运行 '
                'python code/tools/gen_fix_variants.py' % name)

    def test_generic_supports_forced_kind(self):
        text = self.gen.SOURCE.read_text(encoding='utf-8')
        self.assertIn('FORCE_KIND="${FORCE_KIND:-}"', text)
        self.assertIn('专用版，已通过一致性校验', text)

    def test_forced_kind_is_cross_checked(self):
        # 真机验证暴露过：NeoZygisk 自带 bin/zygiskd64，曾让「Zygisk Next 专用版」
        # 误判为已安装并继续执行。必须与自动探测结果交叉校验，且不能拿
        # zygiskd64 当 Zygisk Next 的证据。
        text = self.gen.SOURCE.read_text(encoding='utf-8')
        self.assertIn('与专用版固定的', text)
        self.assertNotIn('test -x "$MODDIR/bin/zygiskd64"', text)
        self.assertNotIn('[ -x "$MODDIR/bin/zygiskd64" ]', text)

    def test_generated_scripts_start_with_shell_shebang(self):
        for name in self.gen.VARIANTS:
            text = (self.gen.HERE / name).read_text(encoding='utf-8')
            self.assertTrue(text.startswith('#!/system/bin/sh\n'))
            self.assertIn('FORCE_KIND=', text)
            self.assertNotIn('\r', text)


if __name__ == '__main__':
    unittest.main()
