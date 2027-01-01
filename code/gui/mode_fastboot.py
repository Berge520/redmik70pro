# -*- coding: utf-8 -*-
"""模式3：Fastboot 参数提权流程"""

import time
import tkinter as tk
from tkinter import ttk

import core
import main as ui

_sleep_cancellable = core.sleep_cancellable


class FastbootFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=ui.C_BG)
        self.app = app

        p = ui.panel(self)
        p.pack(fill='both', expand=True, padx=1, pady=1)
        inner = tk.Frame(p, bg=ui.C_PANEL)
        inner.pack(fill='both', expand=True, padx=14, pady=12)

        ui.header(inner, 'Fastboot 参数提权流程',
                  '通过 Fastboot 下发 androidboot.selinux=permissive 参数，'
                  '使系统以宽松模式启动后完成提权。\n'
                  '新版 KernelSU 通常只需 [1]→[3]，之后在管理器点「越狱」即可。')

        ui.adapt_note(inner, '步骤 2 使用的 fastboot oem 命令是小米机型专属参数，'
                             '仅在红米 K70 Pro 上验证；其他品牌手机执行可能无响应或导致启动异常，请勿尝试。')

        # 顶部一键流程
        top = tk.Frame(inner, bg=ui.C_PANEL)
        top.pack(fill='x', pady=(0, 10))
        self.btn_all = ui.button(top, '★ 一键完整流程', self.do_all, accent=True)
        ui.button(top, '刷新设备连接', app.refresh_devices)
        ui.button(top, '检查 Fastboot 连接', self.check_fb)
        ui.button(top, '检查 Root 状态', self.check_root)

        # 设备状态徽章
        badge = tk.Frame(inner, bg=ui.C_BG, highlightbackground=ui.C_BORDER,
                         highlightthickness=1)
        badge.pack(anchor='w', pady=(0, 12))
        self.badge_dev = badge
        self.lbl_dev = tk.Label(badge, text='设备状态：检测中...', bg=ui.C_BG,
                                fg=ui.C_MUTED, font=ui.FONT_SMALL,
                                padx=10, pady=4)
        self.lbl_dev.pack()

        # ── 常用步骤（新版 KernelSU）──
        ui.section(inner, '常用流程（新版 KernelSU）', '通常只需执行 [1]→[3]')
        grid = tk.Frame(inner, bg=ui.C_PANEL)
        grid.pack(fill='x')

        common_steps = [
            ('1. 重启进入 Fastboot', '重启设备到 bootloader', self.step1),
            ('2. 设置 SELinux 宽松', '下发 permissive 启动参数', self.step2),
            ('3. 继续启动系统', 'fastboot continue', self.step3),
        ]
        self._render_steps(grid, common_steps)

        tk.Label(inner, text='完成 [3] 后，打开 KernelSU 管理器点「越狱」即可；'
                             '若需手动提权，再展开下方旧版流程。',
                 bg=ui.C_PANEL, fg=ui.C_MUTED, font=ui.FONT_SMALL,
                 anchor='w', wraplength=720, justify='left').pack(anchor='w',
                                                                  pady=(2, 0))

        # ── 旧版 KernelSU 补充流程（默认折叠）──
        self._build_legacy_steps(inner)

    def _build_legacy_steps(self, inner):
        """构建「旧版 KernelSU 流程（步骤 4~7）」折叠区。"""
        fold = ui.collapsible(inner, '旧版 KernelSU 流程（步骤 4~7）',
                              expanded=False, hint='仅红米 K70 Pro · 新版通常无需')
        leg = tk.Frame(fold, bg=ui.C_PANEL)
        leg.pack(fill='x', padx=2, pady=(6, 0))

        # 旧版流程依赖 MIUI/HyperOS 的 miui.mqsas 服务漏洞，只在 K70 Pro 验证过；
        # 与步骤 2 的 fastboot oem 命令一样必须显式标注机型专属，避免误执行。
        ui.adapt_note(leg, '步骤 5~7 是旧版 KernelSU 专用流程：其中的 service call '
                           '依赖 MIUI / HyperOS 的 miui.mqsas 服务漏洞，仅在红米 K70 Pro 上验证；'
                           '其他品牌 / 机型请勿执行。')
        tk.Label(leg, text='以下步骤用于较早版本的 KernelSU（需手动推送 ksud 并执行漏洞提权，'
                           '仅适用于红米 K70 Pro）：',
                 bg=ui.C_PANEL, fg=ui.C_MUTED, font=ui.FONT_SMALL,
                 anchor='w', wraplength=680, justify='left').pack(anchor='w', pady=(0, 4))

        leg_grid = tk.Frame(leg, bg=ui.C_PANEL)
        leg_grid.pack(fill='x')
        legacy_steps = [
            ('4. 等待系统启动完成', '轮询 sys.boot_completed', self.step4),
            ('5. 推送 ksud', 'adb push + chmod', self.step5),
            ('6. 执行漏洞提权', 'service call late-load', self.step6),
            ('7. 恢复 SELinux 强制', 'setenforce 1', self.step7),
        ]
        self._render_steps(leg_grid, legacy_steps)

    def _render_steps(self, grid, steps):
        """把步骤列表渲染成两列卡片网格。"""
        for i, (title, desc, cmd) in enumerate(steps):
            row, col = divmod(i, 2)
            card, txt = ui.card(grid, accent=ui.C_ACCENT, fill=ui.C_CARD,
                                pad=(12, 10))
            card.grid(row=row, column=col, sticky='nsew',
                      padx=(0, 10), pady=(0, 10))
            grid.columnconfigure(col, weight=1, uniform='stepcol')

            tk.Label(txt, text=title, bg=ui.C_CARD, fg=ui.C_TEXT,
                     font=ui.FONT_BOLD, anchor='w').pack(anchor='w')
            tk.Label(txt, text=desc, bg=ui.C_CARD, fg=ui.C_MUTED,
                     font=ui.FONT_SMALL, anchor='w').pack(
                anchor='w', pady=(2, 0))

            ttk.Button(card, text='执行', command=cmd, width=6).pack(
                side='right', padx=12)

    def on_device_change(self, st):
        if st.fastboot:
            text = 'Fastboot 已连接'
        elif st.adb:
            text = 'ADB 已连接'
        elif st.adb_recovery:
            text = 'ADB 已连接（Recovery）'
        else:
            text = '未检测到设备'
        self.lbl_dev.configure(text='设备状态：%s' % text,
                               foreground=ui.C_OK if st.any else ui.C_ERR)
        self.badge_dev.configure(
            highlightbackground=ui.C_OK if st.any else ui.C_BORDER)

    # -----------------------------------------------------------
    def check_fb(self):
        def job(_ctl):
            product = core.fastboot_product(self.app.runner, timeout=6)
            if product:
                note = '' if core.match_k70(product) else '（不是红米 K70 Pro，请勿继续）'
                self.app.log_out('[Fastboot 检查] 已连接，设备代号 %s%s' % (product, note))
                return True
            self.app.log_out('[Fastboot 检查] 未检测到设备')
            return False

        self.app.run_task(job, busy_text='正在检查 Fastboot...', done_text='检查完毕')

    def check_root(self):
        def job(_ctl):
            ok = core.is_root(self.app.runner)
            self.app.log_out('[Root 检查] %s' % ('已获取' if ok else '未获取'))
            return ok

        self.app.run_task(job, busy_text='正在检查 Root...', done_text='检查完毕')

    # -----------------------------------------------------------
    def _guard_patched(self, run_next):
        """补丁 ≥ 切点时先确认一次，避免明知会失败还重启进 Fastboot。

        补丁日期只能从 ADB 侧读；已在 Fastboot 时读不到，交给步骤 2 的
        现场回显（permissive_report）判定，不阻止操作。
        """
        app = self.app
        r = app.runner
        if app.device.fastboot and not app.device.adb:
            run_next()
            return

        def job(_ctl):
            if not r.run(['adb', 'get-state'], quiet=True, timeout=5).ok:
                return ''
            return core.getprop(r, 'ro.build.version.security_patch',
                                timeout=10).strip()

        def done(patch):
            def ask():
                if not core.patch_at_or_after(patch):
                    run_next()
                    return
                if not ui.confirm(
                        '固件可能已修补',
                        '本机安全补丁为 %s，晚于 2026-06 的修补节点，\n'
                        'Fastboot 注入（CVE-2026-24087）大概率已被修补。\n\n'
                        '继续只会在第 2 步被 bootloader 拒绝并中止，\n'
                        '不会写入任何分区。是否仍要尝试？' % patch):
                    app.log_out('[已取消] 固件可能已修补，未进入 Fastboot。')
                    return
                app.log_out('[提示] 本机补丁 %s 属于已修补区间，仍继续尝试。'
                            % patch)
                run_next()

            app.ui_call(ask)

        app.run_task(job, on_done=done, busy_text='正在读取固件补丁...',
                     done_text='补丁检查完成')

    def step1(self):
        self._guard_patched(lambda: self.app.run_task(
            self._wait_fastboot, busy_text='正在重启到 Fastboot...',
            done_text='Fastboot 就绪'))

    def _wait_fastboot(self, ctl, timeout=45):
        app = self.app
        r = app.runner
        app.log_out('[步骤1] 重启进入 Fastboot...')
        res = r.run(['adb', 'reboot', 'bootloader'], quiet=True, timeout=20)
        if not res.ok:
            # 多设备 / 未授权 / 离线时指令根本没发出去，立即失败，
            # 不要白等 45 秒再让用户去查驱动。
            app.log_out('[失败] 无法下发重启指令：%s' % (res.first() or '无输出'))
            app.log_out('       请确认只有一台设备连接（关闭「无线调试」或断开多余的手机）后重试。')
            return False

        app.log_out('等待设备进入 Fastboot（最长 %d 秒）...' % timeout)
        # 用墙上时钟而不是循环次数计时：设备未就绪时 fastboot 会阻塞到
        # 单次超时，按次数累计会把"45 秒"放大成好几分钟。
        started = time.time()
        last_note = 0
        while time.time() - started < timeout:
            if ctl.cancelled:
                app.log_out('[已取消] 停止等待 Fastboot。')
                return False
            # 单次探测设短超时：设备未就绪时命令很快返回错误，无需长阻塞。
            # quiet=True 让轮询过程中的命令行/超时不再写入日志，避免刷屏。
            res = r.run(['fastboot', 'getvar', 'product'], quiet=True, timeout=3)
            if 'product' in res.text.lower():
                app.log_out('[成功] 已进入 Fastboot（耗时 %d 秒）。'
                            % int(time.time() - started))
                # Fastboot 序列号可能与 ADB 无线条目不同，立刻改绑，
                # 否则紧随其后的 fastboot_product 会带 -s 打不中设备。
                sn = core.fastboot_serial_present(r, timeout=3)
                if sn:
                    app.runner.serial = sn
                app.device.fastboot = True
                app.device.adb = False
                app.refresh_devices()
                product = core.fastboot_product(r, timeout=6)
                if product:
                    note = '' if core.match_k70(product) else '（不是红米 K70 Pro，请勿继续）'
                    app.log_out('[机型] Fastboot 代号：%s%s' % (product, note))
                return True
            elapsed = int(time.time() - started)
            if elapsed - last_note >= 15:
                last_note = elapsed
                app.log_out('等待中... %d 秒' % elapsed)
            _sleep_cancellable(ctl, 1)
        app.log_out('[超时] 未检测到 Fastboot 设备，请确认驱动已安装或换用 USB 2.0 接口。')
        return False

    def step2(self):
        def job(_ctl):
            r = self.app.runner
            # 先用 fastboot devices（不阻塞）确认有设备在线，避免未连接时被
            # fastboot getvar 的 "waiting for device" 阻塞十几秒。
            if not core.fastboot_serial_present(r, timeout=3):
                return None
            return core.fastboot_product(r)

        def done(result):
            app = self.app
            if result is None:
                app.log_out('[失败] 未检测到 Fastboot 设备：请先执行步骤 1 进入 Fastboot，'
                            '或确认数据线 / 驱动正常。')
                return
            product = result
            if not self._confirm_model(
                    bool(product) and core.match_k70(product),
                    product or '未知机型',
                    '下发 SELinux 参数',
                    label='当前 Fastboot 代号',
                    detail='步骤 2 的 fastboot oem 命令仅在红米 K70 Pro 上验证，\n'
                           '其他机型执行可能无响应或导致启动异常。',
                    unknown_note='已检测到 Fastboot 设备，但读取不到机型代号，'
                                 '无法确认是否为红米 K70 Pro。'):
                return
            self.app.run_task(self._step2_job,
                              busy_text='正在下发 SELinux 参数...',
                              done_text='参数下发结束')

        self.app.run_task(job, on_done=done,
                          busy_text='正在检查 Fastboot 机型...', done_text='检查完成')

    def _step2_job(self, _ctl):
        app = self.app
        app.log_out('[步骤2] 设置 SELinux 宽松模式（permissive）...')
        res, kind = core.fastboot_set_selinux(app.runner, permissive=True)
        return self._report_permissive(app, res, kind)

    def _report_permissive(self, app, res, kind):
        """把 fastboot 下发结果翻译成结论，返回是否成功。"""
        ok, lines = core.permissive_report(kind, res.first())
        for line in lines:
            app.log_out(line)
        return ok

    def step3(self):
        def job(_ctl):
            app = self.app
            app.log_out('[步骤3] 继续启动系统（fastboot continue）...')
            res = app.runner.run(['fastboot', 'continue'], quiet=True, timeout=30)
            if res.ok:
                app.log_out('手机正在启动，请等待完全启动完成，再执行步骤 4。')
            else:
                app.log_out('[警告] fastboot continue 返回非 0，请确认设备处于 Fastboot 模式。')
            return res.ok

        self.app.run_task(job, busy_text='正在继续启动...', done_text='已发送启动命令')

    def step4(self):
        self.app.run_task(lambda ctl: self._wait_boot(ctl),
                          busy_text='正在等待系统启动完成...', done_text='系统已启动')

    def _wait_boot(self, ctl, timeout=180):
        app = self.app
        r = app.runner
        app.log_out('[步骤4] 等待系统启动完成（最长 %d 秒）...' % timeout)
        # 同上：adb wait-for-device 在设备未就绪时会阻塞到单次超时，
        # 必须用墙上时钟计时，否则实际等待时间远超这里写的 180 秒。
        started = time.time()
        last_note = 0
        while time.time() - started < timeout:
            if ctl.cancelled:
                app.log_out('[已取消] 停止等待。')
                return False
            r.run(['adb', 'wait-for-device'], quiet=True, timeout=5)
            boot = core.getprop(r, 'sys.boot_completed', timeout=10)
            if boot == '1':
                app.log_out('[成功] 系统已完全启动（耗时 %d 秒）。'
                            % int(time.time() - started))
                app.refresh_devices()
                return True
            elapsed = int(time.time() - started)
            if elapsed - last_note >= 20:
                last_note = elapsed
                app.log_out('等待中... %d 秒' % elapsed)
            _sleep_cancellable(ctl, 2)
        app.log_out('[超时] 等待超时，请确认手机是否已进入桌面。')
        return False

    def _confirm_model(self, is_k70, desc, action, label='当前设备',
                       detail='旧版流程仅在红米 K70 Pro 上验证，\n'
                              '其他机型执行可能无效或出现异常。',
                       unknown_note='读不到设备机型属性（系统属性异常或非标准 ROM）。'):
        """机型防护：读不到机型或非红米 K70 Pro 时二次确认，返回是否继续。

        action 为动作短语（如「推送 ksud」）；label / detail / unknown_note
        用于按场景定制文案（步骤 2 的 fastboot 代号与旧版流程措辞不同）。
        """
        gate = core.model_gate(is_k70, desc)
        if gate == 'ok':
            return True
        app = self.app
        if gate == 'unknown':
            if ui.confirm(
                    '无法确认机型',
                    '%s\n\n旧版流程仅在红米 K70 Pro 上验证，无法确认当前机型是否匹配。\n'
                    '是否仍要%s？' % (unknown_note, action)):
                app.log_out('[警告] 无法确认机型（未读到机型属性），继续%s风险自负。' % action)
                return True
            app.log_out('[已取消] 无法确认机型，未%s。' % action)
            return False
        if ui.confirm(
                '机型不匹配',
                '%s %s，不是红米 K70 Pro。\n\n%s\n是否仍要%s？'
                % (label, desc, detail, action)):
            app.log_out('[警告] %s %s，不是红米 K70 Pro；继续%s风险自负。'
                        % (label, desc, action))
            return True
        app.log_out('[已取消] 机型不匹配，未%s。' % action)
        return False

    def step5(self):
        def job(_ctl):
            r = self.app.runner
            # 步骤 5 在系统启动后执行，读不到 fastboot 代号，改用 adb 侧机型属性判断。
            if not r.run(['adb', 'get-state'], quiet=True, timeout=5).ok:
                return None
            return core.k70_adapter(r)

        def done(result):
            app = self.app
            if result is None:
                app.log_out('[失败] 未检测到 ADB 设备，请连接并授权后重试。')
                return
            is_k70, desc = result
            if not self._confirm_model(is_k70, desc, '推送 ksud'):
                return
            self.app.run_task(self._step5_job,
                              busy_text='正在推送 ksud...', done_text='推送完成')

        self.app.run_task(job, on_done=done,
                          busy_text='正在检查机型...', done_text='检查完成')

    def _push_ksud(self, require_chmod=True):
        return core.push_ksud(self.app.runner, log=self.app.log_out,
                              require_chmod=require_chmod)

    def _step5_job(self, _ctl):
        app = self.app
        app.log_out('[步骤5] 推送 ksud...')
        ok, _msg = self._push_ksud()
        return ok

    def step6(self):
        def job(_ctl):
            # 一次探测拿全机型 / MIUI / mqsas，避免分三条 adb 命令重复读属性。
            return core.model_probe(self.app.runner)

        def done(probe):
            desc = probe['desc']
            app = self.app
            if not probe['mqsas']:
                if desc == '未知机型':
                    app.log_out('[失败] 未检测到设备或无法读取机型属性，'
                                '请确认 ADB 已连接后重试。')
                elif probe['is_miui']:
                    app.log_out('[失败] 未发现 miui.mqsas 服务：该固件已修补 MQSAS'
                                '（HyperOS 3.0.304+ 起），service call 不会成功。')
                else:
                    app.log_out('[失败] 未发现 miui.mqsas 服务：本机不是小米 / 红米'
                                '（MIUI / HyperOS）机型，旧版提权流程仅适用于红米 K70 Pro。')
                return
            if not self._confirm_model(probe['is_k70'], desc, '执行漏洞提权'):
                return
            self.app.run_task(self._step6_job,
                              busy_text='正在执行提权...', done_text='提权流程结束')

        self.app.run_task(job, on_done=done,
                          busy_text='正在检查机型与服务...', done_text='检查完成')

    def _step6_job(self, ctl):
        return self._exploit_and_report(ctl)

    def _exploit_and_report(self, ctl):
        """下发 mqsas 漏洞并报告是否拿到 Root（步骤 6 与一键流程共用）。"""
        app = self.app
        r = app.runner
        app.log_out('[步骤6] 执行 service call 漏洞...')
        res = core.run_exploit(r)
        if not res.ok:
            app.log_out('[错误] service call 执行失败。')
            return False
        app.log_out('[提示] 命令已发送，等待 3 秒...')
        _sleep_cancellable(ctl, 3)
        if core.is_root(r):
            app.log_out('[成功] Root 已获取。')
        else:
            app.log_out('[!] 尚未获得 Root，请查看 /sdcard/ksulog.txt。')
            self._dump_ksulog(app)
        return True

    @staticmethod
    def _dump_ksulog(app):
        core.log_ksulog(app.runner, app.log_out)

    def step7(self):
        def job(_ctl):
            app = self.app
            app.log_out('[步骤7] 恢复 SELinux 强制模式...')
            if app.runner.su('setenforce 1', quiet=True, timeout=20).ok:
                app.log_out('[成功] 已恢复 Enforcing 模式。')
                return True
            app.log_out('[错误] 恢复失败，请检查 Root 权限。')
            return False

        self.app.run_task(job, busy_text='正在恢复 SELinux...', done_text='操作完成')

    # -----------------------------------------------------------
    def do_all(self):
        self._guard_patched(self._do_all_confirmed)

    def _do_all_confirmed(self):
        if not ui.confirm(
                '确认一键流程',
                '将依次执行：\n'
                '  1. 重启进入 Fastboot\n'
                '  2. 设置 SELinux 宽松\n'
                '  3. 继续启动系统\n'
                '  4. 等待系统启动完成\n'
                '  5. 推送 ksud\n'
                '  6. 执行漏洞提权（旧版 KernelSU）\n\n'
                '新版 KernelSU 执行到 [3] 后，在管理器点「越狱」即可。\n'
                '全程需要数分钟，期间请勿断开 USB。是否开始？'):
            return
        # 流程长达数分钟，期间禁用入口按钮，避免用户重复点击。
        # 必须等 run_task 受理后再禁用：若已有任务在跑，run_task 会弹窗拒绝
        # 且不会回调 on_done，此时若已禁用按钮，入口会一直卡死。
        started = self.app.run_task(
            self._work_all, on_done=self._restore_all_btn,
            on_error=lambda _exc: self._restore_all_btn(),
            busy_text='正在执行一键流程...', done_text='一键流程结束')
        if not started:
            return
        try:
            self.btn_all.state(['disabled'])
        except tk.TclError:
            pass

    def _restore_all_btn(self, _result=None):
        """一键流程结束（成功/失败/取消）后恢复入口按钮。"""
        try:
            self.btn_all.state(['!disabled'])
        except tk.TclError:
            pass

    def _work_all(self, ctl):
        app = self.app
        r = app.runner

        if not self._wait_fastboot(ctl):
            app.log_out('[中止] 未进入 Fastboot，一键流程结束。')
            return False

        if ctl.cancelled:
            app.log_out('[已取消] 一键流程已中断。')
            return False

        product = core.fastboot_product(r)
        if product and not core.match_k70(product):
            app.log_out('[中止] 当前 Fastboot 设备代号为 %s，不是红米 K70 Pro（manet）。'
                        % product)
            app.log_out('      为避免误操作其他机型，一键流程已停止。')
            return False
        if product:
            app.log_out('[机型] Fastboot 代号 %s，符合红米 K70 Pro。' % product)

        app.log_out('[步骤2] 设置 SELinux 宽松模式（permissive）...')
        res, kind = core.fastboot_set_selinux(r, permissive=True)
        if not self._report_permissive(app, res, kind):
            app.log_out('[中止] 宽松模式未生效，一键流程结束；请先解决固件/机型问题。')
            return False

        if ctl.cancelled:
            app.log_out('[已取消] 一键流程已中断。')
            return False

        app.log_out('[步骤3] 继续启动系统...')
        res = r.run(['fastboot', 'continue'], quiet=True, timeout=30)
        if not res.ok:
            app.log_out('[中止] fastboot continue 失败，请确认设备处于 Fastboot 模式。')
            return False

        if not self._wait_boot(ctl):
            app.log_out('[中止] 等待系统启动超时或被取消，一键流程结束。')
            return False

        if ctl.cancelled:
            app.log_out('[已取消] 一键流程已中断。')
            return False

        app.log_out('[步骤5] 推送 ksud...')
        ok, _msg = self._push_ksud(require_chmod=False)
        if not ok:
            return False

        if ctl.cancelled:
            app.log_out('[已取消] 一键流程已中断。')
            return False

        if not core.mqsas_present(r):
            app.log_out('[跳过] 未发现 miui.mqsas 服务：本机 MQSAS 已被修补，步骤 6 不会成功。')
            app.log_out('      新版 KernelSU 请直接在管理器点「越狱」尝试。')
            app.log_out('')
            app.log_out('提示：当前 SELinux 为宽松模式，建议执行 [7. 恢复 SELinux 强制] 提升安全性。')
            return True

        self._exploit_and_report(ctl)

        app.log_out('')
        app.log_out('提示：当前 SELinux 为宽松模式，建议执行 [7. 恢复 SELinux 强制] 提升安全性。')
        return True
