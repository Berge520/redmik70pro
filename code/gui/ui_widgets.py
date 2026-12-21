# -*- coding: utf-8 -*-
"""界面控件工厂：卡片、按钮、表格、日志框等通用构件。

所有模式模块通过 `import main as ui` 间接使用这些函数；main 负责转发，
调用点无需改动。
"""

import tkinter as tk
from tkinter import ttk, messagebox

from ui_theme import *  # noqa: F401,F403


def panel(parent, title=None):
    """创建一个白色卡片面板。"""
    if title:
        lf = ttk.Labelframe(parent, text=' %s ' % title, padding=12)
        lf.pack(fill='both', expand=True)
        return lf
    fr = tk.Frame(parent, bg=C_PANEL, highlightbackground=C_BORDER,
                  highlightthickness=1)
    fr.pack(fill='both', expand=True)
    return fr


def header(parent, title, subtitle=''):
    """面板标题区：左侧强调竖条 + 标题 + 副标题 + 底部细分割线。"""
    box = tk.Frame(parent, bg=C_PANEL)
    box.pack(fill='x', pady=(0, 12))

    line = tk.Frame(box, bg=C_PANEL)
    line.pack(anchor='w', fill='x')
    tk.Frame(line, bg=C_ACCENT, width=4, height=22).pack(side='left', pady=(1, 0))
    ttk.Label(line, text=title, style='Title.TLabel').pack(side='left', padx=(8, 0))
    if subtitle:
        ttk.Label(box, text=subtitle, style='Muted.TLabel',
                  wraplength=720, justify='left').pack(anchor='w', pady=(4, 0))
    tk.Frame(box, bg=C_BORDER, height=1).pack(fill='x', pady=(10, 0))
    return box


def adapt_note(parent, text='仅适配红米 K70 Pro，其他机型请勿使用该功能。'):
    """机型适配横幅：橙色边框 + 标签，用于标注仅 K70 Pro 可用的功能。"""
    row, body = card(parent, accent=C_WARN, fill=C_CARD, pad=(10, 7))
    row.pack(fill='x', pady=(0, 10))
    tk.Label(body, text='! 机型适配', bg=C_CARD, fg=C_WARN,
             font=FONT_BOLD).pack(side='left')
    tk.Label(body, text=text, bg=C_CARD, fg=C_MUTED, font=FONT_SMALL,
             wraplength=640, justify='left').pack(side='left', padx=(8, 0))
    return row


def button(parent, text, command, accent=False):
    btn = ttk.Button(parent, text=text, command=command,
                     style='Accent.TButton' if accent else 'TButton')
    btn.pack(side='left', padx=(0, 8), pady=4)
    return btn


def section(parent, title, hint=''):
    """分区标题：小色块 + 标题 + 可选说明，用于同一面板内的逻辑分组。"""
    row = tk.Frame(parent, bg=C_PANEL)
    row.pack(fill='x', pady=(10, 6))
    tk.Frame(row, bg=C_ACCENT, width=3, height=14).pack(side='left')
    tk.Label(row, text=title, bg=C_PANEL, fg=C_TEXT,
             font=FONT_BOLD).pack(side='left', padx=(7, 0))
    if hint:
        tk.Label(row, text=hint, bg=C_PANEL, fg=C_MUTED,
                 font=FONT_SMALL).pack(side='left', padx=(8, 0))
    return row


def badge(parent, text, color=C_ACCENT, bg=None):
    """小圆角徽章：用于状态、标签、类型等。返回 Label。"""
    lbl = tk.Label(parent, text=text, fg=color, bg=bg or C_PANEL,
                   font=('Microsoft YaHei UI', 8, 'bold'), padx=7, pady=1,
                   highlightbackground=color, highlightthickness=1)
    return lbl


def card(parent, accent=None, fill=C_PANEL, pad=(12, 10)):
    """圆角感卡片容器：细边框 + 可选左侧强调色条。返回可放置内容的 Frame。"""
    outer = tk.Frame(parent, bg=fill, highlightbackground=C_BORDER,
                     highlightthickness=1)
    if accent:
        tk.Frame(outer, bg=accent, width=3).pack(side='left', fill='y')
    inner = tk.Frame(outer, bg=fill)
    inner.pack(side='left', fill='both', expand=True,
               padx=pad[0], pady=pad[1])
    return outer, inner


def stat(parent, label, value='—', color=C_TEXT, bg=C_CARD):
    """统计小卡：上方说明 + 下方数值。返回可更新数值的 Label。"""
    box = tk.Frame(parent, bg=bg, highlightbackground=C_BORDER,
                   highlightthickness=1)
    tk.Label(box, text=label, bg=bg, fg=C_MUTED,
             font=FONT_SMALL, anchor='w').pack(fill='x', padx=12, pady=(9, 0))
    val = tk.Label(box, text=value, bg=bg, fg=color, font=FONT_BOLD, anchor='w')
    val.pack(fill='x', padx=12, pady=(1, 9))
    return box, val


def collapsible(parent, title, expanded=False, hint=''):
    """创建一个可折叠区域，返回内部容器 Frame。

    - title：折叠标题（点击标题栏切换展开/收起）
    - expanded：初始是否展开，默认折叠
    - hint：标题右侧的浅色说明文字
    - 返回值为内容容器，调用方直接往里面 pack 控件即可。
    """
    head = tk.Frame(parent, bg='#f5f5f7', cursor='hand2',
                    highlightbackground=C_BORDER, highlightthickness=1)
    head.pack(fill='x', pady=(8, 0))

    # 左侧强调色条，增强可点击感知
    bar = tk.Frame(head, bg=C_ACCENT, width=3)
    bar.pack(side='left', fill='y')

    arrow = tk.Label(head, text='▼' if expanded else '▶', bg='#f5f5f7',
                     fg=C_ACCENT, font=('Microsoft YaHei UI', 9))
    arrow.pack(side='left', padx=(10, 4), pady=7)
    lbl = tk.Label(head, text=title, bg='#f5f5f7', fg=C_TEXT,
                   font=FONT_BOLD, anchor='w')
    lbl.pack(side='left', pady=7)
    if hint:
        tk.Label(head, text=hint, bg='#f5f5f7', fg=C_MUTED,
                 font=FONT_SMALL, anchor='w').pack(
            side='left', padx=(8, 0), pady=7)

    hover_widgets = (head, arrow, lbl, bar)

    def _set_head_bg(color):
        for w in (head, arrow, lbl):
            w.configure(bg=color)

    def _on_enter(_e=None):
        _set_head_bg('#ebebf0')

    def _on_leave(_e=None):
        _set_head_bg('#f5f5f7')

    body = tk.Frame(parent, bg=C_PANEL)
    body._collapsed = not expanded

    def toggle(_e=None):
        if body._collapsed:
            # 展开：插回 head 之后，保持控件顺序
            body.pack(fill='x', after=head)
            body._collapsed = False
            arrow.configure(text='▼')
        else:
            body.pack_forget()
            body._collapsed = True
            arrow.configure(text='▶')

    for w in hover_widgets:
        w.bind('<Button-1>', toggle)
        w.bind('<Enter>', _on_enter)
        w.bind('<Leave>', _on_leave)

    if expanded:
        body.pack(fill='x', after=head)
    return body


def widget_alive(widget):
    """控件是否仍存活。

    后台任务结束时用户可能已切换模式，原模式的控件已被 destroy。
    此时访问会抛 TclError: invalid command name，必须先判断存活。
    """
    try:
        return widget is not None and bool(widget.winfo_exists())
    except tk.TclError:
        return False


def require_adb(app, silent=False):
    """需要 ADB 前置检查，返回 True 表示可用。

    recovery / sideload 状态（第三方 Recovery）下 adb 命令仍可用，一并放行。
    """
    st = app.device
    if st.adb or st.adb_recovery:
        return True
    if not silent:
        if st.adb_devices:
            states = '、'.join('%s(%s)' % (sn, s) for sn, s in st.adb_devices)
            messagebox.showwarning(
                '设备未就绪',
                '已检测到设备但尚未就绪：%s\n\n'
                '请在手机上点击「允许 USB 调试」后重试。' % states)
        else:
            messagebox.showwarning('未连接设备',
                                   '未检测到 ADB 设备。\n请连接手机、开启 USB 调试并授权后重试。')
    return False


def confirm(title, message, parent=None):
    """统一的二次确认弹窗；返回 True 表示用户确认。

    各模式大量使用 messagebox.askyesno，集中封装便于统一文案风格
    （如需统一"危险操作"红色图标或默认按钮，只改此处）。
    """
    return bool(messagebox.askyesno(title, message, parent=parent))


def dark_text(parent, mono=True, height=None, hscroll=False):
    """构建深色只读文本预览区（日志 / 备份预览共用）。

    返回 (外框, Text)。外框已含竖向滚动条；hscroll=True 时再附加横向滚动条。
    Text 处于 disabled 状态，写入需先置 normal（见 set_dark_text）。
    """
    box = tk.Frame(parent, bg='#1c1c1e', highlightbackground='#2c2c2e',
                   highlightthickness=1)
    kw = {}
    if height:
        kw['height'] = height
    text = tk.Text(box, bg='#1c1c1e', fg='#e5e5ea',
                   font=FONT_MONO if mono else FONT,
                   bd=0, wrap='none', state='disabled', padx=10, pady=8,
                   selectbackground='#0a84ff', **kw)
    vs = ttk.Scrollbar(box, orient='vertical', command=text.yview)
    text.configure(yscrollcommand=vs.set)
    vs.pack(side='right', fill='y')
    if hscroll:
        hs = ttk.Scrollbar(box, orient='horizontal', command=text.xview)
        text.configure(xscrollcommand=hs.set)
        hs.pack(side='bottom', fill='x')
    text.pack(side='left', fill='both', expand=True)
    return box, text


def set_dark_text(text, content):
    """向 dark_text 创建的只读 Text 写入内容（临时切回 normal 再置回 disabled）。"""
    text.configure(state='normal')
    text.delete('1.0', 'end')
    if content:
        text.insert('end', content)
    text.configure(state='disabled')


def ops(parent, *buttons):
    """构建一排「操作」按钮，返回统一的启用/禁用控制器。

    buttons 为 (按钮, 变体名) 二元组序列；变体名可取 'danger'（危险操作，
    红色样式）、'primary'（主操作，强调样式）、'plain'（默认，普通样式）。
    返回 set_enabled(**flags)：按变体名批量启用，未列出的变体保持禁用。
    例如 ops(bar, (btn_disable, 'danger'), (btn_enable, 'plain'))
    之后调用 ctl.set_enabled(danger=True) 即只亮起危险按钮。
    """
    style_of = {'danger': 'Danger.TButton', 'primary': 'Accent.TButton',
                'plain': 'TButton'}
    made = []
    for btn, variant in buttons:
        btn.configure(style=style_of.get(variant, 'TButton'))
        btn.pack(side='left', padx=(0, 8), pady=4)
        btn.state(['disabled'])
        made.append((variant, btn))

    def set_enabled(**flags):
        for variant, btn in made:
            btn.state(['!disabled'] if flags.get(variant) else ['disabled'])

    return set_enabled


def tree3(parent, columns, headers, widths, height=None, style=None,
          stretch=None, select=None):
    """构建带竖向滚动条的多列 Treeview（表头 + 列宽/对齐 + 滚轮）。

    columns：列 id 序列；headers：表头文字序列（与 columns 等长）；
    widths：(列宽, 最小宽, 对齐) 三元组序列，"对齐" 取 'w'/'center'/'e'；
    stretch：各列是否吸收剩余空间，None 表示除末列外均不拉伸（末列拉伸）；
    select：选中回调，传入后自动绑定 <<TreeviewSelect>>。
    返回 (外框, Treeview)。外框已含竖向滚动条，调用方 pack 外框即可。
    """
    n = len(columns)
    if stretch is None:
        stretch = [i == n - 1 for i in range(n)]
    kw = {}
    if height:
        kw['height'] = height
    if style:
        kw['style'] = style
    box = tk.Frame(parent, bg=C_PANEL)
    tree = ttk.Treeview(box, columns=columns, show='headings', **kw)
    for i, col in enumerate(columns):
        w, minw, anchor = widths[i]
        tree.heading(col, text=headers[i])
        tree.column(col, width=w, minwidth=minw, anchor=anchor,
                    stretch=bool(stretch[i]))
    vs = ttk.Scrollbar(box, orient='vertical', command=tree.yview)
    tree.configure(yscrollcommand=vs.set)
    vs.pack(side='right', fill='y')
    tree.pack(side='left', fill='both', expand=True)
    if select:
        tree.bind('<<TreeviewSelect>>', select)
    return box, tree
