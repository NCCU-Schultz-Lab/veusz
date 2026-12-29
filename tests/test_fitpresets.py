#!/usr/bin/env python3
"""Tests for the fit preset library and parameter bounds.

Every preset is fitted to a synthetic noisy curve starting from its
automatic starting values, with each of the fitters Veusz can use.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_fitpresets.py
"""

import contextlib
import io
import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz.document import loader
from veusz import setting
from veusz import utils
from veusz.utils import fitbounds, fitpresets
from veusz.widgets import fit as fitmod
from veusz.widgets import fitcontrols
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

try:
    import scipy  # noqa: F401
    havescipy = True
except ImportError:
    havescipy = False

haveminuit = fitmod.minuit is not None

# name -> (x values, true parameters, relative tolerance on parameters)
def _cases():
    lin = N.linspace
    return {
        'Linear': (lin(0, 10, 60), {'a': 1.5, 'b': -0.7}, 0.05),
        'Polynomial (order 2)': (
            lin(-3, 3, 80), {'c0': 1., 'c1': -2., 'c2': 0.5}, 0.05),
        'Polynomial (order 3)': (
            lin(-3, 3, 80), {'c0': 1., 'c1': -2., 'c2': 0.5, 'c3': 0.3},
            0.05),
        'Polynomial (order 4)': (
            lin(-3, 3, 80),
            {'c0': 1., 'c1': -2., 'c2': 0.5, 'c3': 0.3, 'c4': -0.1}, 0.05),
        'Polynomial (order 5)': (
            lin(-3, 3, 80),
            {'c0': 1., 'c1': -2., 'c2': 0.5, 'c3': 0.3, 'c4': -0.1,
             'c5': 0.05}, 0.08),
        'Gaussian': (
            lin(400, 500, 200),
            {'y0': 0.2, 'A': 3., 'xc': 455., 'w': 12.}, 0.03),
        'Lorentzian': (
            lin(400, 500, 200),
            {'y0': 0.2, 'A': 3., 'xc': 455., 'w': 8.}, 0.05),
        'Pseudo-Voigt': (
            lin(400, 500, 300),
            {'y0': 0.2, 'A': 3., 'xc': 455., 'w': 10., 'eta': 0.4}, 0.15),
        'Voigt': (
            lin(400, 500, 300),
            {'y0': 0.2, 'A': 40., 'xc': 455., 'sigma': 4., 'gamma': 3.},
            0.15),
        'Exponential decay': (
            lin(0, 10, 100), {'y0': 0.5, 'A': 4., 'tau': 1.8}, 0.05),
        'Double exponential decay': (
            lin(0, 30, 300),
            {'y0': 0.5, 'A1': 4., 'tau1': 0.8, 'A2': 2., 'tau2': 7.}, 0.15),
        'Exponential rise to maximum': (
            lin(0, 10, 100), {'y0': 0.3, 'A': 5., 'tau': 2.}, 0.05),
        'Boltzmann sigmoid': (
            lin(20, 90, 100),
            {'A1': 0.1, 'A2': 1.9, 'x0': 58., 'dx': 3.5}, 0.05),
        'Hill': (
            N.logspace(-1.5, 2, 60), {'Vmax': 10., 'K': 3., 'n': 2.2}, 0.05),
        'Michaelis-Menten': (
            lin(0.2, 50, 60), {'Vmax': 12., 'Km': 4.}, 0.05),
        'Power law': (lin(0.5, 20, 60), {'A': 2.5, 'b': 1.6}, 0.05),
        'Arrhenius': (
            lin(280, 360, 30), {'lnA': 25., 'Ea': 55000.}, 0.05),
    }

CASES = _cases()

def evalPreset(function, values, x):
    """Evaluate a preset expression with numpy."""
    env = {k: v for k, v in N.__dict__.items() if not k.startswith('_')}
    env['voigt_profile'] = fitmod.voigtProfile
    env.update(values)
    env['x'] = x
    return eval(function, env) + x*0.

def synthetic(name, noise=0.01, seed=1):
    """Noisy data for a preset: x, y and the absolute noise level."""
    x, true, tol = CASES[name]
    preset = fitpresets.getPreset(name)
    y = evalPreset(preset.function, true, x)
    sigma = noise*N.ptp(y)
    rng = N.random.RandomState(seed)
    return x, y + rng.normal(0, sigma, size=len(x)), sigma

class Fitters:
    """Context manager to choose the fitter used by the fit widget.

    which is 'minuit', 'scipy' (L-M, scipy for bounds) or 'plain' (L-M,
    transformed parameters for bounds).
    """

    def __init__(self, which):
        self.which = which

    def __enter__(self):
        self.minuit = fitmod.minuit
        self.scipyopt = sys.modules.get('scipy.optimize', False)
        if self.which != 'minuit':
            fitmod.minuit = None
        if self.which == 'plain':
            # None in sys.modules makes the import fail
            sys.modules['scipy.optimize'] = None
        return self

    def __exit__(self, *args):
        fitmod.minuit = self.minuit
        if self.scipyopt is False:
            sys.modules.pop('scipy.optimize', None)
        else:
            sys.modules['scipy.optimize'] = self.scipyopt

def fitterNames():
    names = ['plain']
    if havescipy:
        names.append('scipy')
    if haveminuit:
        names.append('minuit')
    return names

def quiet():
    """Hide the iteration log the fitters print."""
    return contextlib.redirect_stdout(io.StringIO())

class DocTest(unittest.TestCase):
    """Base class giving a document with a graph and a fit widget."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = document.CommandInterface(self.doc)
        self.ci.To(self.ci.Add('page'))
        self.ci.To(self.ci.Add('graph'))
        self.ci.Add('fit', name='fit1')
        self.fit = self.doc.resolveWidgetPath(None, '/page1/graph1/fit1')
        # keep the user's real preferences out of the tests
        self.savedpresets = setting.settingdb.get(
            fitpresets.USER_PRESETS_KEY)
        setting.settingdb.database.pop(fitpresets.USER_PRESETS_KEY, None)

    def tearDown(self):
        setting.settingdb.database.pop(fitpresets.USER_PRESETS_KEY, None)
        if self.savedpresets is not None:
            setting.settingdb[fitpresets.USER_PRESETS_KEY] = self.savedpresets

    def setData(self, x, y, err=None):
        self.ci.SetData('x', x)
        if err is None:
            self.ci.SetData('y', y)
        else:
            self.ci.SetData('y', y, symerr=N.zeros(len(y))+err)

    def preset(self, name):
        self.ci.Set('fit1/preset', name)
        self.ci.Action('applyPreset', 'fit1')

    def runFit(self):
        with quiet():
            self.ci.Action('fit', 'fit1')
        return self.ci.Get('fit1/values')

class PresetTableTest(unittest.TestCase):
    """The table itself."""

    def testNamesAndParameters(self):
        names = fitpresets.builtinNames()
        self.assertEqual(len(names), len(set(names)))
        for want in (
                'Linear', 'Polynomial (order 2)', 'Polynomial (order 5)',
                'Gaussian', 'Lorentzian', 'Pseudo-Voigt', 'Voigt',
                'Sum of Gaussians', 'Sum of Lorentzians',
                'Exponential decay', 'Double exponential decay',
                'Exponential rise to maximum', 'Boltzmann sigmoid', 'Hill',
                'Michaelis-Menten', 'Power law', 'Arrhenius'):
            self.assertIn(want, names)

        for preset in fitpresets.BUILTIN:
            function, values, bounds = preset.build()
            # the expression compiles and uses every parameter
            code = compile(function, '<preset>', 'eval')
            for name in values:
                self.assertIn(name, code.co_names, preset.name)
            # parameters do not hide the variable or numpy functions
            self.assertNotIn('x', values)
            self.assertNotIn('y', values)
            for name in ('exp', 'log'):
                self.assertNotIn(name, values)
            # bounds refer to parameters, and start values lie inside
            for name, b in bounds.items():
                self.assertIn(name, values)
                self.assertGreater(values[name], b.get('min', -N.inf))
                self.assertLess(values[name], b.get('max', N.inf))

    def testEveryPresetHasACase(self):
        for name in fitpresets.builtinNames():
            if not name.startswith('Sum of'):
                self.assertIn(name, CASES)

    def testFunctionOfY(self):
        preset = fitpresets.getPreset('Gaussian')
        function = preset.build(variable='y')[0]
        self.assertIn('(y-xc)', function)
        self.assertNotIn('x-', function)
        # exp is not touched by the substitution
        self.assertIn('exp(', function)

    def testGuessesAreClose(self):
        """Starting values from clean data land near the truth."""
        for name in ('Gaussian', 'Lorentzian', 'Exponential decay',
                     'Exponential rise to maximum', 'Michaelis-Menten',
                     'Power law', 'Arrhenius', 'Linear',
                     'Polynomial (order 3)', 'Boltzmann sigmoid'):
            x, true, tol = CASES[name]
            preset = fitpresets.getPreset(name)
            y = evalPreset(preset.function, true, x)
            values = preset.build(x, y)[1]
            for k, v in true.items():
                self.assertAlmostEqual(
                    values[k], v, delta=0.15*abs(v)+1e-6,
                    msg='%s: %s' % (name, k))

    def testGuessSurvivesBadData(self):
        """No exceptions from empty, tiny, constant or non-finite data."""
        datasets = [
            ([], []),
            ([1.], [2.]),
            ([1., 2.], [3., 3.]),
            (N.arange(10.), N.zeros(10)),
            (N.arange(10.), N.full(10, N.nan)),
            (N.zeros(10), N.arange(10.)),
            (N.arange(10.)-5, -N.arange(10.)),
        ]
        for preset in fitpresets.BUILTIN:
            for x, y in datasets:
                function, values, bounds = preset.build(
                    N.array(x), N.array(y), npeaks=3)
                for k, v in values.items():
                    self.assertTrue(
                        N.isfinite(v), '%s: %s' % (preset.name, k))

    def testNegativePeak(self):
        x = N.linspace(0, 10, 200)
        y = 5. - 2.*N.exp(-4*N.log(2)*((x-6.)/1.5)**2)
        values = fitpresets.getPreset('Gaussian').build(x, y)[1]
        self.assertAlmostEqual(values['A'], -2., delta=0.1)
        self.assertAlmostEqual(values['xc'], 6., delta=0.1)
        self.assertAlmostEqual(values['w'], 1.5, delta=0.2)
        self.assertAlmostEqual(values['y0'], 5., delta=0.1)

    def testMultiPeakGuess(self):
        x = N.linspace(0, 100, 500)
        y = 1. + sum(
            A*N.exp(-4*N.log(2)*((x-xc)/w)**2)
            for A, xc, w in ((5., 20., 4.), (3., 48., 6.), (4., 80., 5.)))
        function, values, bounds = fitpresets.getPreset(
            'Sum of Gaussians').build(x, y, npeaks=3)
        self.assertEqual(len(values), 10)
        self.assertEqual(function.count('exp('), 3)
        for i, (A, xc, w) in enumerate(
                ((5., 20., 4.), (3., 48., 6.), (4., 80., 5.)), 1):
            self.assertAlmostEqual(values['A%i' % i], A, delta=0.3)
            self.assertAlmostEqual(values['xc%i' % i], xc, delta=0.5)
            self.assertAlmostEqual(values['w%i' % i], w, delta=0.6)
            self.assertEqual(bounds['w%i' % i], {'min': 0.})

        # asking for more peaks than there are still gives a full set
        function, values, bounds = fitpresets.getPreset(
            'Sum of Lorentzians').build(x, y, npeaks=5)
        self.assertEqual(len(values), 16)
        self.assertTrue(all(N.isfinite(v) for v in values.values()))

class PresetFitTest(DocTest):
    """Done-when: each preset fits a synthetic test curve from its
    automatic starting values."""

    def checkPreset(self, name, fitter):
        x, true, tol = CASES[name]
        x, y, sigma = synthetic(name)
        self.setData(x, y, err=sigma)
        self.preset(name)
        self.assertEqual(self.ci.Get('fit1/preset'), name)
        self.assertEqual(
            sorted(self.ci.Get('fit1/values')), sorted(true))
        with Fitters(fitter):
            values = self.runFit()
        label = '%s with %s fitter' % (name, fitter)
        for k, v in true.items():
            self.assertAlmostEqual(
                values[k], v, delta=tol*abs(v), msg='%s: %s' % (label, k))
        # a good fit of data with known noise
        redchi2 = self.ci.Get('fit1/redchi2')
        self.assertLess(redchi2, 2., label)
        self.assertGreater(redchi2, 0.4, label)

    def testAllPresets(self):
        for fitter in fitterNames():
            for name in CASES:
                if name == 'Voigt' and not havescipy:
                    continue
                with self.subTest(preset=name, fitter=fitter):
                    self.checkPreset(name, fitter)

    def testMultiPeakFit(self):
        peaks = ((5., 20., 4.), (3., 48., 6.), (4., 80., 5.))
        x = N.linspace(0, 100, 400)
        for kind, shape in (
                ('Sum of Gaussians',
                 lambda u: N.exp(-4*N.log(2)*u**2)),
                ('Sum of Lorentzians', lambda u: 1/(1+4*u**2))):
            y = 1. + sum(A*shape((x-xc)/w) for A, xc, w in peaks)
            y = y + N.random.RandomState(3).normal(0, 0.03, size=len(x))
            for fitter in fitterNames():
                with self.subTest(preset=kind, fitter=fitter):
                    self.setData(x, y, err=0.03)
                    self.ci.Set('fit1/presetPeaks', 3)
                    self.preset(kind)
                    with Fitters(fitter):
                        values = self.runFit()
                    for i, (A, xc, w) in enumerate(peaks, 1):
                        self.assertAlmostEqual(
                            values['A%i' % i], A, delta=0.15)
                        self.assertAlmostEqual(
                            values['xc%i' % i], xc, delta=0.2)
                        self.assertAlmostEqual(
                            values['w%i' % i], w, delta=0.4)
                    self.assertLess(self.ci.Get('fit1/redchi2'), 2.)

    def testFitRangeUsedForGuess(self):
        """Starting values come from the range that will be fitted."""
        x = N.linspace(0, 100, 500)
        y = ( 5.*N.exp(-4*N.log(2)*((x-20.)/4.)**2) +
              2.*N.exp(-4*N.log(2)*((x-70.)/6.)**2) )
        self.setData(x, y)
        self.ci.Set('fit1/fitMin', 50.)
        self.preset('Gaussian')
        values = self.ci.Get('fit1/values')
        self.assertAlmostEqual(values['xc'], 70., delta=0.5)
        self.assertAlmostEqual(values['A'], 2., delta=0.1)

    def testPresetWithoutData(self):
        """With no data the preset still fills in its defaults."""
        self.ci.Set('fit1/xData', 'nothere')
        self.preset('Pseudo-Voigt')
        self.assertEqual(
            sorted(self.ci.Get('fit1/values')),
            ['A', 'eta', 'w', 'xc', 'y0'])
        self.assertEqual(
            self.ci.Get('fit1/bounds'),
            {'w': {'min': 0.}, 'eta': {'min': 0., 'max': 1.}})

    def testApplyIsOneUndoStep(self):
        x, y, sigma = synthetic('Gaussian')
        self.setData(x, y)
        before = (self.ci.Get('fit1/function'), self.ci.Get('fit1/values'),
                  self.ci.Get('fit1/bounds'))
        self.assertTrue(self.fit.applyPreset('Gaussian'))
        self.assertNotEqual(self.ci.Get('fit1/function'), before[0])
        self.doc.undoOperation()
        after = (self.ci.Get('fit1/function'), self.ci.Get('fit1/values'),
                 self.ci.Get('fit1/bounds'))
        self.assertEqual(before, after)
        self.assertEqual(self.ci.Get('fit1/preset'), '')

    def testUnknownPreset(self):
        before = self.ci.Get('fit1/function')
        self.assertFalse(self.fit.applyPreset('No such preset'))
        self.assertEqual(self.ci.Get('fit1/function'), before)

    def testSaveAndLoad(self):
        """Preset, bounds and peaks settings survive a save and reload."""
        x, y, sigma = synthetic('Pseudo-Voigt')
        self.setData(x, y)
        self.ci.Set('fit1/presetPeaks', 4)
        self.preset('Pseudo-Voigt')
        self.ci.Set('fit1/bounds', {
            'w': {'min': 0.5, 'max': 30.}, 'y0': {'fixed': True},
            'eta': {'min': 0., 'max': 1.}})
        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'fit.vsz')
            self.ci.Save(fname)
            doc2 = document.Document()
            ci2 = document.CommandInterface(doc2)
            loader.loadDocument(doc2, fname)
        for name in ('preset', 'presetPeaks', 'bounds', 'function',
                     'values'):
            path = '/page1/graph1/fit1/' + name
            self.assertEqual(ci2.Get(path), self.ci.Get(path), name)

class VoigtEverywhereTest(DocTest):
    """voigt_profile() works outside the fit widget too."""

    @unittest.skipIf(not havescipy, 'needs scipy')
    def testFunctionWidget(self):
        self.ci.Add('function', name='f1',
                    function='voigt_profile(x-1, 0.5, 0.3)')
        self.ci.SetDataExpression(
            'v', 'voigt_profile(linspace(-1, 1, 3), 0.5, 0.3)')
        v = self.doc.data['v'].data
        self.assertEqual(len(v), 3)
        self.assertAlmostEqual(v[0], v[2])
        self.assertGreater(v[1], v[0])

class BoundsTest(DocTest):
    """Done-when: a bounded parameter stays inside its bounds; a fixed
    one does not move."""

    def setUp(self):
        DocTest.setUp(self)
        x, y, sigma = synthetic('Gaussian')
        self.sigma = sigma
        self.setData(x, y, err=sigma)
        self.preset('Gaussian')

    def testBoundedStaysInside(self):
        # the true width is 12 and the true height 3: neither allowed
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                self.ci.Set('fit1/bounds', {
                    'w': {'min': 2., 'max': 9.}, 'A': {'max': 2.5},
                    'y0': {'min': 0.3}})
                with Fitters(fitter):
                    values = self.runFit()
                self.assertGreaterEqual(values['w'], 2.)
                self.assertLessEqual(values['w'], 9.)
                self.assertLessEqual(values['A'], 2.5)
                self.assertGreaterEqual(values['y0'], 0.3)
                # the fit ran: limits which matter are reached
                self.assertAlmostEqual(values['w'], 9., delta=0.05)
                self.assertAlmostEqual(values['xc'], 455., delta=0.5)
                self.assertEqual(self.ci.Get('fit1/dof'), 200-4)

    def testReportMarksParameterAtBound(self):
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                self.ci.Set('fit1/bounds', {'w': {'min': 2., 'max': 9.}})
                with Fitters(fitter):
                    values = self.runFit()
                res = self.fit.getFitResult()
                self.assertEqual(res.get('atbound'), ['w'])
                report = self.fit.getFitReport()
                self.assertIn('w *', report)
                self.assertIn('not meaningful', report)

    def testInactiveBoundsGiveFreeAnswer(self):
        """Wide limits do not change the answer."""
        with Fitters('plain'):
            free = self.runFit()
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                self.ci.Set('fit1/bounds', {
                    'w': {'min': 1., 'max': 100.}, 'A': {'min': 0.},
                    'xc': {'max': 600.}})
                with Fitters(fitter):
                    values = self.runFit()
                for k in free:
                    self.assertAlmostEqual(
                        values[k], free[k], delta=1e-3*abs(free[k])+1e-4,
                        msg=k)

    def testFixedDoesNotMove(self):
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                start = self.ci.Get('fit1/values')
                start['y0'] = 0.25
                start['w'] = 11.
                self.ci.Set('fit1/values', start)
                self.ci.Set('fit1/bounds', {
                    'y0': {'fixed': True},
                    # limits on a fixed parameter are ignored
                    'w': {'fixed': True, 'min': 0., 'max': 5.}})
                with Fitters(fitter):
                    values = self.runFit()
                self.assertEqual(values['y0'], 0.25)
                self.assertEqual(values['w'], 11.)
                # the others were fitted
                self.assertAlmostEqual(values['xc'], 455., delta=0.5)
                self.assertNotEqual(values['A'], start['A'])
                # fixed parameters do not use up degrees of freedom
                self.assertEqual(self.ci.Get('fit1/dof'), 200-2)

    def testReportShowsFixed(self):
        """Done-when: the fit report shows fixed parameters as fixed."""
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                self.ci.Set('fit1/bounds', {'y0': {'fixed': True}})
                with Fitters(fitter):
                    self.runFit()
                lines = [
                    l for l in self.fit.getFitReport().split('\n')
                    if l.strip().startswith('y0')]
                self.assertTrue(lines)
                self.assertIn('(fixed)', lines[0])
                self.assertEqual(self.fit.getFitResult()['dof'], 200-3)

    def testFixedWithBounds(self):
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                start = self.ci.Get('fit1/values')
                start['y0'] = 0.2
                self.ci.Set('fit1/values', start)
                self.ci.Set('fit1/bounds', {
                    'y0': {'fixed': True}, 'w': {'min': 0., 'max': 10.}})
                with Fitters(fitter):
                    values = self.runFit()
                self.assertEqual(values['y0'], 0.2)
                self.assertLessEqual(values['w'], 10.)
                self.assertAlmostEqual(values['w'], 10., delta=0.05)

    def testAllFixed(self):
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                start = self.ci.Get('fit1/values')
                self.ci.Set('fit1/bounds', {
                    k: {'fixed': True} for k in start})
                with Fitters(fitter):
                    values = self.runFit()
                self.assertEqual(values, start)
                self.assertEqual(self.ci.Get('fit1/dof'), 200)

    def testStartOutsideBounds(self):
        """A start value outside its limits is moved in, not rejected."""
        for fitter in fitterNames():
            with self.subTest(fitter=fitter):
                self.preset('Gaussian')
                start = self.ci.Get('fit1/values')
                start['w'] = 50.
                self.ci.Set('fit1/values', start)
                self.ci.Set('fit1/bounds', {'w': {'min': 1., 'max': 30.}})
                with Fitters(fitter):
                    values = self.runFit()
                self.assertAlmostEqual(values['w'], 12., delta=0.5)

    def testBadBoundsDoNotFit(self):
        start = self.ci.Get('fit1/values')
        self.ci.Set('fit1/bounds', {'w': {'min': 5., 'max': 1.}})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            values = self.runFit()
        self.assertEqual(values, start)
        self.assertIn('not below its maximum', err.getvalue())

    def testBoundsForOtherNamesIgnored(self):
        self.ci.Set('fit1/bounds', {'nosuch': {'min': 0., 'fixed': True}})
        with Fitters('plain'):
            values = self.runFit()
        self.assertAlmostEqual(values['w'], 12., delta=0.5)
        self.assertEqual(self.ci.Get('fit1/dof'), 200-4)

    def testNoBoundsUsesStandardFitter(self):
        """Without bounds the original fitter is called, unchanged."""
        self.ci.Set('fit1/bounds', {})
        called = []
        orig = utils.fitLM
        def spy(*args, **kwargs):
            called.append(True)
            return orig(*args, **kwargs)
        utils.fitLM = spy
        try:
            with Fitters('plain'):
                self.runFit()
        finally:
            utils.fitLM = orig
        self.assertEqual(called, [True])

class ConstrainedFitterTest(unittest.TestCase):
    """fitConstrained on its own."""

    def setUp(self):
        self.x = N.linspace(0, 10, 50)
        self.y = 2. + 3.*self.x
        self.err = N.ones(50)
        self.func = lambda p, x: p[0] + p[1]*x

    def fit(self, start, lower, upper, fixed, usescipy):
        with quiet():
            return fitbounds.fitConstrained(
                self.func, N.array(start), N.array(lower), N.array(upper),
                N.array(fixed), self.x, self.y, self.err, usescipy=usescipy)

    def testBothWays(self):
        inf = N.inf
        for usescipy in (False, True) if havescipy else (False,):
            with self.subTest(usescipy=usescipy):
                # free within wide limits
                p, chi2, dof = self.fit(
                    [0., 1.], [-10., 0.], [10., inf], [False, False],
                    usescipy)
                self.assertAlmostEqual(p[0], 2., places=3)
                self.assertAlmostEqual(p[1], 3., places=3)
                self.assertEqual(dof, 48)
                self.assertAlmostEqual(chi2, 0., places=4)

                # the slope cannot reach 3
                p, chi2, dof = self.fit(
                    [0., 1.], [-inf, -inf], [inf, 2.5], [False, False],
                    usescipy)
                self.assertLessEqual(p[1], 2.5)
                self.assertAlmostEqual(p[1], 2.5, places=3)
                self.assertGreater(chi2, 1.)

                # lower limit only, with the intercept fixed
                p, chi2, dof = self.fit(
                    [1., 5.], [-inf, 3.5], [inf, inf], [True, False],
                    usescipy)
                self.assertEqual(p[0], 1.)
                self.assertGreaterEqual(p[1], 3.5)
                self.assertAlmostEqual(p[1], 3.5, places=3)
                self.assertEqual(dof, 49)

    def testCleanConstraints(self):
        names = ['a', 'b', 'c']
        lower, upper, fixed = fitbounds.cleanConstraints(
            names, {'a': 1., 'b': 2., 'c': 3.},
            {'a': {'min': 0.}, 'c': {'fixed': True, 'max': 9.},
             'zz': {'min': 1.}})
        self.assertEqual(lower.tolist(), [0., -N.inf, -N.inf])
        self.assertEqual(upper.tolist(), [N.inf, N.inf, 9.])
        self.assertEqual(fixed.tolist(), [False, False, True])
        with self.assertRaises(ValueError):
            fitbounds.cleanConstraints(
                names, {}, {'a': {'min': 1., 'max': 1.}})

    def testTransforms(self):
        for lo, hi in ((0., 1.), (-3., N.inf), (-N.inf, 4.),
                       (-N.inf, N.inf)):
            for p in (0.2, 0.9, 3.5, -2.5):
                if lo < p < hi:
                    u = fitbounds._toInternal(p, lo, hi)
                    self.assertAlmostEqual(
                        fitbounds._toExternal(u, lo, hi), p, places=10)
            for u in (-50., -1., 0., 0.3, 7.):
                p = fitbounds._toExternal(u, lo, hi)
                self.assertGreaterEqual(p, lo)
                self.assertLessEqual(p, hi)

class BoundsSettingTest(unittest.TestCase):
    """The bounds setting type."""

    def setUp(self):
        self.setn = fitcontrols.FitBounds('bounds', {})

    def testNormalize(self):
        self.setn.val = {
            'a': {'min': 1, 'max': None, 'fixed': False}, 'b': {},
            'c': {'fixed': True}}
        self.assertEqual(
            self.setn.val, {'a': {'min': 1.}, 'c': {'fixed': True}})
        self.assertIsInstance(self.setn.val['a']['min'], float)
        for bad in ([], {'a': 1.}, {'a': {'min': 'x'}}, {1: {'min': 0.}},
                    {'a': {'minimum': 0.}}, {'a': {'min': N.inf}},
                    {'a': {'max': float('nan')}}):
            with self.assertRaises(utils.InvalidType):
                self.setn.val = bad

    def testText(self):
        val = {'w': {'min': 0., 'max': 2.5}, 'y0': {'fixed': True},
               'A': {'max': -1., 'fixed': True}}
        self.setn.val = val
        text = self.setn.toUIText()
        self.assertEqual(
            text, 'A: max=-1 fixed\nw: min=0 max=2.5\ny0: fixed')
        self.assertEqual(self.setn.fromUIText(text), val)
        self.assertEqual(
            self.setn.fromUIText('a: min=1, max=2\n\n'),
            {'a': {'min': 1., 'max': 2.}})
        for bad in ('a', 'a: lo=1', 'a: min=x', ': min=1'):
            with self.assertRaises(utils.InvalidType):
                self.setn.fromUIText(bad)

    def testCopy(self):
        self.setn.val = {'a': {'min': 1.}}
        copy = self.setn.copy()
        self.assertIsInstance(copy, fitcontrols.FitBounds)
        self.assertEqual(copy.val, self.setn.val)

class ControlsTest(DocTest):
    """The controls shown in the properties panel."""

    def bounds(self):
        return self.fit.settings.get('bounds')

    def makeBoundsControl(self):
        cntrl = self.bounds().makeControl(None)
        self.changes = []
        cntrl.sigSettingChanged.connect(
            lambda c, setn, val: self.changes.append(val))
        return cntrl

    def testBoundsTable(self):
        self.ci.Set('fit1/values', {'A': 1., 'w': 2., 'y0': 0.})
        self.ci.Set('fit1/bounds', {'w': {'min': 0.}, 'y0': {'fixed': True}})
        cntrl = self.makeBoundsControl()
        self.assertEqual(cntrl.rowCount(), 3)
        self.assertEqual(
            [cntrl.verticalHeaderItem(i).text() for i in range(3)],
            ['A', 'w', 'y0'])
        self.assertEqual(cntrl.item(1, cntrl.COL_MIN).text(), '0')
        self.assertEqual(cntrl.item(1, cntrl.COL_MAX).text(), '')
        self.assertEqual(
            cntrl.item(2, cntrl.COL_FIXED).checkState(),
            qt.Qt.CheckState.Checked)
        self.assertEqual(self.changes, [])

        # type a maximum
        cntrl.item(1, cntrl.COL_MAX).setText('5.5')
        self.assertEqual(self.changes[-1], {
            'w': {'min': 0., 'max': 5.5}, 'y0': {'fixed': True}})

        # tick and untick fixed
        cntrl.item(0, cntrl.COL_FIXED).setCheckState(
            qt.Qt.CheckState.Checked)
        self.assertEqual(self.changes[-1]['A'], {'fixed': True})
        cntrl.item(2, cntrl.COL_FIXED).setCheckState(
            qt.Qt.CheckState.Unchecked)
        self.assertNotIn('y0', self.changes[-1])

        # bad numbers and min >= max are not passed on
        n = len(self.changes)
        cntrl.item(0, cntrl.COL_MIN).setText('abc')
        self.assertEqual(len(self.changes), n)
        cntrl.item(0, cntrl.COL_MIN).setText('')
        self.assertEqual(len(self.changes), n+1)
        cntrl.item(1, cntrl.COL_MAX).setText('-3')
        self.assertEqual(len(self.changes), n+1)

    def testBoundsTableFollowsParameters(self):
        self.ci.Set('fit1/values', {'a': 1., 'b': 2.})
        cntrl = self.makeBoundsControl()
        self.assertEqual(cntrl.rowCount(), 2)
        self.ci.Set('fit1/values', {'a': 1., 'b': 2., 'c': 3.})
        self.assertEqual(cntrl.rowCount(), 3)
        self.ci.Set('fit1/bounds', {'c': {'max': 4.}})
        self.assertEqual(cntrl.item(2, cntrl.COL_MAX).text(), '4')
        self.assertEqual(self.changes, [])

    def testPresetMenu(self):
        x, y, sigma = synthetic('Lorentzian')
        self.setData(x, y)
        setn = self.fit.settings.get('preset')
        cntrl = setn.makeControl(None)
        for name in fitpresets.builtinNames():
            self.assertGreaterEqual(cntrl.findData(name), 0, name)
        self.assertEqual(cntrl.currentData(), '')

        # choosing an entry applies the preset to the widget
        idx = cntrl.findData('Lorentzian')
        cntrl.setCurrentIndex(idx)
        cntrl.slotActivated(idx)
        self.assertEqual(self.ci.Get('fit1/preset'), 'Lorentzian')
        self.assertIn('xc', self.ci.Get('fit1/values'))
        self.assertAlmostEqual(
            self.ci.Get('fit1/values')['xc'], 455., delta=1.)
        self.assertEqual(cntrl.currentData(), 'Lorentzian')

        # the menu follows the setting
        self.ci.Set('fit1/preset', 'Hill')
        self.assertEqual(cntrl.currentData(), 'Hill')
        self.ci.Set('fit1/preset', 'From another computer')
        self.assertEqual(cntrl.currentData(), '')

    def testFitWidgetSettingsOrder(self):
        names = [setn.name for setn in self.fit.settings.getSettingList()]
        self.assertLess(names.index('preset'), names.index('function'))
        self.assertEqual(
            names.index('bounds'), names.index('values')+1)

class UserPresetTest(DocTest):
    """Saving the current function as a named preset."""

    def testSaveApplyRemove(self):
        self.assertEqual(fitpresets.userNames(), [])
        self.ci.Set('fit1/function', 'a*sin(k*x) + c')
        self.ci.Set('fit1/values', {'a': 2., 'k': 0.5, 'c': 1.})
        self.ci.Set('fit1/bounds', {
            'k': {'min': 0.}, 'gone': {'max': 1.}})
        s = self.fit.settings
        fitpresets.saveUserPreset(
            ' My sine ', s.function, s.values, s.bounds)
        self.assertEqual(fitpresets.userNames(), ['My sine'])

        # a second fit widget picks it up
        self.ci.Add('fit', name='fit2')
        self.ci.Set('fit2/preset', 'My sine')
        self.ci.Action('applyPreset', 'fit2')
        self.assertEqual(self.ci.Get('fit2/function'), 'a*sin(k*x) + c')
        self.assertEqual(
            self.ci.Get('fit2/values'), {'a': 2., 'k': 0.5, 'c': 1.})
        # bounds for parameters which no longer exist are not kept
        self.assertEqual(self.ci.Get('fit2/bounds'), {'k': {'min': 0.}})

        # it shows in the menu, with the remove command
        cntrl = s.get('preset').makeControl(None)
        self.assertGreaterEqual(cntrl.findData('My sine'), 0)
        self.assertGreaterEqual(cntrl.findData(cntrl.REMOVE), 0)

        self.assertTrue(fitpresets.removeUserPreset('My sine'))
        self.assertFalse(fitpresets.removeUserPreset('My sine'))
        self.assertIsNone(fitpresets.getPreset('My sine'))
        cntrl.fillItems()
        self.assertLess(cntrl.findData('My sine'), 0)
        self.assertLess(cntrl.findData(cntrl.REMOVE), 0)

    def testNames(self):
        with self.assertRaises(ValueError):
            fitpresets.saveUserPreset('Gaussian', 'a*x', {'a': 1.})
        with self.assertRaises(ValueError):
            fitpresets.saveUserPreset('  ', 'a*x', {'a': 1.})
        self.assertEqual(fitpresets.userNames(), [])

    def testBadPreferencesIgnored(self):
        setting.settingdb[fitpresets.USER_PRESETS_KEY] = {
            'ok': {'function': 'a*x', 'values': {'a': 1}},
            'bad1': 'text', 'bad2': {'function': 3, 'values': {}},
            'bad3': {'function': 'a', 'values': {'a': 'x'}}}
        self.assertEqual(fitpresets.userNames(), ['ok'])
        setting.settingdb[fitpresets.USER_PRESETS_KEY] = 'nonsense'
        self.assertEqual(fitpresets.userNames(), [])

if __name__ == '__main__':
    unittest.main()
