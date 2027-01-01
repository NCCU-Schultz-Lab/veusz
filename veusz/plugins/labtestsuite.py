#    Copyright (C) 2026 NCCU Schultz Lab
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

"""Run the local test suite from inside Veusz: Tools -> Lab -> Run
test suite.

This module holds the parts that need no window: finding the tests,
reading their output and writing a plain-language report. The window
is in ``veusz/dialogs/labtestsuite.py``; ``tests/labtestrunner.py``
gives the same report on the command line.

Each test file runs in its own process (they change global state such
as sys.modules), with the drawing self-test (``runselftest.py``) first.
Unittest files are run through ``tests/labtestrunner.py --json``, which
reports every test as a line of JSON.
"""

import glob
import json
import os
import os.path
import re
import sys

from .. import qtall as qt
from .toolsplugin import (
    ToolsPlugin, ToolsPluginException, toolspluginregistry)
from .labdeps import LAB_MENU

def _(text, disambiguation=None, context='LabTestSuite'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

SELFTEST = 'runselftest.py'
RUNNER = 'labtestrunner.py'
MARKER = '@@labtest '

# friendly names for the test files; others are named from their
# docstring ("Tests for X" -> "X")
FEATURE_NAMES = {
    SELFTEST: _('Plot drawing (comparison with reference plots)'),
    'test_dataexport.py': _('Dataset export (CSV, TSV, Excel)'),
    'test_datafidelity.py': _(
        'Data kept exact (saving, linked imports, CSV blanks, PDF size)'),
    'test_figureexport.py': _('Figure export, copy as picture, batch export'),
    'test_fitpresets.py': _('Fit presets and parameter bounds'),
    'test_fitreport.py': _('Fit report'),
    'test_formatcopy.py': _('Copy and paste formatting'),
    'test_inplaceedit.py': _('Editing plot text in place'),
    'test_labcharts.py': _('Violin plots, pie charts, statistics table'),
    'test_labcsv.py': _('Lab CSV import'),
    'test_labimport.py': _('Excel workbook import'),
    'test_labjcamp.py': _('JCAMP-DX spectrum import'),
    'test_labpeaks.py': _('Baseline and peak tools'),
    'test_labplugins.py': _('Lab plugin basics (Lab menu, optional packages)'),
    'test_labprism.py': _('Prism .pzfx import'),
    'test_labsignal.py': _(
        'Signal tools (smoothing, derivative, integral, FFT, normalize)'),
    'test_labtestsuite.py': _('This test suite runner'),
    'test_plotconveniences.py': _(
        'Fill between curves, waterfall offsets, undo history'),
    'test_plotoptions.py': _(
        'Contour, image and colorbar options, page background'),
    'test_portable.py': _('Saving a copy for standard Veusz'),
    'test_twodplugins.py': _('2D smoothing and density tools'),
    'test_xyzgrid.py': _('2D datasets from x, y, z columns'),
}

# optional packages: import name -> (how to install, what needs it)
PACKAGES = {
    'openpyxl': ('pip install openpyxl',
                 _('Excel .xlsx import and export')),
    'scipy': ('pip install scipy',
              _('extra fitting, filters, signal and peak tools')),
    'iminuit': ('pip install iminuit',
                _('the MINUIT fitter, which gives parameter errors')),
    'h5py': ('pip install h5py', _('HDF5 files')),
    'astropy': ('pip install astropy', _('FITS files')),
    'pyemf3': ('pip install git+https://github.com/jeremysanders/pyemf3',
               _('EMF export and pasting plots into Office as vectors')),
}

# self-test files whose name starts with one of these need a package
SELFTEST_PREFIXES = (
    ('hdf5_', 'h5py'), ('fits_', 'astropy'), ('scipy_', 'scipy'),
    ('openpyxl_', 'openpyxl'),
)

# skip reasons which are deliberate, with what to do instead
SKIP_NOTES = (
    ('uses the Qt clipboard', _(
        'Skipped on Windows on purpose: these drive the clipboard. '
        'Check by hand: copy a page as a picture and paste it into '
        'Word or PowerPoint.')),
)

def repoDirectory():
    """Directory holding the veusz package (the source checkout)."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(here))

# longest time a test file may run before it is stopped, in seconds
# (the drawing self-test draws about a hundred documents)
TIME_LIMIT = 300
SELFTEST_TIME_LIMIT = 900

def testDirectory():
    """The tests directory of the source checkout, or None."""
    d = os.path.join(repoDirectory(), 'tests')
    if os.path.isfile(os.path.join(d, SELFTEST)):
        return d
    return None

def pythonExecutable():
    """Python to run the tests with.

    Inside Veusz on Windows this may be pythonw.exe (no console); its
    output can't always be read, so use python.exe next to it.
    """
    exe = sys.executable
    base = os.path.basename(exe).lower()
    if base.startswith('pythonw'):
        cand = os.path.join(os.path.dirname(exe), 'python' + base[7:])
        if os.path.isfile(cand):
            return cand
    return exe

def childEnvironment(testdir, base=None):
    """Environment for a test process (as a dict)."""
    env = dict(os.environ if base is None else base)
    repo = os.path.dirname(os.path.abspath(testdir))
    old = env.get('PYTHONPATH')
    env['PYTHONPATH'] = repo + (os.pathsep + old if old else '')
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['PYTHONUNBUFFERED'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return env

def readableName(name):
    """test_fill_to_dataset -> 'Fill to dataset' (others unchanged)."""
    if not name.startswith('test'):
        return name
    name = re.sub(r'^test_?', '', name).replace('_', ' ').strip()
    return name[:1].upper() + name[1:] if name else name

def packageInText(text):
    """Name of a known optional package mentioned in text, or None."""
    text = text or ''
    m = re.search(r"No module named '([A-Za-z0-9_]+)", text)
    if m:
        return m.group(1)
    for name in PACKAGES:
        if re.search(r'\b%s\b' % name, text):
            return name
    return None

def installHint(name):
    """How to install package name."""
    return PACKAGES.get(name, ('pip install %s' % name, ''))[0]

class Suite:
    """One test file and its results."""

    def __init__(self, filename, title=None, about=''):
        self.filename = filename
        self.title = title or FEATURE_NAMES.get(filename) or filename
        self.about = about
        self.reset()

    def reset(self):
        # waiting, running, passed, failed, broken, stopped
        self.status = 'waiting'
        self.results = []
        self.output = []
        self.loaderror = None
        self.known = 0          # self-test comparisons not checked
        self.exitcode = None
        self.expected = None    # number of tests, once known
        self._current = None    # self-test file being drawn
        self._done = False

    @property
    def isSelfTest(self):
        return self.filename == SELFTEST

    def count(self, *statuses):
        return sum(1 for r in self.results if r['status'] in statuses)

    def problems(self):
        return [r for r in self.results if r['status'] in ('fail', 'error')]

    def skips(self):
        return [r for r in self.results if r['status'] == 'skip']

    def timeLimit(self):
        """Seconds this test file may run before it is stopped."""
        return SELFTEST_TIME_LIMIT if self.isSelfTest else TIME_LIMIT

    def statusText(self):
        """Short status for the table and the console."""
        npass = self.count('pass')
        nprob = len(self.problems())
        nskip = len(self.skips())
        if self.status == 'waiting':
            return _('Not run')
        if self.status == 'running':
            return _('Running (%i done)') % len(self.results)
        if self.status == 'stopped':
            return _('Stopped')
        if self.status == 'broken':
            return _('Could not run')
        if self.status == 'timedout':
            return _('Timed out after %s') % _durationText(self.timeLimit())
        text = (_('%i passed') % npass if self.status == 'passed' else
                _('%i of %i failed') % (nprob, npass + nprob))
        if nskip:
            text += ', ' + _('%i skipped') % nskip
        return text

class TestRun:
    """The suites found in a tests directory, and their results."""

    def __init__(self, testdir):
        self.testdir = testdir
        self.suites = []
        if not testdir:
            return
        if os.path.isfile(os.path.join(testdir, SELFTEST)):
            self.suites.append(Suite(SELFTEST, about=_(
                'Draws every example and self-test document and compares '
                'the result with a stored reference drawing.')))
        for fn in sorted(glob.glob(os.path.join(testdir, 'test_*.py'))):
            base = os.path.basename(fn)
            about = fileDocstring(fn)
            title = FEATURE_NAMES.get(base)
            if not title:
                m = re.match(r'tests? (?:for|of) (.*?)\.?$', about, re.I)
                title = (m.group(1)[:1].upper() + m.group(1)[1:]
                         if m else base)
            self.suites.append(Suite(base, title, about))

    def suite(self, filename):
        for s in self.suites:
            if s.filename == filename:
                return s
        return None

    def command(self, suite, python):
        """Command line (list) running suite."""
        if suite.isSelfTest:
            return [python, os.path.join(self.testdir, SELFTEST)]
        return [python, os.path.join(self.testdir, RUNNER), '--json',
                os.path.join(self.testdir, suite.filename)]

    def start(self, suite):
        suite.reset()
        suite.status = 'running'

    def feed(self, suite, line):
        """Read one line of output from the suite's process."""
        line = line.rstrip('\r\n')
        if line.startswith(MARKER):
            try:
                self._event(suite, json.loads(line[len(MARKER):]))
            except ValueError:
                suite.output.append(line)
            return
        suite.output.append(line)
        if suite.isSelfTest:
            self._selftestLine(suite, line)

    def _event(self, suite, ev):
        kind = ev.get('event')
        if kind == 'loaded':
            suite.expected = ev.get('count')
            if ev.get('doc') and not suite.about:
                suite.about = ev['doc']
        elif kind == 'loaderror':
            suite.loaderror = ev
        elif kind == 'test':
            suite.results.append(ev)
        elif kind == 'done':
            suite._done = True

    def _selftestLine(self, suite, line):
        """Self-test output: a file name, then an indented outcome."""
        if re.match(r'^[^\s:]+\.(vsz|vszh5|py)$', line):
            suite._current = line
            return
        name = suite._current
        if not name or not line.startswith(' '):
            return
        out = line.strip()
        res = {'event': 'test', 'id': name, 'name': name, 'doc': '',
               'message': '', 'detail': ''}
        if out == 'PASS':
            res['status'] = 'pass'
        elif out.startswith('FAIL'):
            res['status'] = 'fail'
            res['message'] = out.partition(':')[2].strip()
        elif out.startswith('SKIPPED'):
            res['status'] = 'skip'
            pkg = 'h5py' if name.endswith('.vszh5') else None
            for prefix, p in SELFTEST_PREFIXES:
                if name.startswith(prefix):
                    pkg = p
            res['message'] = (_('needs %s') % pkg if pkg else
                              out.partition(':')[2].strip())
        elif out.startswith('SKIPWIP'):
            suite.known += 1
            suite._current = None
            return
        else:
            return
        suite.results.append(res)
        suite._current = None

    def finish(self, suite, exitcode, stopped=False, timedout=False):
        """The suite's process has ended (timedout: it was stopped
        because it ran for longer than its time limit)."""
        suite.exitcode = exitcode
        if timedout:
            suite.status = 'timedout'
            return
        if stopped:
            suite.status = 'stopped'
            return
        if suite.isSelfTest:
            tail = '\n'.join(suite.output[-30:])
            if suite._current:
                # stopped part way through drawing a file
                suite.results.append({
                    'event': 'test', 'id': suite._current,
                    'name': suite._current, 'doc': '', 'status': 'error',
                    'message': lastLine(tail) or _('crashed'),
                    'detail': tail})
            elif not suite.results:
                suite.loaderror = {
                    'message': lastLine(tail) or _(
                        'the self-test ended without drawing anything'),
                    'detail': tail}
            elif exitcode != 0 and not suite.problems():
                suite.results.append({
                    'event': 'test', 'id': '', 'name': _('(self-test)'),
                    'doc': '', 'status': 'error',
                    'message': _('the self-test stopped unexpectedly '
                                 '(exit code %s)') % exitcode,
                    'detail': tail})
        elif suite.loaderror is None and not suite._done:
            tail = '\n'.join(suite.output[-30:])
            if not suite.results:
                suite.loaderror = {
                    'message': lastLine(tail) or _(
                        'the test program ended without running any test'),
                    'detail': tail}
            else:
                suite.results.append({
                    'event': 'test', 'id': '', 'name': _('(test program)'),
                    'doc': '', 'status': 'error',
                    'message': _('the test program stopped unexpectedly '
                                 '(exit code %s)') % exitcode,
                    'detail': tail})
        if suite.loaderror is not None:
            suite.status = 'broken'
        elif suite.problems():
            suite.status = 'failed'
        else:
            suite.status = 'passed'

    def finished(self):
        return [s for s in self.suites
                if s.status in ('passed', 'failed', 'broken', 'timedout')]

    def allPassed(self):
        return bool(self.finished()) and all(
            s.status == 'passed' for s in self.suites)

def _durationText(secs):
    """5 minutes, 30 seconds..."""
    if secs >= 60:
        return _('%i minutes') % round(secs / 60.)
    return _('%i seconds') % round(secs)

def lastLine(text):
    lines = [l.strip() for l in (text or '').splitlines() if l.strip()]
    return lines[-1] if lines else ''

def fileDocstring(path):
    """First line of a Python file's docstring, read without importing."""
    import ast
    try:
        with open(path, encoding='utf-8') as f:
            doc = ast.get_docstring(ast.parse(f.read()))
    except (OSError, SyntaxError, ValueError):
        return ''
    for line in (doc or '').splitlines():
        if line.strip():
            return line.strip()
    return ''

##############################################################################
# the report

def _explainProblem(suite, res):
    """(what was checked, what went wrong, hint) for a failed test."""
    what = res.get('doc') or readableName(res.get('name', ''))
    msg = res.get('message', '')
    hint = ''
    pkg = packageInText(msg) if 'No module named' in msg else None
    if 'veusz.helpers' in msg or ('qtloops' in msg and 'import' in msg):
        hint = _('The compiled helpers of Veusz are missing or out of '
                 'date. Rebuild them (python setup.py build_ext --inplace, '
                 'or start Veusz once from the launcher) and run again.')
    elif pkg:
        hint = _('Package %s is not installed: %s') % (pkg, installHint(pkg))
    elif suite.isSelfTest and 'differed' in msg:
        what = _('Drawing %s') % res.get('name')
        hint = _('The drawing no longer matches the stored reference. '
                 'Either a change altered how this plot draws, or this '
                 'computer draws it slightly differently. The new drawing '
                 'is kept as tests/%s.temp.selftest to compare.') % (
                     res.get('name'))
    elif suite.isSelfTest and 'execute' in msg:
        what = _('Running script %s') % res.get('name')
        hint = _('The script stopped with an error before it could draw.')
    return what, msg, hint

def _skipGroups(run):
    """Group skipped tests by cause.

    Returns (packages, deliberate, other) where packages maps a package
    name to a list of suite titles, deliberate maps a note to suite
    titles and other is a list of (suite title, test, reason).
    """
    packages, deliberate, other = {}, {}, []
    for suite in run.suites:
        for res in suite.skips():
            reason = res.get('message', '')
            note = next((n for key, n in SKIP_NOTES if key in reason), None)
            pkg = None if note else packageInText(reason)
            if note:
                titles = deliberate.setdefault(note, [])
            elif pkg:
                titles = packages.setdefault(pkg, [])
            else:
                other.append((suite.title, readableName(res['name']), reason))
                continue
            titles.append(suite.title)
    return packages, deliberate, other

def _countTitles(titles):
    """['a', 'a', 'b'] -> '2 in a, 1 in b'."""
    counts = {}
    for t in titles:
        counts[t] = counts.get(t, 0) + 1
    return ', '.join(_('%i in %s') % (n, t) for t, n in counts.items())

def reportSections(run):
    """The report as a list of (heading, [paragraphs]); the first
    paragraph of the first section is the overall verdict.

    A paragraph is a string or a list of bullet strings.
    """
    finished = run.finished()
    npass = sum(s.count('pass') for s in finished)
    nprob = sum(len(s.problems()) for s in finished)
    nskip = sum(len(s.skips()) for s in finished)
    broken = [s for s in finished if s.status == 'broken']
    failed = [s for s in finished if s.status == 'failed']
    timedout = [s for s in finished if s.status == 'timedout']
    notrun = [s for s in run.suites if s.status in ('waiting', 'stopped')]

    sections = []
    if not finished:
        sections.append((_('Result'), [_('No tests have been run yet.')]))
        return sections

    if broken or failed or timedout:
        areas = len(broken) + len(failed) + len(timedout)
        verdict = _('Problems found in %i of %i areas.') % (
            areas, len(finished))
        detail = []
        if nprob:
            detail.append(_('%i checks failed, %i passed.') % (nprob, npass))
        if broken:
            detail.append(_('%i test files could not run at all.') %
                          len(broken))
        if timedout:
            detail.append(_('%i test files took too long and were '
                            'stopped.') % len(timedout))
        verdict += ' ' + ' '.join(detail)
    else:
        verdict = _('All good: %i checks passed in %i areas.') % (
            npass, len(finished))
    if nskip:
        verdict += ' ' + _('%i checks were skipped (see below).') % nskip
    if notrun:
        verdict += ' ' + _('%i areas were not run.') % len(notrun)
    sections.append((_('Result'), [verdict]))

    for suite in broken:
        err = suite.loaderror or {}
        msg = err.get('message', '')
        paras = [_('This test file could not run, so nothing in this '
                   'area was checked.'), _('Error: %s') % msg]
        pkg = packageInText(msg) if 'No module named' in msg else None
        if 'veusz.helpers' in msg:
            paras.append(_(
                'The compiled helpers of Veusz are missing or out of '
                'date. Rebuild them (python setup.py build_ext --inplace, '
                'or start Veusz once from the launcher) and run again.'))
        elif pkg:
            paras.append(_('Package %s is not installed: %s') % (
                pkg, installHint(pkg)))
        sections.append((_('Could not run: %s') % suite.title, paras))

    for suite in timedout:
        done = len(suite.results)
        paras = [_(
            'This test file was still running after %s, so it '
            'was stopped. %i checks had finished by then; the rest of '
            'this area was not checked.') % (
                _durationText(suite.timeLimit()), done)]
        if suite.problems():
            paras.append(_('%i of the finished checks failed.') %
                         len(suite.problems()))
        last = lastLine('\n'.join(suite.output[-30:]))
        if last:
            paras.append(_('Last output: %s') % last)
        sections.append((_('Timed out: %s') % suite.title, paras))

    for suite in failed:
        probs = suite.problems()
        total = len(probs) + suite.count('pass')
        paras = [_('%i of %i checks failed.') % (len(probs), total)]
        if suite.about:
            paras.append(_('This area covers: %s') % suite.about)
        bullets = []
        for res in probs:
            what, msg, hint = _explainProblem(suite, res)
            text = '%s: %s' % (what, msg) if msg else what
            if hint:
                text += ('' if text[-1:] in '.!?' else '.') + ' ' + hint
            bullets.append(text)
        paras.append(bullets)
        sections.append((_('Failed: %s') % suite.title, paras))

    packages, deliberate, other = _skipGroups(run)
    if packages or deliberate or other:
        paras = []
        bullets = []
        for pkg in sorted(packages):
            install, what = PACKAGES.get(pkg, (installHint(pkg), ''))
            text = _('%s is not installed') % pkg
            if what:
                text += ' ' + _('(needed for %s)') % what
            text += '. ' + _('Skipped: %s.') % _countTitles(packages[pkg])
            text += ' ' + _('To install: %s') % install
            bullets.append(text)
        for note, titles in deliberate.items():
            bullets.append('%s (%s)' % (note, _countTitles(titles)))
        for title, test, reason in other:
            bullets.append('%s, %s: %s' % (title, test, reason))
        paras.append(_('Skipped checks are not failures: the feature was '
                       'not tested on this computer.'))
        paras.append(bullets)
        sections.append((_('Skipped checks'), paras))

    # optional packages, whether or not something was skipped
    have, lack = [], []
    for name in sorted(PACKAGES):
        (have if _importable(name) else lack).append(name)
    paras = [_('Installed in the Python running Veusz: %s.') % (
        ', '.join(have) or _('none'))]
    if lack:
        paras.append([
            _('%s: %s (%s)') % (n, PACKAGES[n][1], PACKAGES[n][0])
            for n in lack])
    sections.append((_('Optional packages'), paras))

    if run.suite(SELFTEST) in finished and run.suite(SELFTEST).known:
        sections.append((_('Notes'), [_(
            '%i plot comparisons are not checked on any computer (known '
            'differences between platforms, listed in runselftest.py). '
            'This is normal.') % run.suite(SELFTEST).known]))

    if notrun:
        sections.append((_('Not run'), [[s.title for s in notrun]]))

    return sections

def _importable(name):
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False

def reportText(run):
    """The report as plain text (to copy into a message)."""
    import textwrap
    out = []
    for i, (heading, paras) in enumerate(reportSections(run)):
        out.append(heading)
        out.append('=' * len(heading) if i == 0 else '-' * len(heading))
        for para in paras:
            if isinstance(para, list):
                for b in para:
                    out.append(textwrap.fill(
                        b, 78, initial_indent='  * ',
                        subsequent_indent='    '))
            else:
                out.append(textwrap.fill(para, 78))
        out.append('')

    out.append(_('Areas'))
    out.append('-----')
    for s in run.suites:
        out.append('  %s: %s' % (s.title, s.statusText()))
    return '\n'.join(out).rstrip() + '\n'

def reportHTML(run):
    """The report as HTML for the dialog."""
    from html import escape
    out = []
    for i, (heading, paras) in enumerate(reportSections(run)):
        if i == 0:
            ok = run.allPassed()
            colour = '#1a7f37' if ok else (
                '#b42318' if any(s.status in ('failed', 'broken', 'timedout')
                                 for s in run.suites) else '#555555')
            out.append('<p style="font-size:large; color:%s"><b>%s</b></p>'
                       % (colour, escape(paras[0])))
            continue
        out.append('<h3>%s</h3>' % escape(heading))
        for para in paras:
            if isinstance(para, list):
                out.append('<ul>%s</ul>' % ''.join(
                    '<li>%s</li>' % escape(b) for b in para))
            else:
                out.append('<p>%s</p>' % escape(para))
    return '\n'.join(out)

##############################################################################
# the menu entry

class RunTestSuitePlugin(ToolsPlugin):
    """Open the window which runs the local test suite."""

    menu = (LAB_MENU, _('Run test suite'))
    name = 'Lab run test suite'
    description_short = _('Run the local test suite and explain the result')
    description_full = _(
        'Run the tests that come with this copy of Veusz (from its '
        'source folder) and show which features pass, fail or were '
        'skipped, in plain language.')

    # handlePlugin in dialogs/plugin.py calls openWindow instead of
    # applying this as an operation on the document
    opens_window = True

    def openWindow(self, mainwindow):
        from ..dialogs.labtestsuite import TestSuiteDialog
        dialog = TestSuiteDialog(mainwindow)
        mainwindow.showDialog(dialog)
        return dialog

    def apply(self, commandinterface, fieldresults):
        raise ToolsPluginException(
            _('Open the test suite from the Tools > Lab menu.'))

# the tests are only in a source checkout, not in an installed copy
if testDirectory() is not None:
    toolspluginregistry.append(RunTestSuitePlugin)
