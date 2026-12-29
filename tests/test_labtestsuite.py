#!/usr/bin/env python3
"""Tests for the test suite runner (Tools > Lab > Run test suite).

Uses small invented test files in a temporary folder, so it does not
run the real suite.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labtestsuite.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

import veusz.qtall as qt
from veusz import plugins
from veusz.plugins import labtestsuite as lts

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

THISDIR = os.path.dirname(os.path.abspath(__file__))

SELFTEST_OUTPUT = '''\
Testing output
axis.vsz
 PASS
contour_labels.vsz
 SKIPWIP: rendered, but comparison skipped
hdf5_simple.vsz
 SKIPPED: missing support module
scipy_fit.vsz
 SKIPPED: missing support module
lab_violin.vsz
 FAIL: results differed
script.py
 FAIL: did not execute cleanly

Skipped 2 tests (missing support)
2/3 tests FAILED
'''

FAKE_TESTS = {
    'test_good.py': '''
        """Tests for the good feature."""
        import unittest
        class T(unittest.TestCase):
            def test_one(self):
                """One plus one is two."""
                self.assertEqual(1 + 1, 2)
            def test_two(self):
                print('some output from a test')
            @unittest.skip('needs scipy')
            def test_scipy(self):
                pass
            @unittest.skip('uses the Qt clipboard')
            def test_clip(self):
                pass
        ''',
    'test_bad.py': '''
        """Tests for the broken feature."""
        import unittest
        class T(unittest.TestCase):
            def test_passes(self):
                pass
            def test_sum(self):
                """The sum comes out right."""
                self.assertEqual(2 + 2, 5)
            def test_raises(self):
                raise KeyError('missing key')
            def test_sub(self):
                for i in range(3):
                    with self.subTest(i=i):
                        self.assertLess(i, 2)
        ''',
    'test_noload.py': '''
        """Tests for a feature needing a package."""
        import notapackage_xyz
        ''',
    'test_crash.py': '''
        """Tests for a feature which crashes."""
        import os, unittest
        class T(unittest.TestCase):
            def test_a(self):
                pass
            def test_b(self):
                os._exit(3)
        ''',
}

def makeTestDir(selftest_output=SELFTEST_OUTPUT, selftest_code=1,
                extra=None):
    """Make a temporary tests folder with invented test files."""
    d = tempfile.mkdtemp(prefix='labtestsuite')
    tdir = os.path.join(d, 'tests')
    os.mkdir(tdir)
    shutil.copy(os.path.join(THISDIR, lts.RUNNER), tdir)
    with open(os.path.join(tdir, lts.SELFTEST), 'w') as f:
        f.write('import sys\nsys.stdout.write(%r)\nsys.exit(%i)\n' % (
            selftest_output, selftest_code))
    files = dict(FAKE_TESTS)
    files.update(extra or {})
    for name, text in files.items():
        with open(os.path.join(tdir, name), 'w') as f:
            f.write(textwrap.dedent(text))
    return d, tdir

def runSuite(run, suite):
    """Run one suite with subprocess, as the command line does."""
    run.start(suite)
    proc = subprocess.run(
        run.command(suite, sys.executable), cwd=run.testdir,
        env=lts.childEnvironment(run.testdir),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding='utf-8')
    for line in proc.stdout.splitlines():
        run.feed(suite, line)
    run.finish(suite, proc.returncode)

class SelfTestParseTest(unittest.TestCase):
    """Reading the output of runselftest.py."""

    def setUp(self):
        self.trun = lts.TestRun(None)
        self.suite = lts.Suite(lts.SELFTEST)
        self.trun.suites.append(self.suite)
        self.trun.start(self.suite)
        for line in SELFTEST_OUTPUT.splitlines():
            self.trun.feed(self.suite, line)
        self.trun.finish(self.suite, 2)

    def test_counts(self):
        """Passes, failures, skips and unchecked comparisons are counted."""
        s = self.suite
        self.assertEqual(s.status, 'failed')
        self.assertEqual(s.count('pass'), 1)
        self.assertEqual(len(s.problems()), 2)
        self.assertEqual(len(s.skips()), 2)
        self.assertEqual(s.known, 1)

    def test_skip_packages(self):
        """Skipped self-tests name the package they need."""
        msgs = sorted(r['message'] for r in self.suite.skips())
        self.assertEqual(msgs, ['needs h5py', 'needs scipy'])

    def test_report(self):
        """The report explains a differing drawing and a failed script."""
        text = lts.reportText(self.trun)
        self.assertIn('Problems found in 1 of 1 areas', text)
        self.assertIn('lab_violin.vsz.temp.selftest', text)
        self.assertIn('Running script script.py', text)
        self.assertIn('h5py is not installed', text)
        self.assertIn('1 plot comparisons are not checked', text)

    def test_crash(self):
        """A self-test which crashes part way through is a problem."""
        run = lts.TestRun(None)
        suite = lts.Suite(lts.SELFTEST)
        run.suites.append(suite)
        run.start(suite)
        for line in ['Testing output', 'axis.vsz', ' PASS', 'bad.vsz',
                     'Traceback (most recent call last):',
                     'ValueError: boom']:
            run.feed(suite, line)
        run.finish(suite, 1)
        self.assertEqual(suite.status, 'failed')
        self.assertEqual(suite.problems()[0]['name'], 'bad.vsz')
        self.assertEqual(suite.problems()[0]['message'], 'ValueError: boom')

    def test_nothing_ran(self):
        """A self-test which fails before drawing anything could not run."""
        run = lts.TestRun(None)
        suite = lts.Suite(lts.SELFTEST)
        run.suites.append(suite)
        run.start(suite)
        for line in ['Traceback (most recent call last):',
                     "ModuleNotFoundError: No module named "
                     "'veusz.helpers.qtloops'"]:
            run.feed(suite, line)
        run.finish(suite, 1)
        self.assertEqual(suite.status, 'broken')
        self.assertIn('compiled helpers', lts.reportText(run))

class RunnerTest(unittest.TestCase):
    """Running invented unittest files through labtestrunner.py."""

    @classmethod
    def setUpClass(cls):
        cls.tmp, tdir = makeTestDir()
        cls.trun = lts.TestRun(tdir)
        for suite in cls.trun.suites:
            runSuite(cls.trun, suite)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_found(self):
        """The self-test comes first, then the test files by name."""
        self.assertEqual(
            [s.filename for s in self.trun.suites],
            [lts.SELFTEST, 'test_bad.py', 'test_crash.py', 'test_good.py',
             'test_noload.py'])
        good = self.trun.suite('test_good.py')
        self.assertEqual(good.title, 'The good feature')
        self.assertEqual(good.about, 'Tests for the good feature.')

    def test_good(self):
        """Passes and skips are read, and other output is kept."""
        s = self.trun.suite('test_good.py')
        self.assertEqual(s.status, 'passed')
        self.assertEqual(s.count('pass'), 2)
        self.assertEqual(len(s.skips()), 2)
        self.assertIn('some output from a test', s.output)
        self.assertEqual(s.statusText(), '2 passed, 2 skipped')

    def test_bad(self):
        """Failures, errors and failing subtests are problems."""
        s = self.trun.suite('test_bad.py')
        self.assertEqual(s.status, 'failed')
        probs = s.problems()
        self.assertEqual(len(probs), 3)
        sumres = [r for r in probs if r['name'] == 'test_sum'][0]
        self.assertEqual(sumres['doc'], 'The sum comes out right.')
        self.assertIn('AssertionError', sumres['message'])
        self.assertIn('Traceback', sumres['detail'])
        self.assertEqual(
            [r['status'] for r in probs if r['name'] == 'test_raises'],
            ['error'])

    def test_noload(self):
        """A file which can't be imported could not run."""
        s = self.trun.suite('test_noload.py')
        self.assertEqual(s.status, 'broken')
        self.assertIn('notapackage_xyz', s.loaderror['message'])

    def test_crash(self):
        """A process which dies part way through gives an error."""
        s = self.trun.suite('test_crash.py')
        self.assertEqual(s.status, 'failed')
        self.assertEqual(s.count('pass'), 1)
        self.assertIn('stopped unexpectedly', s.problems()[0]['message'])

    def test_report(self):
        """The report sums up and explains in plain words."""
        text = lts.reportText(self.trun)
        self.assertIn('Problems found in 4 of 5 areas', text)
        self.assertIn('Failed: The broken feature', text)
        self.assertIn('The sum comes out right.: AssertionError', text)
        self.assertIn('Could not run: A feature needing a package', text)
        self.assertIn(
            'Package notapackage_xyz is not installed: '
            'pip install notapackage_xyz', text)
        self.assertIn('scipy is not installed', text)
        self.assertIn('Skipped on Windows on purpose', text)
        html = lts.reportHTML(self.trun)
        self.assertIn('#b42318', html)
        self.assertIn('<h3>Skipped checks</h3>', html)

    def test_all_good(self):
        """When everything passes the verdict says so."""
        tmp, tdir = makeTestDir(
            'Testing output\naxis.vsz\n PASS\n', 0)
        try:
            for name in FAKE_TESTS:
                if name != 'test_good.py':
                    os.unlink(os.path.join(tdir, name))
            run = lts.TestRun(tdir)
            for suite in run.suites:
                runSuite(run, suite)
            self.assertTrue(run.allPassed())
            self.assertIn('All good: 3 checks passed in 2 areas',
                          lts.reportText(run))
        finally:
            shutil.rmtree(tmp)

class FakeTreeEdit:
    selwidgets = []

class FakeMainWindow(qt.QMainWindow):
    """Enough of the main window for the plugin and its dialog."""

    def __init__(self):
        qt.QMainWindow.__init__(self)
        self.treeedit = FakeTreeEdit()
        self.dialogs = []

    def showDialog(self, dialog):
        self.dialogs.append(dialog)
        dialog.show()

def waitFor(cond, timeout=60.):
    """Process events until cond() is true."""
    timer = qt.QElapsedTimer()
    timer.start()
    while not cond():
        if timer.elapsed() > timeout * 1000:
            raise RuntimeError('timed out')
        app.processEvents(qt.QEventLoop.ProcessEventsFlag.AllEvents, 50)

class DialogTest(unittest.TestCase):
    """The window in Veusz."""

    def setUp(self):
        self.tmp, self.tdir = makeTestDir(extra={
            'test_a_slow.py': '''
                """Tests for something slow."""
                import time, unittest
                class T(unittest.TestCase):
                    def test_wait(self):
                        time.sleep(30)
                '''})
        self.win = FakeMainWindow()

    def tearDown(self):
        for d in self.win.dialogs:
            d.close()
        app.processEvents()
        shutil.rmtree(self.tmp)

    def test_menu(self):
        """The plugin is in the Lab menu and opens the window."""
        from veusz.dialogs import plugin as plugindialog
        self.assertIn(lts.RunTestSuitePlugin, plugins.toolspluginregistry)
        self.assertEqual(lts.RunTestSuitePlugin.menu[0], 'Lab')
        plugindialog.handlePlugin(self.win, None, lts.RunTestSuitePlugin)
        self.assertEqual(len(self.win.dialogs), 1)
        dlg = self.win.dialogs[0]
        self.assertTrue(dlg.isVisible())
        # in a source checkout the real tests are found
        self.assertEqual(dlg.testdir, THISDIR)
        self.assertIn('test_labtestsuite.py',
                      [s.filename for s in dlg.run.suites])

    def test_run(self):
        """Running fills in the table and the report."""
        from veusz.dialogs.labtestsuite import TestSuiteDialog
        dlg = TestSuiteDialog(self.win, testdir=self.tdir,
                              python=sys.executable)
        self.win.showDialog(dlg)
        dlg.items['test_a_slow.py'].setCheckState(
            0, qt.Qt.CheckState.Unchecked)
        dlg.slotRun()
        self.assertTrue(dlg.isRunning())
        waitFor(lambda: not dlg.isRunning())

        bad = dlg.items['test_bad.py']
        self.assertEqual(bad.text(1), '3 of 4 failed')
        self.assertEqual(bad.childCount(), 3)
        self.assertTrue(bad.isExpanded())
        self.assertEqual(dlg.items['test_a_slow.py'].text(1), 'Not run')
        self.assertIn('s', dlg.items['test_good.py'].text(2))

        report = dlg.reportView.toPlainText()
        self.assertIn('Problems found in 4 of 5 areas', report)
        self.assertIn('1 areas were not run', report)

        # picking a failed test shows its traceback
        dlg.tree.setCurrentItem(bad.child(0))
        self.assertIn('Traceback', dlg.outputView.toPlainText())

        dlg.slotCopy()
        clip = qt.QApplication.clipboard().text()
        self.assertTrue(clip.startswith('Veusz test suite report'))

        # run the problem areas again
        self.assertTrue(dlg.rerunButton.isEnabled())
        dlg.slotRerun()
        waitFor(lambda: not dlg.isRunning())
        self.assertEqual(dlg.items['test_good.py'].text(1), 'Not run')
        self.assertEqual(dlg.items['test_bad.py'].text(1), '3 of 4 failed')

    def test_stop(self):
        """Stop ends a slow run and the rest are not run."""
        from veusz.dialogs.labtestsuite import TestSuiteDialog
        dlg = TestSuiteDialog(self.win, testdir=self.tdir,
                              python=sys.executable)
        self.win.showDialog(dlg)
        for name, item in dlg.items.items():
            item.setCheckState(
                0, qt.Qt.CheckState.Checked if name in (
                    'test_a_slow.py', 'test_good.py') else
                qt.Qt.CheckState.Unchecked)
        dlg.slotRun()
        waitFor(lambda: dlg.current is not None and
                dlg.current.filename == 'test_a_slow.py')
        dlg.slotStop()
        waitFor(lambda: not dlg.isRunning(), 10)
        self.assertEqual(dlg.run.suite('test_a_slow.py').status, 'stopped')
        self.assertEqual(dlg.run.suite('test_good.py').status, 'waiting')
        self.assertEqual(dlg.progress.format(), 'Stopped')

    def test_time_limit(self):
        """A test file running past its time limit is stopped and
        reported as timed out; the next one still runs."""
        from veusz.dialogs.labtestsuite import TestSuiteDialog
        saved = lts.TIME_LIMIT
        lts.TIME_LIMIT = 2
        try:
            dlg = TestSuiteDialog(self.win, testdir=self.tdir,
                                  python=sys.executable)
            self.win.showDialog(dlg)
            for name, item in dlg.items.items():
                item.setCheckState(
                    0, qt.Qt.CheckState.Checked if name in (
                        'test_a_slow.py', 'test_good.py') else
                    qt.Qt.CheckState.Unchecked)
            dlg.slotRun()
            waitFor(lambda: not dlg.isRunning(), 20)
        finally:
            lts.TIME_LIMIT = saved
        self.assertEqual(dlg.run.suite('test_a_slow.py').status, 'timedout')
        self.assertEqual(dlg.run.suite('test_good.py').status, 'passed')
        self.assertIn('Timed out', dlg.items['test_a_slow.py'].text(1))
        report = dlg.reportView.toPlainText()
        self.assertIn('took too long', report)
        self.assertIn('Timed out: Something slow', report)

    def test_close_while_running(self):
        """Closing the window kills the running test."""
        from veusz.dialogs.labtestsuite import TestSuiteDialog
        dlg = TestSuiteDialog(self.win, testdir=self.tdir,
                              python=sys.executable)
        self.win.showDialog(dlg)
        for name, item in dlg.items.items():
            item.setCheckState(
                0, qt.Qt.CheckState.Checked if name == 'test_a_slow.py'
                else qt.Qt.CheckState.Unchecked)
        dlg.slotRun()
        waitFor(lambda: dlg.proc is not None and
                dlg.proc.state() == qt.QProcess.ProcessState.Running)
        proc = dlg.proc
        dlg.close()
        self.assertEqual(proc.state(), qt.QProcess.ProcessState.NotRunning)
        self.assertFalse(dlg.isRunning())

    def test_no_tests(self):
        """Without a tests folder the window says so and can't run."""
        from veusz.dialogs.labtestsuite import TestSuiteDialog
        dlg = TestSuiteDialog(self.win, testdir='')
        self.win.showDialog(dlg)
        self.assertFalse(dlg.runButton.isEnabled())
        self.assertIn('not found', dlg.introLabel.text())

class CommandLineTimeLimitTest(unittest.TestCase):
    """labtestrunner.py stops a test file that runs too long."""

    def test_runner(self):
        tmp, tdir = makeTestDir(extra={
            'test_a_slow.py': '''
                """Tests for something slow."""
                import time, unittest
                class T(unittest.TestCase):
                    def test_wait(self):
                        time.sleep(30)
                '''})
        try:
            # run the copied runner's runAll with a short limit
            code = (
                'import sys; sys.path.insert(0, %r);'
                'from veusz.plugins import labtestsuite as l;'
                'l.TIME_LIMIT = 2; l.SELFTEST_TIME_LIMIT = 2;'
                'import labtestrunner; sys.exit(labtestrunner.runAll())'
                % os.path.dirname(THISDIR))
            proc = subprocess.run(
                [sys.executable, '-c', code], cwd=tdir,
                env=lts.childEnvironment(tdir), timeout=120,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding='utf-8')
        finally:
            shutil.rmtree(tmp)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('Timed out after 2 seconds', proc.stdout)

class HelperTest(unittest.TestCase):
    """Small helpers."""

    def test_python(self):
        """pythonw is swapped for python next to it, if there is one."""
        tmp = tempfile.mkdtemp()
        try:
            for n in ('pythonw.exe', 'python.exe'):
                open(os.path.join(tmp, n), 'w').close()
            old = sys.executable
            sys.executable = os.path.join(tmp, 'pythonw.exe')
            try:
                self.assertEqual(lts.pythonExecutable(),
                                 os.path.join(tmp, 'python.exe'))
            finally:
                sys.executable = old
        finally:
            shutil.rmtree(tmp)

    def test_environment(self):
        """Test processes find this Veusz and draw offscreen."""
        env = lts.childEnvironment('/a/repo/tests', {'PYTHONPATH': 'x'})
        self.assertEqual(env['PYTHONPATH'],
                         os.path.abspath('/a/repo') + os.pathsep + 'x')
        self.assertEqual(env['QT_QPA_PLATFORM'], 'offscreen')

    def test_readable(self):
        self.assertEqual(lts.readableName('test_fill_to_dataset'),
                         'Fill to dataset')

if __name__ == '__main__':
    unittest.main()
