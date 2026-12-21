# -*- coding: utf-8 -*-
"""界面主题：配色、字体与自动刷新间隔。"""

C_BG = '#ececee'          # 窗口背景（macOS 窗口灰）
C_PANEL = '#ffffff'        # 内容卡片白
C_SIDE = '#e7e7ea'         # 侧栏（毛玻璃灰）
C_SIDE_HOVER = '#dcdce1'   # 侧栏悬停
C_SIDE_ACTIVE = '#007aff'  # 侧栏选中（系统蓝）
C_TEXT = '#1d1d1f'         # 主文本（苹果近黑）
C_MUTED = '#86868b'        # 次要文本（苹果灰）
C_OK = '#34c759'           # 系统绿
C_WARN = '#ff9f0a'         # 系统橙
C_ERR = '#ff3b30'          # 系统红
C_ACCENT = '#007aff'       # 系统蓝（强调色）
# 派生色：强调色的深浅变体，统一 hover / 高亮 / 浅底
C_ACCENT_DARK = '#0069d9'
C_ACCENT_LIGHT = '#e5f0ff'
C_BORDER = '#d8d8dd'       # 分隔线 / 卡片描边
C_CARD = '#f5f5f7'         # 卡片内的浅灰填充

FONT = ('Microsoft YaHei UI', 10)
FONT_BOLD = ('Microsoft YaHei UI', 10, 'bold')
FONT_TITLE = ('Microsoft YaHei UI', 15, 'bold')
FONT_SMALL = ('Microsoft YaHei UI', 9)
FONT_MONO = ('Microsoft YaHei UI', 9)

# 空闲时自动刷新设备状态的间隔：支持"先开程序、后插手机"。
AUTO_REFRESH_MS = 5000
