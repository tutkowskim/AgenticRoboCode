"""Headless model/provider comparison using the official portable server."""
import argparse
import csv
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import uuid

from websockets.sync.client import connect
from download import download

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tank_llm.__main__ import load_env
from tank_llm.profiles import profiles


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bots', nargs='+', default=['GPTMini', 'GPTAzure', 'ClaudeHaiku', 'GeminiFlash'], choices=list(profiles()))
    parser.add_argument('--matches', type=int, default=2)
    parser.add_argument('--rounds', type=int, default=2)
    parser.add_argument('--mock', action='store_true', help='Force all bots to mock, regardless of environment')
    parser.add_argument('--strict', action='store_true', help='Assert mock request lifecycle and activation')
    parser.add_argument('--match-timeout', type=int, default=180)
    args = parser.parse_args(argv)
    if args.matches < 1 or args.rounds < 1 or len(args.bots) < 2 or len(set(args.bots)) != len(args.bots):
        parser.error('Use positive matches/rounds and at least two distinct bots')
    if args.strict and not args.mock:
        parser.error('--strict requires --mock')
    load_env(ROOT / '.env')
    jar = download('server')
    output = ROOT / 'artifacts' / ('battle-' + uuid.uuid4().hex)
    output.mkdir(parents=True)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    url = f'ws://127.0.0.1:{port}'
    processes, files = [], []
    try:
        server_log = (output / 'server.log').open('w')
        files.append(server_log)
        server = subprocess.Popen(['java', '-jar', str(jar), '-p', str(port), '-t', '100'],
                                  cwd=output, stdout=server_log, stderr=subprocess.STDOUT)
        processes.append(server)
        deadline = time.monotonic() + 15
        while True:
            try:
                ws = connect(url, open_timeout=1)
                break
            except OSError:
                if time.monotonic() > deadline or server.poll() is not None:
                    raise RuntimeError('Server did not start; see server.log')
                time.sleep(.1)
        with ws:
            hello = json.loads(ws.recv(timeout=5))
            ws.send(json.dumps({'type':'ControllerHandshake', 'sessionId':hello['sessionId'],
                                'name':'Tank LLM Smoke', 'version':'1.0'}))
            for name in args.bots:
                log = (output / f'{name}.log').open('w')
                files.append(log)
                env = dict(os.environ, SERVER_URL=url, LLM_ARTIFACT_DIR=str(output / 'strategies'))
                if args.mock:
                    env['LLM_PROVIDER'] = 'mock'
                    env['BOT_' + name.upper() + '_PROVIDER'] = 'mock'
                    env['MOCK_DELAY'] = '0.3'
                env.pop('SERVER_SECRET', None)
                launcher = ROOT / 'bots' / name / (name + ('.cmd' if os.name == 'nt' else '.sh'))
                command = ['cmd', '/c', str(launcher)] if os.name == 'nt' else [str(launcher)]
                bot = subprocess.Popen(command, cwd=ROOT,
                                       env=env, stdout=log, stderr=subprocess.STDOUT)
                processes.append(bot)
            bots = []
            deadline = time.monotonic() + 15
            while len(bots) < len(args.bots):
                message = json.loads(ws.recv(timeout=max(.1, deadline-time.monotonic())))
                if message['type'] == 'BotListUpdate':
                    bots = message['bots']
            assert not list((output / 'strategies').glob('*/*/prompt.txt')), 'Prefetch detected'
            results = []
            for match in range(args.matches):
                setup = {'gameType':'custom', 'arenaWidth':800, 'arenaHeight':600,
                         'minNumberOfParticipants':len(bots), 'maxNumberOfParticipants':len(bots),
                         'numberOfRounds':args.rounds, 'gunCoolingRate':.1, 'maxInactivityTurns':40,
                         'turnTimeout':100000, 'readyTimeout':10000000, 'defaultTurnsPerSecond':100}
                for key in list(setup):
                    if key not in ('gameType', 'defaultTurnsPerSecond'):
                        setup['is'+key[0].upper()+key[1:]+'Locked'] = False
                ws.send(json.dumps({'type':'StartGame', 'gameSetup':setup,
                                    'botAddresses':[{'host':b['host'], 'port':b['port']} for b in bots]}))
                turns = rounds = 0
                deadline = time.monotonic() + args.match_timeout
                while True:
                    message = json.loads(ws.recv(timeout=max(.1, deadline-time.monotonic())))
                    kind = message['type']
                    if kind == 'TickEventForObserver':
                        turns += 1
                    elif kind == 'RoundStartedEvent':
                        rounds += 1
                    elif kind == 'GameEndedEventForObserver':
                        results.append({'match':match+1, 'ticks':turns, 'rounds':rounds, 'scores':message['results']})
                        break
                    elif kind in ('GameAbortedEvent', 'Error'):
                        raise RuntimeError(f'Battle failed: {kind}')
                assert all(p.poll() is None for p in processes), 'Process exited unexpectedly'
                assert rounds == args.rounds and turns > 0, results
                bots = bots[1:] + bots[:1]  # rotate participant ordering between matches
                # Server 1.7.0 emits GameEnded before stopping its timer/clearing participants.
                # Starting immediately can race that cleanup and trigger an upstream NPE.
                if match + 1 < args.matches:
                    time.sleep(2)
            # Ended events arrive asynchronously at each bot; allow logs to flush.
            time.sleep(.2)
            counts = {}
            telemetry = {}
            for name in args.bots:
                log = (output / f'{name}.log').read_text()
                counts[name] = {'requests': log.count('initial request scheduled'),
                                'activations': log.count('generated strategy activated')}
                assert 'Traceback' not in log, log
                if args.strict:
                    assert counts[name] == {'requests':args.matches, 'activations':args.matches}, log
                    assert 'strategy failed' not in log and 'generation failed' not in log, log
                matches = []
                for folder in sorted((output / 'strategies' / name).glob('*')):
                    item = {'match_id':folder.name}
                    for kind in ['request', 'generation', 'runtime', 'error']:
                        file = folder / f'{kind}.json'
                        if file.exists():
                            item[kind] = json.loads(file.read_text())
                    item['match'] = item.get('request', {}).get('match_number')
                    matches.append(item)
                matches.sort(key=lambda item: item['match'] or 0)
                if args.strict:
                    assert len(matches) == args.matches
                    assert all(item['generation']['sdk_requests'] == 1 for item in matches)
                    assert all(item['runtime']['fallback_turns'] > 0 and item['runtime']['generated_turns'] > 0 for item in matches)
                telemetry[name] = matches
            report = {'results':results, 'bot_pids':[p.pid for p in processes[1:]],
                      'request_counts':counts, 'mock':args.mock, 'processes_reused':True,
                      'telemetry':telemetry}
            (output / 'report.json').write_text(json.dumps(report, indent=2))
            with (output / 'scores.csv').open('w', newline='') as file:
                writer = csv.DictWriter(file, fieldnames=['match', 'name', 'rank', 'totalScore', 'firstPlaces', 'bulletDamage'])
                writer.writeheader()
                for result in results:
                    for score in result['scores']:
                        writer.writerow({'match':result['match'], **{key:score.get(key) for key in writer.fieldnames if key != 'match'}})
            print(json.dumps({'results':results, 'request_counts':counts}, indent=2))
            print('Evidence:', output)
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in reversed(processes):
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for file in files:
            file.close()


if __name__ == '__main__':
    main()
