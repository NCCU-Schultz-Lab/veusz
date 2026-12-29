#!/usr/bin/env python3
"""Tests for the lab baseline and peak plugins (veusz/plugins/labpeaks.py).

The test spectrum is invented: Gaussian peaks of known position, width
and area on a sloping baseline.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labpeaks.py
"""

import math
import os
import subprocess
import sys
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import plugins
from veusz.plugins import labdeps, labpeaks
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

REPODIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAVE_SCIPY = labdeps.available('scipy')
needs_scipy = unittest.skipUnless(HAVE_SCIPY, 'needs scipy')

# known peaks: (position, FWHM, area)
PEAKS = [(820.3, 30., 900.), (1250.7, 45., 2500.), (1602.4, 24., 600.)]
# peak-free ranges, for anchoring the polynomial baseline
ANCHORS = '400:650, 980:1080, 1420:1500, 1750:2000'

def gauss(x, pos, fwhm, area):
    sigma = fwhm / labpeaks.GAUSS_FWHM
    return area/(sigma*math.sqrt(2*math.pi)) * N.exp(
        -0.5*((x-pos)/sigma)**2)

def height(fwhm, area):
    return area / (fwhm/labpeaks.GAUSS_FWHM * math.sqrt(2*math.pi))

def spectrum(step=1., slope=True):
    """Return x, y, baseline of the test spectrum."""
    x = N.arange(400., 2000.+step/2, step)
    base = 5. + 0.004*(x-400.) if slope else N.zeros(len(x))
    y = base.copy()
    for pos, fwhm, area in PEAKS:
        y += gauss(x, pos, fwhm, area)
    return x, y, base

class RoutineTest(unittest.TestCase):
    """The numerical routines, without Veusz."""

    def testParseRegions(self):
        self.assertEqual(
            labpeaks.parseRegions('400:650, 1800 : 2000'),
            [(400., 650.), (1800., 2000.)])
        self.assertEqual(
            labpeaks.parseRegions('1e3 to 2e3; -5..-1  7:3'),
            [(1000., 2000.), (-5., -1.), (3., 7.)])
        self.assertEqual(labpeaks.parseRegions('  '), [])
        for bad in '400', '400-650', 'a:b', '1:2 x':
            with self.assertRaises(ValueError):
                labpeaks.parseRegions(bad)

    def testSortedFinite(self):
        x = N.array([3., 1., N.nan, 2., 5.])
        y = N.array([30., 10., 0., N.inf, 50.])
        xs, ys, idx = labpeaks.sortedFinite(x, y)
        N.testing.assert_array_equal(xs, [1., 3., 5.])
        N.testing.assert_array_equal(ys, [10., 30., 50.])
        N.testing.assert_array_equal(idx, [1, 0, 4])

    def testPolynomial(self):
        x, y, base = spectrum()
        got = labpeaks.baselinePolynomial(
            x, y, 1, labpeaks.parseRegions(ANCHORS))
        N.testing.assert_allclose(got, base, atol=1e-3)
        # a cubic baseline is recovered by a cubic fit
        cubic = 1e-8*(x-1000.)**3 + 2.
        got = labpeaks.baselinePolynomial(x, cubic, 3)
        N.testing.assert_allclose(got, cubic, atol=1e-8)
        with self.assertRaises(ValueError):
            labpeaks.baselinePolynomial(x, y, 2, [(400., 401.)])

    def testRubberBand(self):
        x, y, base = spectrum()
        got = labpeaks.baselineRubberBand(x, y)
        # a straight baseline is the hull of the curve (peak tails
        # lift the ends very slightly)
        N.testing.assert_allclose(got, base, atol=1e-3)
        self.assertTrue(N.all(got <= y + 1e-12))
        # convex background
        y2 = y - base + 1e-5*(x-1200.)**2
        got = labpeaks.baselineRubberBand(x, y2)
        self.assertTrue(N.all(got <= y2 + 1e-9))
        self.assertLess(N.abs(got - 1e-5*(x-1200.)**2).max(), 0.5)

    @needs_scipy
    def testALS(self):
        x, y, base = spectrum()
        got = labpeaks.baselineALS(y, smooth=1e7, asym=0.001)
        self.assertLess(N.abs(got-base).max(), 0.02*(y-base).max())
        with self.assertRaises(ValueError):
            labpeaks.baselineALS(y, smooth=-1)
        with self.assertRaises(ValueError):
            labpeaks.baselineALS(y, asym=1.5)

    @needs_scipy
    def testALSMatchesDense(self):
        """One weighted step equals the dense normal equations."""
        y = N.array([1., 2., 5., 2., 1., 1.5, 1.])
        n = len(y)
        D = N.diff(N.eye(n), 2, axis=0)
        z = N.linalg.solve(N.eye(n) + 10.*D.T@D, y)
        got = labpeaks.baselineALS(y, smooth=10., asym=0.5, maxiter=1)
        N.testing.assert_allclose(got, z, rtol=1e-10)

    @needs_scipy
    def testFindPeaks(self):
        x, y, base = spectrum()
        px, py, idx = labpeaks.findPeaks(x, y-base, prominence=1.)
        self.assertEqual(len(px), 3)
        for (pos, fwhm, area), gx, gy in zip(PEAKS, px, py):
            self.assertAlmostEqual(gx, pos, delta=0.01*fwhm)
            self.assertAlmostEqual(gy, height(fwhm, area),
                                   delta=0.01*height(fwhm, area))
        # limits in units of x
        px, py, idx = labpeaks.findPeaks(
            x, y-base, prominence=1., distance=380.)
        self.assertEqual(len(px), 2)
        px, py, idx = labpeaks.findPeaks(
            x, y-base, height=30.)
        self.assertEqual(len(px), 1)
        # without refining, peaks sit on data points
        px, py, idx = labpeaks.findPeaks(
            x, y-base, prominence=1., refine=False)
        N.testing.assert_array_equal(px, x[idx])

    def testMeasureKnownPeaks(self):
        """The milestone target: positions, FWHMs and areas of known
        peaks on a sloped baseline come back within 1%."""
        x, y, base = spectrum()
        corr = y - labpeaks.baselinePolynomial(
            x, y, 1, labpeaks.parseRegions(ANCHORS))
        rough = [p[0]+4. for p in PEAKS]  # approximate positions
        res = labpeaks.measurePeaks(x, corr, rough)
        self.assertEqual(len(res['position']), 3)
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(
                res['position'][i], pos, delta=0.01*fwhm)
            self.assertAlmostEqual(res['position'][i]/pos, 1., delta=0.01)
            self.assertAlmostEqual(res['fwhm'][i]/fwhm, 1., delta=0.01)
            self.assertAlmostEqual(res['area'][i]/area, 1., delta=0.01)
            self.assertAlmostEqual(
                res['height'][i]/height(fwhm, area), 1., delta=0.01)

    def testMeasureCoarseAndUneven(self):
        """Still within 1% at 4 units a point and on uneven x."""
        x, y, base = spectrum(step=4., slope=False)
        res = labpeaks.measurePeaks(x, y, [p[0] for p in PEAKS])
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(res['fwhm'][i]/fwhm, 1., delta=0.01)
            self.assertAlmostEqual(res['area'][i]/area, 1., delta=0.01)

        rng = N.random.RandomState(1)
        x = N.sort(rng.uniform(400., 2000., 1600))
        y = sum(gauss(x, *p) for p in PEAKS)
        res = labpeaks.measurePeaks(x, y, [p[0] for p in PEAKS])
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(
                res['position'][i], pos, delta=0.02*fwhm)
            self.assertAlmostEqual(res['fwhm'][i]/fwhm, 1., delta=0.01)
            self.assertAlmostEqual(res['area'][i]/area, 1., delta=0.01)

    def testAreaModes(self):
        x, y, base = spectrum(slope=False)
        pk = [p[0] for p in PEAKS]
        # between half-maximum points: erf(sqrt(ln 2)) of a Gaussian
        frac = math.erf(math.sqrt(math.log(2.)))
        res = labpeaks.measurePeaks(
            x, y, pk, areamode=labpeaks.AREA_HALFMAX)
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(
                res['area'][i]/(frac*area), 1., delta=0.01)
            self.assertAlmostEqual(res['left'][i], pos-fwhm/2, delta=0.2)
            self.assertAlmostEqual(res['right'][i], pos+fwhm/2, delta=0.2)
        # user ranges: the range holding each peak; none gives nan
        res = labpeaks.measurePeaks(
            x, y, pk, areamode=labpeaks.AREA_LIMITS,
            limits=[(1100., 1400.), (700., 950.)])
        self.assertAlmostEqual(res['area'][0]/PEAKS[0][2], 1., delta=0.01)
        self.assertAlmostEqual(res['area'][1]/PEAKS[1][2], 1., delta=0.01)
        self.assertTrue(N.isnan(res['area'][2]))
        self.assertEqual(res['left'][1], 1100.)

    def testOverlappingPeaks(self):
        """Limits stop at the valley, so the areas add up to the
        whole."""
        x = N.arange(0., 200.01, 0.5)
        y = gauss(x, 80., 20., 100.) + gauss(x, 115., 20., 100.)
        res = labpeaks.measurePeaks(x, y, [80., 115.], nfwhm=5.)
        self.assertEqual(len(res['position']), 2)
        self.assertAlmostEqual(res['right'][0], res['left'][1])
        self.assertAlmostEqual(res['area'].sum(), 200., delta=1.)
        # two guesses on one peak count once
        res = labpeaks.measurePeaks(x, y, [78., 80., 82.])
        self.assertEqual(len(res['position']), 1)

    @needs_scipy
    def testNoisyPeaks(self):
        """With noise, the top of each peak is fitted over several
        points, so positions and heights hold up."""
        x, y, base = spectrum()
        rng = N.random.RandomState(7)
        y = y - base + rng.normal(0., 0.25, len(x))
        px, py, idx = labpeaks.findPeaks(x, y, prominence=5.)
        self.assertEqual(len(px), 3)
        res = labpeaks.measurePeaks(x, y, px)
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(px[i], pos, delta=0.02*fwhm)
            self.assertAlmostEqual(
                res['position'][i], pos, delta=0.02*fwhm)
            self.assertAlmostEqual(
                res['height'][i]/height(fwhm, area), 1., delta=0.02)
            self.assertAlmostEqual(res['fwhm'][i]/fwhm, 1., delta=0.03)
            self.assertAlmostEqual(res['area'][i]/area, 1., delta=0.02)

    def testIntegrate(self):
        x = N.array([0., 1., 2., 3.])
        y = N.array([0., 2., 2., 0.])
        self.assertAlmostEqual(labpeaks.integrate(x, y, 0., 3.), 4.)
        self.assertAlmostEqual(labpeaks.integrate(x, y, 0.5, 1.5), 1.75)
        self.assertAlmostEqual(labpeaks.integrate(x, y, -5., 50.), 4.)
        self.assertEqual(labpeaks.integrate(x, y, 2., 1.), 0.)

    def testEmpty(self):
        x, y, base = spectrum()
        res = labpeaks.measurePeaks(x, y, [])
        self.assertEqual(len(res['area']), 0)
        self.assertEqual(len(labpeaks.formatTable(res)), 1)

class PluginTest(unittest.TestCase):
    """The plugins inside a document."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = document.CommandInterface(self.doc)
        x, y, base = spectrum()
        self.x, self.y, self.base = x, y, base
        self.ci.SetData('x', x)
        self.ci.SetData('y', y)

    def data(self, name):
        return self.doc.data[name].data

    def baseline(self, **args):
        fields = {
            'ds_x': 'x', 'ds_y': 'y', 'method': 'Polynomial',
            'order': 1, 'regions': ANCHORS,
            'ds_baseline': 'base', 'ds_corrected': 'corr'}
        fields.update(args)
        self.ci.DatasetPlugin('Lab baseline', fields)

    def testRegistered(self):
        for cls in (labpeaks.BaselinePlugin, labpeaks.FindPeaksPlugin,
                    labpeaks.PeakTablePlugin):
            self.assertIn(cls, plugins.datasetpluginregistry)
            self.assertEqual(cls.menu[0], labdeps.LAB_MENU)
            self.assertTrue(cls.name.startswith('Lab '))
        for cls in (labpeaks.ShowPeaksPlugin, labpeaks.FitPeaksPlugin):
            self.assertIn(cls, plugins.toolspluginregistry)
            self.assertEqual(cls.menu[0], labdeps.LAB_MENU)

    def testBaselinePolynomial(self):
        self.baseline()
        N.testing.assert_allclose(self.data('base'), self.base, atol=1e-3)
        N.testing.assert_allclose(
            self.data('corr'), self.y-self.base, atol=1e-3)

    def testBaselineOneOutput(self):
        self.baseline(ds_baseline='')
        self.assertIn('corr', self.doc.data)
        self.assertNotIn('base', self.doc.data)

    def testBaselineRubberBandDips(self):
        # transmittance-like: dips below a sloping line
        self.ci.SetData('t', 100. - (self.y - self.base) - 0.001*self.x)
        self.baseline(ds_y='t', method='Rubber band', dips=True)
        N.testing.assert_allclose(
            self.data('base'), 100. - 0.001*self.x, atol=1e-3)

    def testBaselineUnsortedWithGaps(self):
        """Outputs line up with the input rows; gaps stay gaps."""
        x, y = self.x[::-1].copy(), self.y[::-1].copy()
        y[10] = N.nan
        self.ci.SetData('x', x)
        self.ci.SetData('y', y, symerr=N.full(len(y), 0.1))
        self.baseline()
        base = self.data('base')
        self.assertEqual(len(base), len(x))
        self.assertTrue(N.isnan(base[10]))
        ok = N.isfinite(base)
        N.testing.assert_allclose(
            base[ok], self.base[::-1][ok], atol=1e-3)
        N.testing.assert_allclose(self.doc.data['corr'].serr, 0.1)

    def testBaselineErrors(self):
        # from a script errors are logged and the outputs left empty
        self.baseline(regions='400-650')
        self.assertEqual(len(self.data('base')), 0)
        self.baseline(method='Wavelets')
        self.assertEqual(len(self.data('base')), 0)

    @needs_scipy
    def testBaselineALS(self):
        self.baseline(method='Asymmetric least squares', smooth=1e7,
                      asym=0.001)
        self.assertLess(N.abs(self.data('base')-self.base).max(), 1.)

    def chain(self):
        """Baseline, find peaks, peak table."""
        self.baseline()
        self.ci.DatasetPlugin('Lab find peaks', {
            'ds_x': 'x', 'ds_y': 'corr',
            'ds_peakx': 'px', 'ds_peaky': 'py'})
        self.ci.DatasetPlugin('Lab peak table', {
            'ds_x': 'x', 'ds_y': 'corr', 'ds_peaks': 'px',
            'prefix': 'pk'})

    @needs_scipy
    def testChain(self):
        """Raw spectrum to peak table, within 1% of the known peaks."""
        self.chain()
        self.assertEqual(len(self.data('px')), 3)
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(
                self.data('pk_position')[i], pos, delta=0.01*fwhm)
            self.assertAlmostEqual(
                self.data('pk_fwhm')[i]/fwhm, 1., delta=0.01)
            self.assertAlmostEqual(
                self.data('pk_area')[i]/area, 1., delta=0.01)
            self.assertAlmostEqual(
                self.data('pk_height')[i]/height(fwhm, area), 1.,
                delta=0.01)
        table = self.data('pk_table')
        self.assertEqual(len(table), 4)
        self.assertEqual(table[0].split(),
                         ['Peak', 'Position', 'Height', 'FWHM', 'Area'])
        self.assertEqual(table[2].split()[:2], ['2', '1250.7'])
        self.assertEqual(list(self.data('pk_label')),
                         ['820.3', '1250.7', '1602.4'])

    @needs_scipy
    def testChainUpdatesLive(self):
        """Changing the source data updates the whole chain."""
        self.chain()
        x = self.x
        self.ci.SetData('y', self.base + gauss(x, 1300., 40., 500.))
        self.assertEqual(len(self.data('px')), 1)
        self.assertAlmostEqual(self.data('pk_position')[0], 1300., 1)
        self.assertAlmostEqual(self.data('pk_area')[0]/500., 1., delta=0.01)
        self.assertEqual(len(self.data('pk_table')), 2)

    @needs_scipy
    def testFindDips(self):
        self.ci.SetData('t', 100. - (self.y - self.base))
        self.ci.DatasetPlugin('Lab find peaks', {
            'ds_x': 'x', 'ds_y': 't', 'dips': True,
            'ds_peakx': 'px', 'ds_peaky': 'py'})
        self.assertEqual(len(self.data('px')), 3)
        self.assertAlmostEqual(
            self.data('py')[1], 100.-height(*PEAKS[1][1:]), delta=0.1)
        # depths and areas of dips are negative in the table
        self.ci.SetData('d', -(self.y - self.base))
        self.ci.DatasetPlugin('Lab peak table', {
            'ds_x': 'x', 'ds_y': 'd', 'ds_peaks': 'px', 'dips': True,
            'prefix': 'dip'})
        self.assertAlmostEqual(
            self.data('dip_area')[0]/-PEAKS[0][2], 1., delta=0.01)
        self.assertLess(self.data('dip_height')[0], 0.)

    def testTableWithoutScipy(self):
        """The peak table needs only numpy, given positions."""
        self.baseline()
        self.ci.SetData('guess', [820., 1250., 1600.])
        self.ci.DatasetPlugin('Lab peak table', {
            'ds_x': 'x', 'ds_y': 'corr', 'ds_peaks': 'guess',
            'areamode': 'halfmax', 'prefix': 'pk'})
        frac = math.erf(math.sqrt(math.log(2.)))
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(
                self.data('pk_area')[i]/(frac*area), 1., delta=0.01)

    def testSaveAndReload(self):
        """The plugins are saved in the document and run on reload."""
        import io
        self.baseline()
        self.ci.SetData('guess', [820., 1250., 1600.])
        self.ci.DatasetPlugin('Lab peak table', {
            'ds_x': 'x', 'ds_y': 'corr', 'ds_peaks': 'guess',
            'prefix': 'pk'})
        f = io.StringIO()
        self.doc.saveToFile(f)
        doc2 = document.Document()
        ci2 = document.CommandInterface(doc2)
        exec(f.getvalue(), {
            n: getattr(ci2, n) for n in ci2.safe_commands
            + ci2.unsafe_commands + ci2.import_commands})
        N.testing.assert_allclose(
            doc2.data['pk_area'].data, self.data('pk_area'))
        self.assertEqual(
            list(doc2.data['pk_table'].data), list(self.data('pk_table')))

class ToolsTest(unittest.TestCase):
    """Showing peaks on a graph and the hand-off to fitting."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = document.CommandInterface(self.doc)
        x, y, base = spectrum(slope=False)
        self.ci.SetData('x', x)
        self.ci.SetData('y', y)
        self.ci.SetData('guess', [p[0] for p in PEAKS])
        self.ci.DatasetPlugin('Lab peak table', {
            'ds_x': 'x', 'ds_y': 'y', 'ds_peaks': 'guess',
            'prefix': 'pk'})
        self.ci.To(self.ci.Add('page'))
        self.ci.To(self.ci.Add('graph', name='g'))
        self.ci.Add('xy', name='data', xData='x', yData='y',
                    marker='none')
        self.ci.To('/')

    def tool(self, name, fields):
        """Run a tools plugin as the plugin dialog does."""
        cls = [p for p in plugins.toolspluginregistry if p.name == name][0]
        plugin = cls()
        fields = dict(fields)
        for f in plugin.fields:
            fields.setdefault(f.name, f.default)
        self.doc.applyOperation(
            document.OperationToolsPlugin(plugin, fields))

    def testShowPeaks(self):
        self.tool('Lab show peaks', {
            'graph': '/page1/g', 'prefix': 'pk'})
        self.assertEqual(self.ci.Get('/page1/g/peaks/xData'), 'pk_position')
        self.assertEqual(self.ci.Get('/page1/g/peaks/labels'), 'pk_label')
        self.assertTrue(self.ci.Get('/page1/g/peaks/PlotLine/hide'))
        label = self.ci.Get('/page1/g/peaktable/label')
        self.assertIn("DATA('pk_table')", label)
        # the label text expands to the table rows
        from veusz.utils import textrender
        r = textrender.Renderer(
            qt.QPainter(), qt.QFont(), 0, 0, label, doc=self.doc)
        text = r._expandExpr(r.exprexpansion.search(label).group(1))
        self.assertEqual(
            text.split(r'\\'), list(self.doc.data['pk_table'].data))
        # running it again adds a second set, not an error
        self.tool('Lab show peaks', {
            'graph': '/page1/g', 'prefix': 'pk', 'table': False})
        self.assertIn('peaks2', self.ci.GetChildren('/page1/g'))
        self.assertNotIn('peaktable2', self.ci.GetChildren('/page1/g'))

    def testJoin(self):
        """JOIN() in label text joins rows with line breaks."""
        join = self.doc.evaluate.context['JOIN']
        self.assertEqual(join(['a', 'b', 3]), r'a\\b\\3')
        self.assertEqual(join([1.5, 2.], ', '), '1.5, 2.0')
        self.assertIsNotNone(self.doc.evaluate.compileCheckedExpression(
            "JOIN(DATA('pk_table'))"))

    def testShowPeaksErrors(self):
        with self.assertRaises(plugins.ToolsPluginException):
            self.tool('Lab show peaks', {
                'graph': '/page1/g', 'prefix': 'nothere'})
        with self.assertRaises(plugins.ToolsPluginException):
            self.tool('Lab show peaks', {
                'graph': '/page1', 'prefix': 'pk'})

    def testBuildFunction(self):
        f = labpeaks.FitPeaksPlugin.buildFunction
        self.assertEqual(
            f(1, 2, 2),
            'A1/(1+4*((x-c1)/w1)**2) + A2/(1+4*((x-c2)/w2)**2) + b0 + b1*x')
        # w is the FWHM of both shapes
        for shape in 0, 1:
            env = {'exp': N.exp, 'A1': 3., 'c1': 10., 'w1': 4.}
            env['x'] = N.array([8., 10., 12.])
            N.testing.assert_allclose(
                eval(f(shape, 1), env), [1.5, 3., 1.5])

    def testFitPeaks(self):
        """Starting values from the table; the fit lands on the known
        peaks."""
        self.tool('Lab fit peaks', {
            'graph': '/page1/g', 'ds_x': 'x', 'ds_y': 'y',
            'prefix': 'pk', 'shape': 'Gaussian', 'background': 'Constant',
            'dofit': False})
        vals = self.ci.Get('/page1/g/peakfit/values')
        self.assertEqual(
            sorted(vals),
            ['A1', 'A2', 'A3', 'b0', 'c1', 'c2', 'c3', 'w1', 'w2', 'w3'])
        self.assertAlmostEqual(vals['c2'], PEAKS[1][0], delta=0.5)
        self.assertAlmostEqual(vals['w2'], PEAKS[1][1], delta=0.5)

        # now with noise, so the fit has something to do
        rng = N.random.RandomState(3)
        x, y, base = spectrum(slope=False)
        self.ci.SetData('yn', y + 2. + rng.normal(0., 0.3, len(y)))
        self.tool('Lab fit peaks', {
            'graph': '/page1/g', 'ds_x': 'x', 'ds_y': 'yn',
            'prefix': 'pk', 'shape': 'Gaussian', 'background': 'Constant',
            'dofit': True})
        vals = self.ci.Get('/page1/g/peakfit2/values')
        self.assertAlmostEqual(vals['b0'], 2., delta=0.1)
        for i, (pos, fwhm, area) in enumerate(PEAKS):
            self.assertAlmostEqual(vals['c%d' % (i+1)], pos, delta=0.5)
            self.assertAlmostEqual(
                vals['w%d' % (i+1)]/fwhm, 1., delta=0.02)
            self.assertAlmostEqual(
                vals['A%d' % (i+1)]/height(fwhm, area), 1., delta=0.02)

    def testFitPeaksErrors(self):
        with self.assertRaises(plugins.ToolsPluginException):
            self.tool('Lab fit peaks', {
                'graph': '/page1/g', 'ds_x': 'x', 'ds_y': 'nothere',
                'prefix': 'pk'})

class WithoutScipyTest(unittest.TestCase):
    """Without scipy the tools needing it say so; the rest work."""

    def testWithoutScipy(self):
        code = (
            'import sys\n'
            'sys.modules["scipy"] = None\n'
            'import numpy as N\n'
            'import veusz.qtall as qt\n'
            'app = qt.QApplication(sys.argv)\n'
            'from veusz import document, plugins\n'
            'import veusz.widgets, veusz.dataimport\n'
            'from veusz.plugins import labpeaks\n'
            'assert "pip install scipy" in '
            'labpeaks.FindPeaksPlugin.description_short\n'
            'doc = document.Document()\n'
            'x = N.arange(0., 100., 0.5)\n'
            'doc.setData("x", document.datasets.Dataset(data=x))\n'
            'doc.setData("y", document.datasets.Dataset('
            'data=N.exp(-0.5*((x-50)/4)**2)+0.01*x))\n'
            'def run(cls, fields):\n'
            '    p = cls()\n'
            '    for f in p.fields:\n'
            '        fields.setdefault(f.name, f.default)\n'
            '    mgr = plugins.DatasetPluginManager(\n'
            '        p, doc, fields, raiseerrors=True)\n'
            '    mgr.update(raiseerrors=True)\n'
            '    return mgr\n'
            'for method in "Polynomial", "Rubber band":\n'
            '    run(labpeaks.BaselinePlugin, {"ds_x": "x", "ds_y": "y",\n'
            '        "method": method, "regions": "0:30, 70:100",\n'
            '        "ds_corrected": "corr"})\n'
            'for cls, fields in (\n'
            '    (labpeaks.BaselinePlugin, {"ds_x": "x", "ds_y": "y",\n'
            '        "method": "Asymmetric least squares",\n'
            '        "ds_corrected": "c2"}),\n'
            '    (labpeaks.FindPeaksPlugin, {"ds_x": "x", "ds_y": "y",\n'
            '        "ds_peakx": "px"})):\n'
            '    try:\n'
            '        run(cls, fields)\n'
            '    except plugins.DatasetPluginException as e:\n'
            '        assert "pip install scipy" in str(e), str(e)\n'
            '    else:\n'
            '        raise AssertionError("no error without scipy")\n'
            'print("ok")\n'
        )
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [REPODIR] + [p for p in [env.get('PYTHONPATH')] if p])
        env.setdefault('QT_QPA_PLATFORM', 'offscreen')
        res = subprocess.run(
            [sys.executable, '-c', code], env=env, cwd=REPODIR,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('ok', res.stdout)

if __name__ == '__main__':
    unittest.main()
