"""Portable launcher. No network requests; all game and session data stay on this computer."""
import argparse
import datetime
import os
from pathlib import Path
import re
import shutil
import sys
import uuid
import winreg

import irr_build
import irr_config
import run_recording as rr

ROOT = irr_config.REPO_ROOT
DATA = ROOT / 'Recordings'
GAME_FILES = '''isaac-ng.exe isaac-ng_repentance.exe Galaxy.dll Lua5.3.3r.dll Lua5.3.3f.dll lua51.dll
steam_api.dll EOSSDK-Win32-Shipping.dll curl-ca-bundle.crt dbghelp.dll libcurl.dll libogg.dll
libtheora.dll libtheoraplayer.dll libvorbis.dll msvcp100.dll msvcp110.dll msvcr100.dll
msvcr110.dll OpenAL32.dll vccorlib110.dll'''.split()
DIGESTS = {
    'j514':'c8337b957b7805aee1eac0c49cc7a8ea7ba2e195c7f84a0ab41051406df9426a',
    'j460':'3bdfc8bae0dc7e334b76009d0ad45dfbb16ee5f00c06ffbc3a0094e34d44616b',
    'j746':'617646e6c5783a14701f61f56fecde17143b574611aae14492670ab521b8ceed',
}

def steam_games():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
            steam = Path(winreg.QueryValueEx(key, 'SteamPath')[0])
    except FileNotFoundError:
        return []
    libraries = [steam]
    vdf = steam / 'steamapps/libraryfolders.vdf'
    if vdf.exists():
        libraries.extend(Path(x.replace('\\\\', '\\')) for x in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text('utf-8')))
    return [p / 'steamapps/common/The Binding of Isaac Rebirth' for p in dict.fromkeys(libraries)]

def identify(folder):
    for b in (irr_build.J514, irr_build.J746):
        exe = folder / b.exe_name
        if exe.is_file():
            profile = irr_build.detect_exe(exe)
            if profile and rr.sha256_file(exe) == DIGESTS[profile.id]:
                return profile
    raise ValueError('未识别此游戏版本。支持 Rep J746、Rep+ J460 / J514；不会启动未知版本。')

def prepare(folder, data, native):
    folder = folder.resolve()
    b = identify(folder)
    data = Path(os.path.abspath(data))
    if data.resolve().is_relative_to(folder) or folder.is_relative_to(data.resolve()):
        raise ValueError('录制包和游戏安装目录必须分开。')
    # Check parents without traversing old, potentially large session archives.
    rr.private_tree_parents(data)
    for writable in ('sessions',):
        rr.private_tree_parents(data / writable)
    slot = data / b.id
    rr.private_tree(slot)
    if not slot.exists():
        data.mkdir(parents=True, exist_ok=True)
        # Exclusive staging directory: a partial copy is never used as an installed game.
        stage = data / ('.setup-' + uuid.uuid4().hex)
        game = stage / 'game'
        game.mkdir(parents=True)
        print('首次准备：正在复制游戏资源到录制包旁，请勿关闭窗口。', flush=True)
        for name in GAME_FILES:
            src = folder / name
            if src.is_file() and (not name.endswith('.exe') or name == b.exe_name):
                shutil.copyfile(src, game / name)
        for name in ('packed', 'scripts'):
            src = folder / 'resources' / name
            if src.is_dir():
                shutil.copytree(src, game / 'resources' / name)
        (game / 'mods').mkdir()
        (game / 'data').mkdir()
        if b.steam_appid:
            (game / 'steam_appid.txt').write_text(b.steam_appid, encoding='ascii')
        rr.GameCopy(stage, b).check()
        stage.rename(slot)
    copy = rr.GameCopy(slot, b)
    copy.check()
    if rr.pids_of_exe(copy.exe):
        raise ValueError('这个录制副本还在运行；请先正常关闭其窗口。')
    copy.dll.parent.mkdir(exist_ok=True)
    for dest in (copy.dll, copy.launcher):
        shutil.copyfile(native / dest.name, dest)
    rr.ensure_required_options(copy.profile_save_dir / 'options.ini', dict(b.required_options, EnableMods='1'))
    copy.install_mod()
    if b is irr_build.J514:
        # Steam may populate subscribed mods on launch. Disable them in the
        # isolated copy before boot, without copying their code or touching Steam.
        names = {p.name for p in copy.mods.iterdir() if p.is_dir()}
        for game in steam_games():
            names.update(p.name for p in (game/'mods').glob('*_*') if p.is_dir() and re.search(r'_\d+$', p.name))
        for name in names - {rr.MOD_NAME}:
            target = copy.mods/name
            target.mkdir(exist_ok=True)
            (target/'disable.it').touch(exist_ok=True)
    return copy

def replay_local(path):
    import load_run
    import replay_run as rep
    path = Path(os.path.abspath(path))
    sessions = DATA / 'sessions'
    if path.parent.parent.parent != sessions or path.parent.name != 'runs' or not re.fullmatch(r'run-[0-9]+\.jsonl\.zst', path.name):
        raise ValueError('请选择本录制包 Recordings/sessions/<会话>/runs 下的原始录像；单个分享文件请用 View Recording.cmd。')
    session = path.parent.parent
    rr.private_tree(session)
    rec = next((r for r in (rr.read_json(session/'session.json') or {}).get('runs',[]) if r.get('file') == 'runs/' + path.name), None)
    if not rec or not rec.get('verified') or rec.get('zst_sha256') != rr.sha256_file(path):
        raise ValueError('未找到匹配的本地归档记录，或录像已改变。')
    run = load_run.Run(path)
    rep.resolve_build(run, 'j514')
    proc = run.header.get('proc','')
    if (not re.fullmatch(r'p\d+-\d+', proc)
            or rr.mods_executed(session/'game'/(proc+'.log.txt')) != [rr.MOD_NAME]):
        raise ValueError('无法确认这段录像只运行了录制 Mod；请使用离线查看。')
    if not re.fullmatch(r'run-[a-zA-Z0-9-]+', rec['lua_name']):
        raise ValueError('无效的局标识。')
    snapshot = session/'save'/rec['lua_name']
    manifest = rr.read_json(snapshot/'manifest.json')
    if not manifest or manifest.get('late') is not False or not manifest.get('files'):
        raise ValueError('没有及时保存的开局快照，无法精确重算。')
    if manifest.get('run') != run.header['run'] or rec['lua_name'] != run.header['run']:
        raise ValueError('开局快照不属于这段录像。')
    if run.header['continued'] and 'gamestate1.dat' not in manifest['files']:
        raise ValueError('需要这次继续游戏时的槽 1 存档快照。')
    for name, entry in manifest['files'].items():
        digest = entry.get('sha256', '')
        if (name not in irr_build.J514.save_copy_files
                or not re.fullmatch('[0-9a-f]{64}', digest)
                or entry.get('blob') != '../blobs/' + digest + '.zst'):
            raise ValueError('会话快照不是本启动器的本地存档格式。')
    area = DATA/'Playback'
    copy = prepare(DATA/'j514'/'game', area, ROOT/'companion')
    os.environ['IRR_ALLOW_J514_LAUNCH'] = '1'
    name = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    print('正在独立副本中重算；请勿在游戏窗口操作。', flush=True)
    save = {'continue_save': snapshot} if run.header['continued'] else {'init_save': snapshot}
    sess, info = rep.run_replay(path, name, area/'sessions', attempts=2, copy_root=copy.root,
                                **save, mouse=False, disable_mods='none', build='j514')
    if info.get('error') or not info.get('replay_file'):
        raise RuntimeError(info.get('error') or '没有生成可比对的回放。')
    result = rep.compare(path, info['replay_file'])
    report = sess.dir/'comparison.json'
    rr.write_json(report, result)
    difficulties = {0:'普通', 1:'困难'}
    starts = result['start_meta']
    verdict = '精确一致' if result['exact'] else '未通过精确校验'
    if not result['exact'] and result['gameplay_exact']:
        verdict = '逐逻辑帧一致；开场空轮询次数不同，未通过原始输入严格校验'
    print(f"{verdict}：{result['compared']} 帧；"
          f"难度 {difficulties.get(starts['record']['difficulty'],'未知')} → {difficulties.get(starts['replay']['difficulty'],'未知')}；"
          f"三层分歧帧数 {result['differing_frames']}；MT 分歧 {result['mt']['differing_frames']}。\n报告：{report}")
    if result['mouse']['first_divergent_frame'] is not None:
        print(f"鼠标观测首次不同：第 {result['mouse']['first_divergent_frame']} 帧（包括未开启鼠标射击时的光标位置）。")
    if result['first_gameplay_tick_mismatch']:
        print(f"操作输入首次不同：第 {result['first_gameplay_tick_mismatch']['frame']} 帧。")
    return 0 if result['exact'] else 2


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Isaac Recorder — 离线单人录制')
    ap.add_argument('source', nargs='?', help='拖入游戏目录或游戏 EXE')
    ap.add_argument('--prepare-only', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--recover', type=Path)
    ap.add_argument('--replay', nargs='?', const='', help='在独立 J514 副本中重算本地单人录像')
    a = ap.parse_args(argv)
    if a.replay is not None:
        return replay_local(a.replay or input('拖入本包记录的 J514 单人录像 .jsonl.zst，按回车：').strip().strip('"'))
    if a.self_test:
        import zstandard
        import load_run
        for f in ('companion/rr_mt.dll','companion/rr_launch.exe','mod/isaac_run_recorder/resources/gfx/irr_watch/pixel.anm2'):
            if not (ROOT/f).is_file(): raise FileNotFoundError(f)
        z = zstandard.ZstdCompressor().compress(b'recorder')
        assert zstandard.ZstdDecompressor().decompress(z) == b'recorder'
        print('OK: offline runtime, mod assets, companion, reader, compression')
        return 0
    if a.recover:
        if not a.recover.resolve().is_relative_to((DATA/'sessions').resolve()):
            raise ValueError('请选择本包 Recordings/sessions 内的会话目录。')
        rr.private_tree(a.recover)
        record=rr.read_json(a.recover/'recover.json', {}) or {}
        profile=irr_build.get(record.get('build'))
        expected=rr.GameCopy(DATA/profile.id,profile)
        if (not record.get('use_dll') or Path(record.get('copy','')).resolve()!=expected.root
                or Path(record.get('save_dir','')).resolve()!=expected.profile_save_dir):
            raise ValueError('会话不属于此包的隔离副本，未恢复。')
        rr.private_tree(expected.root)
        return rr.main(['--recover',str(a.recover)])
    folder = Path(a.source.strip('"')) if a.source else next((p for p in steam_games() if (p/'isaac-ng.exe').exists()), None)
    if not folder:
        folder = Path(input('把游戏文件夹拖入此窗口，按回车：').strip().strip('"'))
    if folder.is_file():
        folder = folder.parent
    b = identify(folder)
    print(f'{b.description}\n只录制离线单人游戏；使用独立空白存档，不导入原存档或其它 Mod。')
    print('游戏仍使用自己的 Steam 客户端；完全断网请先切换 Steam 离线模式。')
    if b is irr_build.J514:
        print('普通/困难单人：可随机开局、输入种子或继续槽 1 的存档。请用键盘，保留整个 Recordings 目录。')
    if not a.prepare_only:
        print('关闭游戏会自动归档到：', DATA/'sessions')
        if input('回车开始，输入 q 取消：').strip().lower() == 'q': return 0
    copy = prepare(folder, DATA, ROOT/'companion')
    if a.prepare_only:
        print('OK: isolated ' + b.id)
        return 0
    if b.launch_gate_env:
        os.environ[b.launch_gate_env]='1'
    name=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    return rr.main(['--build',b.id,'--copy',str(copy.root),'--out-root',str(DATA/'sessions'),
                    '--session',name,'--obs','full','--attempts','2'])

if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        print(f'未能启动或完成录制：{exc}', file=sys.stderr)
        sys.exit(1)

