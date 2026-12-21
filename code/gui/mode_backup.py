# -*- coding: utf-8 -*-
"""模式8：模块列表备份与恢复"""

import os
import shutil
import datetime
import tkinter as tk
from tkinter import messagebox, filedialog

import core
import main as ui

BACKUP_NAME = 'modules_backup.txt'


class BackupFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=ui.C_BG)
        self.app = app
        # 备份需持久化：打包成 exe 后 core.ROOT_DIR 指向临时解包目录
        # （_MEIPASS，退出即删），必须改用可写目录（exe 所在目录），
        # 否则每次重启程序备份都会丢失。
        self.backup_path = os.path.join(core._writable_dir(), BACKUP_NAME)

        p = ui.panel(self)
        p.pack(fill='both', expand=True, padx=1, pady=1)
        inner = tk.Frame(p, bg=ui.C_PANEL)
        inner.pack(fill='both', expand=True, padx=14, pady=12)

        ui.header(inner, '模块列表备份与恢复',
                  '把当前设备的模块列表导出为文本文件，便于故障后对照排查，'
                  '也可导出到自定义位置长期留存。')

        bar = tk.Frame(inner, bg=ui.C_PANEL)
        bar.pack(fill='x')
        ui.button(bar, '备份模块列表', self.do_backup, accent=True)
        ui.button(bar, '查看备份内容', self.view_backup)
        ui.button(bar, '另存到指定位置', self.save_as)
        ui.button(bar, '刷新', self.refresh_info)

        # 备份信息
        info, ib = ui.card(inner, accent=ui.C_ACCENT, fill=ui.C_CARD, pad=(12, 10))
        info.pack(fill='x', pady=(14, 10))
        self.lbl_path = tk.Label(ib, text='', bg=ui.C_CARD, fg=ui.C_TEXT,
                                 font=ui.FONT, anchor='w', justify='left')
        self.lbl_path.pack(anchor='w')
        self.lbl_time = tk.Label(ib, text='', bg=ui.C_CARD, fg=ui.C_MUTED,
                                 font=ui.FONT_SMALL, anchor='w')
        self.lbl_time.pack(anchor='w', pady=(2, 0))

        # 内容预览
        ui.section(inner, '备份内容预览')
        box, self.preview = ui.dark_text(inner)
        box.pack(fill='both', expand=True)

        self.refresh_info()

    def on_device_change(self, st):
        self.refresh_info()

    # -----------------------------------------------------------
    def refresh_info(self):
        if os.path.isfile(self.backup_path):
            try:
                mtime = datetime.datetime.fromtimestamp(os.path.getmtime(self.backup_path))
                size = os.path.getsize(self.backup_path)
                self.lbl_path.configure(text='备份文件：%s' % self.backup_path)
                self.lbl_time.configure(
                    text='更新时间：%s    大小：%d 字节' % (
                        mtime.strftime('%Y-%m-%d %H:%M:%S'), size))
            except OSError:
                self.lbl_path.configure(text='备份文件：%s' % self.backup_path)
                self.lbl_time.configure(text='无法读取文件信息')
            self._load_preview()
        else:
            self.lbl_path.configure(text='尚未创建备份')
            self.lbl_time.configure(text='点击「备份模块列表」从设备导出')
            self._set_preview('')

    def _set_preview(self, text):
        ui.set_dark_text(self.preview, text)

    def _load_preview(self):
        try:
            with open(self.backup_path, 'r', encoding='utf-8', errors='replace') as f:
                self._set_preview(f.read())
        except OSError as exc:
            self._set_preview('读取失败：%s' % exc)

    # -----------------------------------------------------------
    def do_backup(self):
        if not ui.require_adb(self.app):
            return
        if os.path.isfile(self.backup_path):
            if not ui.confirm(
                    '覆盖备份',
                    '已存在备份文件：\n%s\n\n是否覆盖？' % self.backup_path):
                return

        def job(_ctl):
            app = self.app
            app.log_out('---------- 备份模块列表 ----------')
            if not core.is_root(app.runner):
                app.log_out('[错误] 未获取 Root，无法读取模块列表。')
                return None
            # 一次拿到 目录 / 显示名 / 状态（remove + disable 标记用 find 批量读取）
            states = core.list_module_states(app.runner)
            if not states:
                # list_module_states 在「命令失败」与「确实没有模块」时都返回 []；
                # 先确认目录可读，否则一次失败的读取会覆盖掉上一份有效备份。
                probe = app.runner.su('ls /data/adb/modules', quiet=True, timeout=15)
                if not probe.ok:
                    app.log_out('[错误] 无法读取 /data/adb/modules，'
                                '已取消本次备份（不覆盖旧备份）。')
                    return None
                app.log_out('[提示] /data/adb/modules 为空，将写入空备份。')
            lines = [
                '# RootTool 模块列表备份',
                '# 时间：%s' % datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                '# 设备：%s' % (core.getprop(app.runner, 'ro.product.model') or '未知'),
                '# 格式：模块目录<TAB>显示名<TAB>状态',
                '',
            ]
            entries = core.module_backup_lines(states)
            lines.extend(entries)
            for line in entries:
                app.log_out('  ' + line)
            try:
                with open(self.backup_path, 'w', encoding='utf-8') as f:
                    f.write('\n'.join(lines) + '\n')
            except OSError as exc:
                app.log_out('[错误] 写入备份失败：%s' % exc)
                return None
            app.log_out('[成功] 已备份 %d 个模块到 %s' % (len(states), self.backup_path))
            return len(states)

        def done(count):
            if not ui.widget_alive(self.lbl_path):
                return
            self.refresh_info()
            if count is not None:
                messagebox.showinfo('备份完成', '已备份 %d 个模块。' % count)

        self.app.run_task(job, on_done=done, busy_text='正在备份模块列表...',
                          done_text='备份完成')

    def view_backup(self):
        if not os.path.isfile(self.backup_path):
            messagebox.showinfo('无备份', '尚未创建备份文件。')
            return
        self._load_preview()

    def save_as(self):
        if not os.path.isfile(self.backup_path):
            messagebox.showinfo('无备份', '请先创建备份。')
            return
        target = filedialog.asksaveasfilename(
            title='另存模块列表备份',
            defaultextension='.txt',
            initialfile='modules_backup_%s.txt' % datetime.datetime.now().strftime('%Y%m%d'),
            filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')])
        if not target:
            return
        try:
            # 直接按文件复制，不把整个备份读进内存。
            shutil.copyfile(self.backup_path, target)
            self.app.log_out('[成功] 已另存到：%s' % target)
            messagebox.showinfo('保存成功', '已保存到：\n%s' % target)
        except OSError as exc:
            messagebox.showerror('保存失败', str(exc))
