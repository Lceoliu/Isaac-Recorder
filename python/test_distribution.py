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

