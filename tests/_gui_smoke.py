# -*- coding: utf-8 -*-
"""手动 GUI 冒烟测试（需要有图形环境，不进 CI）。

完整构造 App、切换若干模式后销毁，用于验证 `main.py` 拆分或控件改动没有回归。
不会启动 adb，也不会写入仓库目录：日志与界面状态都重定向到临时目录。

运行（仓库根目录）：
    python tests/_gui_smoke.py
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'code', 'gui'))

import core  # noqa: E402

_tmp = tempfile.mkdtemp(prefix='roottool-smoke-')
core._writable_dir = lambda: _tmp
core.LOG_DIR = os.path.join(_tmp, 'logs')

import ui_widgets  # noqa: E402
import main  # noqa: E402

# 无设备时若干模式会弹模态框；冒烟测试里静默掉，避免阻塞。
for _name in ('showwarning', 'showinfo', 'showerror'):
    setattr(ui_widgets.messagebox, _name, lambda *a, **k: None)

main.App.refresh_devices = lambda self, **kw: None


def run():
    app = main.App()
    app.withdraw()
    app.update()
    # 覆盖全部 12 个模式：无设备时各模式只渲染骨架，不会启动 adb/fastboot。
    keys = [key for key, _title, _desc in main.MODES]
    for key in keys + keys[::-1]:
        app.show_mode(key)
        app.update()

    # 状态页渲染 + 复制文本（直接喂缓存，不触发检测）
    app.show_mode('status')
    frame = app._frames['status']
    rows = [('设备型号', '23117RK66C', '', ''),
            ('　└ 探测方式：su -c id', '命中', '返回 uid=0', 'ok'),
            ('Fastboot', '未连接', '', 'bad')]
    app.mode_cache['status'] = rows
    frame._render(rows)
    frame.copy_summary()
    app.update()
    # copy_summary 的日志走队列泵（80ms 一轮），等它落地后再测日志裁剪，
    # 否则那条提示会排在新日志之后，导致"最后一行"断言偶发失败。
    time.sleep(0.25)
    app.update()
    assert len(frame.tree.get_children()) == 3, '状态表未渲染出 3 行'

    # 日志分批写入 + 超限裁剪
    app._append_logs([('smoke line %d' % i, 'info')
                      for i in range(main.LOG_MAX_LINES + 1000)])
    app.update()
    total = int(app.log_text.index('end-1c').split('.')[0]) - 1  # 末尾空行不计
    assert total == main.LOG_MAX_LINES, '日志未裁剪到上限：%d' % total
    last = app.log_text.get('%d.0' % total, '%d.end' % total).strip()
    assert last == 'smoke line %d' % (main.LOG_MAX_LINES + 999), last

    app.destroy()
    print('app smoke ok')


if __name__ == '__main__':
    run()
