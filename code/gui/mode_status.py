# -*- coding: utf-8 -*-
"""模式1：设备状态检测"""

import tkinter as tk
from tkinter import messagebox

import core
import main as ui
import status_report


class StatusFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=ui.C_BG)
        self.app = app

        p = ui.panel(self)
        p.pack(fill='both', expand=True, padx=1, pady=1)
        inner = tk.Frame(p, bg=ui.C_PANEL)
        inner.pack(fill='both', expand=True, padx=14, pady=12)

        ui.header(inner, '设备状态检测',
                  '读取型号、Android 版本、SDK、活动槽位、SELinux 状态，'
                  '并多方式探测 Root 与 KernelSU 是否已加载。')
        bar = tk.Frame(inner, bg=ui.C_PANEL)
        bar.pack(fill='x', pady=(0, 4))
        ui.button(bar, '开始检测', self.start, accent=True)
        ui.button(bar, '刷新设备连接', self.refresh_all)
        ui.button(bar, '复制设备信息', self.copy_summary)

        # 结果表：前两列固定宽度（不拉伸），最后一列吸收剩余空间。
        # 若全部拉伸，Tk 会按比例拉伸并插入多余空白列，导致错位。
        cols = ('item', 'value', 'note')
        box, self.tree = ui.tree3(
            inner, cols, ('检测项', '结果', '判断依据 / 说明'),
            ((140, 110, 'w'), (240, 140, 'w'), (370, 180, 'w')),
            height=10, style='Status.Treeview')
        box.pack(fill='both', expand=True, pady=(12, 0))

        self.tree.tag_configure('ok', foreground=ui.C_OK)
        self.tree.tag_configure('bad', foreground=ui.C_ERR)
        self.tree.tag_configure('warn', foreground=ui.C_WARN)

    def on_device_change(self, st):
        # 进入本模式时自动检测。若已有缓存结果则直接复用，
        # 避免每次切换模式都重跑一遍完整检测（约 1~2 秒）。
        cached = self.app.mode_cache.get('status')
        if cached:
            self._render(cached)
            self.app.log_out('[提示] 已恢复上次检测结果，点「开始检测」可重新读取。')
            return
        self.start(silent=True)

    def refresh_all(self):
        """刷新设备连接，并在刷新完成后按最新状态决定是否重新检测。

        refresh_devices 是异步的，调用后 self.app.device 还是旧值，
        直接读取会用到过期状态，因此把后续判断放进 on_done 回调。
        """
        def after_refresh(st):
            if st is None:
                return
            if st.any:
                self.start(silent=True)
            elif st.adb_devices or st.fastboot_devices:
                # 手机插上了但未授权/离线：明确告知，避免"连了却检测不到"的困惑。
                self.app.log_out('[提示] %s' % st.describe())
                msg = ('已检测到设备，但尚未就绪：\n%s\n\n'
                       '· 若状态为 unauthorized：请在手机上点击「允许 USB 调试」后重试。\n'
                       '· 若状态为 offline：请重新插拔数据线或执行 adb kill-server。'
                       % st.describe())
                tk.messagebox.showwarning('设备未就绪', msg)
            else:
                self.app.log_out('[提示] 未检测到设备，请连接手机并开启 USB 调试。')

        self.app.refresh_devices(on_done=after_refresh)

    def _reset(self):
        for i in self.tree.get_children():
            self.tree.delete(i)

    def _add(self, item, value, note='', tag=''):
        self.tree.insert('', 'end', values=(item, value, note), tags=(tag,) if tag else ())

    # -----------------------------------------------------------
    def start(self, silent=False):
        if silent and self.app.busy:
            # 自动触发的检测给正在执行的任务让路：否则 run_task 会弹出
            # 「已有任务正在执行」，在用户操作过程中打断他。
            return
        if not self.app.device.any:
            if silent:
                # 自动触发时不弹窗。若此时设备扫描仍在进行（启动阶段常见），
                # 说明只是还没扫完，不要误报"未检测到设备"——扫描结束后
                # _apply_devices 会再次触发 on_device_change 重新检测。
                if getattr(self.app, '_dev_scanning', False):
                    self._render([])
                    self.app.log_out('[提示] 正在检测设备，请稍候…')
                    return
                # 扫描确已完成且无设备，给出空表提示
                self._render([])
                self.app.log_out('[提示] 未检测到设备，请连接手机后点击「刷新设备连接」。')
                return
            if not ui.confirm(
                    '未检测到设备',
                    '当前未检测到 ADB 或 Fastboot 设备。\n是否仍然尝试检测？'):
                return
        self.app.run_task(self._work, on_done=self._render,
                          busy_text='正在检测设备状态...',
                          done_text='状态检测完成')

    def _render(self, rows):
        """在主线程渲染检测结果（Tk 控件只能在主线程操作）。"""
        # 任务结束时可能已切换模式，控件被销毁则直接放弃本次渲染。
        if not ui.widget_alive(self.tree):
            return
        self._reset()
        for item, value, note, tag in (rows or []):
            self._add(item, value, note, tag)
        if rows:
            self.app.mode_cache['status'] = list(rows)

    def copy_summary(self):
        """把当前检测结果复制为纯文本，便于贴到 Issue / 聊天里排查。"""
        rows = self.app.mode_cache.get('status')
        if not rows:
            messagebox.showinfo('暂无数据', '请先点「开始检测」，再复制设备信息。')
            return
        lines = status_report.summary_lines(rows)
        self.clipboard_clear()
        self.clipboard_append('\n'.join(lines))
        self.update()
        self.app.log_out('[提示] 已复制设备信息到剪贴板（%d 行）。' % len(lines))

    def _work(self, ctl):
        """在后台线程收集检测结果，返回行列表，不触碰任何控件。"""
        r = self.app.runner
        st = self.app.device
        rows = []

        def emit(lines):
            for line in lines:
                self.app.log_out(line)

        if st.adb:
            self.app.log_out('========== [ADB 设备信息] ==========')
            baseline = core.build_baseline(r)
            slot = baseline.get('slot', '')
            adb_ver, fb_ver = core.tool_versions(r)
            # Root 与 KernelSU 共用同一份设备读取结果：`ls /sys/module/`、
            # `test -x /data/adb/ksud`、`getenforce` 都只跑一次。
            facts = core.ProbeFacts(r)
            selinux = facts.selinux
            root = core.probe_root(r, facts)
            ksu = core.probe_ksu(r, facts)
            # 行与日志的映射统一放在 status_report（纯函数，有单测覆盖）。
            rows, logs = status_report.adb_section(
                baseline, slot, selinux, adb_ver, fb_ver, root, ksu)
            emit(logs)
        else:
            rows, logs = status_report.not_ready_section(st.adb_devices)
            emit(logs)

        if st.fastboot:
            self.app.log_out('========== [Fastboot 设备信息] ==========')
            res = r.run(['fastboot', 'getvar', 'all'], quiet=True, timeout=30)
            part_rows, logs = status_report.fastboot_section(res.lines)
            rows.extend(part_rows)
            emit(logs)
        else:
            rows.append(('Fastboot', '未连接', '', 'bad'))

        if not st.any:
            self.app.log_out('[提示] %s' % st.describe())

        self.app.log_out('===================================')
        return rows
