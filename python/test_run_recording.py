"""整局录制格式的单元测试（不启动游戏）。

python -m pytest python/test_run_recording.py -q
真实录制文件的 round-trip（load_run.roundtrip）在 <数据目录>/phase2 有文件时一并检查（数据目录见 irr_config.py）。
"""
import json
import random
from pathlib import Path

import pytest

import irr_config
import load_run
import replay_run
import run_recording as rr

PHASE2 = irr_config.data_root() / 'phase2/sessions'
PHASE3 = irr_config.data_root() / 'phase3/sessions'


@pytest.mark.parametrize('pcol', [None, 2])
def test_row_delta_roundtrip_random(pcol):
    rng = random.Random(1)
    prev_full = {}
    for frame in range(200):
        kf = frame % 50 == 0
        rows = []
        for idx in range(rng.randint(0, 8)):
            base = prev_full.get(idx)
            if base is None or rng.random() < 0.1:
                row = [idx, rng.randint(1, 1000)] + [rng.choice([None, 'Idle', rng.randint(-5000, 5000)]) for _ in range(20)]
            else:
                row = list(base)
                for c in range(2, len(row)):
                    if rng.random() < 0.3:
                        row[c] = rng.choice([None, 'Walk', rng.randint(-5000, 5000)])
            rows.append(row)
        packed = load_run.compress_rows(rows, prev_full, kf, seed_col=1, pcol=pcol)
        text = json.dumps(packed)
        back, prev_full = load_run.expand_rows(json.loads(text), {} if kf else prev_full, pcol)
        assert back == rows


def test_tick_recompress():
    state = {}
    tk = ['i0', ['u', [[0, [[0, 0, None]] * 12]]], 'i1', 'i2', 'i3', ['i4', [], [[1, 15, -1, 1]]], 'u']
    tk2 = ['i0', ['u', [[0, [[0, 0, None]] * 12]]], 'i1-3', ['i4', [], [[1, 15, -1, 1]]], 'u']
    ticks = load_run.Run.expand_ticks(1, tk2, state)
    assert [t.kind for t in ticks] == ['i0', 'u', 'i1', 'i2', 'i3', 'i4', 'u']
    assert load_run.recompress_ticks(ticks, {}) == tk2
    assert len(load_run.Run.expand_ticks(1, tk, {})) == 7


def test_validate_lines_detects_gap():
    hdr = json.dumps({'k': 'header', 'schema': rr.SCHEMA, 'meta': {'seeds': {}}})
    f1 = json.dumps({'k': 'f', 'n': 1, 'gf': 1})
    f3 = json.dumps({'k': 'f', 'n': 3, 'gf': 3})
    st = rr.validate_lines([hdr.encode(), f1.encode(), f3.encode()])
    assert st['truncated'] and st['errors']


def real_runs():
    if not PHASE2.exists():
        return []
    return sorted(PHASE2.glob('*/runs/run-*.jsonl.zst'))[:6]


@pytest.mark.parametrize('path', real_runs() or [None])
def test_real_file_roundtrip(path):
    if path is None:
        pytest.skip('没有 phase2 录制文件')
    try:
        run = load_run.Run(path)
    except KeyError:
        pytest.skip('早期格式的测试文件')
    if not run.keyframes:
        pytest.skip('早期格式的测试文件')
    assert load_run.roundtrip(path, verbose=False)['ok']


# ---------------------------------------------------------------- 第三阶段（recorder 0.2.0）
def test_repair_line():
    bad = b'{"k":"f","n":3,"g":[[55,2,1003,0x1,3,0]],"x":0x-12}'
    fixed, ok = load_run.repair_line(bad)
    assert ok and json.loads(fixed)['g'] == [[55, 2, 1003, 1, 3, 0]] and json.loads(fixed)['x'] == -12
    good = b'{"k":"f","s":"0xff"}'
    assert load_run.repair_line(good) == (good, False)
    st = rr.validate_lines([json.dumps({'k': 'header', 'schema': rr.SCHEMA, 'meta': {'seeds': {}}}).encode(),
                            b'{"k":"f","n":1,"gf":0x1}', b'{"k":"end","frames":1}'])
    assert st['repaired_lines'] == 1 and st['bad_json'] == 0 and st['frames'] == 1 and not st['errors']


def test_mt_salts_and_reseeds_match():
    rec = {'at': 'POST_PLAYER_INIT', 'salt': 7, 'seeded_with': 9, 'before': [1, 2], 'after': [624, 5]}
    late = {'at': 'POST_GAME_STARTED', 'salt': 7, 'seeded_with': 9, 'before': [40, 6], 'after': [624, 5]}
    ha = {'mt': {'available': True, 'reseeds': [rec, late]}}
    assert replay_run.mt_salts(ha) == {'POST_PLAYER_INIT': 7, 'POST_GAME_STARTED': 7}
    assert replay_run.mt_salts({'mt': {'available': False}}) == {}
    hb = {'mt': {'available': True, 'reseeds': [dict(rec, before=[99, 99]), late]}}
    assert replay_run.reseeds_match(ha, hb) is True          # 第一次 reseed 前的 MT 本来就不同
    hc = {'mt': {'available': True, 'reseeds': [rec, dict(late, before=[41, 6])]}}
    assert replay_run.reseeds_match(ha, hc) is False
    assert replay_run.reseeds_match(ha, {'mt': None}) is None


def test_turbo_env_default_off():
    """--turbo 默认关：不加参数时不给游戏进程任何 RR_MT_TURBO* 变量（录制/原速回放行为不变）。"""
    assert replay_run.turbo_env(None) == {}
    assert replay_run.turbo_env('clock') == {'RR_MT_TURBO': '1'}
    assert replay_run.turbo_env('gate') == {'RR_MT_TURBO': '1', 'RR_MT_TURBO_GPU_GATE': '1'}
    with pytest.raises(ValueError):
        replay_run.turbo_env('skip')
    with pytest.raises(ValueError):  # 加速需要 DLL
        replay_run.run_replay('unused.jsonl', 'x', '.', use_dll=False, turbo='gate')


def phase3_runs():
    if not PHASE3.exists():
        return []
    return sorted(PHASE3.glob('*/runs/run-*.jsonl.zst'))[:4] + sorted(PHASE3.glob('kA2-rec/runs/run-*.jsonl.zst'))


@pytest.mark.parametrize('path', phase3_runs() or [None])
def test_phase3_file_roundtrip(path):
    """带 mt 的帧行、IRR_OBS=keyframe（非关键帧无 e）的文件也能逐字节 round-trip。"""
    if path is None:
        pytest.skip('没有 phase3 录制文件')
    run = load_run.Run(path)
    assert load_run.roundtrip(path, verbose=False)['ok']
    if run.header.get('obs') == 'keyframe':
        fs = run.frame(run.frames)
        assert fs.entities is None or fs.keyframe
    assert run.format == 1 and run.app_names is None          # v1 文件：没有外观字段
    fs = run.frame(min(run.frames, 50))
    assert fs.player_appearance is None and fs.pa_rows is None and 'grid_spr' not in (fs.room or {})


# ---------------------------------------------------------------- v2（recorder 0.3.0，header.format = 2）：外观字段
PHASE6 = irr_config.data_root() / 'phase6-art/sessions'
APP = ['key', 'file', 'ov_anim', 'ov_frame', 'flip', 'sx', 'sy', 'rot', 'r', 'g', 'b', 'a', 'ro', 'go', 'bo',
       'sr', 'sg', 'sb', 'sa', 'sro', 'sgo', 'sbo', 'ox', 'oy', 'pox', 'poy']
APP_FIX = ['sx', 'sy', 'rot', 'r', 'g', 'b', 'a', 'ro', 'go', 'bo', 'sr', 'sg', 'sb', 'sa', 'sro', 'sgo', 'sbo', 'ox', 'oy', 'pox', 'poy']


def test_sparse_appearance_roundtrip_random():
    """外观行的稀疏差分：关键帧/新对象完整行、只写变化的对象、消失的对象丢弃；compress_sparse -> expand_sparse 还原。"""
    rng = random.Random(3)
    prev = {}
    for frame in range(300):
        kf = frame % 60 == 0
        keys = sorted(rng.sample(range(12), rng.randint(0, 10)))
        rows, new = [], set()
        for k in keys:
            base = prev.get(k)
            if base is None or rng.random() < 0.05:
                row = [k] + [rng.choice([None, rng.randint(0, 30), rng.randint(-500, 500)]) for _ in range(25)]
                new.add(k)
            else:
                row = list(base)
                for c in range(1, len(row)):
                    if rng.random() < 0.08:
                        row[c] = rng.choice([None, rng.randint(-500, 500)])
            rows.append(row)
        packed = load_run.compress_sparse(rows, {} if kf else prev, kf, new)
        # 未变的对象不写
        assert all(isinstance(r[1], list) or len(r) == 26 for r in packed)
        back, prev = load_run.expand_sparse(json.loads(json.dumps(packed)), {} if kf else prev, keys)
        assert back == rows


def _v2_lines():
    hdr = {'k': 'header', 'schema': 'isaac-run-v1', 'recorder': '0.3.0', 'format': 2,
           'fields': {'player': ['num', 'x', 'y', 'vx', 'vy', 'anim'], 'entity': ['idx', 'type', 'variant', 'subtype', 'x', 'y', 'vx', 'vy',
                                                                        'hp', 'max_hp', 'frame', 'init_seed', 'drop_seed', 'spawner_type',
                                                                        'parent_idx', 'visible', 'coll', 'anim', 'aframe'],
                      'entity_extra': {}, 'fixed_x100': {'player': ['x', 'y', 'vx', 'vy'], 'entity': ['x', 'y', 'vx', 'vy', 'hp', 'max_hp'],
                                                         'entity_extra': {}},
                      'room_frame': ['room_frame', 'clear', 'alive_enemies', 'room_index'],
                      'position_prediction': {'player': 1, 'entity': 4},
                      'appearance': APP, 'player_appearance_extra': ['body_color', 'head_color'], 'appearance_fixed_x100': APP_FIX,
                      'appearance_string_columns': ['file', 'ov_anim'], 'grid_sprite': ['index', 'file', 'anim', 'frame'],
                      'door_sprite': ['slot', 'file', 'anim', 'frame', 'rot', 'ox', 'oy']}}
    room = {'k': 'room', 'n': 1, 'gf': 0, 'room_index': 84, 'top_left': [6000, 14000], 'bottom_right': [58000, 42000],
            'grid': [[22, 2, 0, 1, 2, 0]], 'doors': [[0, 83, 1, 1, 0, 2, 8]],
            'sd': [[0, 'gfx/grid/grid_rock.anm2'], [1, 'normal'], [2, 'gfx/grid/Door_01_NormalDoor.anm2'], [3, 'Opened']],
            'grid_spr': [[22, 0, 1, 2]], 'door_spr': [[0, 2, 3, 0, -9000, 1500, 0]]}
    pa0 = [0, 4, 5, 0, 0, 100, 100, 0, 100, 100, 100, 100, 0, 0, 0, 100, 100, 100, 100, 0, 0, 0, 0, 0, 0, 0, -1, -1]
    ea0 = [7, 6, None, -1, 1, 100, 100, 0, 100, 100, 100, 100, 0, 0, 0, None, None, None, None, None, None, None, 0, 0, 0, -2458]
    e0 = [7, 2, 0, 0, 30000, 30000, 100, 0, 0, 0, 1, 11, 11, 1, -1, 1, 4, 'RegularTear6', 0]
    f1 = {'k': 'f', 'n': 1, 'gf': 1, 't': 0, 'kf': 1, 'tk': ['u'], 'r': [1, 1, 0, 84], 'p': [[0, 32000, 38000, 0, 0, 'WalkDown']],
          'e': [e0], 'sd': [[4, 'gfx/001.000_Player.anm2'], [5, 'HeadDown'], [6, 'gfx/002.000_Tear.anm2']], 'pa': [pa0], 'ea': [ea0],
          'dg': [1, 2, 3]}
    f2 = {'k': 'f', 'n': 2, 'gf': 2, 't': 33, 'tk': ['u'], 'r': [2, 1, 0, 84], 'p': [0], 'e': [[7, [[18, 1]]]],
          'sd': [[7, 'HeadLeft']], 'pa': [[0, [[2, 2], [3, 1], [4, 1]]]], 'ea': [[7, [[25, -50]]]],
          'gs': [[22, 0, 1, 0]], 'ds': [[0, 2, 3, 1, -9000, 1500, 0]], 'dg': [1, 2, 3]}
    f3 = {'k': 'f', 'n': 3, 'gf': 3, 't': 66, 'tk': ['u'], 'r': [3, 1, 0, 84], 'p': [0], 'e': [], 'gs': [[22]], 'dg': [1, 2, 3]}
    return [json.dumps(x, separators=(',', ':'), ensure_ascii=False) for x in (hdr, room, f1, f2, f3)]


def test_v2_synthetic_file(tmp_path):
    p = tmp_path / 'run-v2.jsonl'
    p.write_text('\n'.join(_v2_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    assert run.format == 2 and run.strings[6] == 'gfx/002.000_Tear.anm2'
    a = run.frame(2)
    pa = a.player_appearance[0]
    assert pa['file'] == 'gfx/001.000_Player.anm2' and pa['ov_anim'] == 'HeadLeft' and pa['ov_frame'] == 1 and pa['flip'] == 1
    assert pa['sx'] == 1.0 and pa['body_color'] == -1
    ea = a.entity_appearance[0]
    assert ea['file'] == 'gfx/002.000_Tear.anm2' and ea['ov_anim'] is None and ea['poy'] == -25.08 and ea['sr'] is None
    assert a.room['grid_spr'][22] == [22, 0, 1, 0] and a.room['door_spr'][0][3] == 1
    b = run.frame(3)
    assert b.entity_appearance == [] and 22 not in b.room['grid_spr']   # 实体消失、网格精灵消失
    assert b.player_appearance[0]['ov_anim'] == 'HeadLeft'              # 未列出 = 沿用
    seq = list(run.iter_frames())
    assert [s.pa_rows for s in seq] == [run.frame(n).pa_rows for n in (1, 2, 3)]
    res = load_run.roundtrip(p, sample_every=1, verbose=False)
    assert res['ok'], res


def test_v2_string_dict_conflict(tmp_path):
    lines = _v2_lines()
    f = json.loads(lines[3])
    f['sd'] = [[6, 'something else']]
    lines[3] = json.dumps(f, separators=(',', ':'))
    p = tmp_path / 'bad.jsonl'
    p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    with pytest.raises(ValueError):
        load_run.Run(p)


def phase6_runs():
    if not PHASE6.exists():
        return []
    return sorted(PHASE6.glob('v2-*/runs/run-*.jsonl.zst'))[:4]


@pytest.mark.parametrize('path', phase6_runs() or [None])
def test_phase6_v2_roundtrip(path):
    """真实 v2 机器人录制：逐字节 round-trip（含 sd/pa/ea/gs/ds），且每个实体/玩家都有外观行。"""
    if path is None:
        pytest.skip('没有 phase6 v2 录制文件')
    run = load_run.Run(path)
    assert run.format == 2
    assert load_run.roundtrip(path, verbose=False)['ok']
    for fs in run.iter_frames():
        assert all(a is not None for a in fs.player_appearance)
        if fs.entities is not None:
            assert len(fs.entity_appearance) == len(fs.entities) and all(a is not None for a in fs.entity_appearance)



def test_replay_table_start_players(tmp_path):
    """续局（header.continued）的回放表带 start_players = 录制第 1 帧各玩家位置（定点 x100）；非续局没有这个字段。"""
    lines = _v2_lines()
    hdr = json.loads(lines[0])
    hdr['meta'] = {'seeds': {'start_seed_string': 'ABCD EFGH'}}
    for continued in (True, False):
        hdr['continued'] = continued
        lines[0] = json.dumps(hdr, separators=(',', ':'))
        p = tmp_path / f'run-c{int(continued)}.jsonl'
        p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        run = load_run.Run(p)
        out = tmp_path / f'irr_replay-c{int(continued)}.lua'
        t = replay_run.build_replay_table(run, out)
        text = out.read_text(encoding='utf-8')
        if continued:
            assert replay_run.continue_start_players(run) == [(0, 32000, 38000)]
            assert t['start'] == 'menu:continue' and t['start_players'] == [{'num': 0, 'x': 320.0, 'y': 380.0}]
            assert 'start_players = {[0]={x100=32000,y100=38000}},' in text
        else:
            assert replay_run.continue_start_players(run) == []
            assert t['start'] == 'seed ABCD EFGH' and t['start_players'] == []
            assert 'start_players' not in text


def _mouse_lines():
    """_v2_lines 加鼠标流：第 1 帧两条（第一条 = 开局光标）、第 3 帧一条（带左键）。"""
    lines = _v2_lines()
    hdr = json.loads(lines[0])
    hdr['meta'] = {'seeds': {'start_seed_string': 'ABCD EFGH'}}
    lines[0] = json.dumps(hdr, separators=(',', ':'))
    f1 = json.loads(lines[2])
    f1['ms'] = [[1, 75500, 700, 21692, 8446, 0], [2, 75600, 700, 21723, 8446, 0]]
    lines[2] = json.dumps(f1, separators=(',', ':'), ensure_ascii=False)
    f3 = json.loads(lines[4])
    f3['ms'] = [[3, 152600, 38400, 45415, 20046, 1]]
    lines[4] = json.dumps(f3, separators=(',', ':'), ensure_ascii=False)
    return lines


def test_replay_table_mouse_stream(tmp_path):
    """phase8-mouse：回放表的 mouse_init = 录制第 1 帧第一条 ms（屏幕坐标定点原值 + 按键），mouse[n] = 其余条目
    [r, sx100, sy100, buttons]（r = 上一次 MC_POST_UPDATE 之后第几次渲染）；mouse=False 时没有这两个字段。"""
    p = tmp_path / 'run-ms.jsonl'
    p.write_text('\n'.join(_mouse_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    init, per = replay_run.mouse_stream(run)
    assert init == [75500, 700, 0]
    assert per == {1: [[2, 75600, 700, 0]], 3: [[3, 152600, 38400, 1]]}
    out = tmp_path / 'irr_replay.lua'
    t = replay_run.build_replay_table(run, out)
    text = out.read_text(encoding='utf-8')
    assert t['mouse'] is True and t['mouse_init'] == [75500, 700, 0] and t['mouse_entries'] == 2 and t['mouse_buttons_pressed'] == 1
    assert 'mouse_init = {75500,700,0},' in text and '[1]={{2,75600,700,0}},' in text and '[3]={{3,152600,38400,1}},' in text
    t2 = replay_run.build_replay_table(run, out, mouse=False)
    assert t2['mouse'] is False and 'mouse_init' not in out.read_text(encoding='utf-8') and 'mouse = {' not in out.read_text(encoding='utf-8')
    # 没有任何 ms 的录制：不写鼠标字段
    q = tmp_path / 'run-noms.jsonl'
    q.write_text('\n'.join(_v2_lines()) + '\n', encoding='utf-8')
    assert replay_run.mouse_stream(load_run.Run(q)) == (None, {})


def test_replay_env_mouse():
    """回放进程环境：mouse=True 时多 RR_MT_MOUSE=1（rr_mt.dll 才导出可用的 RRMT_SetMouse），其余同 turbo_env；
    phase12 起总有 RR_MT_FORCEPAUSE=1（装 Game::IsPaused 钩子，只在 start_paused 的局开局窗口由 mod 打开）。"""
    fp = {'RR_MT_FORCEPAUSE': '1'}
    assert replay_run.replay_env(None, False) == fp
    assert replay_run.replay_env(None, True) == dict(fp, RR_MT_MOUSE='1')
    assert replay_run.replay_env('gate', True) == dict(fp, RR_MT_TURBO='1', RR_MT_TURBO_GPU_GATE='1', RR_MT_MOUSE='1')

def test_affinity_mask():
    """回放进程 CPU 亲和（phase8-mouse §H4）：auto = 逻辑 CPU 0；0/off/None = 不限制（不设 RR_MT_AFFINITY）；其它按掩码解析。"""
    assert replay_run.affinity_mask('auto') == 1
    assert replay_run.affinity_mask('0') == 0 and replay_run.affinity_mask('off') == 0 and replay_run.affinity_mask(None) == 0
    assert replay_run.affinity_mask('0x10') == 16 and replay_run.affinity_mask('3') == 3
    assert replay_run.replay_env(None, False, '0x10') == {'RR_MT_AFFINITY': '0x10', 'RR_MT_FORCEPAUSE': '1'}
    assert 'RR_MT_AFFINITY' not in replay_run.replay_env('gate', True, '0')


def test_recording_affinity_env():
    """录制侧 CPU 亲和（phase8-mouse §H4）：带 DLL 的会话默认 RR_MT_AFFINITY=0x1；-NoDll 或 --affinity 0 不设；
    DLL 日志里的 affinity: 行能被解析，FAILED 要能看出来。"""
    assert rr.affinity_env(True) == {'RR_MT_AFFINITY': '0x1'}
    assert rr.affinity_env(True, '0x6') == {'RR_MT_AFFINITY': '0x6'}
    assert rr.affinity_env(True, '0') == {} and rr.affinity_env(False) == {}
    assert replay_run.affinity_mask('auto') == rr.affinity_mask('auto') == 1
    log = 'status=1 ready\naffinity: RR_MT_AFFINITY=0x1 -> SetProcessAffinityMask ok (process mask now 0x1, system 0xFFFFF)\nmore'
    assert rr.dll_affinity_line(log).startswith('affinity: RR_MT_AFFINITY=0x1 -> SetProcessAffinityMask ok')
    assert rr.dll_affinity_line('status=1 ready\n') is None
    assert 'FAILED' in rr.dll_affinity_line('affinity: RR_MT_AFFINITY=0x1 -> SetProcessAffinityMask FAILED (process mask now 0xFF, system 0xFF)')


def test_sparse_bare_int_tolerated():
    """ea/pa 里格式外的裸整数（数字格式损坏修复后的残留，human2b 第 10522 帧）按"该对象外观未变"处理。"""
    prev = {5: [5] + [1] * 25, 9: [9] + [2] * 25}
    rows, cur = load_run.expand_sparse([[5, [[3, 4]]], 9], prev, [5, 9])
    assert rows[0][3] == 5 and rows[1] == prev[9]


# ---------------------------------------------------------------- phase9-robust（强杀/崩溃截断的局）
def _mt_lines():
    """_v2_lines 加 MT：header.mt 可用、每帧 mt（compare 判 exact 需要）。"""
    lines = _v2_lines()
    hdr = json.loads(lines[0])
    hdr['mt'] = {'available': True, 'reseeds': [{'at': 'POST_PLAYER_INIT', 'seeded_with': 5, 'after': [624, 1]},
                                                {'at': 'POST_GAME_STARTED', 'seeded_with': 5, 'before': [30, 2], 'after': [624, 1]}]}
    hdr['meta'] = {'seeds': {'start_seed_string': 'ABCD EFGH'}}
    lines[0] = json.dumps(hdr, separators=(',', ':'))
    for i in (2, 3, 4):
        f = json.loads(lines[i])
        f['mt'] = [100 + i, 7 * i]
        lines[i] = json.dumps(f, separators=(',', ':'), ensure_ascii=False)
    return lines


def test_j514_raw_intro_difference_cannot_mask_later_input_divergence(tmp_path):
    rec, rep = tmp_path / 'rec.jsonl', tmp_path / 'rep.jsonl'
    data = [json.loads(s) for s in _mt_lines()]
    cp = '00000001' * 625
    data[0].update(mode='record', obs='full', continued=True, gf=82, build={'mode':'checkpoint-j514-v1'},
                   mt={'checkpoints':{'player_init':cp, 'game_started':cp}})
    data[0]['meta'].update(difficulty=1, players=[{'type':19}, {'type':20}])
    data[0]['meta']['seeds'].update(is_custom_run=False, start_seed=7)
    data.append({'k':'end','n':3,'reason':'frames','frames':3})
    data[2]['tk'] = [['i0',[[0,[[0,0,0]]]]], 'i1-180', 'u']
    def save(p):
        p.write_text(''.join(json.dumps(o, separators=(',', ':'))+'\n' for o in data), encoding='utf-8')
    save(rec)
    data[0]['mode'] = 'replay'
    save(rep)
    assert replay_run.compare(rec,rep)['exact']
    data[2]['tk'][1] = 'i1-48'
    save(rep)
    c = replay_run.compare(rec,rep)
    assert c['gameplay_exact'] and not c['exact'] and c['first_tick_mismatch']['frame'] == 1
    data[3]['tk'] = [['u',[[1,[[1,1,1]]]]]]
    save(rep)
    c = replay_run.compare(rec,rep)
    assert not c['gameplay_exact'] and c['first_gameplay_tick_mismatch']['frame'] == 2
    data[3]['tk'] = ['u']
    data[0]['continued'] = False
    save(rep)
    assert not replay_run.compare(rec,rep)['gameplay_exact']


def test_partial_tail_dropped(tmp_path):
    """进程被强杀时 mod 的 256 KB 写缓冲可能停在行中间（c2-kill 实测）：最后一行没有换行且解析不了 -> 读取时丢掉并记在
    Run.partial_tail；帧数 = 完整帧行数，顺序重建不出错；会话校验报 last_line_partial、不报错误。"""
    lines = _mt_lines()
    p = tmp_path / 'run-cut.jsonl'
    cut = lines[4][:len(lines[4]) // 2]
    p.write_bytes(('\n'.join(lines[:4]) + '\n' + cut).encode('utf-8'))
    run = load_run.Run(p)
    assert run.frames == 2 and run.end is None
    assert run.partial_tail == [{'line': 4, 'bytes': len(cut.encode('utf-8')), 'kind': 'f'}]
    assert [fs.n for fs in run.iter_frames()] == [1, 2]
    st = rr.validate_lines(rr.iter_lines_raw(p))
    assert st['frames'] == 2 and st['truncated'] and st['last_line_partial'] and st['bad_json'] == 1 and not st['errors']
    # 最后一行完整但缺换行（恰好在行尾截断）：保留
    q = tmp_path / 'run-nonl.jsonl'
    q.write_bytes('\n'.join(lines).encode('utf-8'))
    r2 = load_run.Run(q)
    assert r2.frames == 3 and r2.partial_tail == []
    # 正常文件不受影响
    n = tmp_path / 'run-ok.jsonl'
    n.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    assert load_run.Run(n).frames == 3 and load_run.Run(n).partial_tail == []


def test_compare_truncated_record(tmp_path):
    """录制截断（没有 end 行）+ 回放在同一帧数被帧上限截止（frames）：三层 + MT 全同时 exact = True（以前 end_compatible
    只认 exit/exit_save/restart 等结束方式，截断局永远 exact = False）。长度不同仍不相容。"""
    lines = _mt_lines()
    rec = tmp_path / 'rec.jsonl'
    rec.write_bytes(('\n'.join(lines[:4]) + '\n' + lines[4][:20]).encode('utf-8'))   # 第 3 帧被截断（不完整行）
    rep = tmp_path / 'rep.jsonl'
    rep.write_text('\n'.join(lines[:4] + ['{"k":"end","n":2,"reason":"frames","frames":2}']) + '\n', encoding='utf-8')
    c = replay_run.compare(rec, rep)
    assert c['record_truncated'] and c['record_partial_tail'] and c['end_compatible'] and c['exact']
    assert c['record_frames'] == c['replay_frames'] == 2
    rep3 = tmp_path / 'rep3.jsonl'
    rep3.write_text('\n'.join(lines + ['{"k":"end","n":3,"reason":"frames","frames":3}']) + '\n', encoding='utf-8')
    c3 = replay_run.compare(rec, rep3)
    assert not c3['same_length'] and not c3['end_compatible'] and not c3['exact']
    # 有 end 行的录制：record_truncated = False，规则不变
    full = tmp_path / 'full.jsonl'
    full.write_text('\n'.join(lines + ['{"k":"end","n":3,"reason":"exit_save","frames":3}']) + '\n', encoding='utf-8')
    cf = replay_run.compare(full, rep3)
    assert cf['record_truncated'] is False and cf['end_compatible'] and cf['exact']


def test_process_exit_summary():
    """session.json 的 game_exit（phase9-robust）：TerminateProcess(1) = 异常；正常关窗口 = 0；录制端自己强制结束另有标记。"""
    assert rr.process_exit_summary(None) is None
    killed = rr.process_exit_summary({'pid': 5, 'exit_code': 1, 'exit_hex': '0x00000001', 'seconds': 70.04})
    assert killed == dict(pid=5, exit_code=1, exit_hex='0x00000001', wm_close_sent=False, forced_by_recorder=False,
                          seconds=70.0, abnormal=True)
    ok = rr.process_exit_summary({'pid': 6, 'exit_code': 0, 'exit_hex': '0x00000000', 'wm_close': True, 'forced': False, 'seconds': 3})
    assert ok['abnormal'] is False and ok['wm_close_sent'] is True
    assert '0x00000001' in rr.truncated_note(killed) and '退出码' not in rr.truncated_note(ok) and rr.truncated_note(None)


# ---------------------------------------------------------------- phase10-mods-console（第三方 mod 调用、控制台命令）
GT = 'goodtrip_1630477831'


def _api_lines():
    """_mt_lines 加 api 行（GoodTrip 一次传送 + 一次射击冷却 + 结束本局的 restart）、另一个 mod 的调用、来源不明的调用。"""
    lines = _mt_lines()
    api = [
        {'k': 'api', 'n': 2, 'gf': 1, 'ph': 'r', 'r': 2, 'id': 1, 'm': 'EntityPlayer.SetShootingCooldown', 'self': {'p': 0},
         'a': [2], 'src': GT},
        {'k': 'api', 'n': 2, 'gf': 1, 'ph': 'r', 'r': 2, 'id': 2, 'm': 'Level.EnterDoor', 'set': 1, 'a': [-1], 'src': GT},
        {'k': 'api', 'n': 2, 'gf': 1, 'ph': 'r', 'r': 2, 'id': 3, 'm': 'Game.ChangeRoom', 'a': [84, -1], 'src': GT},
        {'k': 'api', 'n': 2, 'gf': 1, 'ph': 'u', 'rc': 1, 'id': 4, 'm': 'Level.AddCurse', 'a': [2, False], 'src': GT, 'in': 3},
        {'k': 'api', 'n': 2, 'gf': 1, 'ph': 'r', 'r': 2, 'id': 5, 'm': 'Game.StartRoomTransition',
         'a': [86, -1, 1, {'p': 0}, -1], 'src': GT},
        {'k': 'api', 'n': 3, 'gf': 2, 'ph': 'r', 'r': 1, 'af': 1, 'id': 6, 'm': 'EntityPlayer.TakeDamage', 'self': {'p': 0},
         'a': [{'f': 1.5}, 268435456, {'ref': {'p': 0}}, 0], 'src': GT},
        {'k': 'api', 'n': 3, 'gf': 2, 'ph': 'p', 'r': 0, 'id': 7, 'm': 'Isaac.ExecuteCommand', 'a': ['restart'], 'src': GT},
        {'k': 'api', 'n': 3, 'gf': 2, 'ph': 'r', 'r': 1, 'id': 8, 'm': 'Game.ChangeRoom', 'a': [70, -1], 'src': 'other_mod'},
        {'k': 'api', 'n': 3, 'gf': 2, 'ph': 'r', 'r': 1, 'id': 9, 'm': 'Isaac.ExecuteCommand', 'a': ['giveitem c1'], 'src': '?',
         'srcfile': '=(console)'},
    ]
    # api 行写在所属帧的 f 行之前（lines[3] = 第 2 帧，lines[4] = 第 3 帧）
    out = lines[:3] + [json.dumps(a, separators=(',', ':')) for a in api[:5]] + [lines[3]] + \
        [json.dumps(a, separators=(',', ':')) for a in api[5:]] + lines[4:]
    return out


def test_api_lines_indexed_and_roundtrip(tmp_path):
    """recorder 0.4.0 的 api 行：load_run 按 n 归进帧事件、另记 Run.api_lines；帧重建与 round-trip 不受影响；会话校验计数。"""
    p = tmp_path / 'run-api.jsonl'
    p.write_text('\n'.join(_api_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    assert run.frames == 3 and len(run.api_lines) == 9
    fs = run.frame(2)
    assert [e['id'] for e in fs.events if e['k'] == 'api'] == [1, 2, 3, 4, 5]
    assert [e['id'] for f in run.iter_frames() for e in (f.events or []) if e.get('k') == 'api'] == list(range(1, 10))
    assert replay_run.api_mods(run) == [GT, 'other_mod']
    st = rr.validate_lines(rr.iter_lines_raw(p))
    assert st['api_lines'] == 9 and st['kinds']['api'] == 9 and not st['errors']
    assert load_run.roundtrip(p, sample_every=1, verbose=False)


def test_api_replay_table(tmp_path):
    """回放表 api 段：只含被禁用的 mod 的调用；参数按类型编码（整数/浮点/玩家/EntityRef/布尔/字符串）；嵌套调用带 parent；
    结束本局的命令（restart）标 skip；来源不明的调用进 issues。"""
    p = tmp_path / 'run-api.jsonl'
    p.write_text('\n'.join(_api_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    out = tmp_path / 'irr_replay.lua'
    t = replay_run.build_replay_table(run, out, api=[GT])
    text = out.read_text(encoding='utf-8')
    assert t['api_calls'] == 7 and t['api_other_mods_calls'] == 2 and t['api_mods'] == [GT]
    assert [x['id'] for x in t['api_skipped']] == [7]
    assert '{id=1,ph="r",m="EntityPlayer.SetShootingCooldown",src="goodtrip_1630477831",r=2,self=0,a={{"i",2}}}' in text
    assert '{id=2,ph="r",m="Level.EnterDoor",src="goodtrip_1630477831",r=2,set=1,a={{"i",-1}}}' in text
    assert 'id=4,ph="u",m="Level.AddCurse",src="goodtrip_1630477831",rc=1,parent=3,a={{"i",2},{"b",false}}}' in text
    assert 'a={{"i",86},{"i",-1},{"i",1},{"p",0},{"i",-1}}' in text
    assert 'a={{"f",1.5},{"i",268435456},{"ref",0},{"i",0}}' in text and 'af=1' in text
    assert 'skip="结束本局的命令（restart）' in text and 'other_mod' not in text
    assert replay_run.build_replay_table(run, out)['api_calls'] == 0 and 'api = {' not in out.read_text(encoding='utf-8')
    assert any('来源不明' in x for x in replay_run.replayability(run))
    with pytest.raises(replay_run.Unreplayable):
        replay_run.api_arg_lua({'u': 'GridEntity'})
    assert replay_run.api_arg_lua({'v': [1.5, -2.0]}) == '{"v",1.5,-2.0}' and replay_run.api_arg_lua({'ref': None}) == '{"ref"}'
    assert replay_run.api_arg_lua('restart') == '{"s","restart"}' and replay_run.api_arg_lua(None) == '{"n"}'


def test_api_compare_report(tmp_path):
    """compare 的 api 对照（诊断，不进 exact）：回放局里 rp 行按录制 id 对上，执行位置不同的列出。"""
    lines = _api_lines()
    rec = tmp_path / 'rec.jsonl'
    rec.write_text('\n'.join(lines + ['{"k":"end","n":3,"reason":"exit","frames":3}']) + '\n', encoding='utf-8')
    rep_lines = [ln for ln in lines if '"k":"api"' not in ln]
    rp = [{'k': 'api', 'n': 2, 'gf': 1, 'ph': 'r', 'r': 2, 'id': 5, 'm': 'Game.StartRoomTransition', 'src': GT, 'rp': 1,
           'where': 'render'},
          {'k': 'api', 'n': 2, 'gf': 1, 'ph': 'q', 'r': 2, 'id': 3, 'm': 'Game.ChangeRoom', 'src': GT, 'rp': 1, 'where': 'render'}]
    rep_lines = rep_lines[:3] + [json.dumps(x, separators=(',', ':')) for x in rp] + rep_lines[3:]
    rep = tmp_path / 'rep.jsonl'
    rep.write_text('\n'.join(rep_lines + ['{"k":"end","n":3,"reason":"frames","frames":3}']) + '\n', encoding='utf-8')
    c = replay_run.compare(rec, rep)
    assert c['exact'] and c['api']['record_calls'] == 9 and c['api']['replay_executed'] == 2
    assert c['api']['position_changed_count'] == 1 and c['api']['position_changed'][0]['id'] == 3
    assert 1 in c['api']['not_executed'] and c['api']['replay_live_calls'] == 0


def test_disable_and_restore_mods(tmp_path):
    """回放前给要禁用的 mod 放 disable.it（已禁用/不存在的跳过），回放后挪进回放会话目录（不删）。"""
    copy = rr.GameCopy(tmp_path / 'copy')
    for m in (GT, 'already_off'):
        (copy.mods / m).mkdir(parents=True)
    (copy.mods / 'already_off' / 'disable.it').write_bytes(b'')
    placed = replay_run.disable_mods_in_copy(copy, [GT, 'already_off', 'missing_mod'])
    assert placed == [GT] and (copy.mods / GT / 'disable.it').exists()
    moved = replay_run.restore_disabled_mods(copy, placed, tmp_path / 'sess' / 'disabled-mods')
    assert not (copy.mods / GT / 'disable.it').exists() and (copy.mods / 'already_off' / 'disable.it').exists()
    assert moved == [dict(mod=GT, moved_to=str(tmp_path / 'sess' / 'disabled-mods' / GT / 'disable.it'))]
    assert (tmp_path / 'sess' / 'disabled-mods' / GT / 'disable.it').exists()


def _console_lines(spanning=False):
    """_mt_lines 加一次控制台暂停：第 2 帧第 3 次渲染打开（ev pause 第三参数 3）、提交 giveitem c1、同帧解除（spanning=True 时
    unpause 记在第 3 帧：关控制台与第 2 帧的更新在同一次迭代）。"""
    lines = _mt_lines()
    f2 = json.loads(lines[3])
    f2['tk'] = ['i1-2', ['i2', [], [[1, 0, -1, 1]]], 'i3-40', 'u'] if not spanning else ['i1-40', 'u']
    lines[3] = json.dumps(f2, separators=(',', ':'), ensure_ascii=False)
    evs = [{'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'pause', 'a': [100, 5000, 3]},
           {'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'cmd', 'a': ['giveitem', 'c1'], 'src': 'console', 'line': 'giveitem c1', 'r': 3,
            'paused': True, 'k_console': 1}]
    unp = {'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'unpause', 'a': [138, 5600, 39]}
    if spanning:
        unp = {'k': 'ev', 'n': 3, 'gf': 2, 'ev': 'unpause', 'a': [138, 5600, 1]}
        return lines[:3] + [json.dumps(e, separators=(',', ':')) for e in evs] + [lines[3]] + \
            [json.dumps(unp, separators=(',', ':'))] + lines[4:]
    return lines[:3] + [json.dumps(e, separators=(',', ':')) for e in evs + [unp]] + lines[3:]


def test_console_commands_replay_table(tmp_path):
    """控制台命令（ev cmd src=console）：同帧解除的控制台暂停按菜单暂停注入（console=True，open = 暂停开始渲染序号 - 1 的 tick），
    命令在第 r 次渲染执行；暂停跨过本帧更新的不注入暂停，命令在第 min(r, 2) 次渲染执行。会话校验计数。"""
    for spanning in (False, True):
        p = tmp_path / f'run-con-{int(spanning)}.jsonl'
        p.write_text('\n'.join(_console_lines(spanning)) + '\n', encoding='utf-8')
        run = load_run.Run(p)
        assert replay_run.console_commands(run) == [(2, 3, 'giveitem c1', True, not spanning)]
        plans, _ = replay_run.menu_pauses(run)
        out = tmp_path / f'irr_replay-{int(spanning)}.lua'
        t = replay_run.build_replay_table(run, out)
        text = out.read_text(encoding='utf-8')
        if spanning:
            assert plans == [] and '[2]={{r=2,line="giveitem c1"}},' in text
        else:
            assert len(plans) == 1 and plans[0]['console'] and plans[0]['open'] == 'i2' and plans[0]['open_action'] == 15
            assert '[2]={{r=3,line="giveitem c1"}},' in text and 'open="i2",open_action=15' in text
        assert t['console_cmds'][0]['pause_same_frame'] is (not spanning)
        assert any('控制台命令' in x for x in replay_run.replayability(run))
        st = rr.validate_lines(rr.iter_lines_raw(p))
        assert st['console_cmds'] == 1 and st['events']['cmd'] == 1


def test_session_allow_console(tmp_path):
    """--allow-console：不强制 EnableDebugConsole=0，游戏进程环境多 RR_MT_CONSOLE=1（DLL 挂控制台提交函数）；默认会话不变；
    不带 DLL 时拒绝。"""
    s0 = rr.Session('plain', tmp_path, copy_root=tmp_path / 'copy')
    assert s0.forced_options == {'EnableDebugConsole': '0'} and 'RR_MT_CONSOLE' not in s0.extra_env and not s0.allow_console
    s1 = rr.Session('con', tmp_path, copy_root=tmp_path / 'copy', allow_console=True)
    assert s1.forced_options == {} and s1.extra_env.get('RR_MT_CONSOLE') == '1' and s1.info['allow_console'] is True
    s2 = rr.Session('con2', tmp_path, copy_root=tmp_path / 'copy', allow_console=True, forced_options={'PauseOnFocusLost': '0'})
    assert s2.forced_options == {'PauseOnFocusLost': '0'}
    with pytest.raises(ValueError):
        rr.Session('con3', tmp_path, copy_root=tmp_path / 'copy', allow_console=True, use_dll=False)


def _meta_run(tmp_path, name, meta, continued=False, n_frames=3, end=None):
    """_mt_lines 的变体：header.meta 换成给定内容，只留前 n_frames 帧，可加 end 行。"""
    lines = _mt_lines()
    hdr = json.loads(lines[0])
    hdr['meta'] = dict({'seeds': {'start_seed_string': 'ABCD EFGH'}}, **meta)
    hdr['continued'] = continued
    lines[0] = json.dumps(hdr, separators=(',', ':'))
    out = lines[:2 + n_frames]
    if end:
        out.append(json.dumps(dict({'k': 'end', 'n': n_frames, 'frames': n_frames}, reason=end), separators=(',', ':')))
    p = tmp_path / f'{name}.jsonl'
    p.write_text('\n'.join(out) + '\n', encoding='utf-8')
    return p


def test_start_character_and_issues(tmp_path):
    """phase11-human3：回放开局按录制的角色 `restart <玩家 0 角色>` 开预备局再 `seed`（表里 pre 字段）；续局没有 pre；
    Jacob & Esau（19/20）不算多玩家；合作多玩家、贪婪、困难各有 issue（困难的 issue 说明沿用存档里的难度）。"""
    p = _meta_run(tmp_path, 'aza', {'players': [{'type': 7}], 'difficulty': 1, 'challenge': 0})
    run = load_run.Run(p)
    assert replay_run.start_character(run) == 'restart 7'
    t = replay_run.build_replay_table(run, tmp_path / 'irr_replay.lua')
    assert t['pre'] == 'restart 7' and t['start'] == 'seed ABCD EFGH'
    issues = replay_run.replayability(run)
    assert any(s.startswith('难度 1') and '--init-save' in s for s in issues)
    assert not any('角色' in s or '多玩家' in s for s in issues)
    cont = load_run.Run(_meta_run(tmp_path, 'cont', {'players': [{'type': 7}]}, continued=True))
    assert replay_run.start_character(cont) is None
    assert replay_run.build_replay_table(cont, tmp_path / 'irr_replay2.lua')['pre'] is None
    je = load_run.Run(_meta_run(tmp_path, 'je', {'players': [{'type': 19}, {'type': 20}]}))
    assert replay_run.start_character(je) == 'restart 19'
    assert not any('多玩家' in s for s in replay_run.replayability(je))
    coop = load_run.Run(_meta_run(tmp_path, 'coop', {'players': [{'type': 0}, {'type': 7}], 'greed_mode': True}))
    iss = replay_run.replayability(coop)
    assert any('多玩家' in s for s in iss) and any('贪婪' in s for s in iss)
    assert replay_run.start_character(load_run.Run(_meta_run(tmp_path, 'nometa', {}))) is None


def test_start_target_and_name():
    """回放局名预先算：已开局数 + 1，有 pre（预备局）再 + 1。"""
    assert replay_run.start_target(1, None) == 2 and replay_run.start_target(1, 'restart 7') == 3
    assert replay_run.start_target(None, None) == 1
    assert replay_run.replay_run_name('p1-01', 3) == 'run-p1-01-0003'


class _FakeGame:
    """start_replay_run 用的假游戏进程：command 之后按脚本给出 status 序列（模拟极短回放局在轮询前就结束）。"""

    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.sent = []
        self.cur = self.statuses.pop(0)

    def status(self):
        return self.cur

    def command(self, **c):
        self.sent.append(c)
        return len(self.sent)

    def wait_ack(self, cid, timeout=30):
        return self.cur

    def wait(self, pred, timeout, poll=0.1):
        while True:
            if self.cur is not None and pred(self.cur):
                return self.cur
            if not self.statuses:
                raise TimeoutError(f'等待超时，最后状态 {self.cur!r}')
            self.cur = self.statuses.pop(0)


def test_start_replay_run_short_run_already_ended():
    """phase11-human3 的 7 局：回放局（9 帧）在 Python 看到 in_game 之前就结束了（status：in_game False、run None、
    runs 已 +1）。新逻辑按 runs 计数认出回放局（名字预先算好），不再超时重试；带 pre 时目标序号再 +1。"""
    base = {'proc': 'p1-01', 'in_game': True, 'run': 'run-p1-01-0001', 'runs': 1}
    g = _FakeGame([base, dict(base, in_game=False, run=None, runs=2)])
    name, st = replay_run.start_replay_run(g, {'start': 'seed ABCD EFGH', 'pre': None}, 9)
    assert name == 'run-p1-01-0002' and st['runs'] == 2
    assert g.sent == [{'cmd': 'start', 'start': 'seed ABCD EFGH', 'replay': True, 'frames': 9}]
    # 带 pre：预备局（runs=2）不算，等到 runs=3
    g2 = _FakeGame([base, dict(base, run='run-p1-01-0002', runs=2), dict(base, in_game=True, run='run-p1-01-0003', runs=3)])
    name2, st2 = replay_run.start_replay_run(g2, {'start': 'seed ABCD EFGH', 'pre': 'restart 7'}, 100)
    assert name2 == 'run-p1-01-0003' and st2['in_game']
    assert g2.sent[0]['pre'] == 'restart 7'
    # 一直没开出来：照旧超时（外层换进程重试）
    g3 = _FakeGame([base, dict(base)])
    with pytest.raises(TimeoutError):
        replay_run.start_replay_run(g3, {'start': 'seed ABCD EFGH', 'pre': None}, 9)


def test_compare_zero_frame_record(tmp_path):
    """录制 0 帧（按住 R 在第一次逻辑更新前重开，human3 run-0025/0031）：回放 0 帧（0.4.1）或 1 帧（0.4.0）且被帧上限截止
    （frames）都算等长、exact（只比 MT reseed 与开局元数据）；回放 2 帧、或 1 帧但不是帧上限截止的，不相容。"""
    meta = {'players': [{'type': 7}], 'difficulty': 1}
    rec = _meta_run(tmp_path, 'rec0', meta, n_frames=0, end='exit')
    for k in (0, 1):
        c = replay_run.compare(rec, _meta_run(tmp_path, f'rep{k}', meta, n_frames=k, end='frames'))
        assert c['zero_frame_record'] and c['compared'] == 0 and c['same_length'] and c['end_compatible'] and c['exact'], k
    c2 = replay_run.compare(rec, _meta_run(tmp_path, 'rep2', meta, n_frames=2, end='frames'))
    assert not c2['same_length'] and not c2['exact']
    cd = replay_run.compare(rec, _meta_run(tmp_path, 'repd', meta, n_frames=1, end='death'))
    assert not cd['exact']
    # 角色不同（回放开成了 Isaac）：没有帧可比也判不精确
    ci = replay_run.compare(rec, _meta_run(tmp_path, 'repi', {'players': [{'type': 0}], 'difficulty': 1}, n_frames=0, end='frames'))
    assert not ci['start_meta_match'] and not ci['exact']
    assert ci['start_meta']['record']['players'] == [7] and ci['start_meta']['replay']['players'] == [0]


def test_custom_run_flag(tmp_path):
    """phase11-human3：录制是自然局（is_custom_run = false）时回放表写 custom_run = false（回放局在楼层生成前清标记）；
    自定义种子局写 true；续局 / 没有字段时不写。compare 的 start_meta 带 is_custom_run，不同则不 exact。"""
    def seeds(v):
        return {'seeds': {'start_seed_string': 'ABCD EFGH', 'is_custom_run': v}, 'players': [{'type': 7}]}
    for v in (False, True):
        run = load_run.Run(_meta_run(tmp_path, f'c{int(v)}', seeds(v)))
        out = tmp_path / f'irr_replay-c{int(v)}.lua'
        t = replay_run.build_replay_table(run, out)
        assert t['custom_run'] is v and replay_run.record_custom_run(run) is v
        assert f'custom_run = {"true" if v else "false"},' in out.read_text(encoding='utf-8')
    cont = load_run.Run(_meta_run(tmp_path, 'cc', seeds(False), continued=True))
    out = tmp_path / 'irr_replay-cc.lua'
    assert replay_run.build_replay_table(cont, out)['custom_run'] is None
    assert 'custom_run =' not in out.read_text(encoding='utf-8')
    rec = _meta_run(tmp_path, 'rec-nat', seeds(False), n_frames=3, end='exit')
    c = replay_run.compare(rec, _meta_run(tmp_path, 'rep-cust', seeds(True), n_frames=3, end='frames'))
    assert not c['start_meta_match'] and not c['exact'] and c['start_meta']['replay']['is_custom_run'] is True
    assert replay_run.compare(rec, _meta_run(tmp_path, 'rep-nat', seeds(False), n_frames=3, end='frames'))['exact']


def test_inject_restart_extras(tmp_path):
    """phase11-human3：按住 R 重开的局，录制最后一帧的更新里重开已经触发；回放默认注入 ACTION_RESTART（16）的全局查询
    （extra），其它 extra（地图键 13 等）不注入；inject_restart=False 时不注入；inject_extras=True 时全部注入。"""
    lines = _mt_lines()
    for i, extra in ((2, [[0, 16, -1, 1], [0, 13, -1, 1]]), (3, [[0, 13, -1, 1]])):
        f = json.loads(lines[i])
        f['tk'] = [['i1', [], extra], 'u']
        lines[i] = json.dumps(f, separators=(',', ':'), ensure_ascii=False)
    p = tmp_path / 'run-r.jsonl'
    p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    out = tmp_path / 'irr_replay.lua'
    t = replay_run.build_replay_table(run, out)
    text = out.read_text(encoding='utf-8')
    assert t['inject_restart'] and t['extra_ticks'] == 1
    assert 'extras = {' in text and '[1]={["i1"]={{0,16,-1,1}}},' in text and '13,-1' not in text
    t0 = replay_run.build_replay_table(run, out, inject_restart=False)
    assert t0['extra_ticks'] == 0 and 'extras = {' not in out.read_text(encoding='utf-8')
    ta = replay_run.build_replay_table(run, out, inject_extras=True)
    assert ta['extra_ticks'] == 2 and '{0,13,-1,1}' in out.read_text(encoding='utf-8')


def _paused_run(tmp_path, name, header_paused=None, events=(), end=None, mt_shift=False):
    """_mt_lines 的变体：reseed 记录可带 paused（recorder 0.4.2），可在帧后插 ev 行 (n, ev)，可加 end 行（dict），
    mt_shift = 第 2 帧 MT 不同（模拟分歧）。"""
    lines = _mt_lines()
    hdr = json.loads(lines[0])
    hdr['continued'] = True
    if header_paused is not None:
        for r in hdr['mt']['reseeds']:
            r['paused'] = header_paused
    lines[0] = json.dumps(hdr, separators=(',', ':'))
    if mt_shift:
        f = json.loads(lines[3])
        f['mt'] = [999, 999]
        lines[3] = json.dumps(f, separators=(',', ':'), ensure_ascii=False)
    out = lines[:]
    for n, ev in events:
        out.append(json.dumps({'k': 'ev', 'n': n, 'gf': n, 'ev': ev, 'a': [0, 0, 1]}, separators=(',', ':')))
    if end:
        out.append(json.dumps(dict({'k': 'end', 'n': 3, 'frames': 3}, **end), separators=(',', ':')))
    p = tmp_path / f'{name}.jsonl'
    p.write_text('\n'.join(out) + '\n', encoding='utf-8')
    return p


def test_record_start_paused(tmp_path):
    """phase12-human4：录制开局时是否暂停。0.4.2 起看 header.mt.reseeds[0].paused；更早的录制按事件推断（本局第一条
    pause/unpause 是 unpause = 开局时已暂停，控制台 rewind 续上的局）。为真时回放表写 start_paused = true。"""
    cases = [('h1', dict(header_paused=True), (True, 'header')),
             ('h0', dict(header_paused=False, events=[(2, 'unpause')]), (False, 'header')),
             ('e1', dict(events=[(2, 'unpause'), (5, 'pause')]), (True, 'events')),
             ('e0', dict(events=[(2, 'pause'), (2, 'unpause')]), (False, 'events')),
             ('none', dict(), (None, None))]
    for name, kw, want in cases:
        run = load_run.Run(_paused_run(tmp_path, name, **kw))
        assert replay_run.record_start_paused(run) == want, name
        out = tmp_path / f'irr_replay-{name}.lua'
        t = replay_run.build_replay_table(run, out)
        assert t['start_paused'] == want[0] and t['start_paused_from'] == want[1]
        assert ('start_paused = true,' in out.read_text(encoding='utf-8')) == bool(want[0]), name


def test_compare_start_paused(tmp_path):
    """compare 的 start_paused 报告；录制开局暂停、回放没有强制暂停（旧 DLL）且不精确 → first_divergence_category =
    start_paused_not_replayed；回放强制暂停了（end.replay.start_paused.ok）但仍分歧 → 不归这一类；精确时类别为 None。"""
    rec = _paused_run(tmp_path, 'rec', header_paused=True, end=dict(reason='exit_save'))
    forced = {'replay': {'start_paused': {'ok': True, 'hits': 27, 'left_on': False}}}
    ok = replay_run.compare(rec, _paused_run(tmp_path, 'rep-ok', header_paused=True, end=dict(reason='frames', **forced)))
    assert ok['exact'] and ok['first_divergence_category'] is None
    assert ok['start_paused'] == dict(record=True, record_from='header', replay=True, replay_forced=True,
                                      replay_stats=forced['replay']['start_paused'])
    bad = replay_run.compare(rec, _paused_run(tmp_path, 'rep-old', header_paused=False, mt_shift=True, end=dict(reason='frames')))
    assert not bad['exact'] and not bad['start_paused']['replay_forced']
    assert bad['first_divergence_category'] == 'start_paused_not_replayed'
    bad2 = replay_run.compare(rec, _paused_run(tmp_path, 'rep-forced', header_paused=True, mt_shift=True,
                                               end=dict(reason='frames', **forced)))
    assert not bad2['exact'] and bad2['first_divergence_category'] != 'start_paused_not_replayed'
    # 录制开局没暂停：不归这一类
    rec0 = _paused_run(tmp_path, 'rec0', header_paused=False, end=dict(reason='exit_save'))
    c0 = replay_run.compare(rec0, _paused_run(tmp_path, 'rep0', header_paused=False, mt_shift=True, end=dict(reason='frames')))
    assert not c0['exact'] and c0['first_divergence_category'] != 'start_paused_not_replayed'


def test_replay_lua_start_pause(tmp_path):
    """replay.lua（Lua 5.3，lupa）：回放表 start_paused = true 时 start_pause_on/off 各调一次 mt.force_pause(true/false)，
    stats_json 的 start_paused 带 ok、强制次数 hits、left_on；表里没有 start_paused 时不调用、stats 里没有这一项。"""
    lupa = pytest.importorskip('lupa.lua53')
    mod = irr_config.MOD_SRC / 'replay.lua'
    for paused in (True, False):
        tbl = tmp_path / f'tbl{int(paused)}.lua'
        tbl.write_text('return {start = "menu:continue", frames = 3' + (', start_paused = true' if paused else '') + '}\n',
                       encoding='utf-8')
        rt = lupa.LuaRuntime()
        R = rt.execute(f'return dofile([[{mod}]])').load(str(tbl).replace('\\', '/'))
        calls = []
        mt = rt.eval('''function(log) local h = 100
            return {force_pause = function(on) log(on); if not on then h = h + 27 end; return true, 0, h end} end''')(calls.append)
        R.start_pause_on(mt)
        R.start_pause_off(mt)
        st = json.loads(R.stats_json()).get('start_paused')
        if paused:
            assert calls == [True, False] and st == {'ok': True, 'hits': 27, 'left_on': False}
        else:
            assert calls == [] and st is None


# ---------------------------------------------------------------------------------------------- phase13：重建安全（recorder 0.5.0）
def _deg_lines():
    """_mt_lines 改成：第 2 帧是退化帧（"err":1，只有 tk/mt/sd），其后补写 resync room 行，第 3 帧是关键帧（完整行）。"""
    lines = _mt_lines()
    f2 = json.loads(lines[3])
    deg = {'k': 'f', 'n': 2, 'gf': 2, 't': 33, 'err': 1, 'tk': f2['tk'], 'mt': f2['mt'], 'sd': f2['sd']}
    room0 = json.loads(lines[1])
    room0.pop('sd', None)
    room = {'k': 'room', 'n': 3, 'gf': 3, 'resync': 1}   # mod 把 resync 标记写在 gf 之后
    room.update({k: v for k, v in room0.items() if k not in ('k', 'n', 'gf')})
    f30 = json.loads(lines[4])
    f1 = json.loads(lines[2])
    f3 = {'k': 'f', 'n': 3, 'gf': 3, 't': f30['t'], 'kf': 1}   # 键序同 mod：kf 在 t 之后
    f3.update({k: v for k, v in f30.items() if k not in f3})
    f3.update(p=[[0, 32000, 38000, 0, 0, 'WalkDown']], pa=[f1['pa'][0]])
    def mod_order(d):   # 帧行键序同 mod（round-trip 逐字节比较要求）
        head = ['k', 'n', 'gf', 't', 'kf', 'err', 'tk', 'sp', 'ms', 'mt', 'r', 'p', 'e', 'sd', 'pa', 'ea', 'g', 'dr', 'gs', 'ds', 'dg']
        o = {k: d[k] for k in head if k in d}
        o.update({k: v for k, v in d.items() if k not in o})
        return json.dumps(o, separators=(',', ':'), ensure_ascii=False)
    return [lines[0], lines[1], mod_order(f1), mod_order(deg),
            json.dumps(room, separators=(',', ':'), ensure_ascii=False), mod_order(f3)]


def test_degraded_frame_decode(tmp_path):
    """0.5.0 退化帧：读取端标 degraded（观测为 None，不拿上一帧冒充），输入/MT 照常；resync room 行之后关键帧解码正常、
    不标 suspect；round-trip 逐字节；会话校验报 data_issues。"""
    p = tmp_path / 'deg.jsonl'
    end = json.dumps({'k': 'end', 'n': 3, 'reason': 'exit', 'frames': 3, 'errors': 1, 'err_frames': 1, 'write_errors': 0},
                     separators=(',', ':'))
    p.write_text('\n'.join(_deg_lines() + [end]) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    assert run.degraded_frames == [2] and run.input_missing_frames == [] and run.frame_gaps == [] and run.suspect_frames == []
    assert run.resync_rooms and run.resync_rooms[0][1] == 3
    d = run.frame(2)
    assert d.degraded and d.players is None and d.entities is None and d.digest is None and d.room_frame is None
    assert d.mt == [103, 21] and len(d.ticks) == 1 and d.suspect == ['degraded']
    f3 = run.frame(3)
    assert not f3.degraded and f3.suspect is None and f3.players[0]['x'] == 320.0 and f3.room['grid'][22][0] == 22
    seq = list(run.iter_frames())
    assert [s.degraded for s in seq] == [False, True, False] and seq[2].players == f3.players
    assert run.strings[7] == 'HeadLeft'          # 退化帧里的字典条目照样收
    res = load_run.roundtrip(p, sample_every=1, verbose=False)
    assert res['ok'] and res['degraded_frames'] == 1, res
    st = rr.validate_lines(rr.iter_lines_raw(p))
    assert st['degraded_frames'] == [2] and st['resync_rooms'] == 1 and not st['errors']
    issues = rr.data_issues(st)
    assert any('退化帧' in x for x in issues) and any('end.errors=1' in x for x in issues)
    assert any('退化帧' in x for x in run.data_issues())


def test_gap_marks_suspect_frames(tmp_path):
    """帧号缺口（帧行没写出）且之后不是关键帧：缺口之后到下一个关键帧/room 行之前的帧标 suspect（解不出就给 None），
    不静默返回错值；归档校验报帧号缺口与 end.frames 不符。"""
    lines = _mt_lines()
    end = json.dumps({'k': 'end', 'n': 3, 'reason': 'exit', 'frames': 3, 'errors': 0, 'write_errors': 1}, separators=(',', ':'))
    p = tmp_path / 'gap.jsonl'
    p.write_text('\n'.join([lines[0], lines[1], lines[2], lines[4], end]) + '\n', encoding='utf-8')   # 缺第 2 帧
    run = load_run.Run(p)
    assert run.frame_gaps == [(1, 3)] and run.suspect_frames == [3] and run.last_n == 3 and run.frames == 2
    f3 = run.frame(3)
    assert f3.suspect and 'base_broken' in f3.suspect
    assert [s.suspect is not None for s in run.iter_frames()] == [False, True]
    st = rr.validate_lines(rr.iter_lines_raw(p))
    assert st['frame_gaps'] == [[1, 3]]
    issues = rr.data_issues(st)
    assert any('帧号缺口' in x for x in issues) and any('end.frames=3' in x for x in issues) and any('write_errors' in x for x in issues)


def test_compare_skips_degraded_frames(tmp_path):
    """录制里的退化帧没有 digest：compare 跳过这些帧的三层比较（MT 照比），其余全同 -> exact，degraded_skipped 列出；
    录制有帧号缺口 -> exact 一律 False。"""
    rec = tmp_path / 'rec.jsonl'
    rec.write_text('\n'.join(_deg_lines() + ['{"k":"end","n":3,"reason":"exit","frames":3}']) + '\n', encoding='utf-8')
    lines = _mt_lines()
    f3 = json.loads(lines[4])
    rep_lines = list(lines[:4]) + [json.dumps(f3, separators=(',', ':'), ensure_ascii=False),
                                   '{"k":"end","n":3,"reason":"frames","frames":3}']
    rep = tmp_path / 'rep.jsonl'
    rep.write_text('\n'.join(rep_lines) + '\n', encoding='utf-8')
    c = replay_run.compare(rec, rep)
    assert c['exact'] and c['degraded_skipped'] == [2] and c['exact_note']
    # MT 在退化帧上不同 -> 不 exact
    bad = _deg_lines()
    d = json.loads(bad[3])
    d['mt'] = [1, 1]
    bad[3] = json.dumps(d, separators=(',', ':'))
    rec2 = tmp_path / 'rec2.jsonl'
    rec2.write_text('\n'.join(bad + ['{"k":"end","n":3,"reason":"exit","frames":3}']) + '\n', encoding='utf-8')
    assert not replay_run.compare(rec2, rep)['exact']
    gap = tmp_path / 'gap.jsonl'
    gap.write_text('\n'.join([lines[0], lines[1], lines[2], lines[4], '{"k":"end","n":3,"reason":"exit","frames":3}']) + '\n',
                   encoding='utf-8')
    assert not replay_run.compare(gap, rep)['exact']


def test_replay_table_with_degraded_frame(tmp_path):
    """退化帧的 tk 照样进回放表；帧上限 = 最后帧号；replayability 报退化帧（不阻止回放）。"""
    p = tmp_path / 'deg.jsonl'
    p.write_text('\n'.join(_deg_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    info = replay_run.build_replay_table(run, tmp_path / 'irr_replay.lua', mouse=False)
    text = (tmp_path / 'irr_replay.lua').read_text(encoding='utf-8')
    assert info['frames'] == 3 and 'frames = 3,' in text
    assert any('退化帧' in x for x in replay_run.replayability(run))


def test_truncated_note_write_failure():
    """有结束信号却没有 end 行 = end 行没写出去（写失败），不是进程异常结束；flush 间隔决定"丢多少"的措辞。"""
    n = rr.truncated_note({'abnormal': True, 'exit_hex': '0xC0000005'}, {'reason': 'exit', 'write_errors': 3})
    assert '写失败' in n and '异常结束' not in n.split('不是')[0]
    assert '约 1 秒' in rr.truncated_note(None, None, 30) and '约 10 秒' in rr.truncated_note(None, None, None)
    assert '0xC0000005' in rr.truncated_note({'abnormal': True, 'exit_hex': '0xC0000005'})


def test_snapshot_blobs_dedup_and_old_layout(tmp_path):
    """快照按内容去重存 save/blobs/<sha256>（两份同内容快照共用一个 blob），snapshot_files 新旧布局都认，
    replay_run.restore_init_save 从去重布局拷回存档目录。"""
    sd = tmp_path / 'savedir'
    sd.mkdir()
    (sd / 'persistentgamedata1.dat').write_bytes(b'P1' * 100)
    (sd / 'gamestate1.dat').write_bytes(b'G' * 50)
    (sd / 'log.txt').write_text('log')
    blobs = tmp_path / 'save' / 'blobs'
    m1 = rr.snapshot_save(tmp_path / 'save' / 'run-a', sd, blobs=blobs)
    m2 = rr.snapshot_save(tmp_path / 'save' / 'run-b', sd, blobs=blobs)
    assert m1['files']['gamestate1.dat']['sha256'] == m2['files']['gamestate1.dat']['sha256']
    assert len(list(blobs.iterdir())) == 2 and not (tmp_path / 'save' / 'run-a' / 'gamestate1.dat').exists()
    fa = rr.snapshot_files(tmp_path / 'save' / 'run-a')
    assert sorted(fa) == ['gamestate1.dat', 'persistentgamedata1.dat'] and fa['gamestate1.dat'].read_bytes() == b'G' * 50
    old = tmp_path / 'old'
    rr.snapshot_save(old, sd)          # 旧布局：文件直接放在快照目录
    fo = rr.snapshot_files(old)
    assert sorted(fo) == ['gamestate1.dat', 'persistentgamedata1.dat'] and fo['gamestate1.dat'].path.parent == old

    class FakeSess:
        pass
    s = FakeSess()
    s.save_dir = tmp_path / 'target'
    s.save_dir.mkdir()
    (s.save_dir / 'gamestate1.dat').write_bytes(b'old')
    s.dir = tmp_path / 'replaysess'
    s.init_save_from = tmp_path / 'save' / 'run-a'
    s.init_save_exclude = {'gamestate1.dat'}
    s.enforce_options = False
    r = replay_run.restore_init_save(s, 1)
    assert r['copied'] == ['persistentgamedata1.dat'] and r['moved'] == ['gamestate1.dat']
    assert (s.save_dir / 'persistentgamedata1.dat').read_bytes() == b'P1' * 100


def _write_signal(irr, run, save_copy, mtime=None):
    p = irr / f'signal-{run}.start.json'
    p.write_text(json.dumps({'run': run, 'continued': False, 'save_copy': save_copy}), encoding='utf-8')
    if mtime is not None:
        import os
        os.utime(p, (mtime, mtime))
    return p


def test_savewatcher_mod_copy_and_rapid_restarts(tmp_path):
    """mod 的开局拷贝（信号 save_copy + savecopy-<run>-<文件>）直接入库为该局快照（kind=mod、不会晚），连续 3 个开局信号
    一次处理、内容各自正确；同内容去重。"""
    irr, save_root, sd = tmp_path / 'lua', tmp_path / 'save', tmp_path / 'savedir'
    irr.mkdir()
    sd.mkdir()
    for k, content in enumerate([b'A' * 10, b'B' * 10, b'A' * 10], 1):
        run = f'run-p1-01-{k:04d}'
        (irr / f'savecopy-{run}-gamestate1.dat').write_bytes(content)
        (irr / f'savecopy-{run}-persistentgamedata1.dat').write_bytes(b'P')
        _write_signal(irr, run, {'files': {'gamestate1.dat': 10, 'persistentgamedata1.dat': 1, 'gamestate2.dat': None},
                                 'bytes': 11, 'ms': 1})
    recs = {}
    w = rr.SaveWatcher(irr, save_root, recs, sd, check=False)
    w.poll_once()
    assert sorted(recs) == ['run-p1-01-0001', 'run-p1-01-0002', 'run-p1-01-0003']
    for run, content in (('run-p1-01-0001', b'A' * 10), ('run-p1-01-0002', b'B' * 10), ('run-p1-01-0003', b'A' * 10)):
        assert recs[run]['kind'] == 'mod' and recs[run]['late'] is False and recs[run]['absent'] == ['gamestate2.dat']
        assert rr.snapshot_files(save_root / run)['gamestate1.dat'].read_bytes() == content
        assert rr.snapshot_status(save_root / run)['late'] is False
    assert len(list((save_root / 'blobs').iterdir())) == 3   # A、B、P


def test_savewatcher_python_fallback_detects_late(tmp_path):
    """没有 mod 拷贝（旧 mod）时退回 Python 快照：存档文件 mtime 晚于本局开局信号 = late，并写进清单；
    snapshot_status 对旧会话（清单里没有 late）按开局信号推断出同样结论。"""
    import os
    import time as _t
    irr, save_root, sd = tmp_path / 'lua', tmp_path / 'save', tmp_path / 'savedir'
    irr.mkdir()
    sd.mkdir()
    now = _t.time()
    (sd / 'gamestate1.dat').write_bytes(b'later')
    os.utime(sd / 'gamestate1.dat', (now, now))
    _write_signal(irr, 'run-p1-01-0001', None, mtime=now - 5)
    recs = {}
    w = rr.SaveWatcher(irr, save_root, recs, sd, check=False)
    rr_wait = rr.wait_save_quiet
    try:
        rr.wait_save_quiet = lambda *a, **k: 0.0
        w.poll_once()
    finally:
        rr.wait_save_quiet = rr_wait
    rec = recs['run-p1-01-0001']
    assert rec['kind'] == 'python' and rec['late'] and rec['late_reasons']
    assert rr.snapshot_status(save_root / 'run-p1-01-0001')['late'] is True
    # 旧会话布局：清单里没有 late 字段 -> 按 lua/signal-<run>.start.json 推断
    old = tmp_path / 'oldsess'
    (old / 'lua').mkdir(parents=True)
    _write_signal(old / 'lua', 'run-x', None, mtime=now - 5)
    _write_signal(old / 'lua', 'run-y', None, mtime=now + 5)
    for run in ('run-x', 'run-y'):
        rr.snapshot_save(old / 'save' / run, sd)
        man = json.loads((old / 'save' / run / 'manifest.json').read_text(encoding='utf-8'))
        assert 'late' not in man
    assert rr.snapshot_status(old / 'save' / 'run-x')['late'] is True
    assert rr.snapshot_status(old / 'save' / 'run-y')['late'] is False


def test_recover_session(tmp_path):
    """启动器被杀之后 --recover：归档 lua/ 里的原始 run 文件（截断局标出）、mod 开局拷贝入库、session.json 补成
    state=recovered、按 recover.json 还原 options.ini；已收尾的会话拒绝重做；find_unfinished 找得到未收尾的会话。"""
    out_root = tmp_path / 'sessions'
    sdir = out_root / 'kill1'
    (sdir / 'lua').mkdir(parents=True)
    (sdir / 'game').mkdir()
    copy = tmp_path / 'copy'
    save_dir = copy / 'profile' / rr.SAVE_SUBDIR
    save_dir.mkdir(parents=True)
    (save_dir / 'options.ini').write_text('[Options]\nEnableDebugConsole=0\nPauseOnFocusLost=1\n', encoding='utf-8')
    (save_dir / 'persistentgamedata1.dat').write_bytes(b'P' * 7)
    rec = dict(schema='isaac-run-recover-v1', state='recording', name='kill1', session_dir=str(sdir), out_root=str(out_root),
               copy=str(copy), save_dir=str(save_dir), use_dll=True, raw_policy='stage', allow_console=False,
               launcher_pid=1, options_file=str(save_dir / 'options.ini'), forced_before={'EnableDebugConsole': '1'},
               forced={'EnableDebugConsole': '0'}, cmd_history_before=[])
    (sdir / 'recover.json').write_text(json.dumps(rec), encoding='utf-8')
    (sdir / 'session.json').write_text(json.dumps(dict(schema='isaac-run-session-v1', name='kill1', state='recording',
                                                       launches=[], runs=[], notes=[],
                                                       options=dict(before={'EnableDebugConsole': '1'}))), encoding='utf-8')
    lines = _mt_lines()
    (sdir / 'lua' / 'run-p1-01-0001.jsonl').write_bytes(('\n'.join(lines[:4]) + '\n' + lines[4][:30]).encode('utf-8'))
    (sdir / 'lua' / 'savecopy-run-p1-01-0001-persistentgamedata1.dat').write_bytes(b'P' * 7)
    _write_signal(sdir / 'lua', 'run-p1-01-0001', {'files': {'persistentgamedata1.dat': 7, 'gamestate1.dat': None}})
    assert rr.find_unfinished(out_root) == [sdir]
    sess, info = rr.recover_session(sdir)
    assert info['state'] == 'recovered' and info['recovered']['raw_runs_found'] == ['run-p1-01-0001.jsonl']
    r = info['runs'][0]
    assert r['verified'] and r['validation']['truncated'] and r['validation']['frames'] == 2 and r['data_ok'] is True
    assert r['save_snapshot']['kind'] == 'mod' and '异常结束' in r['note']
    assert 'EnableDebugConsole=1' in (save_dir / 'options.ini').read_text(encoding='utf-8')
    assert info['options']['restored'] == {'EnableDebugConsole': '1'}
    assert json.loads((sdir / 'recover.json').read_text(encoding='utf-8'))['state'] == 'recovered'
    assert json.loads((sdir / 'session.json').read_text(encoding='utf-8'))['state'] == 'recovered'
    assert (sdir / 'runs' / 'run-0001.jsonl.zst').exists() and not (sdir / 'lua' / 'run-p1-01-0001.jsonl').exists()
    assert rr.find_unfinished(out_root) == []
    with pytest.raises(RuntimeError):
        rr.recover_session(sdir)


def test_game_process_env_drops_fault(monkeypatch):
    """IRR_FAULT 只在调用方显式给出时传给游戏进程（不从外层环境继承，免得回放进程也注入）；IRR_SAVE_DIR/FILES 总是给。"""
    captured = {}

    class Boom(Exception):
        pass

    def fake_popen(cmd, cwd=None, env=None, stdout=None, stderr=None):
        captured['env'] = env
        raise Boom()
    monkeypatch.setenv('IRR_FAULT', 'frame:1')
    monkeypatch.setattr(rr.subprocess, 'Popen', fake_popen)
    import tempfile
    d = Path(tempfile.mkdtemp())
    copy = rr.GameCopy(d / 'copy')
    with pytest.raises(Boom):
        rr.GameProcess(copy, d / 'irr', 'p1', d / 'logs', use_dll=False, save_dir=d / 'save')
    env = captured['env']
    assert 'IRR_FAULT' not in env and env['IRR_SAVE_DIR'].endswith('/save') and 'gamestate1.dat' in env['IRR_SAVE_FILES']
    with pytest.raises(Boom):
        rr.GameProcess(copy, d / 'irr', 'p2', d / 'logs', use_dll=False, save_dir=d / 'save', extra_env={'IRR_FAULT': 'room:2'})
    assert captured['env']['IRR_FAULT'] == 'room:2'


# ---------------------------------------------------------------------------------------------- phase14（recorder 0.5.1）
MOD_DIR = irr_config.MOD_SRC


def test_metadata_version_matches_main_lua():
    """A3：metadata.xml 的 <version> 与 main.lua 的 VERSION 相同。"""
    import re as _re
    main = (MOD_DIR / 'main.lua').read_text(encoding='utf-8')
    meta = (MOD_DIR / 'metadata.xml').read_text(encoding='utf-8')
    v_main = _re.search(r'local VERSION = "([^"]+)"', main).group(1)
    v_meta = _re.search(r'<version>([^<]+)</version>', meta).group(1).strip()
    assert v_main == v_meta, (v_main, v_meta)


def _recover_fixture(tmp_path, raw_policy='stage'):
    out_root = tmp_path / 'sessions'
    sdir = out_root / 'kill1'
    (sdir / 'lua').mkdir(parents=True)
    (sdir / 'game').mkdir()
    copy = tmp_path / 'copy'
    save_dir = copy / 'profile' / rr.SAVE_SUBDIR
    save_dir.mkdir(parents=True)
    (save_dir / 'options.ini').write_text('[Options]\nEnableDebugConsole=0\n', encoding='utf-8')
    rec = dict(schema='isaac-run-recover-v1', state='recording', name='kill1', session_dir=str(sdir), out_root=str(out_root),
               copy=str(copy), save_dir=str(save_dir), use_dll=True, raw_policy=raw_policy, allow_console=False,
               launcher_pid=1, options_file=str(save_dir / 'options.ini'), forced_before={'EnableDebugConsole': '1'},
               forced={'EnableDebugConsole': '0'}, cmd_history_before=[])
    (sdir / 'recover.json').write_text(json.dumps(rec), encoding='utf-8')
    (sdir / 'session.json').write_text(json.dumps(dict(schema='isaac-run-session-v1', name='kill1', state='recording',
                                                       launches=[], runs=[], notes=['原来的'],
                                                       options=dict(before={'EnableDebugConsole': '1'}))), encoding='utf-8')
    (sdir / 'lua' / 'run-p1-01-0001.jsonl').write_text('\n'.join(_mt_lines()) + '\n', encoding='utf-8')
    return out_root, sdir


def test_recover_force_refuses_when_raw_gone_and_backs_up(tmp_path):
    """A1：--recover 覆盖 session.json 前先备份成 session.before-recover-<时间戳>.json；已收尾且原始 run 文件已挪走
    （runs/ 里有归档、lua/ 里没有原始文件）时 --force 拒绝执行（以前会把 session.json 写成 runs=[]）。"""
    out_root, sdir = _recover_fixture(tmp_path)
    sess, info = rr.recover_session(sdir)
    baks = sorted(sdir.glob('session.before-recover-*.json'))
    assert len(baks) == 1 and json.loads(baks[0].read_text(encoding='utf-8'))['notes'] == ['原来的']
    assert len(info['runs']) == 1 and not list((sdir / 'lua').glob('run-*.jsonl'))
    before = (sdir / 'session.json').read_text(encoding='utf-8')
    with pytest.raises(RuntimeError, match='runs/'):
        rr.recover_session(sdir, force=True)
    assert (sdir / 'session.json').read_text(encoding='utf-8') == before    # 没被改写
    assert len(json.loads(before)['runs']) == 1
    # 原始文件还在（keep 策略）时 --force 可以重做，且再备份一次
    out2, sdir2 = _recover_fixture(tmp_path / 'b', raw_policy='keep')
    rr.recover_session(sdir2)
    assert list((sdir2 / 'lua').glob('run-*.jsonl'))
    _s, info2 = rr.recover_session(sdir2, force=True)
    assert len(info2['runs']) == 1 and len(list(sdir2.glob('session.before-recover-*.json'))) == 2


def test_find_unfinished_skips_live_launcher(tmp_path):
    """A2：recover.json 的 launcher_pid 还活着（另一个窗口正在录）时 find_unfinished 不提示；进程结束后提示。"""
    import subprocess
    import sys
    out_root, sdir = _recover_fixture(tmp_path)
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    try:
        rec = json.loads((sdir / 'recover.json').read_text(encoding='utf-8'))
        rec['launcher_pid'] = child.pid
        (sdir / 'recover.json').write_text(json.dumps(rec), encoding='utf-8')
        assert rr.launcher_alive(child.pid)
        assert rr.find_unfinished(out_root) == []
        with pytest.raises(RuntimeError, match='还在运行'):
            rr.recover_session(sdir)
    finally:
        child.terminate()      # 本测试自己启动的子进程
        child.wait(10)
    assert not rr.launcher_alive(child.pid)
    assert rr.find_unfinished(out_root) == [sdir]
    assert not rr.launcher_alive(None) and not rr.launcher_alive('x')


def test_blob_zstd_layouts(tmp_path):
    """B1：blob 存成 <sha256>.zst（sha256 = 原始内容），snapshot_files 透明返回原始内容；0.5.0 未压缩 blob 与旧的直接文件
    布局照常可读；内容与清单 sha256 不符时报错；已有未压缩 blob 时复用、不重复存。"""
    import hashlib
    import zstandard
    sd = tmp_path / 'savedir'
    sd.mkdir()
    content = bytes(range(256)) * 200
    (sd / 'persistentgamedata1.dat').write_bytes(content)
    (sd / 'options.ini').write_text('[Options]\nA=1\n', encoding='utf-8')
    blobs = tmp_path / 'save' / 'blobs'
    man = rr.snapshot_save(tmp_path / 'save' / 'run-a', sd, blobs=blobs)
    sha = hashlib.sha256(content).hexdigest()
    assert man['files']['persistentgamedata1.dat']['sha256'] == sha
    assert man['files']['persistentgamedata1.dat']['blob'] == f'../blobs/{sha}.zst'
    z = (blobs / f'{sha}.zst').read_bytes()
    assert len(z) < len(content) // 10 and zstandard.ZstdDecompressor().decompress(z) == content
    fa = rr.snapshot_files(tmp_path / 'save' / 'run-a')
    assert fa['persistentgamedata1.dat'].compressed and fa['persistentgamedata1.dat'].read_bytes() == content
    dst = fa['persistentgamedata1.dat'].copy_to(tmp_path / 'out.dat')
    assert dst.read_bytes() == content
    with pytest.raises(TypeError):
        open(fa['persistentgamedata1.dat'], 'rb')    # 压缩 blob 不能当路径用（拿到的会是 .zst）
    # 0.5.0 未压缩 blob 布局
    b0 = tmp_path / 's050' / 'save' / 'blobs'
    b0.mkdir(parents=True)
    (b0 / sha).write_bytes(content)
    snap = tmp_path / 's050' / 'save' / 'run-x'
    snap.mkdir()
    (snap / 'manifest.json').write_text(json.dumps({'files': {'persistentgamedata1.dat': {
        'bytes': len(content), 'sha256': sha, 'blob': f'../blobs/{sha}'}}}), encoding='utf-8')
    f0 = rr.snapshot_files(snap)['persistentgamedata1.dat']
    assert not f0.compressed and f0.read_bytes() == content and Path(f0) == (b0 / sha).resolve()
    # 往已有未压缩 blob 的库里再存同内容：复用 <sha>，不另写 <sha>.zst
    sha2, p2 = rr.put_blob(b0, sd / 'persistentgamedata1.dat')
    assert sha2 == sha and p2 == b0 / sha and not (b0 / f'{sha}.zst').exists()
    # 内容被改坏：读取时按清单 sha256 报错
    (b0 / sha).write_bytes(content[:-1] + b'X')
    with pytest.raises(OSError):
        rr.snapshot_files(snap)['persistentgamedata1.dat'].read_bytes()


@pytest.mark.skipif(__import__('os').name != 'nt', reason='Windows 回收站')
def test_recycle_small_temp_files(tmp_path):
    """B2：只对临时小文件调用回收站：送进去后原处不再有文件；不存在的文件 -> ok=False、不调用。"""
    a = tmp_path / 'irr-test-a.jsonl'
    b = tmp_path / 'irr-test-b.dat'
    a.write_bytes(b'{"k":"header"}\n')
    b.write_bytes(b'x' * 10)
    pol = rr.recycle_bin_policy(Path(tmp_path).anchor)
    if pol.get('drive_type') != 3 or pol.get('nuke_on_delete'):
        pytest.skip(f'临时目录所在盘不能用回收站：{pol}')
    r = rr.recycle_files([a, b])
    assert r['ok'], r
    assert not a.exists() and not b.exists()
    r2 = rr.recycle_files([tmp_path / 'nope.jsonl'])
    assert not r2['ok'] and '不存在' in r2['error']


def _archive_fixture(tmp_path, policy, monkeypatch=None, recycle_result=None):
    sess = object.__new__(rr.Session)
    sess.name = 'arc'
    sess.out_root = tmp_path / 'sessions'
    sess.dir = sess.out_root / 'arc'
    sess.irr_dir = sess.dir / 'lua'
    sess.irr_dir.mkdir(parents=True)
    sess.raw_policy = policy
    sess.allow_console = False
    sess.info = dict(runs=[], launches=[])
    sess.use_dll = True
    sess.snapshots = {'run-p1-01-0001': dict(kind='mod', late=False)}
    (sess.irr_dir / 'run-p1-01-0001.jsonl').write_text('\n'.join(_mt_lines()) + '\n', encoding='utf-8')
    (sess.irr_dir / 'savecopy-run-p1-01-0001-gamestate1.dat').write_bytes(b'G')
    return sess


def test_archive_raw_policies(tmp_path, monkeypatch):
    """B2：recycle 成功 -> raw_disposition=recycled，原始 jsonl 与 savecopy 一起送；失败 -> 退回 stage 并在记录里说明；
    压缩校验没通过的局永远原地保留原始文件。"""
    calls = []

    def fake_ok(paths):
        calls.append([Path(p).name for p in paths])
        return dict(ok=True, files=[str(p) for p in paths])
    monkeypatch.setattr(rr, 'recycle_files', fake_ok)
    s = _archive_fixture(tmp_path / 'a', 'recycle')
    s.archive_runs()
    r = s.info['runs'][0]
    assert r['verified'] and r['raw_disposition'] == 'recycled' and r['raw_recycled'] is True
    assert calls == [['run-p1-01-0001.jsonl', 'savecopy-run-p1-01-0001-gamestate1.dat']]

    monkeypatch.setattr(rr, 'recycle_files', lambda paths: dict(ok=False, error='模拟失败', files=[]))
    s = _archive_fixture(tmp_path / 'b', 'recycle')
    s.archive_runs()
    r = s.info['runs'][0]
    assert r['raw_disposition'] == 'staged' and '模拟失败' in r['raw_recycle_fallback']
    assert Path(r['raw_staged_to']).exists() and not (s.irr_dir / 'run-p1-01-0001.jsonl').exists()
    assert (s.out_root / '_raw_staging' / 'arc' / 'savecopy' / 'savecopy-run-p1-01-0001-gamestate1.dat').exists()
    assert s.summary()['raw_recycle_fallbacks'] == 1

    def boom(*a, **k):
        raise RuntimeError('压缩校验失败（模拟）')
    monkeypatch.setattr(rr, 'compress_and_verify', boom)
    monkeypatch.setattr(rr, 'recycle_files', fake_ok)
    calls.clear()
    s = _archive_fixture(tmp_path / 'c', 'recycle')
    s.archive_runs()
    r = s.info['runs'][0]
    assert 'archive_error' in r and r['raw_disposition'].startswith('kept') and calls == []
    assert (s.irr_dir / 'run-p1-01-0001.jsonl').exists()


def test_compress_and_verify_readable_everywhere(tmp_path):
    """B3：新压缩配置归档的文件 load_run/open_run_lines 都能读、逐字节一致；旧配置（单线程 zstd-19）的文件照常读。"""
    import zstandard
    raw = tmp_path / 'run-p1-01-0001.jsonl'
    raw.write_text('\n'.join(_mt_lines()) + '\n', encoding='utf-8')
    dst = tmp_path / 'run-0001.jsonl.zst'
    res = rr.compress_and_verify(raw, dst)
    assert res['verified'] and res['zstd'] == rr.ARCHIVE_ZSTD
    assert load_run.Run(dst).frames == 3
    with rr.open_run_lines(dst) as f:
        assert f.read() == raw.read_bytes()
    old = tmp_path / 'old.jsonl.zst'
    old.write_bytes(zstandard.ZstdCompressor(level=19, write_checksum=True).compress(raw.read_bytes()))
    assert load_run.Run(old).frames == 3


def _fx_lines(omit_variant_rows=True):
    """fxkey 合成录像：idx 3 = NPC，idx 5 = 省略名单里的特效（variant 21），idx 6 = 名单外的特效（variant 94）。
    omit_variant_rows=False 时生成同一局的 full 模式录像（每帧都有 idx 5）。"""
    lines = [json.loads(x) for x in _v2_lines()]
    hdr = lines[0]
    hdr['obs'] = 'fxkey' if omit_variant_rows else 'full'
    hdr['fx_omit'] = [21] if omit_variant_rows else None

    def er(idx, t, v, x, init):
        return [idx, t, v, 0, x, 1000, 0, 0, 0, 0, 1, init, init, 0, -1, 1, 0, 'Idle', 0]
    ea = [0, 6, None, -1, 0, 100, 100, 0, 100, 100, 100, 100, 0, 0, 0, None, None, None, None, None, None, None, 0, 0, 0, 0]

    def eap(k):
        return [k] + ea[1:]
    f1 = dict(k='f', n=1, gf=1, t=0, kf=1, tk=['u'], r=[1, 1, 0, 84], p=[[0, 32000, 38000, 0, 0, 'WalkDown']],
              e=[er(3, 10, 0, 100, 33), er(5, 1000, 21, 200, 55), er(6, 1000, 94, 300, 66)],
              sd=[[4, 'gfx/001.000_Player.anm2'], [5, 'HeadDown'], [6, 'gfx/x.anm2']],
              pa=[[0, 4, 5, 0, 0, 100, 100, 0, 100, 100, 100, 100, 0, 0, 0, 100, 100, 100, 100, 0, 0, 0, 0, 0, 0, 0, -1, -1]],
              ea=[eap(3), eap(5), eap(6)], dg=[1, 2, 3])
    e2 = [3, [5, [[4, 7]]], [6, [[4, 1]]]] if not omit_variant_rows else [3, [6, [[4, 1]]]]
    if not omit_variant_rows:
        e2 = [3, [5, [[4, 7]]], [6, [[4, 1]]]]
    f2 = dict(k='f', n=2, gf=2, t=33, tk=['u'], r=[2, 1, 0, 84], p=[0], e=e2, dg=[4, 5, 6])
    e3 = [3, 6, er(9, 1000, 94, 400, 99)] + ([5] if not omit_variant_rows else [])
    ea3 = [eap(9)]
    f3 = dict(k='f', n=3, gf=3, t=66, tk=['u'], r=[3, 1, 0, 84], p=[0], e=e3, ea=ea3, dg=[7, 8, 9])
    f4 = dict(k='f', n=4, gf=4, t=99, kf=1, tk=['u'], r=[4, 1, 0, 84], p=[[0, 32000, 38000, 0, 0, 'WalkDown']],
              e=[er(3, 10, 0, 100, 33), er(5, 1000, 21, 207, 55), er(6, 1000, 94, 301, 66), er(9, 1000, 94, 400, 99)],
              pa=[[0, 4, 5, 0, 0, 100, 100, 0, 100, 100, 100, 100, 0, 0, 0, 100, 100, 100, 100, 0, 0, 0, 0, 0, 0, 0, -1, -1]],
              ea=[eap(3), eap(5), eap(6), eap(9)], dg=[10, 11, 12])
    return [json.dumps(x, separators=(',', ':'), ensure_ascii=False) for x in (hdr, lines[1], f1, f2, f3, f4)]


def test_fxkey_reader(tmp_path):
    """B4：fxkey 录像的非关键帧不含省略名单里的特效（不拿关键帧旧值补），并标 fx_omitted；关键帧完整；顺序/随机访问一致；
    逐字节 round-trip；replay_run.explain 比较 fxkey 与 full 时忽略被省略的变体。"""
    p = tmp_path / 'run-fx.jsonl'
    p.write_text('\n'.join(_fx_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    assert run.obs == 'fxkey' and run.fx_omit == [21]
    f1, f2, f3, f4 = (run.frame(n) for n in (1, 2, 3, 4))
    assert f1.fx_omitted is None and f4.fx_omitted is None and run.effects_complete(f1)
    assert f2.fx_omitted == [21] and f3.fx_omitted == [21] and not run.effects_complete(f2)
    assert [e['idx'] for e in f1.entities] == [3, 5, 6]
    assert [e['idx'] for e in f2.entities] == [3, 6] and f2.entities[1]['x'] == 3.01
    assert [e['idx'] for e in f3.entities] == [3, 6, 9]
    assert [e['idx'] for e in f4.entities] == [3, 5, 6, 9] and f4.entities[1]['x'] == 2.07
    assert [run.is_omitted_effect(e) for e in f4.entities] == [False, True, False, False]
    assert [a['_raw'][0] for a in f3.entity_appearance if a] == [3, 6, 9]
    seq = list(run.iter_frames())
    assert [[e['idx'] for e in s.entities] for s in seq] == [[3, 5, 6], [3, 6], [3, 6, 9], [3, 5, 6, 9]]
    assert [s.fx_omitted for s in seq] == [None, [21], [21], None]
    res = load_run.roundtrip(p, sample_every=1, verbose=False)
    assert res['ok'], res
    q = tmp_path / 'run-full.jsonl'
    q.write_text('\n'.join(_fx_lines(False)) + '\n', encoding='utf-8')
    full = load_run.Run(q)
    assert full.fx_omit is None and full.frame(2).fx_omitted is None and [e['idx'] for e in full.frame(2).entities] == [3, 5, 6]
    ex = replay_run.explain(f2, full.frame(2), 'full')
    assert ex.get('fx_omitted_variants_ignored') == [21] and 'effects' not in ex and 'entities_record_only' not in ex


def test_obs_env_and_game_env(monkeypatch):
    """B4：obs_env 生成 IRR_OBS/IRR_FX_OMIT；游戏进程不从外层环境继承 IRR_OBS/IRR_FX_OMIT（只认调用方显式给的）。"""
    assert rr.obs_env('full') == {} and rr.obs_env(None) == {}
    assert rr.obs_env('fxkey') == {'IRR_OBS': 'fxkey'}
    assert rr.obs_env('fxkey', '21,41') == {'IRR_OBS': 'fxkey', 'IRR_FX_OMIT': '21,41'}
    with pytest.raises(ValueError):
        rr.obs_env('bogus')
    captured = {}

    class Boom(Exception):
        pass

    def fake_popen(cmd, cwd=None, env=None, stdout=None, stderr=None):
        captured['env'] = env
        raise Boom()
    monkeypatch.setenv('IRR_OBS', 'keyframe')
    monkeypatch.setenv('IRR_FX_OMIT', '1')
    monkeypatch.setattr(rr.subprocess, 'Popen', fake_popen)
    import tempfile
    d = Path(tempfile.mkdtemp())
    copy = rr.GameCopy(d / 'copy')
    with pytest.raises(Boom):
        rr.GameProcess(copy, d / 'irr', 'p1', d / 'logs', use_dll=False, save_dir=d / 'save')
    assert 'IRR_OBS' not in captured['env'] and 'IRR_FX_OMIT' not in captured['env']
    with pytest.raises(Boom):
        rr.GameProcess(copy, d / 'irr', 'p2', d / 'logs', use_dll=False, save_dir=d / 'save', extra_env=rr.obs_env('fxkey'))
    assert captured['env']['IRR_OBS'] == 'fxkey'


def test_fx_omit_default_list_documented():
    """B4：mod 内置的省略名单与 README 列出的名单一致（都是 EffectVariant 编号）。"""
    import re as _re
    main = (MOD_DIR / 'main.lua').read_text(encoding='utf-8')
    m = _re.search(r'local FX_OMIT_DEFAULT = "([0-9,]+)"\s*\.\.\s*"([0-9,]+)"', main)
    lua_list = sorted(int(x) for x in (m.group(1) + m.group(2)).split(',') if x)
    readme = (MOD_DIR / 'README.md').read_text(encoding='utf-8')
    rm = _re.search(r'<!-- fx_omit_default: ([0-9,]+) -->', readme)
    assert rm, 'README 里要有 <!-- fx_omit_default: ... --> 标记'
    assert lua_list == sorted(int(x) for x in rm.group(1).split(','))


class _StopMain(Exception):
    pass


def _capture_session(monkeypatch):
    """把 rr.Session 换成只记录参数的假类（构造时抛 _StopMain），返回记录 dict。"""
    got = {}

    def fake(*args, **kw):
        got['args'], got['kw'] = args, kw
        raise _StopMain()
    monkeypatch.setattr(rr, 'Session', fake)
    monkeypatch.setattr(rr, 'find_unfinished', lambda out_root: [])
    return got


def test_record_launcher_default_obs_is_fxkey(tmp_path, monkeypatch):
    """phase15：真人录制启动器（run_recording CLI）不传 --obs 时用 fxkey；--obs full 显式选回完整模式。"""
    assert rr.RECORD_DEFAULT_OBS == 'fxkey'
    got = _capture_session(monkeypatch)
    with pytest.raises(_StopMain):
        rr.main(['--session', 'x', '--out-root', str(tmp_path)])
    assert got['kw']['extra_env'] == {'IRR_OBS': 'fxkey'}
    with pytest.raises(_StopMain):
        rr.main(['--session', 'y', '--out-root', str(tmp_path), '--obs', 'full'])
    assert not got['kw']['extra_env']   # full = 不设 IRR_OBS（mod 默认）
    with pytest.raises(_StopMain):
        rr.main(['--session', 'z', '--out-root', str(tmp_path), '--obs', 'keyframe'])
    assert got['kw']['extra_env'] == {'IRR_OBS': 'keyframe'}


def test_record_run_ps1_default_obs_fxkey():
    """phase15：record_run.ps1 的 -Obs 默认 fxkey，并且总是把 --obs 显式传给 Python（-Obs full 才选得回完整模式）。"""
    import re as _re
    ps1 = (irr_config.REPO_ROOT / 'record_run.ps1').read_text(encoding='utf-8-sig')
    m = _re.search(r"\[ValidateSet\('full', 'keyframe', 'fxkey'\)\]\[string\]\$Obs = '(\w+)'", ps1)
    assert m and m.group(1) == 'fxkey'
    assert "$Arguments += @('--obs', $Obs)" in ps1
    assert "if ($Obs -ne 'full')" not in ps1


def test_session_and_replay_defaults_stay_full(tmp_path, monkeypatch):
    """phase15：只改启动器默认。Session 类（测试 harness、回放进程都用它）不设 IRR_OBS，session.json 记 obs = full；
    显式 fxkey 时记 fxkey；replay_run 的 --obs 默认 full。"""
    s0 = rr.Session('plain', tmp_path, copy_root=tmp_path / 'copy')
    assert 'IRR_OBS' not in s0.extra_env and s0.info['obs'] == 'full' and s0.info['fx_omit_override'] is None
    s1 = rr.Session('fx', tmp_path, copy_root=tmp_path / 'copy', extra_env=rr.obs_env('fxkey', '21,41'))
    assert s1.info['obs'] == 'fxkey' and s1.info['fx_omit_override'] == '21,41'
    import inspect
    assert inspect.signature(replay_run.run_replay).parameters['obs'].default == 'full'
    got = {}

    def fake_run_replay(*args, **kw):
        got.update(kw)
        raise _StopMain()
    monkeypatch.setattr(replay_run, 'run_replay', fake_run_replay)
    with pytest.raises(_StopMain):
        replay_run.main([str(tmp_path / 'run-0001.jsonl.zst'), '--name', 'r', '--out-root', str(tmp_path)])
    assert got['obs'] == 'full' and got['fx_omit'] is None


def test_validation_header_records_obs(tmp_path):
    """phase15：session.json runs[].validation.header 带 obs 与 fx_omit（来自 run 文件 header）。"""
    lines = _mt_lines()
    hdr = json.loads(lines[0])
    hdr['obs'], hdr['fx_omit'] = 'fxkey', [21, 41]
    lines[0] = json.dumps(hdr, separators=(',', ':'))
    p = tmp_path / 'run-p1-01-0001.jsonl'
    p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    v = rr.validate_lines(rr.iter_lines_raw(p))
    assert v['header']['obs'] == 'fxkey' and v['header']['fx_omit'] == [21, 41]


# ---------------------------------------------------------------------------------------------- phase17：Repentance+（J460）静态移植
import os as _os
import re as _re17
import struct as _struct

import irr_build


def _fake_pe(path, ts, size):
    """最小 PE 头（只够 irr_build.pe_identity 读时间戳与 SizeOfImage）。"""
    b = bytearray(1024)
    b[0:2] = b'MZ'
    _struct.pack_into('<I', b, 0x3C, 0x80)
    b[0x80:0x84] = b'PE\0\0'
    _struct.pack_into('<I', b, 0x80 + 8, ts)
    _struct.pack_into('<I', b, 0x80 + 24 + 56, size)
    Path(path).write_bytes(bytes(b))


def test_build_profiles_default_and_lookup():
    """默认构建是 j746，常量与 phase17 之前的模块常量相同；j460 的名字/存档目录/ACTION_RESTART 来自静态分析。"""
    d = irr_build.get()
    assert d is irr_build.J746 and irr_build.get('') is d and irr_build.get('J746') is d
    assert d.exe_name == rr.EXE_NAME and list(d.binaries) == rr.BINARIES and d.save_subdir == rr.SAVE_SUBDIR
    assert d.save_copy_files == rr.SAVE_COPY_FILES and d.action_restart == replay_run.ACTION_RESTART == 16
    assert d.required_options == {} and d.allow_no_dll and d.launch_gate_env is None
    j = irr_build.get('j460')
    assert j.exe_name == 'isaac-ng.exe' and j.save_subdir.endswith('Binding of Isaac Repentance+')
    assert j.action_restart == 18 and j.steam_appid == '250900' and not j.allow_no_dll
    assert j.required_options == {'SteamCloud': '0', 'TryImportSave': '0'}
    assert 'rep+rerunstate1.dat' in j.save_copy_files and j.save_copy_files[-1] == 'options.ini'
    with pytest.raises(ValueError):
        irr_build.get('j999')


def test_build_profile_matches_dll_table():
    """irr_build 的 PE 身份与 engine/j746_rec/build_profile.cpp 的 profile 表一致（同一事实来源的两份拷贝）。"""
    src = (irr_config.REPO_ROOT / 'engine/j746_rec/build_profile.cpp').read_text(encoding='utf-8')
    for b in (irr_build.J746, irr_build.J460):
        m = _re17.search(r'const Profile k' + b.id.upper() + r' = \{\s*"(\w+)",\s*"[^"]*",\s*(0x[0-9A-Fa-f]+)u,\s*(\w+)u,', src)
        assert m, b.id
        assert m.group(1) == b.id and int(m.group(2), 16) == b.pe_timestamp and int(m.group(3), 0) == b.size_of_image


def test_build_profile_sig_syntax():
    """build_profile.cpp 每个字节检查串都只用 XX / ?? / @RVA / ~RVA 记号（DLL 的 checkSig 只认这些）。"""
    src = (irr_config.REPO_ROOT / 'engine/j746_rec/build_profile.cpp').read_text(encoding='utf-8')
    sigs = _re17.findall(r'\{0x([0-9A-Fa-f]+), "([^"]+)"\}', src)
    assert len(sigs) >= 30
    for rva, pat in sigs:
        for tok in pat.split():
            assert tok == '??' or _re17.fullmatch(r'[0-9A-F]{2}', tok) or _re17.fullmatch(r'[@~][0-9A-F]{6}', tok), (rva, tok)


def test_pe_identity_and_detect(tmp_path):
    _fake_pe(tmp_path / 'a.exe', 0x69E6E3A7, 0x0092C000)
    _fake_pe(tmp_path / 'b.exe', 0x624393F6, 8540160)
    _fake_pe(tmp_path / 'c.exe', 0x12345678, 0x1000)
    assert irr_build.pe_identity(tmp_path / 'a.exe') == (0x69E6E3A7, 0x92C000)
    assert irr_build.detect_exe(tmp_path / 'a.exe') is irr_build.J460
    assert irr_build.detect_exe(tmp_path / 'b.exe') is irr_build.J746
    assert irr_build.detect_exe(tmp_path / 'c.exe') is None


def test_build_of_header():
    """没有 header.build 的旧录制（0.5.1 及以前）是 j746；0.5.2 起 mod 写 header.build。"""
    assert irr_build.build_of_header({}) is irr_build.J746
    assert irr_build.build_of_header({'build': {'lua': 'repentance', 'dll': 'j746'}}) is irr_build.J746
    assert irr_build.build_of_header({'build': {'lua': 'repplus', 'dll': None}}) is irr_build.J460
    assert irr_build.build_of_header({'build': {'lua': 'repentance', 'dll': 'j460'}}) is irr_build.J460


def test_j460_launch_gate(tmp_path, monkeypatch):
    """J460 副本没有 IRR_ALLOW_J460_LAUNCH=1 时 GameProcess 在启动任何进程之前就拒绝；J746 不受影响。"""
    monkeypatch.delenv('IRR_ALLOW_J460_LAUNCH', raising=False)
    assert irr_build.launch_allowed(irr_build.J746) == (True, None)
    ok, why = irr_build.launch_allowed(irr_build.J460)
    assert not ok and 'IRR_ALLOW_J460_LAUNCH' in why
    assert irr_build.launch_allowed(irr_build.J460, {'IRR_ALLOW_J460_LAUNCH': '1'})[0]
    copy = rr.GameCopy(tmp_path / 'copy', build='j460')
    called = []
    monkeypatch.setattr(rr.subprocess, 'run', lambda *a, **k: called.append(a))
    monkeypatch.setattr(rr.subprocess, 'Popen', lambda *a, **k: called.append(a))
    with pytest.raises(RuntimeError, match='IRR_ALLOW_J460_LAUNCH'):
        rr.GameProcess(copy, tmp_path / 'irr', 'p1', tmp_path / 'logs', use_dll=True)
    assert called == []


def test_gamecopy_build_paths(tmp_path):
    c0 = rr.GameCopy(tmp_path / 'c')
    assert c0.build is irr_build.J746 and c0.exe.name == 'isaac-ng_repentance.exe'
    assert c0.profile_save_dir == (tmp_path / 'c').resolve() / 'profile' / rr.SAVE_SUBDIR
    c1 = rr.GameCopy(tmp_path / 'c', build='j460')
    assert c1.exe.name == 'isaac-ng.exe'
    assert c1.profile_save_dir.as_posix().endswith('profile/Documents/My Games/Binding of Isaac Repentance+')


def test_j460_isolation_issues(tmp_path):
    """J460 副本隔离检查：PE 身份、steam_appid.txt、硬链接、指向 steamapps 的联接。"""
    g = tmp_path / 'game'
    g.mkdir()
    _fake_pe(g / 'isaac-ng.exe', 0x69E6E3A7, 0x0092C000)
    issues = rr.isolation_issues(g, irr_build.J460)
    assert any('steam_appid' in x for x in issues)
    (g / 'steam_appid.txt').write_text('250900\n', encoding='utf-8')
    assert rr.isolation_issues(g, irr_build.J460) == []
    (g / 'steam_appid.txt').write_text('12345', encoding='utf-8')
    assert any('250900' in x for x in rr.isolation_issues(g, irr_build.J460))
    (g / 'steam_appid.txt').write_text('250900', encoding='utf-8')
    _fake_pe(g / 'isaac-ng.exe', 0x624393F6, 8540160)
    assert any('PE' in x for x in rr.isolation_issues(g, irr_build.J460))
    _fake_pe(g / 'isaac-ng.exe', 0x69E6E3A7, 0x0092C000)
    src = tmp_path / 'outside.dll'
    src.write_bytes(b'x')
    _os.link(src, g / 'steam_api.dll')
    assert any('硬链接' in x for x in rr.isolation_issues(g, irr_build.J460))
    (g / 'steam_api.dll').unlink()
    (g / 'dsound.dll').write_bytes(b'x')
    assert any('REPENTOGON' in x for x in rr.isolation_issues(g, irr_build.J460))
    (g / 'dsound.dll').unlink()
    if _os.name == 'nt':
        import _winapi
        steam = tmp_path / 'Steam' / 'steamapps' / 'common' / 'mods'
        steam.mkdir(parents=True)
        _winapi.CreateJunction(str(steam), str(g / 'mods'))
        assert any('联接' in x for x in rr.isolation_issues(g, irr_build.J460))


def test_ensure_required_options(tmp_path):
    """J460 必需选项：没有 options.ini 时新建；有时改写并记下原值；写完回读核对。"""
    p = tmp_path / 'save' / 'options.ini'
    r = rr.ensure_required_options(p, {'SteamCloud': '0', 'TryImportSave': '0'})
    assert r['created'] and r['verified'] and rr.read_options(p) == {'SteamCloud': '0', 'TryImportSave': '0'}
    p.write_text('[Options]\nLanguage=0\nSteamCloud=1\n', encoding='utf-8')
    r = rr.ensure_required_options(p, {'SteamCloud': '0', 'TryImportSave': '0'})
    assert not r['created'] and r['before'] == {'SteamCloud': '1', 'TryImportSave': None}
    v = rr.read_options(p)
    assert v['SteamCloud'] == '0' and v['TryImportSave'] == '0' and v['Language'] == '0'


def test_session_build_options(tmp_path):
    """Session：默认 j746（info 里没有 build 键，行为不变）；j460 不允许 -NoDll；j460 的 save_dir 在副本 profile 下。"""
    s0 = rr.Session('s0', tmp_path, copy_root=tmp_path / 'copy')
    assert s0.build is irr_build.J746 and 'build' not in s0.info
    s1 = rr.Session('s1', tmp_path, copy_root=tmp_path / 'copy', build='j460')
    assert s1.info['build'] == 'j460' and s1.save_dir == s1.copy.profile_save_dir
    with pytest.raises(ValueError, match='NoDll'):
        rr.Session('s2', tmp_path, copy_root=tmp_path / 'copy', build='j460', use_dll=False)


def test_real_docs_watcher_files_changed(tmp_path):
    """RealDocsWatcher：目录本来就存在（J460 的真实 Rep+ 存档）时报告会话期间被改动的文件。"""
    d = tmp_path / 'My Games' / 'Binding of Isaac Repentance+'
    d.mkdir(parents=True)
    (d / 'persistentgamedata1.dat').write_bytes(b'a')
    w = rr.RealDocsWatcher(interval=60, path=d)
    assert w.start_state['exists']
    r0 = rr.RealDocsWatcher(interval=60, path=d).result()
    assert r0['files_changed_during_session'] == [] and not r0['appeared_during_session']
    (d / 'persistentgamedata1.dat').write_bytes(b'abc')
    (d / 'new.dat').write_bytes(b'x')
    r = w.result()
    assert r['files_changed_during_session'] == ['new.dat', 'persistentgamedata1.dat']


def test_replay_restart_action_by_build(tmp_path):
    """phase17：回放注入 R 键重开的 ButtonAction 按录制构建取：J746 16、J460 18（J460 的 16 是 FULLSCREEN，不注入）。"""
    lines = _mt_lines()
    hdr = json.loads(lines[0])
    hdr['build'] = {'lua': 'repplus', 'dll': 'j460'}
    lines[0] = json.dumps(hdr, separators=(',', ':'))
    f = json.loads(lines[2])
    f['tk'] = [['i1', [], [[0, 16, -1, 1], [0, 18, -1, 1]]], 'u']
    lines[2] = json.dumps(f, separators=(',', ':'), ensure_ascii=False)
    p = tmp_path / 'run-j460.jsonl'
    p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    out = tmp_path / 'irr_replay.lua'
    t = replay_run.build_replay_table(run, out)
    text = out.read_text(encoding='utf-8')
    assert t['extra_ticks'] == 1 and '{0,18,-1,1}' in text and '{0,16,-1,1}' not in text
    assert replay_run.resolve_build(run) is irr_build.J460
    with pytest.raises(ValueError, match='j460'):
        replay_run.resolve_build(run, 'j746')
    assert any('J460' in x for x in replay_run.replayability(run))


def test_replay_build_inferred_for_old_runs(tmp_path):
    """0.5.1 以前的录制（没有 header.build）回放构建 = j746，与显式 --build j746 相同。"""
    p = tmp_path / 'run-old.jsonl'
    p.write_text('\n'.join(_mt_lines()) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    assert replay_run.resolve_build(run) is irr_build.J746 and replay_run.resolve_build(run, 'j746') is irr_build.J746
    assert not any('J460' in x for x in replay_run.replayability(run))


# ---------------------------------------------------------------------------------------------- phase19：Repentance+ 修正（静态）
def test_session_test_safety_defaults(tmp_path):
    """phase19 A1/A2：J460 的 Session 默认给游戏进程设 RR_MT_START_SEED（菜单局直接是 seed 局）与 RR_MT_NOSTEAMSTATS=1；
    test_safety=False（真人录制 CLI）不设；J746 不设、info.test_safety = False。"""
    s0 = rr.Session('t0', tmp_path, copy_root=tmp_path / 'copy')
    assert not s0.test_safety and 'RR_MT_START_SEED' not in s0.extra_env and 'RR_MT_NOSTEAMSTATS' not in s0.extra_env
    s1 = rr.Session('t1', tmp_path, copy_root=tmp_path / 'copy', build='j460')
    assert s1.test_safety and s1.info['test_safety'] is True
    assert int(s1.extra_env['RR_MT_START_SEED'], 0) != 0 and s1.extra_env['RR_MT_NOSTEAMSTATS'] == '1'
    s2 = rr.Session('t2', tmp_path, copy_root=tmp_path / 'copy', build='j460', test_safety=False)
    assert not s2.test_safety and 'RR_MT_START_SEED' not in s2.extra_env and 'RR_MT_NOSTEAMSTATS' not in s2.extra_env
    s3 = rr.Session('t3', tmp_path, copy_root=tmp_path / 'copy', build='j460', extra_env={'RR_MT_START_SEED': '7'})
    assert s3.extra_env['RR_MT_START_SEED'] == '7'


def test_mods_executed(tmp_path):
    """phase19 F：真正执行的 mod 看 "Running Lua Script …/main.lua"（最后一次 begin list mods 之后）；LOADED MOD（J460 连禁用的也列）不算。"""
    log = tmp_path / 'log.txt'
    log.write_text('\n'.join([
        '[INFO] - begin list mods',
        '[INFO] - LOADED MOD d:/x/game/mods/isaac_run_recorder/content/',
        '[INFO] - Running Lua Script: D:/x/game/mods/isaac_run_recorder/main.lua',
        '[INFO] - Updating mod \'GoodTrip\'', '[INFO] - Lua is resetting!',
        '[INFO] - begin list mods',
        '[INFO] - LOADED MOD d:/x/game/mods/goodtrip_1630477831/content/',
        '[INFO] - LOADED MOD d:/x/game/mods/isaac_run_recorder/content/',
        '[INFO] - Running Lua Script: D:/x/game/mods/isaac_run_recorder/main.lua',
        '[INFO] - Running Lua Script: resources/scripts/main.lua']) + '\n', encoding='utf-8')
    assert rr.mods_executed(log) == ['isaac_run_recorder']
    assert rr.mods_executed(tmp_path / 'missing.txt') is None


def test_replay_force_pause_table_j460(tmp_path, monkeypatch):
    """phase19 B（实验模式，IRR_FORCE_PAUSES=1）：J460 录制的同帧菜单暂停在回放表里写成强制暂停（force=true、pause_rs，没有
    close_after）；J746 不变。phase20 起 J460 的控制台暂停不再走菜单/强制暂停，而是 conctl（同一次迭代开/关真实控制台），
    在 pauses 里只剩一个 engine 条目。"""
    monkeypatch.delenv('IRR_FORCE_PAUSES', raising=False)
    for force in (False, True):
        if force:
            monkeypatch.setenv('IRR_FORCE_PAUSES', '1')
        for j460 in (False, True):
            lines = _console_lines(False)
            if j460:
                lines[0] = _j460_header(lines[0])
            p = tmp_path / f'run-fp-{int(force)}{int(j460)}.jsonl'
            p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            out = tmp_path / f'irr_replay-fp-{int(force)}{int(j460)}.lua'
            t = replay_run.build_replay_table(load_run.Run(p), out)
            text = out.read_text(encoding='utf-8')
            if j460:
                assert 'open=' not in text and 'force=true' not in text and '[2]={{engine=true,unpause_rs=39}},' in text
                assert 'conctl = {' in text and '[2]={{o=2,c=24}},' in text and t['menu_pauses'] == []
            else:
                assert 'open="i2",open_action=15,unpause_rs=39,close_after=' in text and 'force=true' not in text
                assert 'conctl' not in text and t['console_ctl'] == []


# ---------------------------------------------------------------------------------------------- phase20：J460 控制台/菜单暂停
def _j460_header(line):
    hdr = json.loads(line)
    hdr['build'] = {'lua': 'repplus', 'dll': 'j460'}
    return json.dumps(hdr, separators=(',', ':'))


def test_console_ctl_plans_inferred(tmp_path):
    """phase20：0.5.2 的 J460 录制（没有 ev con）从"有控制台命令的暂停"推算开/关的迭代：o = 暂停开始渲染序号 - 1；
    同帧解除 u = unpause 渲染序号 - 1，跨过更新 u = prs + Isaac.GetFrameCount 差 - 1；c = u - 14。J746 录制返回 []、回放表不变。
    回放表：conctl 段、命令在录制的第 r 次渲染执行（跨过更新的也不再是 min(r, 2)）、控制台暂停不再按菜单注入、跨过更新的不进 pauses。"""
    assert irr_build.J460.console_close_iters == 14 and irr_build.J746.console_close_iters is None
    for spanning in (False, True):
        lines = _console_lines(spanning)
        for j460 in (False, True):
            ls = list(lines)
            if j460:
                ls[0] = _j460_header(ls[0])
            p = tmp_path / f'run-ci-{int(spanning)}{int(j460)}.jsonl'
            p.write_text('\n'.join(ls) + '\n', encoding='utf-8')
            run = load_run.Run(p)
            plans = replay_run.console_ctl_plans(run)
            out = tmp_path / f'irr-ci-{int(spanning)}{int(j460)}.lua'
            t = replay_run.build_replay_table(run, out)
            text = out.read_text(encoding='utf-8')
            if not j460:
                assert plans == [] and 'conctl' not in text
                continue
            # 同帧：unpause 第 39 次渲染 -> u = 38 -> c = 24；跨过更新：P = 138 - 100 = 38 -> u = 3 + 38 - 1 = 40 -> c = 26
            want_c = 26 if spanning else 24
            assert plans == [dict(n=2, o=2, c=want_c, src='inferred', pause_rs=3, update_iter=40 if spanning else 38,
                                  same_frame=not spanning)]
            assert f'[2]={{{{o=2,c={want_c}}}}},' in text and '[2]={{r=3,line="giveitem c1"}},' in text
            assert t['menu_pauses'] == [] and 'open=' not in text
            assert ('[2]={{engine=true,unpause_rs=39}},' in text) is (not spanning)
            assert any('同一次迭代开/关真实控制台' in x for x in replay_run.replayability(run))
            # --no-menu-pause：不写 conctl
            t2 = replay_run.build_replay_table(run, out, inject_pauses=False)
            assert t2['console_ctl'] == [] and 'conctl' not in out.read_text(encoding='utf-8')


def test_console_ctl_plans_from_con_events(tmp_path):
    """phase20（recorder 0.5.3）：有 ev con 的 J460 录制直接用它：0 -> 2 在第 r 次渲染 = 第 r-1 次迭代打开，2 -> 4 = 第 r-1 次
    迭代关闭；没有命令的控制台暂停也列出；4 -> 0 与不成对的事件忽略。"""
    lines = _console_lines(False)
    lines[0] = _j460_header(lines[0])
    con = [{'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'con', 'a': [0, 2, 3, 1]},
           {'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'con', 'a': [2, 4, 25, 0]},
           {'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'con', 'a': [4, 0, 39, 14]},
           {'k': 'ev', 'n': 3, 'gf': 2, 'ev': 'con', 'a': [0, 2, 2, 1]},     # 第 1 次迭代打开（奇数），没有命令
           {'k': 'ev', 'n': 3, 'gf': 2, 'ev': 'con', 'a': [2, 4, 9, 0]},
           {'k': 'ev', 'n': 3, 'gf': 2, 'ev': 'con', 'a': [2, 4, 15, 0]}]   # 没有打开就关闭：忽略
    i_f3 = next(i for i, ln in enumerate(lines) if ln.startswith('{"k":"f"') and json.loads(ln)['n'] == 3)
    out_lines = lines[:i_f3] + [json.dumps(e, separators=(',', ':')) for e in con] + lines[i_f3:]
    p = tmp_path / 'run-con-ev.jsonl'
    p.write_text('\n'.join(out_lines) + '\n', encoding='utf-8')
    run = load_run.Run(p)
    assert replay_run.console_ctl_plans(run) == [dict(n=2, o=2, c=24, src='con', pause_rs=3),
                                                 dict(n=3, o=1, c=8, src='con', pause_rs=2)]
    out = tmp_path / 'irr-con-ev.lua'
    replay_run.build_replay_table(run, out)
    text = out.read_text(encoding='utf-8')
    assert '[2]={{o=2,c=24}},' in text and '[3]={{o=1,c=8}},' in text


def test_menu_pauses_cross_update_j460(tmp_path):
    """phase20：J460 的暂停菜单在偶数迭代的 Game_Update 里关、紧接着做本帧更新，所以 unpause 记在下一帧第 1 次渲染。
    这样的暂停在 J460 录制里列成计划（cross=True、unpause_rs=None；回放表 unpause_rs=1000000000、close_after）；
    J746 录制同样的事件不列（行为不变）。"""
    lines = _mt_lines()
    f2 = json.loads(lines[3])
    f2['tk'] = [['i1', [], [[1, 15, -1, 1]]], 'i2-30', 'u']
    lines[3] = json.dumps(f2, separators=(',', ':'), ensure_ascii=False)
    pa = {'k': 'ev', 'n': 2, 'gf': 1, 'ev': 'pause', 'a': [100, 5000, 2]}
    ua = {'k': 'ev', 'n': 3, 'gf': 2, 'ev': 'unpause', 'a': [129, 5600, 1]}
    base = lines[:3] + [json.dumps(pa, separators=(',', ':')), lines[3], json.dumps(ua, separators=(',', ':'))] + lines[4:]
    for j460 in (False, True):
        ls = list(base)
        if j460:
            ls[0] = _j460_header(ls[0])
        p = tmp_path / f'run-mx-{int(j460)}.jsonl'
        p.write_text('\n'.join(ls) + '\n', encoding='utf-8')
        run = load_run.Run(p)
        plans, _ = replay_run.menu_pauses(run)
        out = tmp_path / f'irr-mx-{int(j460)}.lua'
        t = replay_run.build_replay_table(run, out)
        text = out.read_text(encoding='utf-8')
        if j460:
            assert len(plans) == 1 and plans[0]['cross'] and plans[0]['open'] == 'i1' and plans[0]['open_action'] == 15
            assert plans[0]['unpause_rs'] is None and plans[0]['update_iter'] == 30
            assert '[2]={{open="i1",open_action=15,unpause_rs=1000000000,close_after=' in text and t['menu_pauses']
        else:
            assert plans == [] and 'open=' not in text


def test_replay_env_consolectl():
    """phase20：J460 回放进程多 RR_MT_CONSOLECTL=1；J746 / 不给构建时不变。"""
    assert 'RR_MT_CONSOLECTL' not in replay_run.replay_env(None, False)
    assert 'RR_MT_CONSOLECTL' not in replay_run.replay_env(None, False, build=irr_build.J746)
    assert replay_run.replay_env(None, False, build=irr_build.J460)['RR_MT_CONSOLECTL'] == '1'
    assert replay_run.replay_env(None, False, build='j460')['RR_MT_CONSOLECTL'] == '1'


def test_replay_lua_console_ctl(tmp_path):
    """phase20（lupa）：conctl 在第 o 次渲染打开（mt.console_ctl(1)）、第 c 次渲染关闭（2），各一次；渲染序号跳过时迟到也做并计
    late；打开失败不再关；别的帧不动；stats_json 带 conctl；reset 清状态。"""
    lupa = pytest.importorskip('lupa.lua53')
    mod = irr_config.MOD_SRC / 'replay.lua'
    tbl = tmp_path / 'tbl.lua'
    tbl.write_text('return {start = "seed X", frames = 9, ticks = {}, conctl = {[2] = {{o=2,c=117}}, [5] = {{o=1,c=20}}, '
                   '[7] = {{o=2,c=30}}}}\n', encoding='utf-8')
    rt = lupa.LuaRuntime()
    R = rt.execute(f'return dofile([[{mod}]])').load(str(tbl).replace('\\', '/'))
    calls = []
    mt = rt.eval('''function(log, fail) return {console_ctl = function(op) log(op)
        if fail and op == 1 then return 0, 0, 0, 0, 1 end
        return (op == 1) and 1 or 4, 0, 1, 0, 1 end} end''')(calls.append, False)
    R.console_ctl_render(2, 1, mt)
    assert calls == []
    R.console_ctl_render(2, 2, mt)
    R.console_ctl_render(2, 3, mt)
    assert calls == [1]
    R.console_ctl_render(2, 116, mt)
    R.console_ctl_render(2, 117, mt)
    R.console_ctl_render(2, 118, mt)
    assert calls == [1, 2]
    R.console_ctl_render(3, 2, mt)
    R.console_ctl_render(5, 3, mt)       # o = 1 已过：迟到打开
    R.console_ctl_render(5, 21, mt)      # c = 20 已过：迟到关闭
    assert calls == [1, 2, 1, 2]
    st = json.loads(R.stats_json())['conctl']
    assert st == {'planned': 3, 'opens': 2, 'closes': 2, 'late': 2, 'failed': 0, 'first_fail': None}
    mt_fail = rt.eval('''function(log) return {console_ctl = function(op) log(op); return 0, 0, 0, 0, 0 end} end''')(calls.append)
    R.console_ctl_render(7, 2, mt_fail)
    R.console_ctl_render(7, 40, mt_fail)
    assert calls == [1, 2, 1, 2, 1]
    st = json.loads(R.stats_json())['conctl']
    assert st['failed'] == 1 and st['first_fail'] == '7:open:0'
    R.reset()
    st = json.loads(R.stats_json())['conctl']
    assert st == {'planned': 3, 'opens': 0, 'closes': 0, 'late': 0, 'failed': 0, 'first_fail': None}
    # 没有 conctl 的表：stats 里没有这一项、调用无副作用
    tbl2 = tmp_path / 'tbl2.lua'
    tbl2.write_text('return {start = "seed X", frames = 9, ticks = {}}\n', encoding='utf-8')
    R2 = rt.execute(f'return dofile([[{mod}]])').load(str(tbl2).replace('\\', '/'))
    R2.console_ctl_render(2, 2, mt)
    assert 'conctl' not in json.loads(R2.stats_json()) and calls == [1, 2, 1, 2, 1]


def test_build_profile_console_ctl_entry():
    """phase20：build_profile.cpp 的 J460 有 console_ctl 条目（kJ460ConsoleCtl，含关闭动画常量 14.0f 的字节检查），J746 关闭；
    close_iters 与 irr_build.J460.console_close_iters 相同。"""
    src = (irr_config.REPO_ROOT / 'engine/j746_rec/build_profile.cpp').read_text(encoding='utf-8')
    arr = _re17.search(r'constexpr Sig kJ460ConsoleCtl\[\] = \{(.*?)\n\};', src, _re17.S)
    assert arr and '{0x7AA848, "00 00 60 41"}' in arr.group(1) and arr.group(1).count('{0x') >= 10
    assert _re17.search(r'kJ460ConsoleCtl\),\s*\{0x871678, 0x68D78, 0x286950, 0x87169C, 0x4ABC7, ' +
                        str(irr_build.J460.console_close_iters) + r'\}', src)
    assert 'FEAT0(false, "J746: console/menu pauses already replay exact' in src


def test_replay_lua_force_pause(tmp_path):
    """phase19 B（lupa）：force 暂停在第 pause_rs-1 次渲染之后打开、第 unpause_rs-1 次之后关闭；不注入 MENUBACK、不请求 Esc；
    pause_rs = 1 的在上一帧更新之后打开。解除后的 tick 对齐与录制序号相同。"""
    lupa = pytest.importorskip('lupa.lua53')
    mod = irr_config.MOD_SRC / 'replay.lua'
    tbl = tmp_path / 'tbl.lua'
    tbl.write_text('return {start = "seed X", frames = 9, ticks = {}, pauses = {'
                   '[2] = {{open="i2",open_action=15,unpause_rs=136,force=true,pause_rs=3}},'
                   '[4] = {{open="i0",open_action=15,unpause_rs=5,force=true,pause_rs=1}}}}\n', encoding='utf-8')
    rt = lupa.LuaRuntime()
    R = rt.execute(f'return dofile([[{mod}]])').load(str(tbl).replace('\\', '/'))
    calls = []
    mt = rt.eval('function(log) return {force_pause = function(on) log(on); return true, 0, 0 end} end')(calls.append)
    assert R['global'](2, 'i2', 1, 15) is None          # 不开菜单
    R.force_render(2, 1, mt)
    assert calls == []
    R.force_render(2, 2, mt)
    assert calls == [True]
    R.on_pause_flip(2, True, 3)
    assert R.close_request(2, 100) is None              # 不请求 Esc
    R.force_render(2, 134, mt)
    assert calls == [True]
    R.force_render(2, 135, mt)
    assert calls == [True, False]
    R.on_pause_flip(2, False, 136)
    R.force_after_update(4, mt)
    assert calls == [True, False, True]
    R.force_render(4, 4, mt)
    assert calls == [True, False, True, False]
    assert json.loads(R.stats_json())['force_pauses'] == 2
