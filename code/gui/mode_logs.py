# -*- coding: utf-8 -*-
"""模式9：查看运行日志"""

import os
import glob
import datetime
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import core
import main as ui

KEEP_DAYS = 7
# 单次预览上限：日志可能很大（长时间 adb 输出），一次性读入会卡住界面。
VIEW_LIMIT = 512 * 1024


class LogFrame(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=ui.C_BG)
        self.app = app
        self._files = []
        self._current_path = None

        p = ui.panel(self)
        p.pack(fill='both', expand=True, padx=1, pady=1)
        inner = tk.Frame(p, bg=ui.C_PANEL)
        inner.pack(fill='both', expand=True, padx=14, pady=12)

        ui.header(inner, '查看运行日志',
                  '查看历史会话日志，便于回溯每次提权、模块操作的结果。'
                  '日志保存在工具目录 logs/ 下。')

        # 工具条
        bar = tk.Frame(inner, bg=ui.C_PANEL)
        bar.pack(fill='x')
        ui.button(bar, '查看本次日志', self.load_current, accent=True)
        ui.button(bar, '复制当前日志', self.copy_log)
        ui.button(bar, '另存日志', self.save_as)
        ui.button(bar, '刷新列表', self.refresh)
        ui.button(bar, '打开日志目录', self.open_dir)
        ui.button(bar, '清理 %d 天前日志' % KEEP_DAYS, self.cleanup)
        ui.button(bar, '清除全部日志', self.clear_all)

        self.lbl_info = ttk.Label(inner, text='', style='Muted.TLabel')
        self.lbl_info.pack(anchor='w', pady=(8, 6))

        # 左右分栏：文件列表 + 内容
        split = tk.Frame(inner, bg=ui.C_PANEL)
        split.pack(fill='both', expand=True)

        left = tk.Frame(split, bg=ui.C_PANEL, width=250)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        tk.Label(left, text='日志文件', bg=ui.C_PANEL, fg=ui.C_TEXT,
                 font=ui.FONT_BOLD).pack(anchor='w', pady=(0, 4))

        lb_box = tk.Frame(left, bg=ui.C_PANEL)
        lb_box.pack(fill='both', expand=True)
        self.listbox = tk.Listbox(lb_box, font=(ui.FONT_MONO[0], 9), bd=0,
                                  highlightbackground=ui.C_BORDER, highlightthickness=1,
                                  activestyle='none', selectbackground=ui.C_ACCENT,
                                  selectforeground='#ffffff')
        sb = ttk.Scrollbar(lb_box, orient='vertical', command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.listbox.pack(side='left', fill='both', expand=True)
        self.listbox.bind('<<ListboxSelect>>', self._on_pick)

        right = tk.Frame(split, bg=ui.C_PANEL)
        right.pack(side='left', fill='both', expand=True, padx=(10, 0))
        tk.Label(right, text='日志内容', bg=ui.C_PANEL, fg=ui.C_TEXT,
                 font=ui.FONT_BOLD).pack(anchor='w', pady=(0, 4))
        box, self.text = ui.dark_text(right, hscroll=True)
        box.pack(fill='both', expand=True)

        self.refresh()

    # -----------------------------------------------------------
    def refresh(self):
        # 只列本工具写入的会话日志（core.Logger 固定用 root_*.log），
        # 与 core.prune_logs 的口径一致，避免误列/误删目录里的其他日志。
        self._files = sorted(
            glob.glob(os.path.join(core.LOG_DIR, 'root_*.log')), reverse=True)
        self.listbox.delete(0, 'end')
        for path in self._files:
            self.listbox.insert('end', ' ' + os.path.basename(path))
        self.lbl_info.configure(
            text='共 %d 个日志文件，目录：%s' % (len(self._files), core.LOG_DIR))

    def _on_pick(self, _event):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self._files):
            self._show(self._files[idx])

    def _set_text(self, content):
        # 直接设置文本（非从文件读取）时清空来源路径，避免「另存日志」保存旧文件。
        self._current_path = None
        ui.set_dark_text(self.text, content)
        self.text.see('end')

    def _show(self, path):
        try:
            with open(path, 'rb') as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - VIEW_LIMIT))
                data = handle.read()
            text = data.decode('utf-8', errors='replace')
            if size > VIEW_LIMIT:
                # 截断点可能落在多字节字符或半行中间：丢掉第一行再展示。
                text = text.split('\n', 1)[-1]
                text = ('（日志过大，仅显示末尾 %d KB / 共 %d KB）\n\n'
                        % (VIEW_LIMIT // 1024, max(1, size // 1024))) + text
            self._set_text(text)
            self._current_path = path
            self.lbl_info.configure(text='正在查看：%s' % path)
        except OSError as exc:
            self._set_text('读取失败：%s' % exc)

    def copy_log(self):
        """复制当前预览内容，便于直接贴到 Issue / 聊天里。"""
        content = self.text.get('1.0', 'end-1c')
        if not content.strip():
            messagebox.showinfo('暂无内容', '请先选择或查看一份日志。')
            return
        self.clipboard_clear()
        self.clipboard_append(content)
        self.update()
        self.app.log_out('[日志] 已复制当前预览内容到剪贴板。')

    def save_as(self):
        """把当前日志另存到用户选择的位置（优先复制原文件，保留完整内容）。"""
        content = self.text.get('1.0', 'end-1c')
        if not self._current_path and not content.strip():
            messagebox.showinfo('暂无内容', '请先选择或查看一份日志。')
            return
        target = filedialog.asksaveasfilename(
            title='另存日志',
            defaultextension='.log',
            initialfile='root_log_%s.log' % datetime.datetime.now().strftime('%Y%m%d_%H%M%S'),
            filetypes=[('日志文件', '*.log'), ('文本文件', '*.txt'), ('所有文件', '*.*')])
        if not target:
            return
        try:
            if self._current_path:
                shutil.copyfile(self._current_path, target)
            else:
                with open(target, 'w', encoding='utf-8') as handle:
                    handle.write(content)
            self.app.log_out('[日志] 已另存到：%s' % target)
            messagebox.showinfo('保存成功', '已保存到：\n%s' % target)
        except OSError as exc:
            messagebox.showerror('保存失败', str(exc))

    def load_current(self):
        if hasattr(self.app, 'logger') and os.path.isfile(self.app.logger.path):
            self._show(self.app.logger.path)
        else:
            self._set_text('本次会话暂无日志文件。')

    def open_dir(self):
        """用系统文件管理器打开日志目录（非 Windows 平台仅给出路径提示）。"""
        if os.name != 'nt':
            self.app.log_out('[提示] 当前系统不支持自动打开目录，路径：%s'
                             % core.LOG_DIR)
            return
        try:
            os.startfile(core.LOG_DIR)
            self.app.log_out('[日志] 已打开日志目录：%s' % core.LOG_DIR)
        except OSError as exc:
            self.app.log_out('[错误] 无法打开日志目录：%s' % exc)

    # -----------------------------------------------------------
    def cleanup(self):
        if not ui.confirm(
                '确认清理',
                '将删除 %d 天以前的日志文件。\n\n是否继续？' % KEEP_DAYS):
            return

        import time
        cutoff = time.time() - KEEP_DAYS * 86400
        # 当前会话日志正被写入（Windows 下也删除不掉），需排除，避免报错与误删。
        cur = self.app.logger.path if hasattr(self.app, 'logger') else None
        cur_abspath = os.path.abspath(cur) if cur else ''
        removed = 0
        for path in self._files:
            try:
                if os.path.abspath(path) == cur_abspath:
                    continue
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    removed += 1
            except OSError:
                continue
        self.app.log_out('[日志清理] 已删除 %d 个过期日志。' % removed)
        messagebox.showinfo('清理完成', '已删除 %d 个过期日志文件。' % removed)
        self.refresh()

    def clear_all(self):
        """删除全部历史日志，但保留当前会话正在写入的日志文件。"""
        cur = self.app.logger.path if hasattr(self.app, 'logger') else None
        # 当前会话日志正被写入，不能删（Windows 下也删不掉）
        targets = [p for p in self._files
                   if os.path.abspath(p) != os.path.abspath(cur or '')]
        if not targets:
            messagebox.showinfo('无需清除', '没有可删除的历史日志文件。')
            return

        if not ui.confirm(
                '确认清除全部',
                '将删除全部 %d 个历史日志文件（不含本次会话日志）。\n\n'
                '此操作不可撤销，是否继续？' % len(targets)):
            return

        removed = 0
        failed = 0
        for path in targets:
            try:
                os.remove(path)
                removed += 1
            except OSError:
                failed += 1
        self.app.log_out('[日志清理] 已清除全部历史日志，共删除 %d 个文件。' % removed)
        if failed:
            self.app.log_out('[警告] 有 %d 个文件删除失败（可能被占用）。' % failed)
        messagebox.showinfo(
            '清除完成',
            '已删除 %d 个历史日志文件。%s'
            % (removed, '（%d 个失败）' % failed if failed else ''))
        self.refresh()
