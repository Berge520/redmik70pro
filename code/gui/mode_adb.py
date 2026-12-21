# -*- coding: utf-8 -*-
"""模式2：ADB 直连漏洞提权"""

import time
import tkinter as tk
from tkinter import ttk, simpledialog

import core
import main as ui

_sleep_cancellable = core.sleep_cancellable
# 提权命令统一放在 core 中（模式 2 与模式 6 共用，避免跨 UI 模块 import）。
EXPLOIT_CMD = core.EXPLOIT_CMD


class AdbFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=ui.C_BG)
        self.app = app

        p = ui.panel(self)
        p.pack(fill='both', expand=True, padx=1, pady=1)
        inner = tk.Frame(p, bg=ui.C_PANEL)
        inner.pack(fill='both', expand=True, padx=14, pady=12)

        ui.header(inner, 'ADB 直连漏洞提权',
                  '利用设备已开启的 USB 调试，通过 service call 漏洞加载 ksud 获取临时 Root。\n'
                  '注意：Android 14+ 上该漏洞可能已修复，提权不一定成功。')

        ui.adapt_note(inner, 'ADB 提权依赖 MIUI/HyperOS 的 mqsas 服务漏洞，'
                             '仅在红米 K70 Pro 上验证通过；其他机型调用可能失败或引发系统异常。')

        self.lbl_dev = ttk.Label(inner, text='设备状态：检测中...', style='Panel.TLabel')
        self.lbl_dev.pack(anchor='w', pady=(0, 4))
        self.lbl_sdk = ttk.Label(inner, text='', style='Muted.TLabel')
        self.lbl_sdk.pack(anchor='w', pady=(0, 12))

        box = tk.Frame(inner, bg=ui.C_PANEL)
        box.pack(fill='x')

        ui.button(box, '一键提权（推送 + 提权）', self.do_full, accent=True)
        ui.button(box, '仅推送 ksud', self.do_push_only)
        ui.button(box, '执行自定义 Shell 命令', self.do_custom)
        ui.button(box, '检查 Root 状态', self.do_check_root)

        # 说明
        ui.section(inner, '执行流程说明', 'Android 14+ 上该漏洞可能已修复')
        tip, tb = ui.card(inner, fill=ui.C_CARD, pad=(12, 10))
        tip.pack(fill='x')
        steps = [
            '1. adb push ksud /data/local/tmp/       （推送提权载荷）',
            '2. adb shell chmod 777 /data/local/tmp/ksud',
            '3. service call miui.mqsas.IMQSNative ... late-load',
            '4. 验证 su 是否生效，并读取 /sdcard/ksulog.txt',
            '',
            '若提权成功，请打开 KernelSU 管理器 确认状态。',
            '若失败（Android 14+ 常见），请改用模式 3 的 Fastboot 流程。',
        ]
        for s in steps:
            tk.Label(tb, text=s, bg=ui.C_CARD, fg=ui.C_MUTED,
                     font=ui.FONT_MONO, anchor='w').pack(anchor='w')

    def on_device_change(self, st):
        if st.adb:
            self.lbl_dev.configure(text='设备状态：ADB 已连接', foreground=ui.C_OK)
        elif st.adb_recovery:
            # Recovery 下 adb 可用，但 mqsas 服务不存在，提权无意义。
            self.lbl_dev.configure(text='设备状态：ADB 已连接（Recovery，请重启到系统后再提权）',
                                   foreground=ui.C_WARN)
        else:
            self.lbl_dev.configure(text='设备状态：ADB 未连接', foreground=ui.C_ERR)
        if st.adb and not self.app.busy:
            # 有任务在跑时不读机型：避免与用户操作抢占 Runner，也避免
            # 日志里插入与当前流程无关的机型行。
            self._load_sdk()
        elif not st.adb:
            self.lbl_sdk.configure(text='')

    def _load_sdk(self):
        # 设备状态每次变化都会触发本函数；正在读取时不重复排队，
        # 否则连续插拔/授权会产生多组并行的 adb 调用（Runner 串行执行，
        # 后续几组只是白白排队，还会让日志出现重复机型行）。
        if getattr(self, '_sdk_loading', False):
            return
        self._sdk_loading = True

        def job(_ctl):
            r = self.app.runner
            base = core.build_baseline(r)
            desc = ' / '.join(v for v in (base['model'], base['device']) if v) or '未知机型'
            return base['sdk'], desc, core.match_k70(desc), core.firmware_note(base)

        def done(data):
            self._sdk_loading = False
            sdk, desc, k70, (firmware, tag) = data
            # on_done 在后台线程执行，必须经 ui_call 调度回主线程再改控件
            def apply():
                if not ui.widget_alive(self.lbl_sdk):
                    return
                if sdk:
                    note = ('（Android 14+ 提权成功率较低）'
                            if sdk.isdigit() and int(sdk) >= 34 else '')
                    self.lbl_sdk.configure(text='SDK 版本：%s %s' % (sdk, note))
                else:
                    self.lbl_sdk.configure(text='SDK 版本：读取失败')
                if k70:
                    self.app.log_out('[机型] 已识别：%s，属于红米 K70 Pro。' % desc)
                else:
                    self.app.log_out('[警告] 当前机型为 %s，不是红米 K70 Pro。'
                                     '本工具的提权功能未在该机型验证，'
                                     '请勿执行，否则可能导致手机无法开机。' % desc)
                if tag:
                    self.app.log_out('[固件评估] %s' % firmware)
            self.app.ui_call(apply)

        def fail(exc):
            # 读取失败也要复位标记，否则 SDK 行会永远停在"检测中"。
            self._sdk_loading = False
            self.app.log_out('[警告] 读取机型 / SDK 失败：%s' % exc)

        core.Task(job, on_done=done, on_error=fail).start()

    # -----------------------------------------------------------
    def _require(self):
        # 只做轻量的界面级检查，不在此发起 adb get-state：
        # 该命令最长会阻塞 15 秒，在主线程执行会冻结整个窗口。
        # 真正的设备就绪判定放到后台任务里（_ensure_device）。
        return ui.require_adb(self.app)

    def _ensure_device(self, ctl):
        """后台线程内确认 ADB 设备就绪，避免主线程同步阻塞。"""
        if not self.app.runner.run(['adb', 'get-state'], quiet=True, timeout=15).ok:
            self.app.log_out('[错误] ADB 设备未就绪，请重新连接或重新授权调试。')
            return False
        return True

    def do_full(self):
        if not self._require():
            return
        self.app.run_task(self._work_full, busy_text='正在推送并提权...',
                          done_text='提权流程结束')

    def _work_full(self, ctl):
        app = self.app
        r = app.runner

        if not self._ensure_device(ctl):
            return False

        app.log_out('========== ADB 直连漏洞提权 ==========')

        app.log_out('[预检] 检查 MIUI/HyperOS 的 mqsas 服务接口...')
        if not core.mqsas_present(r):
            app.log_out('[失败] 未发现 miui.mqsas 服务：该固件已修补 MQSAS 接口')
            app.log_out('      （HyperOS 3.0.304+ 起），ADB 提权不可用，已跳过载荷推送。')
            return False
        app.log_out('[预检] MQSAS 服务存在，继续。')

        if not self._push(app):
            return False

        app.log_out('[步骤3] 执行 service call 漏洞...')
        res = core.run_exploit(r)
        if not res.ok:
            app.log_out('[错误] service call 命令执行失败，漏洞利用可能未触发。')
            return False

        app.log_out('[提示] 命令已发送，等待 3 秒让内核加载模块...')
        _sleep_cancellable(ctl, 3)

        app.log_out('[步骤4] 验证 Root 状态...')
        if core.is_root(r):
            app.log_out('[成功] Root 已获取，su 命令生效。')
            app.log_out('请打开 KernelSU 管理器 查看模块状态。')
        else:
            app.log_out('[!] 提权命令已发送，但尚未获得 Root。')
            core.log_ksulog(r, app.log_out)
            app.log_out('若设备上的漏洞已不可用，请改用模式 3（Fastboot 流程）。')
        return True

    def _push(self, app):
        app.log_out('[步骤1] 推送 ksud 到 /data/local/tmp/ 并赋权...')
        ok, _msg = core.push_ksud(app.runner, log=app.log_out)
        return ok

    def do_push_only(self):
        if not self._require():
            return

        def job(ctl):
            app = self.app
            if not self._ensure_device(ctl):
                return False
            app.log_out('========== 仅推送 ksud ==========')
            ok = self._push(app)
            if ok:
                app.log_out('')
                app.log_out('手动提权命令（可复制到终端执行）：')
                app.log_out('adb shell "%s"' % EXPLOIT_CMD)
            return ok

        self.app.run_task(job, busy_text='正在推送 ksud...', done_text='推送完成')

    def do_custom(self):
        if not self._require():
            return
        cmd = simpledialog.askstring(
            '自定义 Shell 命令',
            '请输入要在设备上执行的命令（不含 adb shell 前缀）：\n\n'
            '警告：命令将直接下发到设备执行，请确认无误后再运行。',
            parent=self)
        if not cmd or not cmd.strip():
            return

        # 这是全程序最危险的入口：任意命令会直接下发到设备执行。
        # 即便用户已在输入框确认过，仍要求二次确认，避免误触或粘贴错误。
        if not ui.confirm(
                '确认执行命令',
                '即将在设备上以以下命令执行：\n\n%s\n\n'
                '命令会直接下发到设备，执行后无法撤销。确认继续吗？' % cmd,
                parent=self):
            self.app.log_out('[已取消] 用户放弃了自定义命令执行。')
            return

        def job(ctl):
            app = self.app
            if not self._ensure_device(ctl):
                return None
            app.log_out('---------- 自定义命令：%s ----------' % cmd)
            res = app.runner.shell(cmd, timeout=120)
            app.log_out('---------- 执行结束（返回码 %d）----------' % res.code)
            return res

        self.app.run_task(job, busy_text='正在执行自定义命令...', done_text='命令执行完毕')

    def do_check_root(self):
        if not ui.require_adb(self.app):
            return

        def job(_ctl):
            app = self.app
            app.log_out('---------- Root 状态检查 ----------')
            ok = core.is_root(app.runner)
            app.log_out('[结果] %s' % ('已获取 Root' if ok else '未获取 Root'))
            return ok

        self.app.run_task(job, busy_text='正在检查 Root 状态...', done_text='检查完毕')
