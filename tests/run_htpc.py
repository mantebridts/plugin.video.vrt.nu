# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDENTIALS = os.path.join(ROOT, 'tests', 'userdata', 'credentials.json')
TIMEOUT = 600
MAX_RETRIES = 5

SKIPPED = (
    'test_favorites.TestFavorites.test_get_recent_episodes',
    'test_proxy.',
    'test_routing.TestRouting.test_play_airdateepisode_route',
    'test_vrtplayer.TestVRTPlayer.test_play_unknown_airdate',
)

PARTS = {
    'account': ('test_api.', 'test_favorites.', 'test_routing.'),
    'streams': ('test_kodiutils.', 'test_language.', 'test_search.', 'test_settings.',
                'test_streamservice.', 'test_tokenresolver.', 'test_utils.'),
    'other': (),
}


def all_tests(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from all_tests(test)
        else:
            yield test


def part_of(test):
    return next((part for part, prefixes in PARTS.items() if test.id().startswith(prefixes)), 'other')


def selected_tests():
    suite = unittest.defaultTestLoader.discover('tests', top_level_dir='tests')
    return [test for test in all_tests(suite) if not test.id().startswith(SKIPPED)]


def run_tests(tests, result_file):
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
    problems = [(test.id(), trace) for test, trace in result.failures + result.errors]
    problems += [(test.id(), 'Skipped: ' + reason) for test, reason in result.skipped]
    problems += [(test.id(), 'Unexpected success') for test in result.unexpectedSuccesses]
    with open(result_file, 'w', encoding='utf-8') as fdesc:
        json.dump({'ran': result.testsRun, 'problems': problems}, fdesc)


def copy_source(target):
    files = subprocess.run(['git', '-C', ROOT, 'ls-files', '-z'], check=True, stdout=subprocess.PIPE).stdout.decode().split('\0')
    for name in filter(None, files):
        destination = os.path.join(target, name)
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, name), destination)


def hide_secrets(text, credentials):
    for value in filter(None, credentials.values()):
        text = text.replace(value, '***')
    return re.sub(r'eyJ[\w.-]+', '***', text)


class Runner:
    def __init__(self, workdir, credentials):
        self.workdir = workdir
        self.credentials = credentials
        self.env = dict(os.environ, ADDON_USERNAME=credentials['username'], ADDON_PASSWORD=credentials['password'],
                        PYTHONPATH=os.pathsep.join(('resources/lib', 'tests')), PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')

    def path(self, name):
        return os.path.join(self.workdir, name)

    def start(self, name, selection):
        copy_source(self.path(name))
        with open(self.path(name + '.log'), 'wb') as log:
            return subprocess.Popen([sys.executable, 'tests/run_htpc.py', self.path(name + '.json')] + selection,
                                    cwd=self.path(name), env=self.env, stdout=log, stderr=subprocess.STDOUT)

    def finish(self, name, process):
        try:
            process.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        if os.path.exists(self.path(name + '.json')):
            with open(self.path(name + '.json'), encoding='utf-8') as fdesc:
                return json.load(fdesc)
        with open(self.path(name + '.log'), encoding='utf-8', errors='replace') as fdesc:
            print(f'"{name}" did not finish:\n' + hide_secrets(''.join(fdesc.readlines()[-15:]), self.credentials))
        return {'ran': 0, 'problems': []}


def run_all():
    if not os.path.exists(CREDENTIALS):
        print(f'Test account login not found: {CREDENTIALS}')
        return False
    with open(CREDENTIALS, encoding='utf-8') as fdesc:
        credentials = json.load(fdesc)

    with tempfile.TemporaryDirectory() as workdir:
        runner = Runner(workdir, credentials)
        processes = {part: runner.start(part, [part]) for part in PARTS}
        results = [runner.finish(part, process) for part, process in processes.items()]
        ran = sum(result['ran'] for result in results)
        complete = all(result['ran'] for result in results)
        problems = [problem for result in results for problem in result['problems']]

        if complete and 0 < len(problems) <= MAX_RETRIES:
            names = [name for name, _ in problems]
            for name in names:
                print(f'Failed, trying once more: {name}')
            retry = runner.finish('retry', runner.start('retry', names))
            if retry['ran'] == len(names):
                problems = retry['problems']

    for name, trace in problems:
        print(f'FAILED {name}\n  ' + hide_secrets(trace.strip().split('\n')[-1], credentials))
    success = complete and not problems
    print(f'{ran} tests run: ' + ('all passed' if success else 'NOT all passed'))
    return success


if __name__ == '__main__':
    if len(sys.argv) > 2:
        run_tests([test for test in selected_tests() if part_of(test) in sys.argv[2:] or test.id() in sys.argv[2:]], sys.argv[1])
    else:
        sys.exit(not run_all())
