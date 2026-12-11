"""Run an isolated, seeded J514 input replay and check it against independent engine output.

Developer acceptance test, not a player-facing replay command. Requires a writable
scratch path, the matching companion binaries, and the local retail game. No
network use. The generated inputs, temporary game copies and diagnostics stay in
the scratch directory. Exit 2 means an actual comparison failed, not a pass.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
import irr_build
import load_run
import player
import replay_run as rep
import run_recording as rr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, required=True)
    parser.add_argument('--companion', type=Path, required=True)
    parser.add_argument('--scratch', type=Path, required=True, help='new directory outside the checkout')
    args = parser.parse_args()
    root = args.scratch.resolve()
    if root.is_relative_to(player.ROOT) or root.is_relative_to(args.game.resolve()):
        parser.error('use a fresh scratch directory outside the source and game')
    if player.identify(args.game) is not irr_build.J514:
        parser.error('this check requires J514')
    root.mkdir(parents=True, exist_ok=False)
    os.environ['IRR_ALLOW_J514_LAUNCH'] = '1'
    paths, pids = [], []
    snapshot = None
    for role in ('record', 'replay'):
        copy = player.prepare(args.game, root/role, args.companion)
        session = rr.Session(role, root/'sessions', copy_root=copy.root, build='j514',
                             use_dll=True, raw_policy='stage', init_save_from=snapshot,
                             init_save_exclude=('gamestate1.dat',), test_safety=False,
                             forced_options=dict(rr.FORCED_OPTIONS, PauseOnFocusLost='0'),
                             extra_env={'IRR_J514_SEEDED_TRIAL':'1','IRR_OBS':'full'})
        session.prepare()
        if snapshot is None:
            snapshot = session.dir/'save/pre'
        rr.write_control(session.irr_dir, {'purpose':'j514-seeded-acceptance'})
        try:
            if role == 'replay':
                table = rep.build_replay_table(load_run.Run(paths[0]), session.irr_dir/'irr_replay.lua',
                                               mouse=False, api=[])
            game, status = session.launch_and_enter(attempts=1, timeout=75)
            pids.append(game.pid)
            if role == 'record':
                before = status['runs']
                cmd = game.command(cmd='start', seed_num=20171029, frames=180)
                game.wait_ack(cmd)
                name = game.wait(lambda s: s['runs'] > before and s.get('in_game'), 30)['run']
                for key in ('D', 'UP', 'A'):
                    game.tap(key, .35)
                    time.sleep(.2)
            else:
                name, _ = rep.start_replay_run(game, table, 180)
            game.wait(lambda s: s.get('run') != name or not s.get('in_game'), 40)
        finally:
            if session.g:
                session.g.close()
            session.finish()
        found = [p for p in (session.dir/'runs').glob('*.zst') if load_run.Run(p).frames == 180]
        if len(found) != 1:
            raise RuntimeError(f'{role}: expected one complete 180-frame seeded run')
        paths.extend(found)
    c = rep.compare(*paths)
    result = {k:c[k] for k in ('compared','start_meta_match','first_tick_mismatch','first_divergent_frame',
                               'differing_frames','mt','end_compatible','exact')}
    result['separate_game_pids'] = pids[0] != pids[1]
    ok = (result['separate_game_pids'] and c['compared'] == 180 and c['exact']
          and c['first_tick_mismatch'] is None and not c['degraded_skipped'])
    result['accepted'] = ok
    text = json.dumps(result, ensure_ascii=False, indent=2)
    (root/'result.json').write_text(text+'\n', encoding='utf-8')
    print(text)
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
