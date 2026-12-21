# -*- coding: utf-8 -*-
"""测试共用的替身对象。

文件名不以 test 开头，不会被 unittest discover 收集。
"""

import core


class FakeRunner:
    """最小 Runner 替身：按预设返回固定输出，并记录调用参数。

    routes 可选，{命令片段: (返回码, 输出行)}；按插入顺序取第一个命中的片段，
    未命中时回落到 lines / code。
    """

    def __init__(self, lines=None, code=0, routes=None):
        self.lines = list(lines or [])
        self.code = code
        self.routes = dict(routes or {})
        self.calls = []

    def _result(self, cmd):
        for key, (code, lines) in self.routes.items():
            if key in cmd:
                return core.CmdResult(code, list(lines))
        return core.CmdResult(self.code, list(self.lines))

    def run(self, args, **kwargs):
        self.calls.append(list(args))
        return self._result(' '.join(args))

    def shell(self, cmd, **kwargs):
        self.calls.append(['shell', cmd])
        return self._result(cmd)

    def su(self, cmd, **kwargs):
        self.calls.append(['su', cmd])
        return self._result(cmd)

    def commands(self):
        """所有调用拼成字符串列表，便于按片段统计执行次数。"""
        return [' '.join(call) for call in self.calls]

    def count(self, fragment):
        """包含指定片段的调用次数。"""
        return sum(1 for cmd in self.commands() if fragment in cmd)
