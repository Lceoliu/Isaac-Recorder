"""Offline regressions for the install and player entry point. Uses only generated fixtures."""
import os
import json
from types import SimpleNamespace
from pathlib import Path
import xml.etree.ElementTree as ET
import pytest
import irr_build
import run_recording as rr

def test_clean_install_includes_nested_assets(tmp_path):
    target=rr.GameCopy(tmp_path/'copy', 'j514')
    assets=target.install_mod()['files']
    ET.parse(target.mods/rr.MOD_NAME/'metadata.xml')
    for name in ('pixel.anm2','pixel.png'):
        rel='resources/gfx/irr_watch/'+name
        assert (target.mods/rr.MOD_NAME/rel).is_file() and rel in assets

@pytest.mark.parametrize('subdir',['mods/isaac_run_recorder/resources','profile/Documents/My Games/save'])
def test_nested_alias_rejected_before_write(tmp_path, subdir):
    import _winapi
    outside=tmp_path/'outside'
    outside.mkdir()
    root=tmp_path/'copy'
    game=root/'game'
    game.mkdir(parents=True)
    path=(root if subdir.startswith('profile') else game)/subdir
    path.parent.mkdir(parents=True)
    _winapi.CreateJunction(str(outside),str(path))
    assert any('联接' in x for x in rr.isolation_issues(game,irr_build.J514))
    assert not any(outside.iterdir())

def test_j514_recording_cannot_be_replayed_as_j460():
    import replay_run
    run=SimpleNamespace(header={'build':{'lua':'repplus','mode':'passive-j514'}})
    assert irr_build.build_of_header(run.header) is irr_build.J514
    with pytest.raises(ValueError,match='J514'):
        replay_run.resolve_build(run, None)


def test_j514_matching_requires_two_valid_checkpoints():
    from replay_run import reseeds_match
    good = '00000001' * 624 + '00000270'
    def header(a,b):
        return {'build':{'mode':'checkpoint-j514-v1'}, 'mt':{'checkpoints':{'player_init':a,'game_started':b}}}
    assert reseeds_match(header(good,good),header(good,good))
    for bad in ('', None, '0'*5000, good[:-8]+'00000271', good[:-1]+'z'):
        assert not reseeds_match(header(bad,good),header(bad,good))
    assert not reseeds_match(header(good,good),header(good,good[:-1]+'1'))


def j514_run(types=(0,), difficulty=0, custom=False, continued=False):
    good = '00000001'*625
    meta = dict(difficulty=difficulty, challenge=0, players=[dict(type=t,controller_index=0) for t in types],
                seeds=dict(is_custom_run=custom,start_seed_string='ABCD EFGH'), options=dict(MouseControl=False))
    return SimpleNamespace(header=dict(build={'mode':'checkpoint-j514-v1'}, mt={'checkpoints':dict(player_init=good, game_started=good)},
                           mode='record', obs='full', continued=continued, gf=700 if continued else 0, meta=meta), end={'reason':'exit'}, partial_tail=False,
                           frames=1, last_n=1, event_lines={}, degraded_frames=[], frame_gaps=[], input_missing_frames=[],
                           lines=[json.dumps(dict(tk=[['u',[[i,[[i+1,1,0]]] for i in range(len(types))]]],ms=[[1,-900,100,0,0,0]]))],
                           frame_line={1:0})


@pytest.mark.parametrize('case', ['unknown','greed','greedier','challenge','mouse','coop','split_twins','partial','replay','fxkey','wrong_id'])
def test_j514_rejects_unsupported_runs_before_launch(case):
    from replay_run import j514_eligibility
    run = j514_run({'split_twins':(19,20),'coop':(0,1),'wrong_id':(41,)}.get(case,(0,)),
                   difficulty={'greed':2, 'greedier':3}.get(case,1))
    meta = run.header['meta']
    if case == 'unknown': del meta['seeds']['is_custom_run']
    if case == 'split_twins': meta['players'][1]['controller_index'] = 1
    if case == 'challenge': meta['challenge'] = 1
    if case == 'mouse': meta['options']['MouseControl'] = True
    if case == 'partial': run.partial_tail = True
    if case == 'replay': run.header['mode'] = 'replay'
    if case == 'fxkey': run.header['obs'] = 'fxkey'
    with pytest.raises(ValueError):
        j514_eligibility(run)


@pytest.mark.parametrize('difficulty,custom,continued', [(0,False,False),(1,False,False),(1,True,False),(0,True,True),(1,False,True)])
def test_j514_solo_start_contract_and_inputs(tmp_path,difficulty,custom,continued):
    from replay_run import build_replay_table
    for character in (*range(11),13,14,15,16,18,19,*range(21,38)):
        types = {19:(19,20),35:(35,40)}.get(character,(character,))
        run = j514_run(types,difficulty,custom,continued)
        table = build_replay_table(run,tmp_path/'input.lua')
        data = json.loads((tmp_path/'input.json').read_text(encoding='utf8'))
        assert table['start'] == ('menu:continue' if continued else 'seed ABCD EFGH')
        assert table['pre'] == (None if continued else f'restart {character}')
        assert data['continued'] == continued and data['custom_run'] == custom
        assert data['character'] == character and data['difficulty'] == difficulty
        assert data['players'] == len(types) and data['mouse_init'] == [-900,100,0]
        assert [data['ticks']['1']['u'][str(i)]['25'] for i in range(len(types))] == list(range(1,1+len(types)))


def test_j514_intro_diagnostic_never_folds_actions():
    from replay_run import idle_intro_only
    hold = {0:[[0,0,0]]}
    a = [(f'i{i}',hold,[]) for i in range(6)] + [('u',hold,[])]
    b = a[:4]+a[-1:]
    assert idle_intro_only(a,b)
    for change in [('i4',{0:[[1,1,0]]},[]),('i4',hold,[[0,14,-1,1]]),('i7',hold,[])]:
        assert not idle_intro_only(a[:4]+[change]+a[5:],b)
    assert not idle_intro_only(a,b[:-1]+[('u',{0:[[1,1,0]]},[])])
    a[2] = ('i2',{0:[[1,1,0]]},[])
    assert not idle_intro_only(a,b)
    b[2] = a[2]
    assert idle_intro_only(a,b)
    a[3] = b[3] = ('i3',{0:[[1,1,0]]},[])
    assert not idle_intro_only(a,b)


def test_j514_continue_requires_real_snapshot(monkeypatch,tmp_path):
    import replay_run as rep
    monkeypatch.setattr(rep.load_run, 'Run', lambda _: j514_run(continued=True))
    with pytest.raises(ValueError, match='开局存档'):
        rep.run_replay('x','resume',tmp_path,build='j514',init_save=tmp_path)
    with pytest.raises(ValueError, match='gamestate1'):
        rep.run_replay('x','resume',tmp_path,build='j514',continue_save=tmp_path)


@pytest.mark.parametrize('recorded,live', [(1,0), (0,1), (1,None)])
def test_j514_wrong_difficulty_never_starts_seed(recorded,live):
    from replay_run import start_replay_run
    game = SimpleNamespace(status=lambda: {'difficulty':live})
    with pytest.raises(ValueError,match='未开始回放'):
        start_replay_run(game, {'difficulty':recorded}, 100)

