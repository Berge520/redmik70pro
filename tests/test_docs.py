# -*- coding: utf-8 -*-
"""文档链接检查：确保 README / docs 里的相对链接都指向真实文件。

指向仓库外的 GitHub 相对链接（如 `../../releases`）与纯锚点会跳过。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r'\]\(([^)]+)\)')


def markdown_files():
    files = [ROOT / 'README.md', ROOT / 'code' / 'README.md']
    files.extend(sorted((ROOT / 'docs').glob('*.md')))
    return [path for path in files if path.is_file()]


class DocsLinksTest(unittest.TestCase):
    def test_relative_links_exist(self):
        missing = []
        for path in markdown_files():
            text = path.read_text(encoding='utf-8')
            for target in LINK_RE.findall(text):
                if re.match(r'^(https?:|#|mailto:)', target):
                    continue
                target_path = target.split('#', 1)[0].strip()
                if not target_path:
                    continue
                resolved = (path.parent / target_path).resolve()
                try:
                    resolved.relative_to(ROOT)
                except ValueError:
                    # 指向仓库根之外的链接（GitHub 页面相对路径），跳过。
                    continue
                if not resolved.exists():
                    missing.append('%s -> %s' % (path.name, target))
        self.assertEqual(missing, [], '存在失效的相对链接：\n' + '\n'.join(missing))


class DocsTreeTest(unittest.TestCase):
    def test_gui_modules_are_listed(self):
        """code/README.md 的目录树必须覆盖 gui/ 下的全部源码文件。

        新增模块时容易只改代码不补文档，这里做一次显式对齐检查。
        """
        readme = (ROOT / 'code' / 'README.md').read_text(encoding='utf-8')
        gui = ROOT / 'code' / 'gui'
        missing = [path.name for path in sorted(gui.iterdir())
                   if path.suffix in ('.py', '.pyw') and path.name not in readme]
        self.assertEqual(missing, [],
                         'code/README.md 的目录树缺少：%s' % '、'.join(missing))


if __name__ == '__main__':
    unittest.main()
