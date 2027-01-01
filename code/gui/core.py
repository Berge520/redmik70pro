# -*- coding: utf-8 -*-
"""
RootTool 核心逻辑层
封装 adb / fastboot / ksud 的调用，向上提供线程安全的执行接口。

设计要点：
- 所有外部命令通过 run() 统一执行，保证 CWD 固定为工具根目录，
  避免"双击能跑、管理员跑找不到 adb"的经典问题。
- 输出逐行回调给 UI，实现实时日志。
- 不依赖任何第三方库，仅用 Python 标准库。
"""

import atexit
import functools
import json
import os
import re
import sys
import shutil
import subprocess
import threading
import time
from datetime import datetime


# ---------------------------------------------------------------
#  路径解析
# ---------------------------------------------------------------
def _bundle_dir():
    """只读资源目录：adb / fastboot / ksud 等随程序分发的文件所在处。

    - 打包成单文件 exe：PyInstaller 会把数据解包到 sys._MEIPASS，
      二进制即位于该目录（--add-data 打入），故指向它。
    - 源码运行：本文件位于 <root>/gui/core.py，向上一级即为仓库根目录。
    """
    mei = getattr(sys, '_MEIPASS', None)
    if mei:
        return mei
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _writable_dir():
    """可写目录：日志等需要持久化的数据写在这里。

    - 打包成 exe：优先 exe 自身所在目录（与程序同级，便于用户查看）；
      放在 Program Files 等只读位置时回退 %LOCALAPPDATA%\\RootTool。
      临时解包目录 _MEIPASS 退出即删，不能用于写日志。
    - 源码运行：与 _bundle_dir() 一致，即仓库根目录；不可写时同样回退。
    """
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = _bundle_dir()
    fallback = os.path.join(
        os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'RootTool')
    for candidate in (base, fallback):
        try:
            os.makedirs(candidate, exist_ok=True)
            probe = os.path.join(candidate, '.write-test')
            with open(probe, 'w', encoding='utf-8'):
                pass
            os.remove(probe)
            return candidate
        except OSError:
            continue
    # 两处都不可写时仍返回原目录：Logger 会吞掉写入异常，不影响主流程。
    return base


def get_root_dir():
    """工具根目录（即 adb.exe / fastboot.exe / ksud 所在目录）。"""
    return _bundle_dir()


ROOT_DIR = get_root_dir()
LOG_DIR = os.path.join(_writable_dir(), 'logs')

# 二进制可能直接放在资源目录，也可能放在 tools/ 子目录（本仓库的布局）。
# 两者都纳入查找范围，避免源码运行时"开箱即挂"。
_TOOL_DIRS = (ROOT_DIR, os.path.join(ROOT_DIR, 'tools'))

# 应用的显示名称 / 版本，集中定义避免各处漂移。
APP_NAME = '小米/红米 临时Root 专业工具'
APP_VERSION = 'v0.0.7'
APP_TITLE = '%s %s' % (APP_NAME, APP_VERSION)

# 隐藏子进程黑窗（Windows）
_CREATE_NO_WINDOW = 0x08000000


def _popen_kwargs():
    kw = {
        'cwd': ROOT_DIR,
        'stdin': subprocess.DEVNULL,
        'stdout': subprocess.PIPE,
        'stderr': subprocess.STDOUT,
        'shell': False,
    }
    if sys.platform == 'win32':
        kw['creationflags'] = _CREATE_NO_WINDOW
    return kw


def _decode(data):
    """解码命令输出：设备侧（adb shell）是 UTF-8，Windows 本地提示可能是 GBK。

    先按 UTF-8 严格解码，失败再退回 GBK；两者都失败时用 UTF-8 替换非法字节。
    """
    if data is None:
        return ''
    if isinstance(data, str):
        return data
    for enc in ('utf-8', 'gbk'):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode('utf-8', errors='replace')


@functools.lru_cache(maxsize=None)
def find_tool(name):
    """在根目录、tools/ 子目录和 PATH 中查找可执行文件，返回绝对路径或 None。

    查找顺序：根目录 → tools/ → PATH。
    这样无论二进制放在根目录（打包后的常见布局）还是 tools/（本仓库布局），
    都能被找到，源码运行无需手工移动文件或改 PATH。

    结果按进程缓存：状态检测会连续执行十几条命令，每条都重新扫一遍
    tools/ 与 PATH 纯属浪费。运行期间新放入的二进制需要重启程序才会被
    发现（启动自检本来就会提示"放入后重启"）；单测用 cache_clear() 复位。
    """
    candidates = [name]
    if sys.platform == 'win32' and not name.lower().endswith('.exe'):
        candidates.insert(0, name + '.exe')
    for base in _TOOL_DIRS:
        for cand in candidates:
            local = os.path.join(base, cand)
            if os.path.isfile(local):
                return local
    for cand in candidates:
        found = shutil.which(cand)
        if found:
            return found
    return None


# ---------------------------------------------------------------
#  日志
# ---------------------------------------------------------------
# 日志保留数量：仅保留最近的若干份，超出的在启动时自动清理，避免无限增长。
LOG_KEEP = 30


def prune_logs(keep=LOG_KEEP, log_dir=None):
    """清理 logs/ 下过期的会话日志，仅保留最近 keep 份。

    按文件名（含时间戳）倒序排列，删除多余项。任何异常都静默忽略，
    清理失败不应影响主流程。
    """
    directory = log_dir or LOG_DIR
    try:
        names = [n for n in os.listdir(directory)
                 if n.startswith('root_') and n.endswith('.log')]
    except OSError:
        return
    if len(names) <= keep:
        return
    names.sort(reverse=True)
    for name in names[keep:]:
        try:
            os.remove(os.path.join(directory, name))
        except OSError:
            pass


class Logger:
    """按会话写入 logs/root_YYYYmmdd_HHMMSS.log，并转发到 UI 回调。

    文件句柄按会话复用（每行写后立即 flush），避免长任务里每行都
    open/close 一次；进程退出时由 atexit 关闭句柄。
    """

    def __init__(self, sink=None, log_dir=None):
        self.sink = sink
        directory = log_dir or LOG_DIR
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError:
            pass
        prune_logs(log_dir=directory)
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.path = os.path.join(directory, 'root_%s.log' % stamp)
        self._lock = threading.Lock()
        self._handle = None
        atexit.register(self.close)

    def write(self, text):
        line = '[%s] %s' % (datetime.now().strftime('%H:%M:%S'), text)
        with self._lock:
            try:
                if self._handle is None:
                    self._handle = open(self.path, 'a', encoding='utf-8')
                self._handle.write(line + '\n')
                self._handle.flush()
            except OSError:
                # 句柄异常（磁盘满、目录被删）时回到"下次重新打开"的状态。
                self._handle = None
        if self.sink:
            self.sink(line)

    def close(self):
        with self._lock:
            if self._handle is not None:
                try:
                    self._handle.close()
                except OSError:
                    pass
                finally:
                    self._handle = None


# ---------------------------------------------------------------
#  界面状态（窗口尺寸 / 上次模式）
# ---------------------------------------------------------------
def ui_state_path(directory=None):
    return os.path.join(directory or _writable_dir(), 'ui-state.json')


def load_ui_state(directory=None):
    """读取上次退出时保存的界面状态；文件缺失或损坏时返回空字典。"""
    try:
        with open(ui_state_path(directory), encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_ui_state(data, directory=None):
    """原子写入界面状态；写失败静默忽略，不影响退出流程。"""
    try:
        path = ui_state_path(directory)
        temp = path + '.tmp'
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
        os.replace(temp, path)
    except OSError:
        pass


# 恢复窗口几何时的尺寸下限：太小会导致内容区与日志区挤在一起。
GEOMETRY_MIN = (900, 620)
# 窗口左上角至少要有这么多像素落在屏幕内，否则视为"不可见"。
GEOMETRY_MARGIN = 120

_GEOMETRY_RE = re.compile(r'^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$')


def sanitize_geometry(geometry, screen_w, screen_h):
    """校验并修正从 ui-state.json 恢复的窗口几何串。

    换显示器、拔掉外接屏或改分辨率后，上次保存的位置可能已落在屏幕外，
    直接恢复会得到"程序启动了但看不见窗口"的假死现象。这里做三件事：
      - 解析失败（格式不对/空值）返回空串，由调用方用默认几何；
      - 尺寸收敛到屏幕以内，且不小于 GEOMETRY_MIN；
      - 位置越界时回到左上角附近，保证窗口可见。
    """
    match = _GEOMETRY_RE.match((geometry or '').strip())
    if not match:
        return ''
    width, height, x, y = (int(value) for value in match.groups())
    # 先抬到最小值、再压回屏幕：屏幕比最小值还小时（远程桌面 / 小屏）
    # 以屏幕为准，避免恢复出比屏幕还大的窗口。
    width = min(max(GEOMETRY_MIN[0], width), screen_w)
    height = min(max(GEOMETRY_MIN[1], height), screen_h)
    if (x < 0 or y < 0
            or x > screen_w - GEOMETRY_MARGIN
            or y > screen_h - GEOMETRY_MARGIN):
        x, y = 40, 40
    return '%dx%d+%d+%d' % (width, height, x, y)


# ---------------------------------------------------------------
#  进程执行
# ---------------------------------------------------------------
class CmdResult:
    def __init__(self, code, lines):
        self.code = code
        self.lines = lines

    @property
    def text(self):
        return '\n'.join(self.lines)

    @property
    def ok(self):
        return self.code == 0

    def first(self):
        return self.lines[0].strip() if self.lines else ''


# 不需要目标序列号的 host 级子命令：多设备时也必须能执行，
# 不能注入 -s（adb 对 host 命令不接受设备选择，fastboot 亦同）。
_ADB_HOST_ONLY = frozenset((
    'devices', 'start-server', 'kill-server', 'version', 'help',
    'connect', 'disconnect', 'reconnect', 'pair', 'mdns', 'keygen',
    '--version', '-h', '--help',
))
_FB_HOST_ONLY = frozenset(('devices', '--version', '-h', '--help'))


def inject_serial(args, serial):
    """给 adb / fastboot 的设备级命令注入 -s <serial>。

    同一台手机同时开着 USB 调试与无线调试时，adb 会列出两条 transport，
    任何不带 -s 的命令都会报 more than one device/emulator。
    已有 -s 或属于 host 级子命令（devices / start-server / version ...）时原样返回。
    """
    args = list(args)
    if not serial or len(args) < 2 or args[0] not in ('adb', 'fastboot'):
        return args
    if args[1] == '-s':
        return args
    host_only = _ADB_HOST_ONLY if args[0] == 'adb' else _FB_HOST_ONLY
    if args[1] in host_only:
        return args
    return [args[0], '-s', serial] + args[1:]


class Runner:
    """统一命令执行器。

    run() 会实时把每一行输出喂给 emit 回调，方便 UI 显示进度。
    支持通过 cancel_check 回调实现取消：执行期间轮询该回调，
    一旦返回 True 立即终止子进程。
    """

    def __init__(self, logger=None, emit=None):
        self.logger = logger
        self.emit = emit
        # 当前正在运行的子进程；取消时由 run() 内部 kill。
        self._proc = None
        self._proc_lock = threading.Lock()
        # 串行化 run()：run 内部用单一 self._proc 槽位记录当前子进程，
        # 若两个命令并发执行，后启动的会覆盖前者的槽位，导致前者被
        # cancel_current() 误杀并打印「命令已取消」。加锁后同一时刻只有
        # 一条命令在跑，从根本上消除这类误报（adb/fastboot 本身也不宜并发）。
        self._run_lock = threading.Lock()
        # 全局取消判据：由上层（如 UI 的任务层）设置一个无参回调，
        # 返回 True 表示请求取消。run() 在每个命令执行期间轮询它，
        # 因此无需每个调用点都显式传 cancel_check。
        self.cancel_check = None
        # 目标设备序列号：由 App 在设备刷新后写入。None 表示单设备 / 未指定；
        # 非 None 时设备级命令自动带 -s，避免多 transport 时报
        # more than one device/emulator。
        self.serial = None

    def _log(self, msg):
        if self.logger:
            self.logger.write(msg)

    def _out(self, msg):
        if self.emit:
            self.emit(msg)

    def cancel_current(self):
        """强制终止当前正在执行的子进程（若有）。

        由取消流程调用，配合 run() 的轮询实现"立即停下"。
        """
        with self._proc_lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass

    def run(self, args, timeout=60, quiet=False, cancel_check=None):
        """执行命令（进程级串行，见 _run_lock）。

        多设备（同一台手机 USB + 无线调试并存）时，设备级命令自动带上
        -s <serial>；host 级子命令（devices / start-server ...）不带。
        """
        if isinstance(args, str):
            args = [args]
        args = inject_serial(args, self.serial)
        # 整个执行过程持锁，保证同一时刻只有一条命令在跑，
        # 避免并发命令互相覆盖 self._proc 造成误杀/误报取消。
        with self._run_lock:
            return self._run_once(args, timeout, quiet, cancel_check)

    def _run_once(self, args, timeout, quiet, cancel_check):
        """run() 的实际实现，需在 _run_lock 保护下调用。

        args: 列表形式的命令，如 ['adb', 'devices']
        quiet: 不向 emit 输出原始行，且不把命令行/取消/超时写入日志
               （轮询类命令用 quiet=True，避免日志被刷屏）
        cancel_check: 无参回调，返回 True 表示请求取消，子进程将被终止
        """
        if isinstance(args, str):
            args = [args]

        exe = find_tool(args[0])
        if not exe:
            msg = '[错误] 未找到命令 %s，请确认已安装并放入工具目录或加入 PATH。' % args[0]
            self._log(msg)
            if not quiet:
                self._out(msg)
            return CmdResult(127, [msg])

        argv = [exe] + list(args[1:])
        # quiet 命令多为设备轮询，写日志只会刷屏，故只在非 quiet 时记录。
        if not quiet:
            self._log('执行: ' + ' '.join(argv))

        try:
            proc = subprocess.Popen(argv, **_popen_kwargs())
        except OSError as exc:
            msg = '[错误] 无法启动 %s：%s' % (args[0], exc)
            self._log(msg)
            if not quiet:
                self._out(msg)
            return CmdResult(126, [msg])

        with self._proc_lock:
            self._proc = proc

        # 边执行边轮询：
        #  - 到达超时 → kill 并标记超时
        #  - cancel_check 返回 True → kill 并标记已取消
        # 不能直接用 communicate(timeout=...) 一把梭，否则无法在运行中途响应取消。
        deadline = time.time() + timeout
        cancelled = False
        timed_out = False
        # 未显式传入时使用全局取消判据，使所有命令默认支持取消。
        probe = cancel_check if cancel_check is not None else self.cancel_check
        # 轮询切片从 0.1 秒起逐步放宽到 0.5 秒：短命令（getprop、test）
        # 立刻返回，长命令（adb push）减少空转唤醒次数。
        wait = 0.1
        try:
            while True:
                try:
                    out, _ = proc.communicate(timeout=wait)
                    break
                except subprocess.TimeoutExpired:
                    if probe is not None and probe():
                        cancelled = True
                        proc.kill()
                        out, _ = proc.communicate()
                        break
                    if time.time() >= deadline:
                        timed_out = True
                        proc.kill()
                        out, _ = proc.communicate()
                        break
                    wait = min(0.5, wait * 1.5)
        finally:
            with self._proc_lock:
                self._proc = None

        lines = []
        for raw in _decode(out).splitlines():
            line = raw.rstrip('\r\n')
            if line:
                lines.append(line)
                if not quiet:
                    self._out(line)

        if cancelled:
            msg = '[已取消] 命令已被用户中断。'
            lines.append(msg)
            if not quiet:
                self._log('命令已取消: %s' % ' '.join(argv))
        elif timed_out:
            msg = '[超时] 命令执行超过 %d 秒已终止。' % timeout
            lines.append(msg)
            if not quiet:
                self._log('命令超时: %s' % ' '.join(argv))

        # 静默命令（轮询 / 检查类）失败时只把结论留在会话日志里：
        # 既不刷 UI，也保证事后能查到原始回显，便于判断是驱动、连接
        # 还是固件补丁导致（例如 CVE-2026-24087 的 Invalid Argument）。
        if quiet and proc.returncode != 0 and not cancelled:
            tail = ' | '.join(lines[-5:]) if lines else '(无输出)'
            self._log('静默命令失败(%d): %s -> %s'
                      % (proc.returncode, ' '.join(argv), tail))

        return CmdResult(proc.returncode, lines)

    def shell(self, cmd, **kw):
        """执行 adb shell <cmd>（cmd 为单个字符串）。"""
        return self.run(['adb', 'shell', cmd], **kw)

    def su(self, cmd, **kw):
        """以 root 执行 adb shell su -c <cmd>。

        整个 cmd 必须作为一个参数交给 su：adb shell 会把多个参数用空格拼成
        一条命令发到设备端，设备端 shell 再按 ; && 管道拆分——复合命令
        （for 循环、grep ...; [ $? ]、|| echo 等）会被拆坏，报
        "syntax error: unexpected 'do'" 或丢掉参数（cat 读 stdin 无输出）。
        这里统一用单引号包裹，内部单引号按 POSIX 规则转义为 '\\''。
        """
        quoted = "'" + cmd.replace("'", "'\\''") + "'"
        return self.run(['adb', 'shell', 'su', '-c', quoted], **kw)


# ---------------------------------------------------------------
#  设备检测
# ---------------------------------------------------------------
class DeviceState:
    def __init__(self):
        self.adb = False
        self.fastboot = False
        # 处于 recovery / sideload 状态的设备：第三方 Recovery（TWRP 等）
        # 会启动 adbd 且自带 root shell，此时 adb 命令仍可用，但状态
        # 不是 'device'。单独标记，供重启等功能区分对待。
        self.adb_recovery = False
        # 明细：ADB 侧每台设备的 (序列号, 状态)，状态可能是
        # device / unauthorized / offline / recovery / sideload 等；
        # Fastboot 侧为序列号列表。
        # 保留明细是为了在"手机已插上但未授权/离线"时给出可读提示，
        # 而不是笼统地判定为"未检测到设备"。
        self.adb_devices = []
        self.fastboot_devices = []

    @property
    def any(self):
        return self.adb or self.fastboot or self.adb_recovery

    @property
    def adb_usable(self):
        """ADB 是否可用（普通 device 状态或 recovery/sideload 状态）。"""
        return self.adb or self.adb_recovery

    def recovery_targets(self):
        """返回处于 recovery / sideload 状态的设备 (序列号, 状态) 列表。"""
        return [(sn, s) for sn, s in self.adb_devices
                if s.lower() in ('recovery', 'sideload')]

    def describe(self):
        """返回一句可读的连接状态描述，用于日志与按钮反馈。"""
        if self.adb and self.fastboot:
            return 'ADB 与 Fastboot 均已连接'
        if self.adb:
            if adb_multi(self):
                parts = ['%s(%s)' % (sn, s) for sn, s in self.adb_devices]
                return '检测到多台 ADB 设备（请断开多余设备）：' + '、'.join(parts)
            return 'ADB 已连接'
        if self.adb_recovery:
            rec = self.recovery_targets()
            parts = ['%s(%s)' % (sn, s) for sn, s in rec]
            return 'ADB 已连接（Recovery 模式）：' + '、'.join(parts)
        if self.fastboot:
            return 'Fastboot 已连接'
        # 有设备但未就绪：把真实状态（unauthorized/offline）透出，
        # 这是"明明连了手机却检测不到"最常见的原因。
        if self.adb_devices:
            parts = ['%s(%s)' % (sn, state) for sn, state in self.adb_devices]
            return '检测到 ADB 设备但未就绪：' + '、'.join(parts)
        if self.fastboot_devices:
            return '检测到 Fastboot 设备但未就绪：' + '、'.join(self.fastboot_devices)
        return '未检测到设备'


# 无线调试（mDNS）在 adb devices 里的条目形如
# adb-<序列号>-<随机串>._adb-tls-connect._tcp，与 USB 条目指向同一台手机。
_MDNS_SUFFIX = '._adb-tls-connect._tcp'


def _is_network_serial(sn):
    """adb devices 里的网络 transport 条目：mDNS 名，或 ip:port（adb tcpip / connect）。"""
    return (sn.startswith('adb-') or sn.endswith(_MDNS_SUFFIX)
            or ':' in sn)


def _network_host(sn):
    """网络条目的主机部分：ip:port 取 ip；mDNS 名取不到 IP，返回 ''。"""
    if ':' in sn and not sn.endswith(_MDNS_SUFFIX):
        return sn.rsplit(':', 1)[0]
    return ''


def pick_adb_serial(st):
    """从 DeviceState 里挑出唯一可操作的目标序列号，挑不出返回 ''。

    同一台手机可能同时出现多条 transport：USB 序列号、无线调试 mDNS 条目
    （adb-<序列号>-xxx._adb-tls-connect._tcp）、tcpip 的 ip:port（adb tcpip /
    adb connect）。规则：
      · USB 条目恰好一条 → 用它（忽略并存的网络条目）；
      · USB 条目多于一条 → 多台真机，返回 ''；
      · 只有网络条目：仅一条 → 用它；多条 ip:port 且同 IP → 视为同一台取第一条；
        其余情况（多 IP / 无法确认）→ 返回 ''，交上层提示用户。
    """
    alive = [(sn, s.lower()) for sn, s in st.adb_devices
             if s.lower() in ('device', 'recovery', 'sideload')]
    usb = [sn for sn, _ in alive if not _is_network_serial(sn)]
    if len(usb) == 1:
        return usb[0]
    if len(usb) > 1:
        return ''
    if len(alive) == 1:
        return alive[0][0]
    hosts = {_network_host(sn) for sn, _ in alive}
    if len(hosts) == 1 and '' not in hosts:
        return alive[0][0]
    return ''


def adb_multi(st):
    """是否存在多台无法自动去重的可用 ADB 设备。

    同一台手机的 USB + 无线调试双条目不算多台（pick_adb_serial 能唯一去重）；
    两台及以上真机时 pick 返回 ''，需要提示用户断开多余设备。
    """
    usable = [sn for sn, s in st.adb_devices
              if s.lower() in ('device', 'recovery', 'sideload')]
    return len(usable) > 1 and not pick_adb_serial(st)


def start_adb_server(runner):
    """确保 adb server 正在运行，返回是否成功。

    adb devices 在 server 未启动时虽然会自动拉起，但首次拉起需要数秒，
    且偶发因端口占用/旧进程残留而失败，导致"手机已连接却列出空表"。
    这里显式 start-server 并等待，可显著降低这类漏检。
    """
    # -a 让 server 监听所有接口；仅本机使用可去掉，这里保持默认行为。
    res = runner.run(['adb', 'start-server'], quiet=True, timeout=30)
    return res.ok


def _parse_adb_devices(lines):
    """解析 adb devices 输出，返回 [(序列号, 状态)]。

    跳过 "List of devices attached" 等表头行、adb server 启动提示
    （形如 "* daemon not running; starting now at tcp:5037"），
    只保留形如 "abcdef\tdevice" 的有效行。状态可能是
    device / unauthorized / offline / recovery / sideload 等。
    """
    out = []
    for line in lines:
        if line.lstrip().startswith('*'):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[0] != 'List':
            out.append((parts[0], parts[1]))
    return out


def detect_devices(runner, timeout=20):
    """检测 ADB / Fastboot 连接状态，返回 DeviceState。

    timeout 可调小，供 UI 主线程上的轻量探测使用（避免长时间冻结窗口）。
    """
    st = DeviceState()

    res = runner.run(['adb', 'devices'], quiet=True, timeout=timeout)
    st.adb_devices = _parse_adb_devices(res.lines)
    st.adb = any(state == 'device' for _, state in st.adb_devices)
    # recovery / sideload 状态的设备：第三方 Recovery 下 adb 仍可用，
    # 区别于 unauthorized / offline（真正不可用），单独标记。
    st.adb_recovery = any(
        state.lower() in ('recovery', 'sideload') for _, state in st.adb_devices)

    res = runner.run(['fastboot', 'devices'], quiet=True, timeout=timeout)
    for line in res.lines:
        parts = line.split()
        if len(parts) >= 2 and parts[1].lower() in ('fastboot', 'fastbootd'):
            st.fastboot_devices.append(parts[0])
    st.fastboot = bool(st.fastboot_devices)

    return st


def tool_versions(runner):
    """读取 adb / fastboot 版本首行，供状态页排查环境差异。"""
    adb = runner.run(['adb', 'version'], quiet=True, timeout=10).first()
    fastboot = runner.run(['fastboot', '--version'], quiet=True, timeout=10).first()
    return adb, fastboot


def find_ksud():
    """返回 ksud 载荷的绝对路径（根目录或 tools/），找不到返回 None。"""
    for base in _TOOL_DIRS:
        path = os.path.join(base, 'ksud')
        if os.path.isfile(path):
            return path
    return None


# MIUI mqsas 服务漏洞的提权命令（供模式 2 / 模式 6 共用）。
# 放在 core 中以免 UI 模块之间互相 import 造成耦合。
EXPLOIT_CMD = ('service call miui.mqsas.IMQSNative 21 i32 1 '
               's16 /data/local/tmp/ksud i32 1 s16 late-load '
               's16 /sdcard/ksulog.txt i32 60')

# 设备侧 ksud 的固定落点：push、chmod、漏洞命令三处必须一致。
KSUD_REMOTE = '/data/local/tmp/ksud'
KSULOG_REMOTE = '/sdcard/ksulog.txt'


def push_ksud(runner, log=None, require_chmod=True, timeout=90):
    """把随包的 ksud 推到设备并赋执行权限，返回 (ok, 说明)。

    模式 2 / 模式 3（分步与一键）/ 模式 6 共用同一段逻辑，避免各处
    路径、chmod 与文案漂移。log 为日志回调（可空），会按级别输出
    `[成功]` / `[警告]` / `[错误]` 行。require_chmod=False 时 chmod
    失败只作为警告（ok 仍为 True），供"后续步骤可能自行成功"的一键流程使用。
    """
    def say(level, msg):
        if log:
            log('[%s] %s' % (level, msg))

    ksud = find_ksud()
    if not ksud:
        msg = '工具目录（或 tools/）下找不到 ksud 文件。'
        say('错误', msg)
        return False, msg
    if not runner.run(['adb', 'push', ksud, '/data/local/tmp/'],
                      quiet=True, timeout=timeout).ok:
        msg = 'adb push 失败，请确认设备已启动并连接。'
        say('错误', msg)
        return False, msg
    if not runner.shell('chmod 777 ' + KSUD_REMOTE,
                        quiet=True, timeout=20).ok:
        if require_chmod:
            msg = 'chmod 失败，请确认调试授权正常。'
            say('错误', msg)
            return False, msg
        msg = 'chmod 未成功，后续提权可能失败。'
        say('警告', msg)
        return True, msg
    msg = 'ksud 已推送并赋权。'
    say('成功', msg)
    return True, msg


def run_exploit(runner, timeout=40):
    """下发 MQSAS 漏洞提权命令，返回 CmdResult（不等待、不判断 Root）。"""
    return runner.run(['adb', 'shell', EXPLOIT_CMD], quiet=True, timeout=timeout)


def ksulog_tail(runner, tail=25, timeout=15):
    """读取设备侧 /sdcard/ksulog.txt 的末尾若干行；读不到返回 []。"""
    res = runner.shell('cat ' + KSULOG_REMOTE, quiet=True, timeout=timeout)
    return res.lines[-tail:] if res.lines else []


def log_ksulog(runner, log, tail=25):
    """把设备侧 ksulog 末尾若干行输出到日志回调；无内容时不输出。"""
    lines = ksulog_tail(runner, tail=tail)
    if not lines:
        return False
    log('---------- %s ----------' % KSULOG_REMOTE)
    for line in lines:
        log(line)
    log('----------------------------------------')
    return True


# ---------------------------------------------------------------
#  Fastboot 下发启动参数（模式 3 / 模式 4 共用）
# ---------------------------------------------------------------
# 高通在 2026 年 6 月安全公告中修复 CVE-2026-24087 后，bootloader 只允许
# set-gpu-preemption 接收 0/1，多余参数会被直接拒绝。把回显归一成结论，
# 避免各 UI 模块各自解释"命令返回非 0"。
FB_OK = 'ok'
FB_PATCHED = 'patched'
FB_UNSUPPORTED = 'unsupported'
FB_BLOCKED = 'blocked'
FB_NODEV = 'nodev'
FB_FAILED = 'failed'

FB_PATCHED_HINT = ('bootloader 已包含 CVE-2026-24087 补丁，拒绝把额外参数拼进内核命令行；'
                   '该固件上无法通过此命令进入宽松模式。')


def classify_fastboot(text):
    """把 fastboot 的失败回显归一成结论码。"""
    low = (text or '').lower()
    if 'invalid argument' in low or 'value must be 1 or 0' in low:
        return FB_PATCHED
    if 'unknown command' in low or 'not support' in low or 'unrecognized' in low:
        return FB_UNSUPPORTED
    if 'not allowed' in low or 'locked' in low or 'permission denied' in low:
        return FB_BLOCKED
    if ('no devices' in low or 'waiting for' in low or "couldn't find" in low
            or '< waiting' in low):
        return FB_NODEV
    return FB_FAILED


def fastboot_set_selinux(runner, permissive=True, timeout=30):
    """下发 androidboot.selinux 启动参数。

    返回 (CmdResult, 结论码)。结论码为 FB_OK 表示命令成功。
    """
    value = 'permissive' if permissive else 'enforcing'
    res = runner.run(
        ['fastboot', 'oem', 'set-gpu-preemption', '0',
         'androidboot.selinux=' + value],
        timeout=timeout)
    return res, (FB_OK if res.ok else classify_fastboot(res.text))


def permissive_report(kind, first_line=''):
    """把下发结果翻译成统一的结论日志行，返回 (是否成功, [日志行])。

    模式 3 与模式 4 共用同一套文案，避免两处解释不一致。
    """
    if kind == FB_OK:
        return True, ['[成功] 启动参数已下发（需继续启动系统后生效）。',
                      '说明：该参数仅本次启动有效，属临时修改。']
    lines = {
        FB_PATCHED: ['[失败] ' + FB_PATCHED_HINT,
                     '结论：本轮无法进入宽松模式，后续步骤不会成功，请勿继续。'],
        FB_UNSUPPORTED: ['[失败] 该 bootloader 不识别此 OEM 命令，机型或固件不匹配：%s'
                         % (first_line or '无输出')],
        FB_NODEV: ['[失败] 未检测到 Fastboot 设备，请确认已进入 Fastboot 模式并装好驱动。'],
        FB_BLOCKED: ['[失败] bootloader 拒绝执行（可能处于锁定或受限状态）。'],
    }.get(kind)
    if lines is None:
        lines = ['[失败] 参数下发被拒绝：%s' % (first_line or '无输出')]
    return False, lines


def parse_fastboot_fields(lines, keys):
    """把 getvar 输出解析成 {key: value}，自动剥离 "(bootloader)" 前缀。

    keys 为需要保留的小写键名集合；同一键重复出现时以最后一次为准。
    """
    wanted = set(key.lower() for key in keys)
    found = {}
    for line in lines:
        if ':' not in line:
            continue
        name, _, value = line.partition(':')
        name = name.strip()
        if ')' in name:
            name = name.rsplit(')', 1)[-1].strip()
        name = name.lower()
        if name in wanted:
            found[name] = value.strip()
    return found


def fastboot_product(runner, timeout=20):
    """读取 Fastboot 侧设备代号（getvar product），失败返回空串。"""
    res = runner.run(['fastboot', 'getvar', 'product'], quiet=True, timeout=timeout)
    return parse_fastboot_fields(res.lines, ('product',)).get('product', '')


def mqsas_present(runner, timeout=15):
    """检查 MIUI/HyperOS 的 mqsas 服务是否仍暴露漏洞接口。"""
    res = runner.shell('service list', quiet=True, timeout=timeout)
    return 'miui.mqsas' in res.text


def is_miui(runner, timeout=10):
    """是否小米 / 红米（MIUI / HyperOS）机型：ro.miui.ui.version.name 非空。

    用于区分「mqsas 服务被固件修补」与「本机根本不是小米系，压根没有该服务」，
    避免把非 MIUI 机型的失败误报成固件已修补。命令失败（如 adb 报错）按否处理。
    """
    res = runner.shell('getprop ro.miui.ui.version.name',
                       quiet=True, timeout=timeout)
    return res.ok and bool(res.first().strip())


# ---------------------------------------------------------------
#  固件基线评估（状态页与 Issue 排查共用）
# ---------------------------------------------------------------
# 高通 2026-06 公告修复 CVE-2026-24087；此后发布的固件默认按已修补看待。
FB_PATCH_CUTOFF = '2026-06-01'


def build_baseline(runner):
    """读取机型 / 构建号 / 安全补丁 / 内核版本（附 A/B 活动槽）。

    正常路径只需一次 `getprop` 转储 + 一次 `uname -r`；转储失败时回退
    到逐项读取，保证老系统也能拿到数据。活动槽一并从同一份转储里取，
    状态页无需再单独执行 `getprop ro.boot.slot_suffix`。
    """
    props = getprop_map(runner)

    def value(key):
        return (props.get(key, '') if props else getprop(runner, key)).strip()

    return {
        'model': value('ro.product.model'),
        'device': value('ro.product.device'),
        'release': value('ro.build.version.release'),
        'sdk': value('ro.build.version.sdk'),
        'build': value('ro.build.display.id'),
        'patch': value('ro.build.version.security_patch'),
        'slot': value('ro.boot.slot_suffix'),
        'kernel': runner.shell('uname -r', quiet=True, timeout=15).first().strip(),
    }


def patch_at_or_after(patch, cutoff=FB_PATCH_CUTOFF):
    """安全补丁日期是否 ≥ 切点；格式无法解析时返回 None。

    返回 None 与 False 必须区分：前者是"读不懂"，后者是"确认早于切点"，
    固件评估要据此给出不同结论。
    """
    try:
        parts = tuple(int(x) for x in (patch or '').split('-'))
        cut = tuple(int(x) for x in cutoff.split('-'))
    except ValueError:
        return None
    if len(parts) != 3:
        return None
    return parts >= cut


def firmware_note(baseline):
    """按机型与安全补丁给出"漏洞面是否可能已修补"的结论，返回 (说明, tag)。"""
    desc = '%s %s' % (baseline.get('device', ''), baseline.get('model', ''))
    if not match_k70(desc):
        return ('未识别为红米 K70 Pro（manet），本工具未验证该机型', 'bad')
    patch = baseline.get('patch', '')
    if not patch:
        return ('未读取到安全补丁日期，无法判断漏洞面状态', 'warn')
    patched = patch_at_or_after(patch)
    if patched is None:
        return ('安全补丁格式无法识别：%s' % patch, 'warn')
    if patched:
        return ('安全补丁 %s 晚于 2026-06，Fastboot 注入大概率已修补，'
                '请先按失效预期执行' % patch, 'warn')
    return ('安全补丁 %s 早于 2026-06，Fastboot 注入可能仍可用，需现场验证' % patch, '')


# ---------------------------------------------------------------
#  机型适配标注
# ---------------------------------------------------------------
# 本工具的全部漏洞链与服务调用只在红米 K70 Pro 上实测过。
# getprop 列举的多种属性任一命中即视为 K70 Pro（不同系统版本属性值不一），
# 任一项不符就给出告警，提示用户相关功能对其他机型不保证可用。
# 注意：manet 才是 K70 Pro；vermeer 是红米 K70，2211133C 是小米 13，
# 这两者曾被误写进表里，导致非目标机型被判定为"已识别"。
K70_PRO_MARKERS = ('manet', '23117RK66C', 'K70 Pro')

K70_ADAPT_NOTE = ('本功能仅在红米 K70 Pro 上验证；'
                  '其他机型可能不支持或出现异常，操作前请自行评估风险。')


def match_k70(desc):
    """判断机型描述是否命中红米 K70 Pro 的代号 / 型号 / 市场名。"""
    low = (desc or '').lower()
    return any(marker.lower() in low for marker in K70_PRO_MARKERS)


def _getprop_ok(runner, key, timeout=10):
    """读单个属性；命令失败（无设备 / 未授权）返回 ''。

    直接 getprop() 在 adb 失败时会把 "error: no devices/emulators found"
    当值返回，进而被当成机型描述；这里按退出码过滤。
    """
    res = runner.shell('getprop ' + key, quiet=True, timeout=timeout)
    return res.first().strip() if res.ok else ''


def k70_adapter(runner):
    """读取设备型号，返回 (是否确定为 K70 Pro, 型号描述字符串)。"""
    keys = ('ro.product.model', 'ro.product.device',
            'ro.product.marketname', 'ro.product.vendor.model')
    props = getprop_map(runner)
    parts = []
    for key in keys:
        val = (props.get(key, '') if props else
               _getprop_ok(runner, key)).strip()
        if val and val not in parts:
            parts.append(val)
    desc = ' / '.join(parts) or '未知机型'
    return match_k70(desc), desc


def model_gate(is_k70, desc):
    """机型门禁结论：'ok'（确认是红米 K70 Pro）/ 'mismatch'（确认不是）/ 'unknown'（读不到机型）。

    供模式 3 的单步操作决定是否需要二次确认：读不到机型属性时同样要确认，
    不能当作"匹配"直接放行。
    """
    if desc == '未知机型':
        return 'unknown'
    return 'ok' if is_k70 else 'mismatch'


def model_probe(runner, timeout=15):
    """一次探测机型与 mqsas 状态，返回 dict：is_k70 / desc / is_miui / mqsas。

    供模式 3 单步防护使用：属性转储只跑一次，机型与 MIUI 判定共用同一份；
    mqsas 状态来自 service list。无设备时 desc 为 '未知机型'、其余为 False。
    """
    props = getprop_map(runner, timeout=timeout)
    keys = ('ro.product.model', 'ro.product.device',
            'ro.product.marketname', 'ro.product.vendor.model')
    parts = []
    for key in keys:
        val = (props.get(key, '') if props else
               _getprop_ok(runner, key)).strip()
        if val and val not in parts:
            parts.append(val)
    desc = ' / '.join(parts) or '未知机型'
    miui = (props.get('ro.miui.ui.version.name', '') if props else
            _getprop_ok(runner, 'ro.miui.ui.version.name')).strip()
    res = runner.shell('service list', quiet=True, timeout=timeout)
    return {
        'is_k70': match_k70(desc),
        'desc': desc,
        'is_miui': bool(miui),
        'mqsas': 'miui.mqsas' in res.text,
    }


def is_root(runner):
    """判断是否已获得真实 Root 权限。

    只认真实证据：su 执行 id 后输出 uid=0，或当前 shell 本身 uid=0。
    不再使用 /data/adb/ksud 是否存在、内核模块是否加载之类的旁证——
    这些在"推送了载荷但提权尚未成功"时也会成立，会造成误判。
    """
    res = runner.su('id', quiet=True, timeout=15)
    if res.ok and 'uid=0' in res.text:
        return True
    res = runner.shell('id', quiet=True, timeout=15)
    if 'uid=0' in res.text:
        return True
    return False


def is_admin():
    """当前进程是否以管理员权限运行。"""
    if sys.platform != 'win32':
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def enable_dpi_awareness():
    """声明进程为 DPI 感知，避免高分屏上界面被位图拉伸而发虚。

    必须在创建 Tk 窗口之前调用（窗口创建后再声明不会生效）。Windows 8.1+
    走 shcore.SetProcessDpiAwareness(1)（系统级感知，不随显示器切换），
    更老的系统退回 user32.SetProcessDPIAware()。非 Windows 平台或调用失败
    返回 False，不影响启动。
    """
    if sys.platform != 'win32':
        return False
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return True
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:
        return False


# 提权重启时传给新实例的命令行标记：新实例据此跳过单实例询问，
# 因为旧实例会在提权成功后自行退出，不需要（也不应该）被强制结束。
ELEVATED_FLAG = '--elevated'


def relaunch_as_admin():
    """以管理员权限重新启动当前程序（触发 UAC 提权）。

    返回 (是否已发起, 说明)：
      - 成功发起：返回 (True, '')，调用方应随后彻底退出当前实例。
      - 用户取消 UAC 或失败：返回 (False, 原因)。

    打包为 exe 时用 sys.executable；开发态（python 运行 .py）时用
    ShellExecuteW 重新以管理员身份拉起 python 并带上原脚本参数。

    开发态务必使用【绝对路径】的脚本并显式指定工作目录，否则提权后
    新进程的工作目录会变（继承系统目录），相对路径的 main.py 找不到，
    导致新实例启动失败。

    额外附带 ELEVATED_FLAG 参数：新实例据此跳过"是否结束旧实例"的单实例
    询问。提权是"旧实例主动让位"的场景——旧实例会在本函数成功后自行退出，
    若新实例仍去询问并强杀旧实例，就会出现新旧互相打断、"关了又开"的错乱。
    """
    if sys.platform != 'win32':
        return False, '仅支持 Windows 平台提权。'
    if is_admin():
        return False, '当前已是管理员权限。'
    import ctypes
    try:
        if getattr(sys, 'frozen', False):
            # 已打包：直接提权重启 exe，工作目录设为 exe 所在目录
            exe = os.path.abspath(sys.executable)
            params = ELEVATED_FLAG
            workdir = os.path.dirname(exe)
        else:
            # 开发态：提权重启 python 并传入原脚本（转为绝对路径）
            exe = os.path.abspath(sys.executable)
            script = os.path.abspath(sys.argv[0])
            rest = ' '.join('"%s"' % a for a in sys.argv[1:])
            params = ' '.join(p for p in ('"%s"' % script, rest, ELEVATED_FLAG) if p)
            workdir = os.path.dirname(script)
        # SW_SHOWNORMAL = 1；lpOperation = 'runas' 触发 UAC；
        # lpDirectory 显式指定新进程的工作目录，避免继承系统目录。
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, 'runas', exe, params, workdir, 1)
        # 返回值 > 32 表示成功发起；<= 32 为错误码（如用户取消为 5）
        if ret > 32:
            return True, ''
        return False, '提权请求被取消或失败（错误码 %d）。' % ret
    except Exception as exc:
        return False, '提权失败：%s' % exc


# 单实例互斥由 gui/single_instance.py 统一负责（启动器 roottool.pyw 调用），
# 此处不再重复实现，避免两套互斥机制互相干扰。


_KSU_PKG = 'me.weishu.kernelsu'


class ProbeFacts:
    """Root / KernelSU 探测所需的原始事实：按需读取并缓存。

    状态页会连续调用 probe_root() 与 probe_ksu()；若两者各自执行
    `ls /sys/module/`、`test -x /data/adb/ksud`、`getenforce` 等命令，
    就会出现重复的 adb 往返（慢设备上每次几十毫秒）。传入同一个
    ProbeFacts 实例即可共用结果，同时仍然"用到才读"——探测在拿到
    决定性证据后会短路，不会白白多跑命令。
    """

    def __init__(self, runner):
        self.runner = runner
        self._cache = {}

    def _get(self, key, loader):
        if key not in self._cache:
            self._cache[key] = loader()
        return self._cache[key]

    @property
    def su_id(self):
        """`su -c id` 的结果（最权威的 Root 判据）。"""
        return self._get('su_id', lambda: self.runner.su('id', quiet=True, timeout=15))

    @property
    def shell_id(self):
        """当前 adb shell 自身的 `id` 结果。"""
        return self._get('shell_id', lambda: self.runner.shell('id', quiet=True, timeout=15))

    @property
    def su_path(self):
        """su 二进制路径（找不到为空串）。"""
        return self._get('su_path', lambda: self.runner.shell(
            'which su || command -v su || ls /system/bin/su /system/xbin/su /sbin/su 2>/dev/null',
            quiet=True, timeout=15).first())

    @property
    def ksud_exists(self):
        """ksud 载荷是否可执行。"""
        return self._get('ksud', lambda: self.runner.shell(
            'test -x /data/adb/ksud', quiet=True, timeout=15).ok)

    @property
    def kernel_modules(self):
        """`ls /sys/module/` 的小写文本（判断 kernelsu 是否加载）。"""
        return self._get('modules', lambda: self.runner.shell(
            'ls /sys/module/', quiet=True, timeout=15).text.lower())

    @property
    def selinux(self):
        """`getenforce` 首行（Permissive / Enforcing / 空）。"""
        return self._get('selinux', lambda: self.runner.shell(
            'getenforce', quiet=True, timeout=15).first().strip())

    @property
    def ksu_packages(self):
        """`pm list packages` 全文（判断 KernelSU 管理器包）。"""
        return self._get('packages', lambda: self.runner.shell(
            'pm list packages', quiet=True, timeout=25).text)

    @property
    def adb_dir_exists(self):
        """/data/adb 目录是否存在（KernelSU 运行痕迹的弱旁证）。"""
        return self._get('adb_dir', lambda: self.runner.shell(
            'test -d /data/adb', quiet=True, timeout=15).ok)


def probe_root(runner, facts=None):
    """多方式探测 Root 状态。

    返回 (状态, 依据, tag, 明细列表)：
      - 状态：'已获取' / '疑似已获取（未确认）' / '未获取'
      - 依据：一句话说明
      - tag：'ok' / 'warn' / 'bad'
      - 明细：[(方式, 结果描述, 是否命中布尔值)]

    权威口径与 is_root 保持一致：只有真实 uid=0 证据才判"已获取"，
    其余（su 二进制存在、内核模块加载、SELinux 宽松）均只作旁证。
    facts 可用于与 probe_ksu 共用同一批设备读取结果。
    """
    facts = facts or ProbeFacts(runner)
    detail = []
    # 方式 1：su -c id（最权威）
    res = facts.su_id
    su_uid = res.ok and 'uid=0' in res.text
    detail.append(('su -c id', '返回 uid=0' if su_uid else '未返回 uid=0', su_uid))
    # 方式 2：当前 shell 自身 uid（部分开发版/root shell 下直接即为 0）
    shell_uid = 'uid=0' in facts.shell_id.text
    detail.append(('adb shell id', '返回 uid=0' if shell_uid else '未返回 uid=0', shell_uid))
    if su_uid or shell_uid:
        return '已获取', 'su/shell 返回 uid=0', 'ok', detail

    # 方式 3：su 二进制是否存在（旁证）
    su_path = facts.su_path
    has_su = bool(su_path)
    detail.append(('su 二进制', su_path or '未找到', has_su))

    # 方式 4：KernelSU 载荷（旁证）
    has_ksud = facts.ksud_exists
    detail.append(('KernelSU 载荷', '/data/adb/ksud 存在' if has_ksud else '不存在', has_ksud))

    # 方式 5：内核模块（旁证）
    has_kmod = 'kernelsu' in facts.kernel_modules
    detail.append(('内核模块', 'kernelsu 已加载' if has_kmod else '未发现 kernelsu', has_kmod))

    # 方式 6：SELinux 是否宽松（旁证）
    sel = facts.selinux
    is_perm = sel.lower() == 'permissive'
    detail.append(('SELinux', '%s' % (sel or '未知'), is_perm))

    if has_ksud:
        return '疑似已获取（未确认）', '/data/adb/ksud 存在（旁证，不代表已提权）', 'warn', detail
    if has_kmod:
        return '疑似已获取（未确认）', '内核模块 kernelsu 已加载（旁证）', 'warn', detail
    if is_perm:
        return '疑似已获取（未确认）', 'SELinux 处于 Permissive（旁证）', 'warn', detail
    return '未获取', 'su 与 shell 均未返回 uid=0', 'bad', detail


def probe_ksu(runner, facts=None):
    """多方式探测 KernelSU 是否已加载。

    返回 (状态, 依据, tag, 明细列表)，明细同 probe_root。
    只要管理器包存在即认为"已安装"；载荷/内核模块存在即认为"已加载"。
    facts 可用于与 probe_root 共用同一批设备读取结果。
    """
    facts = facts or ProbeFacts(runner)
    detail = []
    # 方式 1：管理器包
    has_pkg = _KSU_PKG in facts.ksu_packages
    detail.append(('管理器包', _KSU_PKG if has_pkg else '未安装', has_pkg))
    if has_pkg:
        return '已安装（管理器存在）', '检测到包 %s' % _KSU_PKG, 'ok', detail

    # 方式 2：内核模块
    has_kmod = 'kernelsu' in facts.kernel_modules
    detail.append(('内核模块', 'kernelsu 已加载' if has_kmod else '未发现 kernelsu', has_kmod))
    if has_kmod:
        return '已加载（内核模块）', '内核模块 kernelsu 已加载', 'ok', detail

    # 方式 3：ksud 载荷
    has_ksud = facts.ksud_exists
    detail.append(('ksud 载荷', '/data/adb/ksud 存在' if has_ksud else '不存在', has_ksud))
    if has_ksud:
        return '已加载（LKM 模式）', '/data/adb/ksud 存在', 'ok', detail

    # 方式 4：/data/adb 目录（弱旁证）
    has_dir = facts.adb_dir_exists
    detail.append(('/data/adb 目录', '存在' if has_dir else '不存在', has_dir))
    if has_dir:
        return '疑似已加载（目录存在）', '/data/adb 目录存在', 'warn', detail

    return '未检测到', '未发现管理器包 / 内核模块 / ksud 载荷', 'bad', detail


def preflight():
    """启动自检：返回 (ok, 问题列表)。"""
    problems = []
    for name in ('adb', 'fastboot'):
        if not find_tool(name):
            problems.append('未找到 %s.exe，请放入工具目录或加入 PATH。' % name)
    ksud = find_ksud()
    if not ksud:
        problems.append('工具目录（或 tools/）下缺少 ksud 文件。')
    else:
        try:
            if os.path.getsize(ksud) == 0:
                problems.append('ksud 文件为空，请重新解压完整工具包。')
        except OSError:
            problems.append('无法读取 ksud 文件，请检查磁盘权限。')
    return (not problems), problems


# ---------------------------------------------------------------
#  Android 信息读取
# ---------------------------------------------------------------
def getprop(runner, key, timeout=15):
    return runner.shell('getprop ' + key, quiet=True, timeout=timeout).first()


# getprop 无参转储的每行形如 "[ro.product.device]: [manet]"。
_PROP_RE = re.compile(r'^\[([^\]]+)\]: \[(.*)\]$')


def getprop_map(runner, timeout=15):
    """一次 `getprop` 转储读取全部属性；解析失败返回空字典。

    状态页一次要读 5~6 个属性，逐项执行会多出几秒；转储失败时调用方
    回退到逐项 getprop，保证老系统也能工作。
    """
    res = runner.shell('getprop', quiet=True, timeout=timeout)
    props = {}
    for line in res.lines:
        match = _PROP_RE.match(line.strip())
        if match:
            props[match.group(1)] = match.group(2)
    return props


def list_modules(runner):
    """返回已安装模块的目录名列表。

    仅保留通过白名单校验的目录名——这些名字随后会被拼入 su 命令，
    若放任 `ls` 输出直接透传，恶意模块可借助特殊目录名实现命令注入。
    """
    res = runner.su('ls /data/adb/modules/', quiet=True, timeout=20)
    if not res.ok:
        return []
    out = []
    for line in res.lines:
        name = line.strip()
        if name and valid_module_name(name):
            out.append(name)
    return out


def read_module_name(runner, folder):
    """读取模块的显示名（module.prop 中的 name）。"""
    if not valid_module_name(folder):
        return ''
    res = runner.su('cat /data/adb/modules/%s/module.prop' % folder,
                    quiet=True, timeout=15)
    for line in res.lines:
        if line.startswith('name='):
            return line[5:].strip()
    return ''


def read_module_names(runner):
    """一次 su 读取全部模块的显示名，返回 {目录名: 名称}。

    模块页 / 备份 / Zygisk 扫描都要读 name，逐模块 `cat module.prop` 会变成
    N 次 adb 往返（N=10~30 时相当可观）。这里用一条 shell 循环批量读取；
    命令失败、缺 grep/cut 或某行没有解析出名称时都不写入结果，
    调用方会回退到逐模块读取，保证精简 ROM 上也能工作。
    """
    cmd = ('for d in /data/adb/modules/*; do '
           '[ -f "$d/module.prop" ] || continue; '
           "n=$(grep -m1 '^name=' \"$d/module.prop\" 2>/dev/null | cut -d= -f2-); "
           'echo "${d##*/}|$n"; done')
    res = runner.su(cmd, quiet=True, timeout=25)
    if not res.ok:
        return {}
    names = {}
    for line in res.lines:
        folder, _, name = line.partition('|')
        folder = folder.strip()
        name = name.strip()
        if name and valid_module_name(folder):
            names[folder] = name
    return names


def list_module_names(runner):
    """返回 [(目录名, 显示名)]：名称批量读取，缺失项逐模块回退。"""
    folders = list_modules(runner)
    names = read_module_names(runner)
    out = []
    for folder in folders:
        name = names.get(folder)
        if name is None:
            name = read_module_name(runner, folder)
        out.append((folder, name))
    return out


def module_state(runner, folder):
    """读取模块状态，返回 'enabled' / 'disabled' / 'removed'。

    KernelSU / Magisk 约定：
      /data/adb/modules/<模块>/disable  —— 存在则被禁用（重启后不加载，文件保留）
      /data/adb/modules/<模块>/remove   —— 存在则标记为待删除（重启后由管理器清理）
    """
    if not valid_module_name(folder):
        return 'enabled'
    base = '/data/adb/modules/%s' % folder
    if runner.su('test -f %s/remove' % base, quiet=True, timeout=15).ok:
        return 'removed'
    if runner.su('test -f %s/disable' % base, quiet=True, timeout=15).ok:
        return 'disabled'
    return 'enabled'


def _module_markers(runner):
    """批量读取 remove / disable 标记，返回 (removed, disabled, ok)。

    用一条 find 覆盖全部模块，避免每个模块两次 su 调用；find 不可用或
    命令失败时 ok=False，由调用方回退到逐模块探测。
    """
    res = runner.su('find /data/adb/modules -maxdepth 2 -name remove -o '
                    '-name disable 2>/dev/null', quiet=True, timeout=20)
    if not res.ok:
        return set(), set(), False
    removed, disabled = set(), set()
    for line in res.lines:
        parts = line.strip().split('/')
        if len(parts) < 2:
            continue
        name, marker = parts[-2], parts[-1]
        if not valid_module_name(name):
            continue
        if marker == 'remove':
            removed.add(name)
        elif marker == 'disable':
            disabled.add(name)
    return removed, disabled, True


def list_module_states(runner):
    """返回 [(folder, name, state)]。

    显示名用一条 shell 循环批量读取，remove / disable 标记用一条 find
    批量读取；只有对应批量查询失败时才回退到逐模块 su 的老路径，
    保证精简 ROM 上也能工作。
    """
    pairs = list_module_names(runner)
    if not pairs:
        return []
    removed, disabled, batch_ok = _module_markers(runner)
    out = []
    for folder, name in pairs:
        if folder in removed:
            state = 'removed'
        elif folder in disabled:
            state = 'disabled'
        elif batch_ok:
            state = 'enabled'
        else:
            state = module_state(runner, folder)
        out.append((folder, name, state))
    return out


# 模块名安全校验：只允许字母、数字、下划线、连字符、点，且不含 ..
_MODULE_RE = re.compile(r'^[A-Za-z0-9_.-]+$')


def valid_module_name(name):
    if not name or '..' in name:
        return False
    return bool(_MODULE_RE.match(name))


# 模块状态的展示名：备份文本与模块页共用，避免两处措辞不一致。
MODULE_STATE_LABEL = {
    'enabled': '已启用',
    'disabled': '已禁用',
    'removed': '待删除',
}


def module_state_label(state):
    """把模块状态码翻译成中文展示名（未知状态原样返回）。"""
    return MODULE_STATE_LABEL.get(state, state or '')


def module_backup_lines(states):
    """把 [(folder, name, state)] 格式化成备份文本行。

    三列制表符分隔：目录名 / 显示名 / 状态。带上状态是为了故障后能对照
    "当时哪些模块被禁用或待删除"，而不只是知道装过什么。
    """
    return ['%s\t%s\t%s' % (folder, name or '', module_state_label(state))
            for folder, name, state in states]


# Xposed 模块标识：包名（含点）或模块目录名，允许字母/数字/下划线/连字符/点，
# 但不能以点开头或结尾，且不含连续的 ".."（避免路径穿越）。
# 该值会被拼入 root 命令，故必须严格白名单，杜绝 shell 元字符注入。
_XP_ID_RE = re.compile(r'^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*$')


def valid_xposed_id(name):
    if not name:
        return False
    return bool(_XP_ID_RE.match(name))


# ---------------------------------------------------------------
#  重启控制
# ---------------------------------------------------------------
def soft_reboot(runner):
    """软重启：只重启 Android 用户空间框架，不切断电源。

    依次尝试多种方式，任一成功即返回 (True, 命中的命令, 尝试明细)：
      1. setprop ctl.restart zygote —— 重启 zygote，系统框架整体重启
      2. svc power reboot userspace —— Android 官方软重启入口
    该操作不清缓存、不断电，通常 10~30 秒恢复，可让模块 / Root 服务重新加载。
    全部失败时返回 (False, '', 尝试明细)，供调用方把"试过哪些方式"透出给用户。
    """
    methods = (
        "setprop ctl.restart zygote",
        "svc power reboot userspace",
    )
    tried = []
    for cmd in methods:
        r = runner.su(cmd, quiet=True, timeout=30)
        tried.append((cmd, r.ok))
        if r.ok:
            return True, cmd, tried
    return False, '', tried


def _reboot_cmd(runner, target):
    """下发重启到指定目标，兼容普通系统与第三方 Recovery。

    普通系统：adb reboot <target> 直接生效。
    第三方 Recovery（TWRP 等）：adbd 以 root 运行，状态为 recovery，
    直接 reboot 同样可用，但偶发需要 shell 形式，故加兜底。
    失败时把原始回显（more than one device / unauthorized / offline）
    透出到界面：quiet=True 时回显只进会话日志，用户只看到笼统的失败。
    """
    args = ['adb', 'reboot'] + ([target] if target else [])
    res = runner.run(args, quiet=True, timeout=20)
    if res.ok:
        return True
    emit = getattr(runner, 'emit', None)
    if emit and res.first():
        emit('[失败原因] %s' % res.first())
    cmd = 'reboot ' + target if target else 'reboot'
    return runner.shell(cmd, quiet=True, timeout=20).ok


def full_reboot(runner):
    """完整重启手机（等价于手动关机再开机）。"""
    return _reboot_cmd(runner, '')


def reboot_recovery(runner):
    """重启到 Recovery 模式。"""
    return _reboot_cmd(runner, 'recovery')


def reboot_bootloader(runner):
    """重启到 Fastboot / bootloader 模式。"""
    return _reboot_cmd(runner, 'bootloader')


def reboot_edl(runner):
    """重启到 EDL（高通 9008 深度刷机模式）。

    小米 / 红米机型常见：进入后窗口将无法识别设备（无 adb / fastboot），
    需借助特定工具与 9008 驱动进行底层刷写。部分机型/固件会忽略该指令。

    返回 True 只代表 adbd 接受了指令，真实去向由 edl_verdict() 判定。
    """
    # 旧实现会在失败后写 /sys/kernel/reboot/reason 兜底，但该节点只是
    # 重启原因记录，写它不会进 9008（真机验证为无效动作），已移除。
    return _reboot_cmd(runner, 'edl')


def power_off(runner):
    """关机（断开电源），recovery 下用 shell 兜底。"""
    if runner.run(['adb', 'shell', 'reboot', '-p'], quiet=True, timeout=20).ok:
        return True
    return runner.shell('reboot -p', quiet=True, timeout=20).ok


EDL_OFFLINE_TIMEOUT = 15
EDL_COMEBACK_TIMEOUT = 30
EDL_STILL_ONLINE = 'still-online'
EDL_IGNORED = 'ignored'
EDL_OFFLINE = 'offline'
EDL_CANCELLED = 'cancelled'


def edl_verdict(runner, ctl=None, offline_timeout=EDL_OFFLINE_TIMEOUT,
                comeback_timeout=EDL_COMEBACK_TIMEOUT, interval=3,
                sleep=None):
    """EDL 指令下发后判定设备去向，返回 EDL_* 常量之一。

    `adb reboot edl` 返回 0 只代表"指令被 adbd 接受"，并不代表设备真的进了
    9008：bootloader 已锁或未获 EDL 授权的机型会直接忽略，表现为普通重启。
    实测红米 K70 Pro（锁 BL）就是如此，故下发后再看一眼：
      · 一直在线（offline_timeout 内没掉线）→ EDL_STILL_ONLINE，指令没生效
      · 掉线后又以 adb 身份回来（comeback_timeout 内）→ EDL_IGNORED，被忽略
      · 掉线后一直没回来 → EDL_OFFLINE，大概率已进入 9008 或关机
    sleep 取可中断等待，用户取消时返回 EDL_CANCELLED。
    """
    sleep = sleep or sleep_cancellable
    waited = 0
    while waited < offline_timeout:
        if sleep(ctl, interval):
            return EDL_CANCELLED
        waited += interval
        if not runner.run(['adb', 'get-state'], quiet=True, timeout=5).ok:
            break
    else:
        return EDL_STILL_ONLINE

    waited = 0
    while waited < comeback_timeout:
        if sleep(ctl, interval):
            return EDL_CANCELLED
        waited += interval
        if runner.run(['adb', 'get-state'], quiet=True, timeout=5).ok:
            return EDL_IGNORED
    return EDL_OFFLINE


# ---------------------------------------------------------------
#  Fastboot 去向判定
# ---------------------------------------------------------------
# 超时取 20 秒：实测 adb reboot bootloader 到 fastboot devices 可见约 3~8 秒，
# 20 秒覆盖慢速 USB / 首次驱动加载的余量，又不让用户干等太久。
# 界面可调（模式 11 →「Fastboot 去向判定超时」），持久化在 ui-state.json，
# 取值夹在 MIN / MAX 之间；非法值由 clamp_fastboot_timeout 回落默认。
FASTBOOT_WAIT_TIMEOUT = 20
FASTBOOT_TIMEOUT_MIN = 5
FASTBOOT_TIMEOUT_MAX = 60
# 下发后至少等这么久才采信 adb get-state 的"仍在线"：刚下发时 adbd 尚未退出，
# 立刻探测会误判成"回了系统"。超过该宽限期仍在线才判定指令被忽略。
FASTBOOT_ADB_GRACE = 3
FASTBOOT_ENTERED = 'entered'
FASTBOOT_BACK_TO_ADB = 'back-to-adb'
FASTBOOT_NOT_ENTERED = 'not-entered'
FASTBOOT_CANCELLED = 'cancelled'


def clamp_fastboot_timeout(value):
    """校验可调的 Fastboot 判定超时（秒）：非法值回落默认，越界夹到边界。"""
    try:
        n = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return FASTBOOT_WAIT_TIMEOUT
    return max(FASTBOOT_TIMEOUT_MIN, min(FASTBOOT_TIMEOUT_MAX, n))


def fastboot_serial_present(runner, timeout=5):
    """当前是否有 fastboot / fastbootd 设备在线，返回其序列号或 ''。"""
    res = runner.run(['fastboot', 'devices'], quiet=True, timeout=timeout)
    for line in res.lines:
        parts = line.split()
        if len(parts) >= 2 and parts[1].lower() in ('fastboot', 'fastbootd'):
            return parts[0]
    return ''


def fastboot_verdict(runner, ctl=None, timeout=FASTBOOT_WAIT_TIMEOUT,
                     interval=1, grace=FASTBOOT_ADB_GRACE, sleep=None):
    """adb reboot bootloader 下发后确认设备是否真的进了 Fastboot。

    adb reboot 返回 0 只代表 adbd 接受了指令：部分机型会忽略并重启回系统，
    设备立即断链时 adb 也可能返回 error: closed。故下发后轮询确认：
      · 探测到 fastboot 设备 → 立即 FASTBOOT_ENTERED
      · 超过 grace 秒后 adb get-state 又成功 → 立即 FASTBOOT_BACK_TO_ADB
        （设备回了系统，不必等满 timeout）
      · 超时仍未探测到 → 按 adb 是否在线区分 FASTBOOT_BACK_TO_ADB /
        FASTBOOT_NOT_ENTERED（驱动 / 线缆 / 仍在重启）
    sleep 取可中断等待，用户取消时返回 FASTBOOT_CANCELLED。
    """
    sleep = sleep or sleep_cancellable
    waited = 0
    while waited < timeout:
        if sleep(ctl, interval):
            return FASTBOOT_CANCELLED
        waited += interval
        if fastboot_serial_present(runner):
            return FASTBOOT_ENTERED
        if waited >= grace and runner.run(['adb', 'get-state'],
                                          quiet=True, timeout=5).ok:
            return FASTBOOT_BACK_TO_ADB
    if runner.run(['adb', 'get-state'], quiet=True, timeout=5).ok:
        return FASTBOOT_BACK_TO_ADB
    return FASTBOOT_NOT_ENTERED


# ---------------------------------------------------------------
#  Zygisk 框架探测与激活（兼容 NeoZygisk 与 Zygisk Next）
# ---------------------------------------------------------------
# 具体实现已拆分到同目录 zygisk_core.py（便于单文件维护），此处仅做转发，
# 使既有 `core.xxx` 调用保持零改动。模块内常量与函数清单见 zygisk_core.py。
from zygisk_core import *  # noqa: F401,F403
from zygisk_core import (  # noqa: F401 - 显式列出以便静态检查与 IDE 补全
    ZYGISK_MODULE,
    ZYGISK_MODULE_DIR,
    ZYGISK_NEO_BIN,
    ZYGISK_NEO_TMP,
    ZYGISK_NEO_PROP,
    ZYGISK_NEXT_BIN,
    ZYGISK_NEXT_BIN64,
    ZYGISK_NEXT_PROC,
    ZYGISK_MONITOR_LOG,
    ZY_NONE,
    ZY_NEO,
    ZY_NEXT,
    ZY_LABEL,
    detect_zygisk,
    zygisk_monitor_running,
    zygisk_read_prop,
    zygisk_status,
    zygisk_zygote_count,
    start_zygisk_daemon,
    zygote64_pid,
    zygote_injected,
    restart_zygote,
)



# ---------------------------------------------------------------
#  Xposed 框架检测
# ---------------------------------------------------------------
# 具体实现已拆分到同目录 xposed_core.py（便于单文件维护），此处仅做转发，
# 使既有 `core.xxx` 调用保持零改动。模块内常量与函数清单见 xposed_core.py。
from xposed_core import *  # noqa: F401,F403
from xposed_core import (  # noqa: F401 - 显式列出以便静态检查与 IDE 补全
    XP_NONE,
    XP_VECTOR,
    XP_LSPOSED,
    XP_ORIGINAL,
    XP_ORIGINAL_INSTALLED,
    XP_CLI,
    VECTOR_MODULE_DIR,
    XP_VECTOR_CLI_PATHS,
    XP_LOG_DIR,
    XP_ORIG_CONF,
    XP_ORIG_LIST,
    XP_ORIG_DISABLED,
    valid_xposed_id,
    valid_scope_target,
    detect_xposed,
    xposed_original_lists,
    xposed_fd_attached,
    xposed_module_list,
    xposed_hook_evidence,
    xposed_module_scope,
    xposed_scope_list,
    xposed_scope_add,
    xposed_scope_remove,
    xposed_vectord_running,
)


# ---------------------------------------------------------------
#  异步任务
# ---------------------------------------------------------------
class Task:
    """把一段耗时逻辑放到后台线程，避免界面卡死。

    用法：
        Task(fn).start()          # fn(ctl) 在后台执行
        Task(fn, on_done=cb)      # 完成后在主线程由 UI 自行调度
    ctl.cancelled 可被 UI 置位以实现中断。
    """

    def __init__(self, fn, on_done=None, on_error=None):
        self.fn = fn
        self.on_done = on_done
        self.on_error = on_error
        self.cancelled = False
        self.thread = None
        # 后台异常会记录在这里：没有 on_error 时也不再"凭空消失"，
        # 便于调试与单测断言（GUI 主流程都传了 on_error）。
        self.error = None

    def start(self):
        self.thread = threading.Thread(target=self._wrap, daemon=True)
        self.thread.start()

    def _wrap(self):
        try:
            result = self.fn(self)
            if self.on_done:
                self.on_done(result)
        except Exception as exc:  # noqa: BLE001 - 后台线程需兜底
            self.error = exc
            if self.on_error:
                self.on_error(exc)

    def cancel(self):
        self.cancelled = True


def sleep_cancellable(ctl, seconds, step=0.2):
    """可中断的等待：按 step 轮询多次，一旦 ctl.cancelled 就立即返回。

    返回 True 表示等待被取消提前结束，False 表示完整睡满 seconds。
    ctl 为 None 或无 cancelled 属性时退化为 time.sleep。
    供各模式模块共享，避免在 UI 模块之间互相 import。
    """
    if ctl is None or not hasattr(ctl, 'cancelled'):
        time.sleep(seconds)
        return False
    remain = float(seconds)
    while remain > 0:
        if ctl.cancelled:
            return True
        chunk = step if remain > step else remain
        time.sleep(chunk)
        remain -= chunk
    return ctl.cancelled
