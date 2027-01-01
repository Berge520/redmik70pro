# -*- coding: utf-8 -*-
"""
RootTool 图形界面主窗口
Tkinter 实现，零第三方依赖。左侧模式导航，右侧功能面板，底部实时日志。
"""

import os
import sys
import time
import queue
import tkinter as tk
from tkinter import ttk, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402

# 版本号集中在 core 中定义，避免多处硬编码导致漂移。
APP_TITLE = core.APP_TITLE
APP_GEOMETRY = '1080x720'
APP_MIN = (900, 620)

# 日志控件保留的最大行数：超出后裁剪最旧的行，防止长时间运行内存膨胀。
# 完整日志始终写入 logs/ 下的会话文件，不依赖控件内容。
LOG_MAX_LINES = 5000

# 配色 —— macOS 桌面风格：浅灰窗口底 + 半透明灰侧栏 + 纯白圆角卡片
from ui_theme import *  # noqa: F401,F403
from ui_widgets import *  # noqa: F401,F403

# 侧栏模式定义：(key, 标题, 说明)
MODES = [
    ('status', '1. 设备状态检测', '型号/版本/Root/SELinux/槽位'),
    ('adb', '2. ADB 直连提权', '依赖设备已开启调试'),
    ('fastboot', '3. Fastboot 参数提权', '分步或一键流程'),
    ('selinux', '4. SELinux 模式切换', '宽松 / 强制'),
    ('modules', '5. Root 模块管理', '查看 / 禁用 / 启用 / 卸载模块'),
    ('zygisk', '6. Zygisk 崩溃修复', '应用变砖恢复向导'),
    ('safemode', '7. KernelSU 安全模式自救', '自动 / 手动'),
    ('backup', '8. 模块列表备份恢复', '导出 / 查看'),
    ('log', '9. 查看运行日志', '本次与历史日志'),
    ('xposed', '10. Xposed 模块管理', '查询 / 禁用 / 启用'),
    ('reboot', '11. 重启控制', '软重启 / 完整重启 / 关机'),
    ('links', '12. 相关链接', 'GitHub 项目与依赖'),
]

# 模式 key → 标题：状态栏用。预先算好，避免每次切换模式都重建一遍字典。
MODE_TITLES = {key: title for key, title, _desc in MODES}


class App(tk.Tk):
    def __init__(self):
        # 高分屏适配：必须在创建任何 Tk 窗口前声明 DPI 感知，否则 Windows
        # 会按 96 DPI 渲染再位图拉伸，界面发虚。失败时静默忽略。
        core.enable_dpi_awareness()
        super().__init__()
        self.title(APP_TITLE)
        self.geometry(APP_GEOMETRY)
        self.minsize(*APP_MIN)
        self.configure(bg=C_BG)
        # 接管窗口关闭（右上角 X），确保退出前也走清理流程，
        # 否则直接 destroy 会漏掉 adb server 清理并触发 _MEI 删除警告。
        self.protocol('WM_DELETE_WINDOW', self.on_close)

        self._ui_queue = queue.Queue()
        self._busy = False
        self._closing = False
        self._current_key = None
        self._frames = {}
        self._last_device_sig = None
        self._current_task = None
        # 任务代际号：每次发起任务 / 切换模式都会自增。
        # 后台任务在启动时记下当时的代际，回调（on_done/on_error）执行前
        # 比对代际，只有"仍是当前代"的回调才允许落地。
        # 这样快速点击切换模式或连续触发检测时，早先任务迟到的回调会被
        # 安全丢弃，不会去写已经销毁的控件、也不会错误复位 _busy。
        self._generation = 0
        # 设备刷新代际号：独立于任务代际。
        # 设备检测是后台异步的，且启动时会先刷新再渲染模式。若与任务共用
        # 同一代际，紧随其后的 show_mode 会把它作废，导致"启动检测不到、
        # 必须手动点刷新"。故设备刷新单独计数，只被"更晚的设备刷新"取代，
        # 不被模式切换影响。
        self._dev_generation = 0
        # 是否有设备扫描正在进行中。用于区分"扫描未完成"与"确实无设备"，
        # 避免启动阶段误报"未检测到设备"。
        self._dev_scanning = False
        # 各模式的检测结果缓存，切换模式回来时可秒开
        self.mode_cache = {}

        self.logger = core.Logger(sink=self._queue_log)
        self.runner = core.Runner(logger=self.logger, emit=self._queue_out)
        self.device = core.DeviceState()

        self._build_style()
        self._build_layout()
        self._pump_queue()

        # 应用窗口图标（打包后为内嵌 ico，源码运行时现场渲染）
        try:
            import branding
            branding.apply_window_icon(self)
        except Exception:
            pass

        self.logger.write('===== 图形界面启动 =====')
        self.logger.write('工具目录：%s' % core.ROOT_DIR)
        # 自检失败会弹模态框：等主窗口画出来再弹，否则弹窗可能落在尚未渲染的
        # 窗口后面，用户只会看到"程序启动了但没反应"。
        self.after(300, self._run_preflight)
        self.set_status('正在检测设备...')
        # 先发起首次设备扫描，再渲染模式骨架。
        # show_mode 会立即回调当前模式的 on_device_change，此时 device 仍为空；
        # 若扫描尚未开始（_dev_scanning 为 False），状态页会把"还没扫完"误判成
        # "未检测到设备"，提示用户去点刷新。先置扫描标记即可避免这条假告警；
        # 扫描完成后由 _apply_devices 统一再触发一次 on_device_change。
        # 恢复上次的窗口尺寸与模式；损坏或缺失时回落默认值。
        state = core.load_ui_state()
        # 位置/尺寸先校验：换显示器或改分辨率后，上次保存的几何可能落在
        # 屏幕外，直接恢复会出现"程序已启动、但看不到窗口"的假死现象。
        geometry = core.sanitize_geometry(state.get('geometry'),
                                          self.winfo_screenwidth(),
                                          self.winfo_screenheight())
        if geometry:
            try:
                self.geometry(geometry)
            except tk.TclError:
                pass
        keys = [key for key, _title, _desc in MODES]
        start = state.get('mode')
        # Fastboot 去向判定超时可调（模式 11 里修改），非法值回落默认。
        self.fastboot_timeout = core.clamp_fastboot_timeout(
            state.get('fastboot_timeout'))
        self.refresh_devices(initial=True)
        self.show_mode(start if start in keys else MODES[0][0])
        self.after(AUTO_REFRESH_MS, self._auto_refresh)

    def _run_preflight(self):
        """启动自检：缺少 adb/fastboot/ksud 时明确告知，而不是静默失败。"""
        if self._closing:
            # 已被延迟调度：用户在 300ms 内关掉窗口时不再弹任何东西。
            return
        ok, problems = core.preflight()
        if ok:
            self.logger.write('自检通过：adb / fastboot / ksud 均已就绪。')
            return
        for p in problems:
            self.logger.write('[警告] ' + p)
        messagebox.showwarning(
            '环境自检未通过',
            '检测到以下问题，部分功能将不可用：\n\n· ' + '\n· '.join(problems) +
            '\n\n请把缺失文件放入工具目录：\n%s' % core.ROOT_DIR)

    # -----------------------------------------------------------
    #  样式
    # -----------------------------------------------------------
    def _build_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass
        st.configure('TFrame', background=C_BG)
        st.configure('Panel.TFrame', background=C_PANEL)
        st.configure('TLabel', background=C_BG, foreground=C_TEXT, font=FONT)
        st.configure('Panel.TLabel', background=C_PANEL, foreground=C_TEXT, font=FONT)
        st.configure('Title.TLabel', background=C_PANEL, foreground=C_TEXT, font=FONT_TITLE)
        st.configure('Muted.TLabel', background=C_PANEL, foreground=C_MUTED, font=FONT)

        # ── 普通按钮：白底细描边、圆润，hover 泛蓝 ──
        st.configure('TButton', font=FONT, padding=(14, 7), relief='flat',
                     background='#ffffff', foreground=C_TEXT,
                     bordercolor=C_BORDER, focuscolor='#ffffff',
                     lightcolor='#ffffff', darkcolor='#ffffff')
        st.map('TButton',
               background=[('disabled', '#f5f5f7'), ('pressed', '#e8e8ed'),
                           ('active', '#f0f0f5')],
               foreground=[('disabled', '#b0b0b5')],
               bordercolor=[('active', C_ACCENT)])
        # ── 强调按钮：系统蓝底 + 白字 ──
        st.configure('Accent.TButton', font=FONT_BOLD, padding=(14, 8), relief='flat',
                     background=C_ACCENT, foreground='#ffffff',
                     bordercolor=C_ACCENT, focuscolor=C_ACCENT,
                     lightcolor=C_ACCENT, darkcolor=C_ACCENT)
        st.map('Accent.TButton',
               background=[('disabled', '#b3d1ff'), ('pressed', C_ACCENT_DARK),
                           ('active', C_ACCENT_DARK)],
               foreground=[('disabled', '#f0f6ff')])
        # ── 危险按钮：红色底 + 白字（卸载 / 清除等不可撤销操作） ──
        st.configure('Danger.TButton', font=FONT_BOLD, padding=(14, 8), relief='flat',
                     background=C_ERR, foreground='#ffffff',
                     bordercolor=C_ERR, focuscolor=C_ERR,
                     lightcolor=C_ERR, darkcolor=C_ERR)
        st.map('Danger.TButton',
               background=[('disabled', '#f5c2c2'), ('pressed', '#c62828'),
                           ('active', '#c62828')],
               foreground=[('disabled', '#fff5f5')])

        st.configure('TCheckbutton', background=C_PANEL, font=FONT,
                     focuscolor=C_PANEL)

        # ── 分组框 ──
        st.configure('TLabelframe', background=C_PANEL, bordercolor=C_BORDER,
                     relief='solid', borderwidth=1)
        st.configure('TLabelframe.Label', background=C_PANEL, foreground=C_TEXT,
                     font=FONT_BOLD)

        # ── 表格 ──
        st.configure('Treeview', font=FONT, rowheight=28, relief='flat',
                     background='#ffffff', fieldbackground='#ffffff',
                     bordercolor=C_BORDER, borderwidth=0)
        st.configure('Treeview.Heading', font=FONT_BOLD, relief='flat',
                     background='#f5f5f7', foreground=C_TEXT, padding=(6, 6))
        st.map('Treeview.Heading', background=[('active', '#ebebf0')])
        st.map('Treeview', background=[('selected', C_ACCENT)],
               foreground=[('selected', '#ffffff')])

        # ── 滚动条：细瘦扁平，去掉 clam 的立体槽 ──
        for orient in ('Vertical', 'Horizontal'):
            st.configure('%s.TScrollbar' % orient, background='#c7c7cc',
                         troughcolor=C_BG, bordercolor=C_BG, arrowcolor='#8e8e93',
                         relief='flat', borderwidth=0, width=10)
            st.map('%s.TScrollbar' % orient,
                   background=[('active', C_ACCENT), ('pressed', C_ACCENT)])
        st.configure('Log.Vertical.TScrollbar', background='#48484a',
                     troughcolor='#1c1c1e', bordercolor='#1c1c1e',
                     arrowcolor='#8e8e93', relief='flat', borderwidth=0, width=10)
        st.configure('Log.Horizontal.TScrollbar', background='#48484a',
                     troughcolor='#1c1c1e', bordercolor='#1c1c1e',
                     arrowcolor='#8e8e93', relief='flat', borderwidth=0)

    # -----------------------------------------------------------
    #  整体布局
    # -----------------------------------------------------------
    def _build_layout(self):
        # 顶部状态栏
        self._build_header()

        body = tk.Frame(self, bg=C_BG)
        body.pack(fill='both', expand=True)

        # 左侧导航
        side = tk.Frame(body, bg=C_SIDE, width=228)
        side.pack(side='left', fill='y')
        side.pack_propagate(False)
        self._build_sidebar(side)

        # 侧栏与内容区之间的分隔线
        tk.Frame(body, bg=C_BORDER, width=1).pack(side='left', fill='y')

        # 右侧内容区（与侧栏留出内边距，形成卡片感）
        right = tk.Frame(body, bg=C_BG)
        right.pack(side='left', fill='both', expand=True, padx=(12, 12),
                   pady=(10, 0))

        # 内容区：放进可纵向滚动的画布，避免高内容（如 Zygisk/Xposed/模块列表）
        # 超出窗口高度时被裁掉、导致表格只露出表头却看不到数据。
        self._build_content_area(right)

        # 底部日志
        self._build_logpanel(right)

    def _build_content_area(self, parent):
        """构造可纵向滚动的模式内容容器，暴露为 self.content。"""
        holder = tk.Frame(parent, bg=C_BG)
        holder.pack(fill='both', expand=True)

        canvas = tk.Canvas(holder, bg=C_BG, highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(holder, orient='vertical', command=canvas.yview,
                            style='Log.Vertical.TScrollbar')
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)

        self.content = tk.Frame(canvas, bg=C_BG)
        self._content_window = canvas.create_window(
            (0, 0), window=self.content, anchor='nw')
        self._content_canvas = canvas

        # 内容尺寸变化时同步滚动范围
        def _on_content_config(_e):
            canvas.configure(scrollregion=canvas.bbox('all'))

        def _on_canvas_config(e):
            # 让内容宽度始终等于画布宽度（横向不滚动，只纵向滚动）
            canvas.itemconfigure(self._content_window, width=e.width)

        self.content.bind('<Configure>', _on_content_config)
        canvas.bind('<Configure>', _on_canvas_config)

        # 鼠标滚轮：指针在内容区上时滚动；表格/日志等自带滚动条的控件不接管。
        canvas.bind_all('<MouseWheel>', lambda e: self._wheel_if_inside(e, canvas))
        canvas.bind_all('<Button-4>', lambda e: self._wheel_if_inside(e, canvas, True))
        canvas.bind_all('<Button-5>', lambda e: self._wheel_if_inside(e, canvas, True))

    def _wheel_if_inside(self, event, canvas, linux=False):
        """仅当鼠标位于内容区上方时滚动，避免影响日志区/表格自身滚动。"""
        try:
            w = self.winfo_containing(event.x_root, event.y_root)
        except Exception:
            return
        # 指针在表格/日志等自带滚动条的控件上时不接管
        while w is not None:
            if w is canvas:
                if linux:
                    canvas.yview_scroll(-1 if event.num == 4 else 1, 'units')
                else:
                    canvas.yview_scroll(int(-event.delta / 120), 'units')
                return
            if w in (self.log_text,):
                return
            if w.winfo_class() in ('Treeview', 'Text'):
                return
            w = w.master

    def _build_header(self):
        head = tk.Frame(self, bg=C_SIDE, height=56)
        head.pack(fill='x')
        head.pack_propagate(False)

        # 左侧标题组：整体垂直居中，避免与标题栏贴太近
        left = tk.Frame(head, bg=C_SIDE)
        left.pack(side='left', padx=(18, 0))
        tk.Label(left, text='RootTool', bg=C_SIDE, fg=C_TEXT,
                 font=('Microsoft YaHei UI', 15, 'bold')).pack(side='left')
        tk.Label(left, text=core.APP_NAME + ' ' + core.APP_VERSION,
                 bg=C_SIDE, fg=C_MUTED,
                 font=('Microsoft YaHei UI', 9)).pack(side='left', padx=(8, 0),
                                                       pady=(4, 0))

        # 设备状态指示（胶囊样式，浅底细描边）
        def _pill(text, fg, on_click=None):
            f = tk.Frame(head, bg='#f2f2f5', highlightbackground=C_BORDER,
                         highlightthickness=1)
            f.pack(side='right', padx=(8, 0), pady=(6, 0))
            l = tk.Label(f, text=text, bg='#f2f2f5', fg=fg,
                         font=('Microsoft YaHei UI', 9), padx=10, pady=4)
            l.pack()
            if on_click is not None:
                # 可点击胶囊：手型光标 + 悬停高亮 + 点击回调
                l.configure(cursor='hand2')

                def _enter(_e):
                    l.configure(bg='#e6e6eb')
                    f.configure(bg='#e6e6eb')

                def _leave(_e):
                    l.configure(bg='#f2f2f5')
                    f.configure(bg='#f2f2f5')

                l.bind('<Enter>', _enter)
                l.bind('<Leave>', _leave)
                l.bind('<Button-1>', lambda _e: on_click())
            return l, f

        self.lbl_adb, _ = _pill('● ADB 未连接', C_MUTED)
        self.lbl_fb, _ = _pill('● Fastboot 未连接', C_MUTED)
        # 权限指示灯：显示 Windows 侧是否以管理员运行。
        # 措辞避免与"手机 Root"混淆，未提权时点击可直接触发 UAC 提权重启。
        self._admin_ok = core.is_admin()
        self.lbl_admin, self._admin_pill = _pill(
            '● 管理员权限' if self._admin_ok else '● 未提权（点击提权）',
            C_OK if self._admin_ok else C_WARN,
            on_click=None if self._admin_ok else self.elevate)

        btn = tk.Button(head, text='刷新设备', command=self.refresh_devices,
                        bg=C_ACCENT, fg='#ffffff', activebackground=C_ACCENT_DARK,
                        activeforeground='#ffffff', bd=0, font=FONT_BOLD,
                        padx=16, pady=6, cursor='hand2', relief='flat')
        btn.pack(side='right', padx=(12, 18), pady=(5, 0))
        btn.bind('<Enter>', lambda e: btn.configure(bg=C_ACCENT_DARK))
        btn.bind('<Leave>', lambda e: btn.configure(bg=C_ACCENT))

        # 底部分隔线，把顶栏与内容区分开
        tk.Frame(head, bg=C_BORDER, height=1).place(x=0, rely=1.0,
                                                    y=-1, relwidth=1)

    def _build_sidebar(self, parent):
        # 品牌区：与应用图标同源的圆角方块 + 名称
        brand = tk.Frame(parent, bg=C_SIDE)
        brand.pack(fill='x', padx=16, pady=(16, 6))
        logo = tk.Frame(brand, bg=C_ACCENT, width=34, height=34)
        logo.pack(side='left')
        logo.pack_propagate(False)
        tk.Label(logo, text='R', bg=C_ACCENT, fg='#ffffff',
                 font=('Segoe UI', 16, 'bold')).pack(expand=True)
        box = tk.Frame(brand, bg=C_SIDE)
        box.pack(side='left', padx=(10, 0))
        tk.Label(box, text='临时 Root 工具', bg=C_SIDE, fg=C_TEXT,
                 font=FONT_BOLD).pack(anchor='w')
        tk.Label(box, text=core.APP_VERSION + ' · manet', bg=C_SIDE, fg=C_MUTED,
                 font=('Microsoft YaHei UI', 8)).pack(anchor='w')

        tk.Frame(parent, bg=C_BORDER, height=1).pack(fill='x', padx=0, pady=(6, 0))
        tk.Label(parent, text='功能模式', bg=C_SIDE, fg=C_MUTED,
                 font=('Microsoft YaHei UI', 9)).pack(anchor='w', padx=16,
                                                      pady=(12, 8))

        self._nav_buttons = {}
        for key, title, _desc in MODES:
            row = tk.Frame(parent, bg=C_SIDE, cursor='hand2')
            row.pack(fill='x', padx=8, pady=1)

            # 左侧选中指示条
            bar = tk.Frame(row, bg=C_SIDE, width=3)
            bar.pack(side='left', fill='y')

            # 序号徽章（1~12），独立于标题，便于对齐
            num, _, rest = title.partition('. ')
            badge = tk.Label(row, text=num, bg='#dcdce1', fg=C_MUTED,
                             font=('Microsoft YaHei UI', 8), width=3, pady=2)
            badge.pack(side='left', padx=(10, 8), pady=7)

            lbl = tk.Label(row, text=rest, bg=C_SIDE, fg=C_TEXT,
                           font=FONT, anchor='w')
            lbl.pack(side='left', fill='x', expand=True, pady=7)

            widgets = (row, lbl, bar, badge)
            for w in widgets:
                w.bind('<Button-1>', lambda e, k=key: self.show_mode(k))
            for w in (row, lbl, badge):
                w.bind('<Enter>', lambda e, r=row, l=lbl, b=badge:
                       self._nav_hover(r, l, b, True))
                w.bind('<Leave>', lambda e, r=row, l=lbl, b=badge:
                       self._nav_hover(r, l, b, False))
            self._nav_buttons[key] = {'row': row, 'lbl': lbl, 'bar': bar,
                                      'badge': badge}

        # 底部弹性空白，把「退出」顶到侧栏最下方
        tk.Frame(parent, bg=C_SIDE).pack(fill='both', expand=True)

        tk.Frame(parent, bg=C_BORDER, height=1).pack(fill='x')
        quit_row = tk.Frame(parent, bg=C_SIDE, cursor='hand2')
        quit_row.pack(fill='x')
        tk.Frame(quit_row, bg=C_SIDE, width=3).pack(side='left', fill='y')
        quit_lbl = tk.Label(quit_row, text='⏻  退出', bg=C_SIDE, fg=C_TEXT,
                            font=FONT, anchor='w', padx=13, pady=10)
        quit_lbl.pack(side='left', fill='x', expand=True)
        quit_lbl.bind('<Button-1>', lambda e: self.on_close())
        quit_row.bind('<Button-1>', lambda e: self.on_close())
        quit_lbl.bind('<Enter>', lambda e: (quit_row.configure(bg=C_SIDE_HOVER),
                                            quit_lbl.configure(bg=C_SIDE_HOVER,
                                                               fg=C_ERR)))
        quit_lbl.bind('<Leave>', lambda e: (quit_row.configure(bg=C_SIDE),
                                            quit_lbl.configure(bg=C_SIDE,
                                                               fg=C_TEXT)))

    def _nav_hover(self, row, lbl, badge, entering):
        # 选中项由 _highlight_nav 接管，不做 hover 覆盖
        if row.cget('bg') == C_SIDE_ACTIVE:
            return
        color = C_SIDE_HOVER if entering else C_SIDE
        row.configure(bg=color)
        lbl.configure(bg=color)
        badge.configure(bg='#d0d0d6' if entering else '#dcdce1')

    def _highlight_nav(self, key):
        """高亮当前模式：系统蓝背景 + 白字（macOS 侧栏选中）。"""
        for k, w in self._nav_buttons.items():
            active = (k == key)
            bg = C_SIDE_ACTIVE if active else C_SIDE
            fg = '#ffffff' if active else C_TEXT
            w['row'].configure(bg=bg)
            w['lbl'].configure(bg=bg, fg=fg)
            w['bar'].configure(bg=bg)
            w['badge'].configure(
                bg='#ffffff' if active else '#dcdce1',
                fg=C_ACCENT if active else C_MUTED)

    def _build_logpanel(self, parent):
        # 固定高度的日志面板：不参与纵向伸缩，避免内容区（expand=True）
        # 把日志区挤到只剩标题栏，导致「无法看见日志」。
        wrap = tk.Frame(parent, bg=C_BG, height=210)
        wrap.pack(fill='x', side='bottom', expand=False, pady=(0, 0))
        wrap.pack_propagate(False)

        # 与内容区之间的分隔线
        tk.Frame(wrap, bg=C_BORDER, height=1).pack(fill='x', pady=(6, 8))

        bar = tk.Frame(wrap, bg=C_BG)
        bar.pack(fill='x')
        tk.Label(bar, text='●', bg=C_BG, fg=C_ACCENT, font=FONT).pack(side='left')
        tk.Label(bar, text='实时日志', bg=C_BG, fg=C_TEXT,
                 font=FONT_BOLD).pack(side='left', padx=(4, 0))
        self.lbl_busy = tk.Label(bar, text='', bg=C_BG, fg=C_ACCENT, font=FONT_BOLD)
        self.lbl_busy.pack(side='left', padx=(10, 0))
        self.btn_cancel = ttk.Button(bar, text='取消', command=self.cancel_task)
        self.btn_cancel.pack(side='left', padx=(10, 0))
        self.btn_cancel.state(['disabled'])
        self.lbl_status = tk.Label(bar, text='就绪', bg=C_BG, fg=C_MUTED, font=FONT)
        self.lbl_status.pack(side='left', padx=8)
        tk.Button(bar, text='清空日志', command=self.clear_log, bd=0, font=FONT,
                  bg=C_BG, fg=C_ACCENT, activebackground=C_BG,
                  activeforeground=C_ACCENT_DARK,
                  cursor='hand2').pack(side='right')
        tk.Button(bar, text='打开日志目录', command=self.open_log_dir, bd=0, font=FONT,
                  bg=C_BG, fg=C_ACCENT, activebackground=C_BG,
                  activeforeground=C_ACCENT_DARK,
                  cursor='hand2').pack(side='right', padx=8)

        # 日志区：macOS 终端风深灰底 + 圆角描边。
        # 填满 wrap 的剩余空间（wrap 已固定高度，此处不再用固定高度）。
        box = tk.Frame(wrap, bg='#1c1c1e',
                       highlightbackground='#2c2c2e', highlightthickness=1)
        box.pack(fill='both', expand=True, pady=(0, 6))
        self.log_text = tk.Text(box, bg='#1c1c1e', fg='#e5e5ea', insertbackground='#e5e5ea',
                                font=FONT_MONO, bd=0, wrap='none', state='disabled',
                                padx=10, pady=8, selectbackground='#0a84ff')
        vs = ttk.Scrollbar(box, orient='vertical', command=self.log_text.yview,
                           style='Log.Vertical.TScrollbar')
        hs = ttk.Scrollbar(box, orient='horizontal', command=self.log_text.xview,
                           style='Log.Horizontal.TScrollbar')
        self.log_text.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side='right', fill='y')
        hs.pack(side='bottom', fill='x')
        self.log_text.pack(side='left', fill='both', expand=True)

        self.log_text.tag_configure('err', foreground='#ff6961')
        self.log_text.tag_configure('ok', foreground='#5dd879')
        self.log_text.tag_configure('warn', foreground='#ffd60a')
        self.log_text.tag_configure('info', foreground='#64b5ff')

    # -----------------------------------------------------------
    #  日志与状态（线程安全）
    # -----------------------------------------------------------
    def _queue_log(self, line):
        self._ui_queue.put(('log', line))

    def _queue_out(self, line):
        self._ui_queue.put(('out', line))

    def _pump_queue(self):
        # 日志按批次写入：一次 insert 完成整批，避免逐行触发 Tk 重排 + see()。
        pending = []
        # 每轮最多处理若干条，避免后台刷出上千行时长时间占住主线程
        # （剩余条目留到下一轮，顺序不变）。
        budget = 500
        try:
            while budget > 0:
                budget -= 1
                kind, payload = self._ui_queue.get_nowait()
                if kind == 'log':
                    pending.append((payload, 'info'))
                elif kind == 'out':
                    pending.append((payload, self._classify(payload)))
                elif kind == 'status':
                    self.lbl_status.configure(text=payload)
                elif kind == 'busy':
                    on, text = payload
                    self.lbl_busy.configure(text=text if on else '')
                elif kind == 'devices':
                    # 先落地已排队的日志，保证"先日志后弹窗"的阅读顺序。
                    self._append_logs(pending)
                    pending = []
                    try:
                        self._apply_devices(payload)
                    except Exception as exc:  # noqa: BLE001 - 单个模式处理失败不应阻断队列
                        pending.append(('设备状态更新失败：%s' % exc, 'err'))
                elif kind == 'call':
                    # 后台线程请求在主线程执行 UI 操作（Tk 非线程安全）
                    self._append_logs(pending)
                    pending = []
                    try:
                        payload()
                    except Exception as exc:  # noqa: BLE001 - 单个回调失败不应中断轮询
                        pending.append(('界面更新失败：%s' % exc, 'err'))
        except queue.Empty:
            pass
        self._append_logs(pending)
        self.after(80, self._pump_queue)

    @staticmethod
    def _classify(line):
        low = line.lower()
        # 先判断成功/提示，再判断错误：避免输出里偶然出现 "error"
        # 字样（如路径、模块名）被误标为红色错误。
        if '[成功]' in line or '[√]' in line:
            return 'ok'
        if '[警告]' in line or '[!]' in line or '[提示]' in line or '[已取消]' in line:
            return 'warn'
        if ('[错误]' in line or '[失败]' in line or '[超时]' in line
                or 'error:' in low or 'failed' in low):
            return 'err'
        return 'plain'

    def _append_logs(self, entries):
        """批量追加日志行。

        - 一次 insert 写完一批，长任务（adb push / 一键流程）下不再逐行
          触发 Tk 重排，界面明显更顺滑；
        - 只有用户本来就停在底部时才自动滚到底，向上翻看历史日志不会
          被新日志强行拽回末尾；
        - 超过 LOG_MAX_LINES 时裁掉最旧的行，避免长时间运行把内存撑大
          （磁盘上的完整日志不受影响，可在模式 9 查看）。
        """
        if not entries:
            return
        at_bottom = self.log_text.yview()[1] >= 0.999
        self.log_text.configure(state='normal')
        for text, tag in entries:
            self.log_text.insert('end', text + '\n', tag)
        self._trim_log()
        if at_bottom:
            self.log_text.see('end')
        self.log_text.configure(state='disabled')

    def _trim_log(self):
        """把日志控件裁剪到 LOG_MAX_LINES 行以内。"""
        # 注意：Text 末尾总有一个空行，'end-1c' 落在它上面（内容 N 行时行号为
        # N+1），因此行数要减 1，否则会少算一行、且把空行当成最后一行。
        total = int(self.log_text.index('end-1c').split('.')[0]) - 1
        if total <= LOG_MAX_LINES:
            return
        self.log_text.delete('1.0', '%d.0' % (total - LOG_MAX_LINES + 1))

    def clear_log(self):
        self.log_text.configure(state='normal')
        self.log_text.delete('1.0', 'end')
        self.log_text.configure(state='disabled')

    def set_status(self, text):
        self._ui_queue.put(('status', text))

    def set_busy_indicator(self, on, text='⏳ 执行中'):
        """在日志标题旁显示/隐藏忙碌标记，让用户明确知道任务在跑。"""
        self._ui_queue.put(('busy', (on, text)))

    def log(self, text, tag=None):
        self._queue_log(text)

    def log_out(self, text):
        self._queue_out(text)

    def ui_call(self, fn):
        """从后台线程安全地更新界面。

        Tkinter 只能在主线程操作控件，后台线程直接调用 tree.insert()
        等会抛 RuntimeError 且被静默吞掉，表现为界面空白。
        """
        self._ui_queue.put(('call', fn))

    def open_log_dir(self):
        try:
            os.startfile(core.LOG_DIR)
        except Exception:
            messagebox.showinfo('日志目录', core.LOG_DIR)

    # -----------------------------------------------------------
    #  设备状态
    # -----------------------------------------------------------
    def refresh_devices(self, initial=False, on_done=None):
        # 设备检测使用独立的设备代际：只被"更晚的设备刷新"取代，
        # 不会被 show_mode 的模式切换作废（否则启动时会把自己的首次
        # 检测结果丢掉，表现为"必须手动点刷新才检测得到"）。
        self._dev_generation += 1
        gen = self._dev_generation
        self._dev_scanning = True

        def job(_ctl):
            # 先确保 adb server 已启动：server 未运行时 adb devices 首次
            # 自动拉起需数秒，且偶发因旧进程/端口占用失败，会表现为
            # "手机已连接却检测不到"。显式 start-server 可消除这类漏检。
            core.start_adb_server(self.runner)
            return core.detect_devices(self.runner)

        def done(st):
            # 设备代际过期：已有更新的刷新发起，丢弃本次结果。
            if gen != self._dev_generation:
                return
            self._dev_scanning = False
            self.device = st
            self._ui_queue.put(('devices', st))
            if not initial:
                self.set_status('设备状态已刷新：%s' % st.describe())
            # on_done 由后台线程回调，需调度回主线程再执行。
            if on_done is not None:
                self._ui_queue.put(('call', lambda: on_done(st)))

        def fail(exc):
            # 检测线程异常时也必须复位扫描标记，否则状态页会一直停留在
            # 「正在检测设备，请稍候…」，且后续自动检测全部被跳过。
            self._dev_scanning = False
            self._ui_queue.put(('log', '[设备检测] 出错：%s' % exc))

        if not initial:
            self.set_status('正在检测设备...')
        core.Task(job, on_done=done, on_error=fail).start()

    def _auto_refresh(self):
        """空闲时周期性刷新设备，支持"先开程序、后插手机"。

        任务执行期间（_busy）跳过，避免与 adb push / fastboot 流程抢占；
        已有扫描在跑时也跳过，防止慢速 adb 下线程堆积。
        """
        if self._closing:
            return
        if not self._busy and not self._dev_scanning:
            self.refresh_devices(initial=True)
        self.after(AUTO_REFRESH_MS, self._auto_refresh)

    def _apply_devices(self, st):
        # 绑定目标序列号：同一台手机同时开 USB 与无线调试时，adb 会列出两条
        # transport，所有设备级命令必须带 -s，否则报 more than one device。
        # 多台真机（pick 返回 ''）时置 None，由各操作自己的前置检查提示用户。
        if st.adb_usable:
            self.runner.serial = core.pick_adb_serial(st) or None
        elif st.fastboot and st.fastboot_devices:
            self.runner.serial = st.fastboot_devices[0]
        else:
            self.runner.serial = None
        # recovery / sideload 状态（第三方 Recovery）下 adb 仍可用，
        # 指示灯用不同文案与配色区分，避免用户误以为"未连接"。
        if st.adb and core.adb_multi(st):
            # 多台真机无法自动去重：serial 已置 None，其他模式操作会报
            # more than one device，这里用橙色指示灯明确提示。
            self.lbl_adb.configure(text='● ADB 已连接（多台设备）', fg=C_WARN)
        elif st.adb:
            self.lbl_adb.configure(text='● ADB 已连接', fg=C_OK)
        elif st.adb_recovery:
            self.lbl_adb.configure(text='● ADB 已连接（Recovery）', fg=C_WARN)
        else:
            self.lbl_adb.configure(text='● ADB 未连接', fg=C_MUTED)
        self.lbl_fb.configure(
            text='● Fastboot 已连接' if st.fastboot else '● Fastboot 未连接',
            fg=C_OK if st.fastboot else C_MUTED)

        # 仅在连接状态真正变化时通知各模式。
        # 否则每次刷新都会触发一轮自动加载，导致任务被"已有任务在执行"挡掉。
        # 签名带上序列号：换机或授权状态变化同样算变化，必须作废旧缓存，
        # 否则状态页 / 模块页会继续显示上一台设备的数据。
        sig = (tuple(st.adb_devices), tuple(st.fastboot_devices))
        if sig == self._last_device_sig:
            return
        self._last_device_sig = sig
        # 连接状态变化后，之前的检测结果可能已失效
        self.mode_cache.clear()
        # 多台真机只在状态变化时提示一次，避免每 5 秒刷新都刷屏。
        if st.adb and core.adb_multi(st):
            self.log_out('[提示] 检测到多台 ADB 设备：%s；请断开多余设备（或关闭无线调试）后再操作。'
                         % '、'.join('%s(%s)' % (sn, s) for sn, s in st.adb_devices))

        frame = self._frames.get(self._current_key)
        if frame is not None and hasattr(frame, 'on_device_change'):
            # frame 可能已被 show_mode 销毁，先确认存活再回调
            if widget_alive(frame):
                frame.on_device_change(st)

    # -----------------------------------------------------------
    #  模式切换
    # -----------------------------------------------------------
    def show_mode(self, key):
        if self._current_key == key and key in self._frames:
            return

        # 切换模式即作废上一代：旧模式挂起的后台回调（on_done/on_error）
        # 会因代际不符被丢弃，不会去写已 destroy 的控件，也不会误复位 _busy。
        self._generation += 1
        # 主动取消仍在跑的旧任务，尽早终止其 adb 子进程，避免切换后
        # 后台残留任务继续占用设备、与新模式的检测争抢资源。
        if self._current_task is not None:
            try:
                self._current_task.cancel()
            except Exception:
                pass
            self.runner.cancel_current()
        self._busy = False
        self.set_busy_indicator(False)
        self._set_cancel_state(False)
        self._current_task = None

        self._highlight_nav(key)

        # 销毁当前内容区，并从缓存中剔除已销毁的 frame。
        # 否则再次进入同一模式时会拿到已 destroy 的控件，pack 时报
        # "bad window path name"。
        for f in self.content.winfo_children():
            f.destroy()
        self._frames.clear()

        self._current_key = key
        frame = self._create_frame(key)
        self._frames[key] = frame
        frame.pack(fill='both', expand=True)
        # 切换模式后自动加载：此前已作废旧任务，这里可安全触发。
        if hasattr(frame, 'on_device_change'):
            frame.on_device_change(self.device)
        self.set_status('当前模式：%s' % MODE_TITLES[key])

    def _create_frame(self, key):
        import mode_status
        import mode_adb
        import mode_fastboot
        import mode_selinux
        import mode_modules
        import mode_zygisk
        import mode_safemode
        import mode_backup
        import mode_logs
        import mode_xposed
        import mode_reboot
        import mode_links

        mapping = {
            'status': mode_status.StatusFrame,
            'adb': mode_adb.AdbFrame,
            'fastboot': mode_fastboot.FastbootFrame,
            'selinux': mode_selinux.SelinuxFrame,
            'modules': mode_modules.ModulesFrame,
            'zygisk': mode_zygisk.ZygiskFrame,
            'safemode': mode_safemode.SafeModeFrame,
            'backup': mode_backup.BackupFrame,
            'log': mode_logs.LogFrame,
            'xposed': mode_xposed.XposedFrame,
            'reboot': mode_reboot.RebootFrame,
            'links': mode_links.LinksFrame,
        }
        return mapping[key](self.content, self)

    # -----------------------------------------------------------
    #  任务执行封装
    # -----------------------------------------------------------
    def run_task(self, fn, on_done=None, busy_text='正在执行...', done_text='完成',
                 on_error=None):
        """在后台执行 fn(ctl)，期间禁用模式切换。

        on_done / on_error 会被调度回主线程执行，因此回调里可以安全
        操作 Tk 控件（Tk 非线程安全，后台线程直接改控件会静默失败）。

        注意：任务结束时用户可能已切换到别的模式，原模式的控件已被
        destroy。回调实现需自行确认控件存活（参考各模式的 _alive()）。

        返回是否已受理：已有任务在执行时返回 False（并弹窗提示），此时
        on_done / on_error 都不会被调用——调用方若要在此之前禁用按钮，
        必须以本返回值为准，否则按钮会永远停在禁用状态。
        """
        if self._busy:
            messagebox.showwarning('请稍候', '已有任务正在执行，请等待完成。')
            return False

        # 记录本任务的代际：切换模式或再次发起任务会自增代际，
        # 使本任务迟到的回调失效。
        self._generation += 1
        gen = self._generation

        self._busy = True
        # 计时基准随任务走：与 refresh_devices 等并发任务互不干扰，
        # 耗时显示始终对应本次任务。
        started = time.time()
        self.set_status(busy_text)
        self.set_busy_indicator(True)
        self._set_cancel_state(True)

        def done(result):
            def apply():
                # 代际已过期：说明用户已切换模式或发起了新任务，
                # 本次回调属于"迟到的旧任务"，直接丢弃，不碰 UI、不复位 _busy。
                if gen != self._generation:
                    return
                self._busy = False
                # 任务结束后立刻解除全局取消判据：否则被取消过的任务会把
                # cancel_check 永久留在 True，之后所有轮询（refresh_devices、
                # SDK 读取等）的 adb 命令都会被误杀，表现为"设备突然检测不到"。
                self._current_task = None
                self.runner.cancel_check = None
                self.set_busy_indicator(False)
                self._set_cancel_state(False)
                self.set_status('%s（耗时 %.1f 秒）'
                                % (done_text, time.time() - started))
                if on_done:
                    on_done(result)
            self._ui_queue.put(('call', apply))

        def err(exc):
            def apply():
                if gen != self._generation:
                    return
                self._busy = False
                self._current_task = None
                self.runner.cancel_check = None
                self.set_busy_indicator(False)
                self._set_cancel_state(False)
                self.set_status('执行出错')
                self.log('执行出错：%s' % exc)
                # 供调用方恢复被禁用的入口（如一键流程按钮），必须在弹窗前
                # 执行，避免用户关掉弹窗后仍看到入口处于不可用状态。
                if on_error is not None:
                    on_error(exc)
                messagebox.showerror(
                    '执行出错',
                    '%s\n\n详细信息已写入实时日志，可通过模式 9 查看。' % exc)
            self._ui_queue.put(('call', apply))

        self._current_task = core.Task(fn, on_done=done, on_error=err)
        # 让所有经 runner 执行的命令默认响应取消：轮询当前任务的 cancelled 标志。
        self.runner.cancel_check = lambda: self._current_task is not None and self._current_task.cancelled
        self._current_task.start()
        return True

    def cancel_task(self):
        """请求中断当前任务。

        立即终止正在执行的子进程（长命令如 adb push 也能即刻停下），
        同时置位 cancelled 标志，让尚在纯 Python 轮询的任务尽早退出。
        """
        task = self._current_task
        if task is None or not self._busy:
            return
        task.cancel()
        self.runner.cancel_current()
        self.log('已发送取消请求，正在中断当前命令...')

    def _set_cancel_state(self, enabled):
        try:
            self.btn_cancel.state(['!disabled'] if enabled else ['disabled'])
        except tk.TclError:
            pass

    @property
    def busy(self):
        return self._busy

    # -----------------------------------------------------------
    #  关闭
    # -----------------------------------------------------------
    def elevate(self):
        """以管理员权限重新启动程序（点击「未提权」胶囊时触发）。"""
        if self._busy:
            messagebox.showinfo('请稍候', '有任务正在执行，请等待任务结束后再提权。')
            return
        if not messagebox.askyesno(
                '以管理员身份重启',
                '部分操作（如识别 USB 设备、fastboot 刷写）需要管理员权限。\n\n'
                '将重新启动本程序并弹出 UAC 提权确认框，当前窗口会关闭。\n'
                '是否继续？'):
            return
        ok, msg = core.relaunch_as_admin()
        if ok:
            self.logger.write('已发起管理员提权重启，正在彻底退出当前实例')
            self._shutdown_cleanup()
            self._quit_process()
        else:
            messagebox.showwarning('提权未完成', msg)
            self.logger.write('提权未完成：%s' % msg)

    def _save_ui_state(self):
        """退出前保存窗口尺寸、当前模式与可调超时，下次启动直接恢复。"""
        try:
            core.save_ui_state({
                'geometry': self.geometry(),
                'mode': self._current_key,
                'fastboot_timeout': getattr(self, 'fastboot_timeout',
                                            core.FASTBOOT_WAIT_TIMEOUT),
            })
        except Exception:
            pass

    def set_fastboot_timeout(self, value):
        """设置 Fastboot 去向判定超时（秒）并立即持久化，返回落地的有效值。

        由模式 11 的「Fastboot 去向判定超时」输入框调用：越界夹到
        FASTBOOT_TIMEOUT_MIN~MAX，非法输入回落当前有效值。
        """
        current = getattr(self, 'fastboot_timeout', core.FASTBOOT_WAIT_TIMEOUT)
        try:
            parsed = int(float(value))
        except (TypeError, ValueError, OverflowError):
            parsed = current
        self.fastboot_timeout = core.clamp_fastboot_timeout(parsed)
        self._save_ui_state()
        return self.fastboot_timeout

    def _quit_process(self):
        """彻底退出当前进程，避免留下无窗口的僵尸实例。

        仅 destroy() 只销毁 Tk 窗口，并不保证进程退出：后台任务线程、
        自循环的 after 轮询、以及被 ShellExecuteW 拉起后仍在的父进程
        都可能让进程悬挂。提权重启场景尤其明显——旧实例不彻底退出，
        用户就会看到"开了多个程序、旧的关不掉"。

        这里先清除单实例登记（让新实例能立刻接管），再销窗口，
        最后用 os._exit(0) 强制结束进程（不触发 atexit / 非守护线程 join）。
        """
        self._closing = True
        self._save_ui_state()
        try:
            import single_instance
            single_instance.clear_registry()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
        try:
            os._exit(0)
        except Exception:
            sys.exit(0)

    def on_close(self):
        if self._busy:
            if not messagebox.askyesno('确认退出', '仍有任务在执行，确定要退出吗？'):
                return
        self._closing = True
        self._save_ui_state()
        self.logger.write('用户关闭程序')
        # 退出前收尾：单文件 exe 退出时 PyInstaller 要删除临时解包目录
        # （%TEMP%\_MEIxxxxxx），而常驻的 adb server 会占用从该目录加载的
        # adb.exe，导致删除失败并弹出 "Failed to remove temporary directory"。
        # 先关掉 adb server 并回收子进程，可避免该警告。
        self._shutdown_cleanup()
        # 清除单实例登记，否则下次启动可能误判"仍有实例在运行"
        # （例如旧实例被强杀、登记文件残留时）。
        try:
            import single_instance
            single_instance.clear_registry()
        except Exception:
            pass
        self.destroy()

    def _shutdown_cleanup(self):
        """退出清理：结束 adb server 与仍在运行的子进程。"""
        self.logger.write('正在清理 adb server 与后台子进程...')
        try:
            # kill-server 会终止常驻 adb 进程，释放对 _MEI 目录内 adb.exe 的占用。
            self.runner.run(['adb', 'kill-server'], quiet=True, timeout=8)
        except Exception as exc:
            self.logger.write('清理 adb server 失败：%s' % exc)
        # 兜底：若仍有本工具启动的子进程残存，直接回收。
        try:
            self.runner.cancel_current()
        except Exception:
            pass


# ---------------------------------------------------------------
#  公共 UI 工具（供各模式模块复用）
# ---------------------------------------------------------------
