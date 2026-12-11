"""Windows game profiles for offline recording. Unknown executables are rejected."""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field, replace
from pathlib import Path


@dataclass(frozen=True)
class BuildProfile:
    id: str
    description: str
    exe_name: str
    pe_timestamp: int
    size_of_image: int
    # 副本 game/ 里必须存在的文件（GameCopy.check 逐个算 sha256）
    binaries: tuple
    # 存档目录（相对用户目录；DLL 会话 = <副本>/profile/<它>）
    save_subdir: str
    # mod 开局时拷出的存档文件（IRR_SAVE_FILES）；Python 快照/核对也用它
    save_copy_files: tuple
    # 启动前必须写进副本存档目录 options.ini 的键（永久生效，会话结束不还原），写完回读核对
    required_options: dict = field(default_factory=dict)
    # 副本 game/steam_appid.txt 必须是这个内容（None = 不需要）
    steam_appid: str | None = None
    # ButtonAction.ACTION_RESTART（R 键重开；replay_run 注入它的全局查询）
    action_restart: int = 16
    # 菜单暂停：MENUBACK、PAUSE（两个构建相同）
    menu_open_actions: tuple = (15, 12)
    # 不带 DLL 的会话是否允许（会写真实 Documents 存档）
    allow_no_dll: bool = True
    # 启动这个构建的副本前必须设置的环境变量（None = 不需要）
    launch_gate_env: str | None = None
    # 真实用户存档目录是否本来就存在（RealDocsWatcher 改为监视文件变化而不是"目录是否出现"）
    real_save_preexisting: bool = False
    static_only: bool = False
    # phase19：测试/回放进程（Session 默认）给游戏进程设的环境变量：菜单开出的自然局改成 custom seed 局（A1）、
    # Steam 统计/成就写入变成空操作（A2）。真人录制不设（run_recording CLI 传 test_safety=False）。空 = 不需要（J746）
    test_safety_env: dict = field(default_factory=dict)
    # phase20：控制台关闭后再过几次主循环迭代状态才回 0（J460 Console::Update，DAT_00baa848 = 14.0f）。非 None = 回放在录制的
    # 同一次迭代经 rr_mt.dll 开/关真实控制台（replay_run.console_ctl_plans、RR_MT_CONSOLECTL=1）；None = 不用（J746 走菜单暂停注入）
    console_close_iters: int | None = None

    def real_save_dir(self, userprofile=None) -> Path:
        return Path(userprofile or os.environ.get('USERPROFILE', '')) / self.save_subdir


_J746_SAVE_FILES = ('gamestate1.dat', 'gamestate2.dat', 'gamestate3.dat', 'persistentgamedata1.dat', 'persistentgamedata2.dat',
                    'persistentgamedata3.dat', 'options.ini')

J746 = BuildProfile(
    id='j746',
    description='Repentance v1.7.8a.J746 offline GOG x86',
    exe_name='isaac-ng_repentance.exe',
    pe_timestamp=0x624393F6,
    size_of_image=8540160,
    binaries=('isaac-ng_repentance.exe', 'Galaxy.dll', 'Lua5.3.3r.dll'),
    save_subdir='Documents/My Games/Binding of Isaac Repentance (Galaxy)',
    save_copy_files=_J746_SAVE_FILES,
)

# J460：存档目录 = 用户目录 + "Documents/" + "My Games/" + "Binding of Isaac Repentance+/"（FUN_009a9510，RVA 0x5A9510：
# userenv!GetUserProfileDirectoryA，失败再 getenv USERPROFILE、HOMEDRIVE+HOMEPATH）。本地文件名 "%spersistentgamedata%d.dat"
# / "%sgamestate%d.dat" / "%srep+rerunstate%d.dat"（Manager_LoadPersistentData 0x559E70、Manager_LoadGameState 0x559FA0）；
# "rep+persistentgamedata%d.dat" / "rep+gamestate%d.dat" 是 Steam Cloud（ISteamRemoteStorage）里的文件名，只在
# options.ini SteamCloud=1（默认 1，FUN_00924440 读 "SteamCloud" 默认值 1）且 Steam 接口可用时使用 -> 隔离副本必须 SteamCloud=0。
# TryImportSave 默认 0（同一函数），强制 0 防止从别的存档导入。
J460 = BuildProfile(
    id='j460',
    description='Repentance+ v1.9.7.17.J460 Steam x86 (buildid 22878971)',
    exe_name='isaac-ng.exe',
    pe_timestamp=0x69E6E3A7,
    size_of_image=0x0092C000,
    binaries=('isaac-ng.exe', 'Lua5.3.3r.dll', 'steam_api.dll', 'steam_appid.txt'),
    save_subdir='Documents/My Games/Binding of Isaac Repentance+',
    save_copy_files=_J746_SAVE_FILES[:-1] + ('rep+rerunstate1.dat', 'rep+rerunstate2.dat', 'rep+rerunstate3.dat', 'options.ini'),
    required_options={'SteamCloud': '0', 'TryImportSave': '0'},
    steam_appid='250900',
    action_restart=18,      # J460 enums.lua：FULLSCREEN 16、MUTE 17、RESTART 18（J746：RESTART 16、FULLSCREEN 17、MUTE 18）
    allow_no_dll=False,     # 不带 DLL 会写真实 Rep+ 存档（以及 Steam Cloud），不允许
    launch_gate_env='IRR_ALLOW_J460_LAUNCH',
    real_save_preexisting=True,
    static_only=False,
    # 0x52525252：任意非 0 的固定种子（菜单局/预备局用；harness 与回放的正式局仍由 `seed` 命令开出，与以前相同）
    test_safety_env={'RR_MT_START_SEED': '0x52525252', 'RR_MT_NOSTEAMSTATS': '1'},
    console_close_iters=14,
)

J514 = replace(J460, id='j514', description='Repentance+ 1.9.7.20.J514（离线录制 / 种子局引擎重放）',
               pe_timestamp=1795651007, size_of_image=9781248, console_close_iters=None,
               launch_gate_env='IRR_ALLOW_J514_LAUNCH', test_safety_env={})
BUILDS = {b.id: b for b in (J746, J460, J514)}
DEFAULT = J746


def get(name=None) -> BuildProfile:
    """name = None / '' -> j746（默认）；未知名字抛 ValueError。"""
    if name in (None, ''):
        return DEFAULT
    if isinstance(name, BuildProfile):
        return name
    try:
        return BUILDS[str(name).lower()]
    except KeyError:
        raise ValueError(f'未知构建 {name!r}（可选 {sorted(BUILDS)}）') from None


def pe_identity(exe_path):
    """(PE TimeDateStamp, SizeOfImage)；只读文件头。"""
    with open(exe_path, 'rb') as f:
        head = f.read(4096)
    pe = struct.unpack_from('<I', head, 0x3C)[0]
    if head[pe:pe + 4] != b'PE\0\0':
        raise ValueError(f'{exe_path} 不是 PE 文件')
    ts = struct.unpack_from('<I', head, pe + 8)[0]
    size = struct.unpack_from('<I', head, pe + 24 + 56)[0]
    return ts, size


def detect_exe(exe_path):
    """按 PE 时间戳 + SizeOfImage 返回 BuildProfile；不认识返回 None。"""
    ts, size = pe_identity(exe_path)
    for b in BUILDS.values():
        if b.pe_timestamp == ts and b.size_of_image == size:
            return b
    return None


def build_of_header(header) -> BuildProfile:
    """录制文件 header -> 构建。0.5.2 起 header.build（mod build.lua）：dll = "j460" 或 lua = "repplus" -> j460；
    没有 header.build 的旧录制（0.5.1 及以前）一律是 J746。"""
    b = (header or {}).get('build') or {}
    if b.get('mode') in ('passive-j514','checkpoint-j514-v1'):
        return J514
    if b.get('dll') == 'j460' or b.get('lua') == 'repplus':
        return J460
    return J746


def launch_allowed(build: BuildProfile, environ=None):
    """(允许, 原因)。J460 需要显式环境变量（实机阶段的用户许可）；J746 恒允许。"""
    env = os.environ if environ is None else environ
    if build.launch_gate_env and env.get(build.launch_gate_env) != '1':
        return False, (f'{build.id} 副本的启动被拦住：需要环境变量 {build.launch_gate_env}=1（Repentance+ 实机阶段需要用户许可；'
                       f'共享 Steam 账号，本机启动会把远端踢下线。见 docs/REPPLUS_PORT.md §6）')
    return True, None
