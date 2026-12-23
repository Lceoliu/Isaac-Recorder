"""Run an isolated J514 input replay and check it against independent engine output.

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
    parser.add_argument('--frames', type=int, default=180)
    start = parser.add_mutually_exclusive_group()
    start.add_argument('--seed', type=int)
    start.add_argument('--natural', action='store_true', help='let the game pick the seed')
    start.add_argument('--resume', action='store_true', help='continue a saved slot 1 from --initial-save')
    parser.add_argument('--character', type=int, choices=(*range(11),13,14,15,16,18,19,*range(21,38)),
                        help='vanilla selection ID (19 = Jacob and Esau)')
    parser.add_argument('--difficulty', choices=('normal','hard'), default='normal')
    parser.add_argument('--initial-save', type=Path, help='local trusted start snapshot from a solo game at this difficulty')
    parser.add_argument('--cross-room', action='store_true', help='walk through the north door; requires a seed with that door')
    args = parser.parse_args()
    if args.frames < 90 or (args.seed is not None and not 1 <= args.seed < 2**32):
        parser.error('use at least 90 frames and a positive 32-bit seed')
    if args.resume and (args.character is not None or not args.initial_save or 'gamestate1.dat' not in rr.snapshot_files(args.initial_save)):
        parser.error('--resume requires a slot 1 snapshot and takes the saved character')
    root = args.scratch.resolve()
    if root.is_relative_to(player.ROOT) or root.is_relative_to(args.game.resolve()):
        parser.error('use a fresh scratch directory outside the source and game')
    if player.identify(args.game) is not irr_build.J514:
        parser.error('this check requires J514')
    root.mkdir(parents=True, exist_ok=False)
    os.environ['IRR_ALLOW_J514_LAUNCH'] = '1'
    paths, pids = [], []
    wanted = 1 if args.difficulty == 'hard' else 0
    if wanted and not args.initial_save:
        parser.error('hard requires --initial-save from a Hard run in the isolated game')
    snapshot = args.initial_save
    for role in ('record', 'replay'):
        copy = player.prepare(args.game, root/role, args.companion)
        session = rr.Session(role, root/'sessions', copy_root=copy.root, build='j514',
                             use_dll=True, raw_policy='stage', init_save_from=snapshot,
                             init_save_exclude=() if args.resume else ('gamestate1.dat',), test_safety=False,
                             forced_options=dict(rr.FORCED_OPTIONS, PauseOnFocusLost='0'),
                             extra_env={'IRR_J514_SEEDED_TRIAL':'1','IRR_OBS':'full', 'IRR_J514_RESTORE':'1' if role=='replay' else '0'})
        session.prepare()
        rr.write_control(session.irr_dir, {'purpose':'j514-seeded-acceptance'})
        try:
            if role == 'replay':
                table = rep.build_replay_table(load_run.Run(paths[0]), session.irr_dir/'irr_replay.lua',
                                               mouse=False, api=[])
            game, status = session.launch_and_enter(attempts=1, timeout=75)
            if status.get('difficulty') != wanted:
                raise RuntimeError(f'{role}: menu game difficulty {status.get("difficulty")} != {wanted}')
            pids.append(game.pid)
            if role == 'record':
                before = status['runs']
                if args.resume:
                    name = status['run']
                else:
                    restart = f'restart {args.character or 0}'
                    desc = dict(start=restart) if args.natural else dict(seed_num=args.seed or 20171029,
                                pre=restart if args.character is not None else None)
                    cmd = game.command(cmd='start', frames=args.frames, **desc)
                    game.wait_ack(cmd)
                    target = rep.start_target(before, desc.get('pre'))
                    name = game.wait(lambda s: s['runs'] == target and s.get('in_game'), 30)['run']
                if args.cross_room:
                    game.tap('W', 2.7)
                for key in ('D', 'UP', 'A'):
                    game.tap(key, .35)
                    time.sleep(.2)
                if args.frames >= 450:
                    for key in ('D', 'RIGHT', 'W', 'UP'):
                        game.tap(key, 1.4)
                        time.sleep(.15)
            elif args.resume:
                name = status['run']
            else:
                name, _ = rep.start_replay_run(game, table, args.frames)
            if args.resume and role == 'record':
                game.wait(lambda s: s.get('n', 0) >= args.frames or not s.get('in_game'), max(40, args.frames / 12 + 20))
            else:
                game.wait(lambda s: s.get('run') != name or not s.get('in_game'), max(40, args.frames / 12 + 20))
        finally:
            if session.g:
                session.g.close()
            session.finish()
        found = [p for p in (session.dir/'runs').glob('*.zst') if load_run.Run(p).header.get('run') == name]
        if len(found) != 1:
            raise RuntimeError(f'{role}: expected one complete {name}')
        paths.extend(found)
        if role == 'record':
            snapshot = session.dir/'save'/name
    c = rep.compare(*paths)
    result = {k:c[k] for k in ('compared','start_meta','start_meta_match','first_tick_mismatch','first_divergent_frame',
                               'differing_frames','mt','mouse','end_compatible','intro_idle_polls','gameplay_exact','exact')}
    result['separate_game_pids'] = pids[0] != pids[1]
    result['difficulties'] = [load_run.Run(p).header['meta']['difficulty'] for p in paths]
    result['distinct_rooms'] = [len({json.loads(r.lines[i])['room_index'] for i, _ in r.room_lines})
                                for r in map(load_run.Run, paths)]
    reached_end = c['compared'] >= args.frames or (c['same_death_frame'] and c['record_end'] == c['replay_end'] == 'death')
    m = result['start_meta']['record']
    expected = m['continued'] == args.resume and (args.resume or m['is_custom_run'] == (not args.natural))
    if args.character is not None:
        expected = expected and m['players'][0] == args.character
    ok = (expected and result['separate_game_pids'] and result['difficulties'] == [wanted,wanted] and reached_end and c['exact']
          and c['first_tick_mismatch'] is None and not c['degraded_skipped']
          and (not args.cross_room or min(result['distinct_rooms']) > 1))
    result['accepted'] = ok
    text = json.dumps(result, ensure_ascii=False, indent=2)
    (root/'result.json').write_text(text+'\n', encoding='utf-8')
    print(text)
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
