# -*- coding: utf-8 -*-
"""模式11：重启控制（软重启 / 完整重启 / Recovery / Fastboot / EDL / 关机）"""

import tkinter as tk
from tkinter import messagebox, ttk

import core
import main as ui

# EDL 下发后按设备实际去向给出结论（指令返回 0 不代表真进了 9008）
EDL_VERDICT_TEXT = {
    core.EDL_IGNORED:
        '[提示] 设备已以 ADB 身份回到系统：本机忽略了 EDL 指令，'
        '常见于 bootloader 已锁或未获 EDL 授权的机型。',
    core.EDL_OFFLINE:
        '[提示] 设备已离线，大概率已进入 9008；若未进入，请长按电源键 10~15 秒重启。',
    core.EDL_STILL_ONLINE:
        '[提示] 指令下发后设备仍在线，EDL 未生效，请确认当前处于系统 / ADB 模式。',
}

# Fastboot 去向判定：adb reboot bootloader 返回 0 不代表真进了 fastboot
FASTBOOT_VERDICT_TEXT = {
    core.FASTBOOT_ENTERED:
        '[成功] 已确认进入 Fastboot（fastboot devices 可见），可到「模式 3」继续。',
    core.FASTBOOT_BACK_TO_ADB:
        '[提示] 设备已以 ADB 身份回到系统：bootloader 指令被忽略或已重启回系统，'
        '请确认设备支持该指令且未被策略限制。',
    core.FASTBOOT_NOT_ENTERED:
        '[提示] 未检测到 Fastboot 设备：可能是 fastboot 驱动未安装、线缆仅充电，'
        '或设备仍在重启过程中；请稍候到「模式 3」手动确认。',
    core.FASTBOOT_CANCELLED:
        '[已取消] 已停止等待 Fastboot 判定。',
}


class RebootFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=ui.C_BG)
        self.app = app

        p = ui.panel(self)
        p.pack(fill='both', expand=True, padx=1, pady=1)
        inner = tk.Frame(p, bg=ui.C_PANEL)
        inner.pack(fill='both', expand=True, padx=14, pady=12)

        ui.header(inner, '重启控制',
                  '软重启只重启 Android 系统框架与 Root 服务，不切断电源、不清缓存，'
                  '通常 10~30 秒恢复，可用于让刚禁用 / 启用的模块生效。')

        # 软重启主卡片（推荐操作，突出显示）
        soft, sb = ui.card(inner, accent=ui.C_ACCENT, fill=ui.C_ACCENT_LIGHT,
                           pad=(12, 12))
        soft.pack(fill='x', pady=(0, 12))
        tk.Label(sb, text='软重启系统框架（推荐）', bg=ui.C_ACCENT_LIGHT,
                 fg=ui.C_ACCENT, font=('Microsoft YaHei UI', 12, 'bold')).pack(anchor='w')
        tk.Label(sb,
                 text='重启 zygote 与系统服务，让模块 / Root 服务重新加载。\n'
                      '不切断电源、不清除数据，比完整重启快得多。\n'
                      '执行期间手机可能短暂黑屏或卡顿，属正常现象。',
                 bg=ui.C_ACCENT_LIGHT, fg=ui.C_TEXT, font=ui.FONT_SMALL,
                 justify='left').pack(anchor='w', pady=(2, 0))
        ui.button(sb, '立即软重启', self.soft, accent=True).pack(anchor='w',
                                                                pady=(8, 0))

        # 其它重启方式
        ui.section(inner, '其它重启方式')

        grid = tk.Frame(inner, bg=ui.C_PANEL)
        grid.pack(fill='x')

        self._card(grid, '完整重启', '等同手动关机再开机，约 1~2 分钟。\n'
                                    '模块 / 系统改动均会生效。',
                   '执行完整重启', self.full, ui.C_ERR, 0, 0)
        self._card(grid, '重启到 Recovery', '进入 Recovery 模式，\n可用于刷机、双清等操作。',
                   '进入 Recovery', self.recovery, ui.C_WARN, 0, 1)
        self._card(grid, '重启到 Fastboot', '进入 bootloader 模式，\n'
                                            '可搭配模式 3 做参数提权。',
                   '进入 Fastboot', self.bootloader, ui.C_ACCENT, 1, 0)
        self._card(grid, '重启到 EDL', '进入 9008 深度刷机模式（小米常见）。\n'
                                       '进入后本工具将无法识别设备。',
                   '进入 EDL', self.edl, ui.C_ACCENT, 1, 1)
        self._card(grid, '关机', '彻底关闭手机电源。\n'
                                 '关机后需手动按电源键开机。',
                   '关闭手机', self.poweroff, ui.C_MUTED, 2, 0)

        # Fastboot 去向判定超时：界面可调，持久化到 ui-state.json
        opt = tk.Frame(inner, bg=ui.C_PANEL)
        opt.pack(fill='x', pady=(4, 0))
        tk.Label(opt, text='Fastboot 去向判定超时（秒）：', bg=ui.C_PANEL,
                 fg=ui.C_MUTED, font=ui.FONT_SMALL).pack(side='left')
        self._timeout_var = tk.StringVar(master=self,
                                         value=str(self._get_timeout()))
        self._spin_timeout = ttk.Spinbox(
            opt, from_=core.FASTBOOT_TIMEOUT_MIN, to=core.FASTBOOT_TIMEOUT_MAX,
            width=4, textvariable=self._timeout_var,
            command=self._commit_timeout)
        self._spin_timeout.pack(side='left', padx=(4, 6))
        self._spin_timeout.bind('<FocusOut>', self._commit_timeout)
        self._spin_timeout.bind('<Return>', self._commit_timeout)
        tk.Label(opt,
                 text='（%d~%d，仅影响「进入 Fastboot」下发后确认去向的等待时间）'
                      % (core.FASTBOOT_TIMEOUT_MIN, core.FASTBOOT_TIMEOUT_MAX),
                 bg=ui.C_PANEL, fg=ui.C_MUTED,
                 font=ui.FONT_SMALL).pack(side='left')

    def _get_timeout(self):
        """当前生效的 Fastboot 判定超时（秒）。"""
        return getattr(self.app, 'fastboot_timeout', core.FASTBOOT_WAIT_TIMEOUT)

    def _commit_timeout(self, _event=None):
        """把输入框里的超时写回 App 并持久化；非法输入回落为当前有效值。"""
        try:
            raw = self._timeout_var.get()
        except tk.TclError:
            return
        n = self.app.set_fastboot_timeout(raw)
        try:
            self._timeout_var.set(str(n))
        except tk.TclError:
            pass

    def _card(self, parent, title, desc, btn, cmd, color, row, col):
        """构建一个重启选项卡片。"""
        card, body = ui.card(parent, accent=color)
        card.grid(row=row, column=col, sticky='nsew',
                  padx=(0, 8) if col == 0 else (8, 0), pady=(0, 8))
        parent.grid_columnconfigure(col, weight=1)
        tk.Label(body, text=title, bg=ui.C_PANEL, fg=color,
                 font=ui.FONT_BOLD).pack(anchor='w')
        tk.Label(body, text=desc, bg=ui.C_PANEL, fg=ui.C_MUTED,
                 font=ui.FONT_SMALL, justify='left').pack(anchor='w', pady=(2, 6))
        ui.button(body, btn, cmd)

    # -----------------------------------------------------------
    def _preflight(self, on_ready):
        """后台确认 ADB 可用，就绪后回到主线程调用 on_ready。

        探测（adb get-state + 必要时一次轻量完整检测）最长会阻塞十几秒，
        放在主线程会让窗口假死；这里改为后台任务，点击后界面立即可响应。
        on_ready 只在设备确实可用、且目标序列号唯一时执行。
        """
        def job(_ctl):
            r = self.app.runner
            if r.run(['adb', 'get-state'], quiet=True, timeout=5).ok:
                return None, False, ''
            st = core.detect_devices(r, timeout=6)
            target = core.pick_adb_serial(st)
            # Recovery 下用一次 shell id 代替完整 is_root，避免额外 su 往返。
            recovery_root = False
            if target and st.adb_recovery and not st.adb:
                r.serial = target
                recovery_root = 'uid=0' in r.shell('id', quiet=True, timeout=6).text
            return st, recovery_root, target

        def done(result):
            st, recovery_root, target = result
            if st is None:
                on_ready()
                return
            self.app.device = st
            if target:
                self.app.runner.serial = target

            # 1) 就绪且目标唯一：放行
            if target and (st.adb or (st.adb_recovery and recovery_root)):
                if st.adb_recovery and not st.adb:
                    rec = '、'.join('%s(%s)' % (sn, s) for sn, s in st.recovery_targets())
                    self.app.log_out('[提示] 设备处于 Recovery 模式：%s' % rec)
                on_ready()
                return

            # 2) 设备已处于 Fastboot：无需再次重启
            if st.fastboot and not st.adb_usable:
                messagebox.showinfo(
                    '设备已在 Fastboot 模式',
                    '设备当前已处于 Fastboot（bootloader）模式：%s\n\n'
                    '无需再次重启，可直接到「模式 3」继续操作；\n'
                    '若要回到系统，可执行「完整重启」或在手机上长按电源键。'
                    % '、'.join(st.fastboot_devices))
                return

            # 3) 多台可用设备且无法确定唯一目标（同一台手机的无线条目已在 pick 中去重）
            if st.adb_usable and not target:
                states = '、'.join('%s(%s)' % (sn, s) for sn, s in st.adb_devices)
                messagebox.showwarning(
                    '检测到多台设备',
                    '检测到多台可用的 ADB 设备，无法确定要操作哪一台：\n%s\n\n'
                    '请断开多余的设备，或关闭手机的「无线调试」后重试。' % states)
                return

            # 4) Recovery 下无可用 shell（官方 Recovery）
            if st.adb_recovery:
                rec = '、'.join('%s(%s)' % (sn, s) for sn, s in st.recovery_targets())
                messagebox.showwarning(
                    'Recovery 下无法执行',
                    '设备当前处于 Recovery 模式：%s\n\n'
                    '官方 Recovery 不提供可用的 adb shell，无法下发重启指令，\n'
                    '请在手机上手动操作 Recovery 菜单。\n\n'
                    '（若是 TWRP 等第三方 Recovery，应可直接操作；\n'
                    '此提示出现说明当前 Recovery 未提供 shell 权限。）' % rec)
                return

            # 5) 有设备但未授权 / 离线
            if st.adb_devices:
                states = '、'.join('%s(%s)' % (sn, s) for sn, s in st.adb_devices)
                messagebox.showwarning(
                    '设备未就绪',
                    '已检测到设备但尚未就绪：%s\n\n'
                    '请在手机上点击「允许 USB 调试」后重试。' % states)
                return

            messagebox.showwarning('未连接设备',
                                   '未检测到 ADB 设备。\n请连接手机、开启 USB 调试并授权后重试。')

        self.app.run_task(job, on_done=done, busy_text='正在检查设备连接...',
                          done_text='设备检查完成')

    def _refresh_after(self):
        """重启指令下发后刷新设备连接，让界面指示灯与真实状态同步。

        重启会让设备短暂离线 / 切换模式，稍作延迟再刷新，结果更准确。
        App 本身即 tk.Tk，可直接用 after 调度；已开始退出时不再排期，
        避免窗口销毁后回调报 invalid command name。
        """
        if getattr(self.app, '_closing', False):
            return
        self.app.after(2500, self.app.refresh_devices)

    def _confirm(self, title, text):
        return ui.confirm(title, text)

    def soft(self):
        # 先做后台连接检查，避免 adb 卡住时冻结窗口。
        self._preflight(self._soft_flow)

    def _soft_flow(self):
        if not self._confirm(
                '确认软重启',
                '即将软重启系统框架，手机将短暂黑屏 / 卡顿约 10~30 秒。\n\n'
                '不会清除数据，但请先保存正在编辑的内容。\n是否继续？'):
            return

        def job(_ctl):
            app = self.app
            app.log_out('---------- 软重启系统框架 ----------')
            # Root 探测要跑 su，必须在后台线程；放在主线程会冻结窗口。
            if not core.is_root(app.runner):
                app.log_out('[提示] 软重启已取消：当前未获取 Root 权限。')
                return 'noroot'
            ok, cmd, tried = core.soft_reboot(app.runner)
            if ok:
                app.log_out('[成功] 已下发软重启指令（%s）。' % cmd)
                app.log_out('手机将在数秒后开始重启框架，请稍候等待桌面恢复。')
            else:
                app.log_out('[失败] 软重启未成功，你的设备可能不支持。')
                for name, hit in tried:
                    app.log_out('       已尝试：%s（%s）' % (name, '成功' if hit else '失败'))
                app.log_out('       可改用「完整重启」，效果等同但耗时更长。')
            return ok

        def done(result):
            self._refresh_after()
            if result == 'noroot':
                messagebox.showwarning(
                    '需要 Root 权限',
                    '软重启系统框架需要 Root 权限。\n\n'
                    '请先执行「模式 2 临时 Root」或「模式 3 参数提权」后再试。\n'
                    '（若只是想重启手机，可改用「完整重启」。）')
                return
            if not result:
                messagebox.showwarning(
                    '软重启未成功',
                    '设备可能不支持软重启。\n\n'
                    '已尝试多种方式均失败（详见实时日志），\n'
                    '建议改用「完整重启」。')

        self.app.run_task(job, on_done=done, busy_text='正在软重启系统框架...',
                          done_text='软重启指令已下发')

    def full(self):
        self._simple(
            '完整重启',
            '即将完整重启手机，约 1~2 分钟。\n\n是否继续？',
            core.full_reboot, '正在完整重启...', '完整重启指令已下发',
            '手机将断开 ADB 连接并重新启动。')

    def recovery(self):
        self._simple(
            '重启到 Recovery',
            '即将重启进入 Recovery 模式。\n\n'
            '部分机型 Recovery 下无法使用 ADB，需手动操作。\n是否继续？',
            core.reboot_recovery, '正在重启到 Recovery...', 'Recovery 指令已下发',
            '手机将重启进入 Recovery 模式。')

    def bootloader(self):
        self._simple(
            '重启到 Fastboot',
            '即将重启进入 Fastboot（bootloader）模式。\n\n'
            '进入后可用模式 3 做参数提权。\n是否继续？',
            core.reboot_bootloader, '正在重启到 Fastboot...', 'Fastboot 指令已下发',
            '手机将重启进入 Fastboot，可用「fastboot devices」确认。',
            check='fastboot')

    def edl(self):
        self._simple(
            '重启到 EDL',
            '即将重启进入 EDL（9008 深度刷机模式）。\n\n'
            '进入后本工具将无法识别设备，需用专用工具与 9008 驱动操作。\n'
            '部分机型 / 固件会忽略此指令。\n是否继续？',
            core.reboot_edl, '正在重启到 EDL...', 'EDL 指令已下发',
            '手机将进入 9008 模式，此时本工具不再识别设备，如需刷写请使用专用工具。',
            check='edl')

    def poweroff(self):
        self._simple(
            '确认关机',
            '即将关闭手机电源。\n\n'
            '关机后设备将完全断开，需手动按电源键开机。\n是否继续？',
            core.power_off, '正在关机...', '关机指令已下发',
            '手机正在关机，稍后需手动开机。')

    def _simple(self, title, ask, fn, busy, done_text, tail, check=None):
        """共通的重启操作流程：后台检查连接 → 确认 → 执行。

        check 指定下发后的去向判定：'edl' / 'fastboot'，None 表示不判定。
        """
        self._preflight(
            lambda: self._simple_flow(title, ask, fn, busy, done_text, tail,
                                      check))

    def _simple_flow(self, title, ask, fn, busy, done_text, tail, check=None):
        if not self._confirm(title, ask):
            return

        def job(ctl):
            app = self.app
            app.log_out('---------- %s ----------' % title)
            if fn(app.runner):
                app.log_out('[成功] %s' % done_text)
                app.log_out(tail)
                verdict = None
                if check == 'edl':
                    verdict = core.edl_verdict(app.runner, ctl)
                    if verdict in EDL_VERDICT_TEXT:
                        app.log_out(EDL_VERDICT_TEXT[verdict])
                        if verdict == core.EDL_IGNORED:
                            app.log_out('       EDL 需专用工具与授权，本工具不会再识别设备。')
                elif check == 'fastboot':
                    timeout = getattr(app, 'fastboot_timeout',
                                      core.FASTBOOT_WAIT_TIMEOUT)
                    verdict = core.fastboot_verdict(app.runner, ctl,
                                                    timeout=timeout)
                    if verdict in FASTBOOT_VERDICT_TEXT:
                        app.log_out(FASTBOOT_VERDICT_TEXT[verdict])
                return True, verdict
            app.log_out('[失败] 指令下发失败，请确认设备已连接且处于 ADB 模式。')
            return False, None

        def done(result):
            ok, verdict = result if isinstance(result, tuple) else (result, None)
            cancelled = verdict in (core.EDL_CANCELLED, core.FASTBOOT_CANCELLED)
            if ok and verdict and not cancelled:
                # 去向判定已完成（EDL / Fastboot），设备状态已稳定，立即刷新指示灯，
                # 不必再等 _refresh_after 的固定延迟。
                self.app.refresh_devices()
            else:
                # 重启 / 关机后连接状态必然变化，延迟刷新一次让指示灯同步。
                self._refresh_after()

        self.app.run_task(job, on_done=done, busy_text=busy, done_text=done_text)
