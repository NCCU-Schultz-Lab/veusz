#!/usr/bin/env python3
#    Copyright (C) 2026 Schultz Lab, NCCU
#
#    This file is part of Veusz.
#
#    Veusz is free software: you can redistribute it and/or modify it
#    under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 2 of the License, or
#    (at your option) any later version.
#
#    Veusz is distributed in the hope that it will be useful, but
#    WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
#    General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with Veusz. If not, see <https://www.gnu.org/licenses/>.
#
##############################################################################

"""Run the lab test files and explain the outcome.

Two ways to use it:

  python labtestrunner.py
      Run runselftest.py and every test_*.py here, each in its own
      process, then print a plain-language report (the same one as
      Tools > Lab > Run test suite inside Veusz).

  python labtestrunner.py --json test_labcsv.py
      Run one unittest file and write each result as a line of JSON
      starting with "@@labtest ". Used by the report above and by the
      dialog in Veusz; anything else the tests print is passed through.

Run it from anywhere; it sets up PYTHONPATH and QT_QPA_PLATFORM itself
when it starts the test processes.
"""

import importlib.util
import json
import os
import sys
import time
import traceback
import unittest

MARKER = '@@labtest '

def emit(obj):
    """Write one result line (to the real stdout, even if redirected)."""
    out = sys.__stdout__
    out.write(MARKER + json.dumps(obj) + '\n')
    out.flush()

def firstLine(text):
    """First non-blank line of a docstring, or ''."""
    for line in (text or '').strip().splitlines():
        line = line.strip()
        if line:
            return line
    return ''

def lastLine(text):
    """Last non-blank line of a traceback (the error itself)."""
    lines = [l.strip() for l in (text or '').strip().splitlines() if l.strip()]
    return lines[-1] if lines else ''

class JSONResult(unittest.TestResult):
    """Test result which reports each outcome as a JSON line."""

    def __init__(self):
        unittest.TestResult.__init__(self)
        self.counts = {'pass': 0, 'fail': 0, 'error': 0, 'skip': 0}
        self._start = {}

    def startTest(self, test):
        unittest.TestResult.startTest(self, test)
        self._start[test.id()] = time.perf_counter()

    def _report(self, test, status, message='', detail=''):
        self.counts[status] += 1
        tid = test.id()
        t0 = self._start.get(tid)
        parts = tid.split('.')
        emit({
            'event': 'test',
            'id': tid,
            'name': parts[-1],
            'class': parts[-2] if len(parts) > 1 else '',
            'doc': firstLine(getattr(test, '_testMethodDoc', None)),
            'status': status,
            'message': message,
            'detail': detail,
            'time': (time.perf_counter() - t0) if t0 is not None else 0.,
        })

    def addSuccess(self, test):
        unittest.TestResult.addSuccess(self, test)
        self._report(test, 'pass')

    def addFailure(self, test, err):
        unittest.TestResult.addFailure(self, test, err)
        detail = self.failures[-1][1]
        self._report(test, 'fail', lastLine(detail), detail)

    def addError(self, test, err):
        unittest.TestResult.addError(self, test, err)
        detail = self.errors[-1][1]
        self._report(test, 'error', lastLine(detail), detail)

    def addSkip(self, test, reason):
        unittest.TestResult.addSkip(self, test, reason)
        self._report(test, 'skip', reason)

    def addExpectedFailure(self, test, err):
        unittest.TestResult.addExpectedFailure(self, test, err)
        self._report(test, 'pass', 'failed as expected')

    def addUnexpectedSuccess(self, test):
        unittest.TestResult.addUnexpectedSuccess(self, test)
        self._report(
            test, 'fail', 'passed, but was marked as expected to fail')

    def addSubTest(self, test, subtest, err):
        unittest.TestResult.addSubTest(self, test, subtest, err)
        if err is not None:
            detail = self._exc_info_to_string(err, test)
            status = 'fail' if issubclass(
                err[0], test.failureException) else 'error'
            self._report(subtest, status, lastLine(detail), detail)

def runFile(path):
    """Run the unittest file path, reporting as JSON lines.

    Returns a process exit code: 0 if everything passed (or was
    skipped), 1 if a test failed, 2 if the file could not be loaded.
    """
    path = os.path.abspath(path)
    modname = os.path.splitext(os.path.basename(path))[0]
    sys.path.insert(0, os.path.dirname(path))
    emit({'event': 'file', 'file': os.path.basename(path)})

    try:
        spec = importlib.util.spec_from_file_location(modname, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[modname] = mod
        spec.loader.exec_module(mod)
        suite = unittest.defaultTestLoader.loadTestsFromModule(mod)
    except BaseException:
        detail = traceback.format_exc()
        emit({'event': 'loaderror', 'message': lastLine(detail),
              'detail': detail})
        return 2

    emit({'event': 'loaded', 'doc': firstLine(mod.__doc__),
          'count': suite.countTestCases()})

    result = JSONResult()
    suite.run(result)
    emit(dict(event='done', **result.counts))
    return 0 if result.wasSuccessful() else 1

def runAll():
    """Run every test file in its own process and print a report."""
    import subprocess
    import threading

    testdir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.dirname(testdir))
    from veusz.plugins import labtestsuite

    run = labtestsuite.TestRun(testdir)
    env = labtestsuite.childEnvironment(testdir)
    for suite in run.suites:
        print('Running %s ...' % suite.title, flush=True)
        run.start(suite)
        proc = subprocess.Popen(
            run.command(suite, sys.executable), cwd=testdir, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding='utf-8', errors='replace')
        # stop a test file which runs for too long
        timedout = threading.Event()
        def kill():
            timedout.set()
            proc.kill()
        timer = threading.Timer(suite.timeLimit(), kill)
        timer.start()
        try:
            for line in proc.stdout:
                run.feed(suite, line)
            code = proc.wait()
        finally:
            timer.cancel()
        run.finish(suite, code, timedout=timedout.is_set())
        print('  %s' % suite.statusText(), flush=True)

    print()
    print(labtestsuite.reportText(run))
    return 0 if run.allPassed() else 1

def main(argv):
    if len(argv) >= 2 and argv[0] == '--json':
        code = 0
        for path in argv[1:]:
            code = max(code, runFile(path))
        return code
    if not argv:
        return runAll()
    print(__doc__)
    return 2

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
