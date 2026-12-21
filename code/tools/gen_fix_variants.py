# -*- coding: utf-8 -*-
"""从 fix_zygisk.sh 生成三个专用版脚本（单一实现，避免逻辑漂移）。

用法（仓库根目录）：
    python code/tools/gen_fix_variants.py          # 重新生成
    python code/tools/gen_fix_variants.py --check  # 只校验（CI / 单测）

生成物：
    fix_neozygisk.sh   NeoZygisk 专用（FORCE_KIND=neo）
    fix_zygisknext.sh  Zygisk Next 专用（FORCE_KIND=next）
    fix_lspd.sh        NeoZygisk 专用版的历史文件名别名

专用版与通用版的区别只有文件头的 FORCE_KIND：固定框架、跳过自动探测，
其余命令、清理顺序、zygote 重建与验证判据全部来自 fix_zygisk.sh 同一份实现。
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'fix_zygisk.sh'
# 生成物从这里开始拼接通用的脚本主体（之前的文件头由本脚本重写）。
BODY_MARKER = 'PATH=/system/bin:/vendor/bin:/data/adb/ksu/bin:$PATH'

VARIANTS = {
    'fix_neozygisk.sh': (
        'neo',
        'NeoZygisk 专用版（固定 FORCE_KIND=neo，路径固定、逻辑确定）',
    ),
    'fix_zygisknext.sh': (
        'next',
        'Zygisk Next 专用版（固定 FORCE_KIND=next，路径固定、逻辑确定）',
    ),
    'fix_lspd.sh': (
        'neo',
        'NeoZygisk 专用版的历史文件名别名（与 fix_neozygisk.sh 内容等价）',
    ),
}

HEADER = """#!/system/bin/sh
# 本文件由 code/tools/gen_fix_variants.py 从 fix_zygisk.sh 生成，请勿手工修改。
# 变体：{desc}
#
# 用法：
#   adb push code/tools/{name} /data/local/tmp/
#   adb shell su -c "sh /data/local/tmp/{name}"

FORCE_KIND={kind}

"""


def render(name):
    """返回指定变体的完整脚本文本（LF 换行）。"""
    kind, desc = VARIANTS[name]
    text = SOURCE.read_text(encoding='utf-8')
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.strip() == BODY_MARKER:
            body = ''.join(lines[index:])
            break
    else:
        raise SystemExit('fix_zygisk.sh 缺少脚本主体起始行：' + BODY_MARKER)
    return HEADER.format(desc=desc, name=name, kind=kind) + body


def main(argv):
    check = '--check' in argv
    stale = []
    for name in VARIANTS:
        expected = render(name)
        path = HERE / name
        actual = path.read_text(encoding='utf-8') if path.exists() else ''
        if actual == expected:
            continue
        stale.append(name)
        if not check:
            with path.open('w', encoding='utf-8', newline='\n') as handle:
                handle.write(expected)

    if check:
        if stale:
            print('以下脚本与 fix_zygisk.sh 不同步：' + '、'.join(stale))
            print('请运行：python code/tools/gen_fix_variants.py')
            return 1
        print('专用版脚本均已与 fix_zygisk.sh 同步。')
        return 0

    for name in VARIANTS:
        print(('已更新 ' if name in stale else '无变化 ') + name)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
