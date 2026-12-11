"""Offline regressions for the install and player entry point. Uses only generated fixtures."""
import os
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
    from types import SimpleNamespace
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


@pytest.mark.parametrize('case', ['natural','continue','greed','greedier','challenge','mouse','coop','partial','replay','fxkey'])
def test_j514_rejects_unsupported_runs_before_launch(case):
    from types import SimpleNamespace
    from replay_run import j514_eligibility
    good = '00000001'*625
    meta = dict(difficulty={'greed':2, 'greedier':3}.get(case,1), challenge=int(case=='challenge'), players=[{}]*(2 if case=='coop' else 1),
                seeds=dict(is_custom_run=case!='natural',start_seed_string='ABCD EFGH'),
                options=dict(MouseControl=case=='mouse'))
    run = SimpleNamespace(header=dict(build={'mode':'checkpoint-j514-v1'}, mt={'checkpoints':dict(player_init=good, game_started=good)},
                            mode='replay' if case=='replay' else 'record', obs='fxkey' if case=='fxkey' else 'full',
                            continued=case=='continue', meta=meta), end={'reason':'exit'}, partial_tail=case=='partial',
                          frames=180, event_lines={}, degraded_frames=[], frame_gaps=[], input_missing_frames=[])
    with pytest.raises(ValueError):
        j514_eligibility(run)


@pytest.mark.parametrize('recorded,live', [(1,0), (0,1), (1,None)])
def test_j514_wrong_difficulty_never_starts_seed(recorded,live):
    from types import SimpleNamespace
    from replay_run import start_replay_run
    game = SimpleNamespace(status=lambda: {'difficulty':live})
    with pytest.raises(ValueError,match='未开始回放'):
        start_replay_run(game, {'difficulty':recorded}, 100)

