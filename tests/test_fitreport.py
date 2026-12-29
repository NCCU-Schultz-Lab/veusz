#!/usr/bin/env python3
"""Tests for the fit report: parameter standard errors, goodness of
fit, residual and confidence band datasets, and the report panel.

The reference problems in tests/data/nist/ are from the NIST
Statistical Reference Datasets (nonlinear regression), which give
certified parameter values and standard deviations.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_fitreport.py
"""

import csv
import io
import math
import json
import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz.utils import fitstats
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.widgets import fit as fitmod

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

DATADIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'data', 'nist')

try:
    import iminuit
except ImportError:
    iminuit = None

def readNIST(name):
    """Read a NIST StRD nonlinear regression file.

    Returns dict with x, y, start1, start2, certified values and
    standard deviations, and residual statistics."""

    with open(os.path.join(DATADIR, name + '.dat')) as f:
        lines = f.read().splitlines()

    out = {'start1': [], 'start2': [], 'values': [], 'errors': []}
    for line in lines:
        p = line.split()
        if len(p) == 6 and p[0].startswith('b') and p[1] == '=':
            for key, v in zip(('start1', 'start2', 'values', 'errors'), p[2:]):
                out[key].append(float(v))
        elif line.startswith('Residual Sum of Squares:'):
            out['ssres'] = float(p[-1])
        elif line.startswith('Residual Standard Deviation:'):
            out['residsd'] = float(p[-1])
        elif line.startswith('Degrees of Freedom:'):
            out['dof'] = int(p[-1])

    # data follow the last line starting with Data:
    start = max(i for i, l in enumerate(lines) if l.startswith('Data:'))
    data = N.array([
        [float(v) for v in l.split()] for l in lines[start+1:] if l.strip()])
    out['y'], out['x'] = data[:, 0], data[:, 1]
    return out

NISTMODELS = {
    'Misra1a': 'b1*(1-exp(-b2*x))',
    'DanWood': 'b1*x**b2',
    'Thurber': '(b1 + b2*x + b3*x**2 + b4*x**3) / '
               '(1 + b5*x + b6*x**2 + b7*x**3)',
}

class UseFitter:
    """Context manager choosing Minuit or the built-in fitter."""

    def __init__(self, useminuit):
        self.useminuit = useminuit

    def __enter__(self):
        self.saved = fitmod.minuit
        if not self.useminuit:
            fitmod.minuit = None

    def __exit__(self, *args):
        fitmod.minuit = self.saved

class Quiet:
    """Hide the fitters' console output."""

    def __enter__(self):
        self.saved = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = io.StringIO()

    def __exit__(self, *args):
        sys.stdout, sys.stderr = self.saved

def makeFit(x, y, function, values, yerr=None, **settings):
    """Make a document with a fit widget. Returns (doc, interface, widget)."""
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.SetData('x', x)
    ci.SetData('y', y, symerr=yerr)
    ci.To(ci.Add('page', name='page1'))
    ci.To(ci.Add('graph', name='graph1'))
    ci.Add('xy', name='xy1')
    ci.Add('fit', name='fit1', function=function, values=values, **settings)
    widget = doc.resolveWidgetPath(None, '/page1/graph1/fit1')
    return doc, ci, widget

def doFit(ci):
    with Quiet():
        ci.Action('fit', '/page1/graph1/fit1')

def relerr(a, b):
    return abs(a-b) / abs(b)

class StatsFunctionsTest(unittest.TestCase):
    """Numerical helpers."""

    def test_t_quantiles(self):
        # values from standard tables
        for p, dof, expected in (
                (0.975, 1, 12.7062047362),
                (0.975, 4, 2.7764451052),
                (0.975, 12, 2.1788128297),
                (0.95, 30, 1.6972608866),
                (0.995, 7, 3.4994832974),
                (0.975, 1000, 1.9623390808),
        ):
            self.assertAlmostEqual(
                fitstats.studentTQuantile(p, dof), expected, places=7)

    def test_t_quantiles_scipy(self):
        try:
            from scipy import stats
        except ImportError:
            self.skipTest('scipy not installed')
        for dof in (1, 2, 3, 5, 10, 37, 200, 5000):
            for p in (0.5, 0.75, 0.9, 0.975, 0.995, 0.99995):
                self.assertAlmostEqual(
                    fitstats.studentTQuantile(p, dof),
                    stats.t.ppf(p, dof), delta=1e-9*max(1, stats.t.ppf(p, dof)))

    def test_critical_value(self):
        v, dist = fitstats.criticalValue(95., 10, False)
        self.assertEqual(dist, 'normal')
        self.assertAlmostEqual(v, 1.959963985, places=8)
        v, dist = fitstats.criticalValue(95., 10, True)
        self.assertEqual(dist, 't')
        self.assertAlmostEqual(v, 2.2281388520, places=8)

    def test_fixed_parameter(self):
        """A parameter held fixed has no error and is not counted."""
        x = N.linspace(0, 5, 12)
        y = 2 + 3*x + N.sin(7*x)*0.1
        func = lambda p, xv: p[0] + p[1]*xv
        res = fitstats.fitStatistics(
            func, ['a', 'b'], [2., 3.], x, y, N.ones(12), fixed=['a'])
        self.assertEqual(res['dof'], 11)
        self.assertEqual(res['fixed'], ['a'])
        self.assertEqual(res['errors'][0], 0.)
        resid = y - (2+3*x)
        self.assertAlmostEqual(
            res['errors'][1],
            math.sqrt((resid**2).sum()/11 / (x**2).sum()), places=10)
        text = fitstats.formatReport(res)
        self.assertIn('(fixed)', text)
        self.assertNotIn('Correlation matrix', text)
        rows = fitstats.reportTable(res)
        self.assertEqual([r for r in rows if r and r[0] == 'a'][0][2], 'fixed')

class NISTTest(unittest.TestCase):
    """Certified values of NIST reference problems."""

    def check(self, name, start, useminuit, valtol=5e-6, errtol=5e-6):
        ref = readNIST(name)
        nparam = len(ref['values'])
        names = ['b%i' % (i+1) for i in range(nparam)]
        with UseFitter(useminuit):
            doc, ci, widget = makeFit(
                ref['x'], ref['y'], NISTMODELS[name],
                dict(zip(names, ref[start])))
            doFit(ci)

        res = widget.getFitResult()
        self.assertEqual(res['names'], names)
        self.assertEqual(res['npoints'], len(ref['x']))
        self.assertEqual(res['dof'], ref['dof'])
        self.assertTrue(res['scaled'])
        for n, v, e, rv, re in zip(
                names, res['values'], res['errors'],
                ref['values'], ref['errors']):
            self.assertLess(relerr(v, rv), valtol, '%s value' % n)
            self.assertLess(relerr(e, re), errtol, '%s error' % n)
            # values written back to the widget
            self.assertEqual(widget.settings.values[n], v)
        self.assertLess(relerr(res['ssres'], ref['ssres']), 1e-7)
        self.assertLess(relerr(res['residsd'], ref['residsd']), 1e-7)

    def test_misra1a_lm(self):
        self.check('Misra1a', 'start1', False)
        self.check('Misra1a', 'start2', False)

    def test_danwood_lm(self):
        self.check('DanWood', 'start1', False)
        self.check('DanWood', 'start2', False)

    def test_thurber_lm(self):
        self.check('Thurber', 'start1', False)
        self.check('Thurber', 'start2', False)

    @unittest.skipIf(iminuit is None, 'iminuit not installed')
    def test_misra1a_minuit(self):
        self.check('Misra1a', 'start1', True)
        self.check('Misra1a', 'start2', True)

    @unittest.skipIf(iminuit is None, 'iminuit not installed')
    def test_danwood_minuit(self):
        self.check('DanWood', 'start1', True)
        self.check('DanWood', 'start2', True)

    @unittest.skipIf(iminuit is None, 'iminuit not installed')
    def test_thurber_minuit(self):
        self.check('Thurber', 'start2', True)

class StraightLineTest(unittest.TestCase):
    """Compare against the textbook formulas for a straight line."""

    def setUp(self):
        rng = N.random.RandomState(42)
        self.x = N.linspace(0, 10, 25)
        self.sigma = 0.3 + 0.05*self.x
        self.y = 1.5 + 0.7*self.x + rng.normal(size=25)*self.sigma

    def linefit(self, w):
        """Weighted straight line fit: values and covariance."""
        A = N.vstack([N.ones_like(self.x), self.x]).T
        cov = N.linalg.inv(A.T @ (A * w[:, None]))
        return cov @ (A.T @ (w*self.y)), cov

    def test_unweighted(self):
        for useminuit in (False, True):
            if useminuit and iminuit is None:
                continue
            with UseFitter(useminuit):
                doc, ci, widget = makeFit(
                    self.x, self.y, 'a + b*x', {'a': 0., 'b': 1.})
                doFit(ci)
            res = widget.getFitResult()

            vals, cov = self.linefit(N.ones(25))
            resid = self.y - (vals[0] + vals[1]*self.x)
            ssres = (resid**2).sum()
            cov = cov * ssres/23
            sstot = ((self.y-self.y.mean())**2).sum()

            N.testing.assert_allclose(res['values'], vals, rtol=1e-7)
            N.testing.assert_allclose(
                res['errors'], N.sqrt(N.diag(cov)), rtol=1e-6)
            N.testing.assert_allclose(res['covariance'], cov, rtol=1e-6)
            self.assertAlmostEqual(res['rsquared'], 1-ssres/sstot, places=9)
            self.assertAlmostEqual(
                res['adjrsquared'], 1-(ssres/23)/(sstot/24), places=9)
            self.assertAlmostEqual(res['residsd'], math.sqrt(ssres/23))
            self.assertEqual(res['critdist'], 't')
            self.assertEqual(res['weighting'], 'equal')

            # the assumed size of the errors must not matter
            with UseFitter(useminuit):
                doc2, ci2, widget2 = makeFit(
                    self.x, self.y, 'a + b*x', {'a': 0., 'b': 1.},
                    defErr=123.)
                doFit(ci2)
            res2 = widget2.getFitResult()
            N.testing.assert_allclose(res2['values'], vals, rtol=1e-7)
            N.testing.assert_allclose(
                res2['errors'], res['errors'], rtol=1e-6)

    def test_error_bars(self):
        """With error bars, the errors are not scaled."""
        for useminuit in (False, True):
            if useminuit and iminuit is None:
                continue
            with UseFitter(useminuit):
                doc, ci, widget = makeFit(
                    self.x, self.y, 'a + b*x', {'a': 0., 'b': 1.},
                    yerr=self.sigma)
                doFit(ci)
            res = widget.getFitResult()

            w = 1/self.sigma**2
            vals, cov = self.linefit(w)
            resid = self.y - (vals[0] + vals[1]*self.x)
            chi2 = (w*resid**2).sum()

            self.assertFalse(res['scaled'])
            N.testing.assert_allclose(res['values'], vals, rtol=1e-6)
            N.testing.assert_allclose(res['covariance'], cov, rtol=1e-5)
            self.assertAlmostEqual(res['chi2'], chi2, places=6)
            self.assertAlmostEqual(res['redchi2'], chi2/23, places=6)
            self.assertAlmostEqual(widget.settings.chi2, chi2, places=6)
            self.assertEqual(res['critdist'], 'normal')
            self.assertEqual(res['weighting'], 'errors')

            # weighted R-squared
            ymean = (w*self.y).sum()/w.sum()
            r2 = 1 - chi2/(w*(self.y-ymean)**2).sum()
            self.assertAlmostEqual(res['rsquared'], r2, places=8)

    def test_relative_weights(self):
        with UseFitter(False):
            doc, ci, widget = makeFit(
                self.x, self.y, 'a + b*x', {'a': 0., 'b': 1.},
                defErrType='relative')
            doFit(ci)
        res = widget.getFitResult()
        w = 1/self.y**2
        vals, cov = self.linefit(w)
        resid = self.y - (vals[0] + vals[1]*self.x)
        cov = cov * (w*resid**2).sum()/23
        N.testing.assert_allclose(res['values'], vals, rtol=1e-6)
        N.testing.assert_allclose(res['covariance'], cov, rtol=1e-5)
        self.assertEqual(res['weighting'], 'relative')

class OutputTest(unittest.TestCase):
    """Datasets, label, report text and saving."""

    def setUp(self):
        ref = readNIST('Misra1a')
        self.ref = ref
        with UseFitter(False):
            self.doc, self.ci, self.widget = makeFit(
                ref['x'], ref['y'], NISTMODELS['Misra1a'],
                {'b1': 250., 'b2': 0.0005})
            doFit(self.ci)

    def model(self, x):
        b1, b2 = self.ref['values']
        return b1*(1-N.exp(-b2*x))

    def test_residuals(self):
        resid = self.doc.data['fit1_resid'].data
        self.assertEqual(len(resid), len(self.ref['x']))
        N.testing.assert_allclose(
            resid, self.ref['y']-self.model(self.ref['x']), atol=1e-6)

    def test_band(self):
        d = self.doc.data
        bandx = d['fit1_bandx'].data
        self.assertEqual(len(bandx), self.widget.settings.steps)
        self.assertAlmostEqual(bandx[0], self.ref['x'].min())
        self.assertAlmostEqual(bandx[-1], self.ref['x'].max())
        N.testing.assert_allclose(
            d['fit1_band'].data, self.model(bandx), rtol=1e-6)

        # delta method with analytic derivatives
        b1, b2 = self.ref['values']
        res = self.widget.getFitResult()
        cov = N.array(res['covariance'])
        g = N.array([1-N.exp(-b2*bandx), b1*bandx*N.exp(-b2*bandx)])
        se = N.sqrt(N.einsum('ix,ij,jx->x', g, cov, g))
        tcrit = 2.1788128297  # 97.5% point of t with 12 dof
        self.assertAlmostEqual(res['critvalue'], tcrit, places=7)
        N.testing.assert_allclose(d['fit1_band'].serr, tcrit*se, rtol=1e-5)
        N.testing.assert_allclose(
            d['fit1_lo'].data, self.model(bandx)-tcrit*se, rtol=1e-6)
        N.testing.assert_allclose(
            d['fit1_hi'].data, self.model(bandx)+tcrit*se, rtol=1e-6)

    def test_confidence_level(self):
        """Band widens with the confidence level and updates on re-fit."""
        w95 = self.doc.data['fit1_band'].serr.copy()
        self.ci.Set('/page1/graph1/fit1/confLevel', 99.)
        doFit(self.ci)
        w99 = self.doc.data['fit1_band'].serr
        tratio = 3.0545395894 / 2.1788128297
        N.testing.assert_allclose(w99/w95, tratio, rtol=1e-6)
        self.assertEqual(self.widget.getFitResult()['conflevel'], 99.)

    def test_refit_updates_and_undo(self):
        old = self.doc.data['fit1_resid'].data.copy()
        y = self.ref['y'] + 1.
        self.ci.SetData('y', y)
        doFit(self.ci)
        new = self.doc.data['fit1_resid'].data
        self.assertEqual(len(new), len(old))
        self.assertFalse(N.allclose(new, old))

        # one undo step takes back the whole fit
        self.doc.undoOperation()
        N.testing.assert_allclose(self.doc.data['fit1_resid'].data, old)

    def test_prefix_and_disable(self):
        self.ci.Set('/page1/graph1/fit1/outPrefix', 'ads')
        doFit(self.ci)
        for suffix in ('resid', 'bandx', 'band', 'lo', 'hi'):
            self.assertIn('ads_'+suffix, self.doc.data)

        with UseFitter(False):
            doc, ci, widget = makeFit(
                self.ref['x'], self.ref['y'], NISTMODELS['Misra1a'],
                {'b1': 250., 'b2': 0.0005}, outDatasets=False)
            doFit(ci)
        # only the statistics, kept for the report
        self.assertEqual(sorted(doc.data), ['fit1_fitstats', 'x', 'y'])
        self.assertNotIn('datasets', widget.getFitResult())

    def test_no_overwrite(self):
        """A dataset the fit did not make is not overwritten."""
        doc, ci, widget = makeFit(
            self.ref['x'], self.ref['y'], NISTMODELS['Misra1a'],
            {'b1': 250., 'b2': 0.0005})
        ci.SetData('fit1_lo', [42., 43.])
        with UseFitter(False), Quiet():
            doFit(ci)
        self.assertEqual(list(doc.data['fit1_lo'].data), [42., 43.])
        res = widget.getFitResult()
        self.assertEqual(res['datasets']['lo'], 'fit1_lo_2')
        self.assertEqual(len(doc.data['fit1_lo_2'].data), 50)

        # fitting again reuses the fit's own datasets
        with UseFitter(False), Quiet():
            doFit(ci)
        self.assertNotIn('fit1_lo_3', doc.data)
        self.assertEqual(list(doc.data['fit1_lo'].data), [42., 43.])

    def test_saved_text_portable(self):
        """The saved document uses no setting unknown to standard
        Veusz, and the report still loads from it."""
        with UseFitter(False):
            doFit(self.ci)
        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'fit.vsz')
            self.ci.Save(fname)
            with open(fname, encoding='utf-8') as f:
                text = f.read()
        self.assertNotIn('fitResult', text)
        self.assertIn("SetDataText('fit1_fitstats'", text)

    def test_old_document_setting(self):
        """Statistics stored by earlier versions are still read, and
        are not saved again."""
        with UseFitter(False):
            doFit(self.ci)
        result = self.widget.getFitResult()
        self.doc.applyOperation(
            document.OperationDatasetDelete('fit1_fitstats'))
        self.assertIsNone(self.widget.getFitResult())
        self.ci.Set('/page1/graph1/fit1/fitResult', json.dumps(result))
        self.assertEqual(self.widget.getFitResult(), result)
        self.assertNotIn(
            'fitResult', self.widget.settings.saveText(False))

    def test_fit_range(self):
        """Residuals cover all points even if only a range is fitted."""
        with UseFitter(False):
            doc, ci, widget = makeFit(
                self.ref['x'], self.ref['y'], NISTMODELS['Misra1a'],
                {'b1': 250., 'b2': 0.0005}, fitMin=150., fitMax=600.)
            doFit(ci)
        res = widget.getFitResult()
        self.assertEqual(res['npoints'], 9)
        self.assertEqual(len(doc.data['fit1_resid'].data), 14)
        self.assertAlmostEqual(doc.data['fit1_bandx'].data[0], 190.8)
        self.assertAlmostEqual(doc.data['fit1_bandx'].data[-1], 593.1)

    def test_report_text(self):
        text = self.widget.getFitReport()
        self.assertIn('/page1/graph1/fit1', text)
        self.assertIn('y = b1*(1-exp(-b2*x))', text)
        self.assertIn('Levenberg-Marquardt', text)
        self.assertIn('238.94213', text)   # b1
        self.assertIn('2.707', text)       # its standard error
        self.assertIn('R-squared', text)
        self.assertIn('Adjusted R-squared', text)
        self.assertIn('Residual standard deviation', text)
        self.assertIn('Correlation matrix', text)
        self.assertIn('scaled by the square root of reduced', text)
        self.assertIn('fit1_resid', text)
        self.assertIn('95%', text)

    def test_report_table(self):
        rows = fitstats.reportTable(self.widget.getFitResult())
        byname = {}
        for r in rows:
            if r:
                byname.setdefault(r[0], r)
        self.assertLess(
            relerr(float(byname['b1'][1]), self.ref['values'][0]), 1e-6)
        self.assertLess(
            relerr(float(byname['b2'][2]), self.ref['errors'][1]), 1e-5)
        self.assertEqual(byname['Number of points'][1], '14')
        self.assertIn('R-squared', byname)
        # round trip through the csv module
        f = io.StringIO()
        csv.writer(f).writerows(rows)
        self.assertEqual(
            [r for r in csv.reader(io.StringIO(f.getvalue()))], rows)

    def test_label_formats(self):
        self.ci.To('/page1/graph1')
        self.ci.Add('label', name='label1')
        self.ci.Set('fit1/outLabel', 'label1')
        doFit(self.ci)
        text = self.ci.Get('label1/label')
        self.assertIn('b1 = 238.9', text)
        self.assertNotIn(r'\pm', text)
        self.assertIn(r'\chi^{2}_{\nu}', text)

        self.ci.Set('fit1/outLabelFormat', 'values-errors')
        doFit(self.ci)
        text = self.ci.Get('label1/label')
        self.assertIn(r'b1 = 238.9 \pm 2.707', text)
        self.assertIn('R^{2} = 0.99', text)
        # no error bars, so chi-squared would be arbitrary
        self.assertNotIn(r'\chi', text)

        self.ci.Set('fit1/outLabelFormat', 'report')
        doFit(self.ci)
        text = self.ci.Get('label1/label')
        self.assertIn('Adjusted R^{2}', text)
        self.assertIn('N = 14', text)

    def test_saved_in_document(self):
        """Errors survive saving and loading the document."""
        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'fit.vsz')
            self.ci.Save(fname)
            doc2 = document.Document()
            document.loadDocument(doc2, fname)
        widget2 = doc2.resolveWidgetPath(None, '/page1/graph1/fit1')
        self.assertEqual(
            widget2.getFitResult(), self.widget.getFitResult())
        self.assertEqual(widget2.getFitReport(), self.widget.getFitReport())
        N.testing.assert_allclose(
            doc2.data["fit1_lo"].data, self.doc.data["fit1_lo"].data,
            rtol=1e-6)

    def test_no_result(self):
        doc, ci, widget = makeFit(
            self.ref['x'], self.ref['y'], 'a+b*x', {'a': 0., 'b': 1.})
        self.assertIsNone(widget.getFitResult())
        self.assertEqual(widget.getFitReport(), '')
        ci.Set('/page1/graph1/fit1/fitResult', 'not json')
        self.assertIsNone(widget.getFitResult())

    def test_fit_variable_y(self):
        """Fitting x as a function of y."""
        rng = N.random.RandomState(1)
        yv = N.linspace(1, 5, 20)
        xv = 2 + 3*yv + rng.normal(size=20)*0.1
        with UseFitter(False):
            doc, ci, widget = makeFit(
                xv, yv, 'a + b*y', {'a': 0., 'b': 1.}, variable='y')
            doFit(ci)
        res = widget.getFitResult()
        self.assertEqual(res['depvar'], 'x')
        self.assertAlmostEqual(res['values'][1], 3, delta=0.1)
        N.testing.assert_allclose(
            doc.data['fit1_resid'].data,
            xv - (res['values'][0] + res['values'][1]*yv), atol=1e-8)

    def test_no_degrees_of_freedom(self):
        """Two points and two parameters: no errors, but no crash."""
        with UseFitter(False):
            doc, ci, widget = makeFit(
                N.array([1., 2.]), N.array([1., 3.]),
                'a + b*x', {'a': 0., 'b': 1.})
            doFit(ci)
        res = widget.getFitResult()
        self.assertEqual(res['dof'], 0)
        self.assertIn('n/a', widget.getFitReport())

class ConsoleOutputTest(unittest.TestCase):
    """Only the report is printed unless every step is asked for."""

    def output(self, verbose, useminuit):
        from veusz import setting
        ref = readNIST('Misra1a')
        saved = setting.settingdb['fit_verbose']
        setting.settingdb['fit_verbose'] = verbose
        out = io.StringIO()
        try:
            with UseFitter(useminuit):
                doc, ci, widget = makeFit(
                    ref['x'], ref['y'], NISTMODELS['Misra1a'],
                    {'b1': 250., 'b2': 0.0005})
                savedout = sys.stdout, sys.stderr
                sys.stdout = sys.stderr = out
                try:
                    ci.Action('fit', '/page1/graph1/fit1')
                finally:
                    sys.stdout, sys.stderr = savedout
        finally:
            setting.settingdb['fit_verbose'] = saved
        return out.getvalue(), widget.getFitReport()

    def test_quiet_builtin(self):
        quiet, report = self.output(False, False)
        loud, report2 = self.output(True, False)
        self.assertIn(report.splitlines()[0], quiet)
        self.assertLess(len(quiet.splitlines()), len(loud.splitlines()))
        self.assertEqual(report, report2)

    @unittest.skipIf(fitmod.minuit is None, 'iminuit not installed')
    def test_quiet_minuit(self):
        quiet, report = self.output(False, True)
        self.assertNotIn('Fitting via Minuit', quiet)
        loud, report = self.output(True, True)
        self.assertIn('Fitting via Minuit', loud)

class ReportDockTest(unittest.TestCase):
    """The docked report panel."""

    def setUp(self):
        from veusz.windows.fitreport import FitReportDock
        ref = readNIST('Misra1a')
        self.ref = ref
        self.doc, self.ci, self.widget = makeFit(
            ref['x'], ref['y'], NISTMODELS['Misra1a'],
            {'b1': 250., 'b2': 0.0005})
        self.dock = FitReportDock(self.doc, None)
        self.dock.show()
        app.processEvents()

    def tearDown(self):
        self.dock.close()
        self.dock.deleteLater()

    def test_updates_on_fit(self):
        self.assertIn('No fit has been done', self.dock.reportText())
        self.assertFalse(self.dock.copybutton.isEnabled())
        with UseFitter(False):
            doFit(self.ci)
        self.assertEqual(self.dock.reportText(), self.widget.getFitReport())
        self.assertIn('238.94213', self.dock.reportText())
        self.assertTrue(self.dock.copybutton.isEnabled())

        # fit again with different data
        self.ci.SetData('y', self.ref['y']*2)
        with UseFitter(False):
            doFit(self.ci)
        self.assertIn('477.88426', self.dock.reportText())

        # undo goes back to the previous report
        self.doc.undoOperation()
        self.assertIn('238.94213', self.dock.reportText())

    def test_follows_latest_fit(self):
        self.ci.To('/page1/graph1')
        self.ci.Add('fit', name='line', function='a+b*x',
                    values={'a': 0., 'b': 1.})
        with UseFitter(False):
            doFit(self.ci)
            self.assertEqual(self.dock.path, '/page1/graph1/fit1')
            with Quiet():
                self.ci.Action('fit', '/page1/graph1/line')
        self.assertEqual(self.dock.path, '/page1/graph1/line')
        self.assertIn('y = a+b*x', self.dock.reportText())
        self.assertEqual(self.dock.fitcombo.count(), 2)
        self.assertEqual(
            self.dock.fitcombo.currentText(), '/page1/graph1/line')

        # choose the other one, as the tree selection does
        self.dock.selectedWidgets([self.widget], None)
        self.assertIn('b1*(1-exp(-b2*x))', self.dock.reportText())

    def test_no_autoshow(self):
        from veusz import setting
        self.dock.hide()
        self.dock.mainwin = object()   # as if docked in a window
        saved = setting.settingdb['fit_report_autoshow']
        setting.settingdb['fit_report_autoshow'] = False
        try:
            with UseFitter(False):
                doFit(self.ci)
        finally:
            setting.settingdb['fit_report_autoshow'] = saved
            self.dock.mainwin = None
        self.assertTrue(self.dock.isHidden())
        # but the report is up to date when opened
        self.dock.show()
        self.assertIn('238.94213', self.dock.reportText())

    def test_hidden_then_shown(self):
        self.dock.hide()
        self.ci.Set('/page1/graph1/fit1/fitResult', '')
        self.dock.show()
        app.processEvents()
        self.assertIn('No fit has been done', self.dock.reportText())

    def test_no_fits(self):
        self.ci.Remove('/page1/graph1/fit1')
        self.assertIn('no fits', self.dock.reportText())
        self.assertFalse(self.dock.fitcombo.isEnabled())

    def test_copy_and_save(self):
        with UseFitter(False):
            doFit(self.ci)
        self.dock.slotCopy()
        clipboard = qt.QApplication.clipboard()
        if clipboard is not None and clipboard.text():
            self.assertEqual(clipboard.text(), self.dock.reportText())

        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'report.csv')
            self.assertTrue(self.dock.saveCSV(fname))
            with open(fname, newline='', encoding='utf-8') as f:
                rows = list(csv.reader(f))
        self.assertEqual(rows[0], ['Fit', '/page1/graph1/fit1'])
        params = [r for r in rows if r and r[0] == 'b1'][0]
        self.assertLess(relerr(float(params[1]), self.ref['values'][0]), 1e-6)
        self.assertLess(relerr(float(params[2]), self.ref['errors'][0]), 1e-6)

if __name__ == '__main__':
    unittest.main()
