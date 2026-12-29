#!/usr/bin/env python3
"""Tests for the violin plot and pie chart widgets and the lab
statistics table tool.

All data here are invented.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labcharts.py
"""

import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz.document import operations
from veusz.plugins import labdeps, labstats
from veusz.widgets import violin, pie
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

def makeDoc():
    """Return (document, command interface) with some invented data."""
    doc = document.Document()
    ci = document.CommandInterface(doc)
    rng = N.random.RandomState(7)
    ci.SetData('a', rng.normal(5, 1, 80))
    ci.SetData('b', N.concatenate(
        [rng.normal(3, 0.5, 50), rng.normal(7, 0.7, 30)]))
    ci.SetData('c', list(rng.exponential(1.5, 40)+2) + [N.nan, N.inf])
    ci.SetData('empty', [])
    ci.SetData('one', [4.])
    ci.SetData('flat', [2., 2., 2.])
    ci.SetDataText('names', ['A', 'B', 'C'])
    return doc, ci

def render(ci):
    """Export the page, so that drawing errors are raised."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'out.svg')
        ci.Export(out)
        assert os.path.getsize(out) > 0

class KDETest(unittest.TestCase):
    """The numpy kernel density estimate behind the violins."""

    def setUp(self):
        self.data = N.sort(N.random.RandomState(3).normal(2., 1.5, 300))

    def testIntegratesToOne(self):
        bw = violin.bandwidth(self.data)
        grid = N.linspace(self.data[0]-6*bw, self.data[-1]+6*bw, 2000)
        dens = violin.gaussianKDE(self.data, grid, bw)
        self.assertAlmostEqual(N.trapezoid(dens, grid), 1., places=4)
        self.assertTrue(N.all(dens >= 0))

    def testBandwidthRules(self):
        n = len(self.data)
        scott = violin.bandwidth(self.data, 'scott')
        self.assertAlmostEqual(
            scott, N.std(self.data, ddof=1)*n**(-0.2))
        silver = violin.bandwidth(self.data, 'silverman')
        self.assertLess(silver, scott)
        self.assertAlmostEqual(
            violin.bandwidth(self.data, 'scott', 0.5), scott*0.5)
        self.assertEqual(violin.bandwidth(N.array([1.])), 0.)
        self.assertEqual(violin.bandwidth(N.array([2., 2., 2.])), 0.)

    @unittest.skipUnless(labdeps.available('scipy'), 'needs scipy')
    def testMatchesScipy(self):
        from scipy.stats import gaussian_kde
        grid = N.linspace(-3, 8, 50)
        ours = violin.gaussianKDE(
            self.data, grid, violin.bandwidth(self.data, 'scott'))
        N.testing.assert_allclose(
            ours, gaussian_kde(self.data, 'scott')(grid), rtol=1e-6)

    def testBinnedCloseToDirect(self):
        data = N.sort(N.random.RandomState(4).normal(0, 1, 20000))
        bw = violin.bandwidth(data)
        grid = N.linspace(-3, 3, 40)
        binned = violin.gaussianKDE(data, grid, bw)
        diff = (grid[:, N.newaxis]-data[N.newaxis, :])/bw
        direct = N.exp(-0.5*diff**2).sum(axis=1)/(
            len(data)*bw*N.sqrt(2*N.pi))
        N.testing.assert_allclose(binned, direct, rtol=1e-2, atol=1e-4)

class ViolinStatsTest(unittest.TestCase):
    """Summary statistics drawn inside a violin."""

    def testStats(self):
        data = [1., 2., 3., 4., 5., 6., 7., 8., 9., N.nan, 100.]
        st = violin.ViolinStats(data)
        self.assertEqual(st.n, 10)
        self.assertAlmostEqual(st.median, 5.5)
        self.assertAlmostEqual(st.botquart, 3.25)
        self.assertAlmostEqual(st.topquart, 7.75)
        # 100 is beyond 1.5 IQR, so the whisker stops at 9
        self.assertEqual(st.topwhisker, 9.)
        self.assertEqual(st.botwhisker, 1.)
        self.assertAlmostEqual(st.mean, 14.5)

    def testCut(self):
        data = N.arange(20.)
        st0 = violin.ViolinStats(data, cut=0.)
        self.assertEqual(st0.range(), (0., 19.))
        st2 = violin.ViolinStats(data, cut=2.)
        lo, hi = st2.range()
        self.assertAlmostEqual(lo, -2*st2.bw)
        self.assertAlmostEqual(hi, 19+2*st2.bw)

    def testDegenerate(self):
        self.assertIsNone(violin.ViolinStats([]).range())
        self.assertIsNone(violin.ViolinStats([N.nan]).range())
        one = violin.ViolinStats([4.])
        self.assertEqual(one.range(), (4., 4.))
        self.assertEqual(len(one.grid), 0)
        self.assertEqual(violin.ViolinStats([2., 2.]).range(), (2., 2.))

    def testLog(self):
        data = [0., -1., 1., 10., 100., 1000.]
        st = violin.ViolinStats(data, log=True)
        self.assertEqual(st.n, 4)
        self.assertAlmostEqual(st.median, 10**1.5)
        self.assertTrue(N.all(st.grid > 0))

class ViolinWidgetTest(unittest.TestCase):
    """The violin widget in a document."""

    def setUp(self):
        self.doc, self.ci = makeDoc()
        ci = self.ci
        ci.To(ci.Add('page'))
        ci.To(ci.Add('graph'))
        ci.To(ci.Add('violin'))
        ci.Set('values', ('a', 'b', 'c'))
        ci.Set('labels', 'names')

    def testRegistered(self):
        klass = document.thefactory.getWidgetClass('violin')
        self.assertIs(klass, violin.Violin)
        self.assertTrue(klass.allowusercreation)

    def testAxisRange(self):
        ci = self.ci
        render(ci)
        w = self.doc.resolveWidgetPath(None, '/page1/graph1/violin1')
        st = w.calcStats()
        lo = min(s.range()[0] for s in st)
        hi = max(s.range()[1] for s in st)
        yaxis = self.doc.resolveWidgetPath(None, '/page1/graph1/y')
        self.assertLessEqual(yaxis.plottedrange[0], lo)
        self.assertGreaterEqual(yaxis.plottedrange[1], hi)
        xaxis = self.doc.resolveWidgetPath(None, '/page1/graph1/x')
        self.assertLessEqual(xaxis.plottedrange[0], 0.5)
        self.assertGreaterEqual(xaxis.plottedrange[1], 3.5)

    def testAllOptionsDraw(self):
        ci = self.ci
        for inner in ('box', 'quartiles', 'median', 'none'):
            for side in ('both', 'left', 'right'):
                for direction in ('vertical', 'horizontal'):
                    ci.Set('inner', inner)
                    ci.Set('side', side)
                    ci.Set('direction', direction)
                    render(ci)
        for scale in ('width', 'area', 'count'):
            ci.Set('scale', scale)
            ci.Set('showpoints', True)
            ci.Set('meanmarker', 'cross')
            render(ci)

    def testOddData(self):
        ci = self.ci
        ci.Set('values', ('a', 'empty', 'one', 'flat', 'nosuchdataset'))
        ci.Set('showpoints', True)
        render(ci)
        ci.Set('values', ())
        render(ci)
        ci.Set('values', ('a', 'b'))
        ci.Set('posn', [1., 4.])
        render(ci)
        ci.Set('/page1/graph1/y/log', True)
        render(ci)

    def testLabelsAndSaveLoad(self):
        ci = self.ci
        w = self.doc.resolveWidgetPath(None, '/page1/graph1/violin1')
        labels, posns = w.getAxisLabels('horizontal')
        self.assertEqual(list(labels), ['A', 'B', 'C'])
        self.assertEqual(list(posns), [1., 2., 3.])

        ci.Set('side', 'left')
        ci.Set('Fill/fills', [('solid', 'red', False)])
        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'violin.vsz')
            ci.Save(fname)
            doc2 = document.Document()
            ci2 = document.CommandInterface(doc2)
            doc2.load(fname)
            self.assertEqual(ci2.Get('/page1/graph1/violin1/side'), 'left')
            self.assertEqual(
                ci2.Get('/page1/graph1/violin1/values'), ('a', 'b', 'c'))
            render(ci2)

class PieTest(unittest.TestCase):
    """The pie chart widget."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = ci = document.CommandInterface(self.doc)
        ci.SetData('vals', [35., 25., 20., 12., 8.])
        ci.SetDataText('labs', ['W', 'E', 'A', 'T', 'O'])
        ci.To(ci.Add('page'))
        ci.To(ci.Add('pie'))
        ci.Set('values', 'vals')
        self.widget = self.doc.resolveWidgetPath(None, '/page1/pie1')

    def testRegistered(self):
        klass = document.thefactory.getWidgetClass('pie')
        self.assertIs(klass, pie.Pie)
        self.assertTrue(klass.allowusercreation)

    def testAngles(self):
        fracs, starts, sweeps = pie.sliceAngles([1., 1., 2.])
        N.testing.assert_allclose(fracs, [0.25, 0.25, 0.5])
        N.testing.assert_allclose(starts, [90., 0., -90.])
        N.testing.assert_allclose(sweeps, [-90., -90., -180.])
        fracs, starts, sweeps = pie.sliceAngles(
            [1., 1., 2.], startangle=0., clockwise=False)
        N.testing.assert_allclose(starts, [0., 90., 180.])
        N.testing.assert_allclose(sweeps, [90., 90., 180.])

    def testBadValues(self):
        fracs, starts, sweeps = pie.sliceAngles([3., N.nan, -2., 0., 1.])
        N.testing.assert_allclose(fracs, [0.75, 0., 0., 0., 0.25])
        self.assertAlmostEqual(abs(sweeps).sum(), 360.)
        fracs, starts, sweeps = pie.sliceAngles([0., N.nan])
        self.assertEqual(fracs.sum(), 0.)

    def texts(self):
        vals = self.widget.getValues()
        fracs = pie.sliceAngles(vals)[0]
        return self.widget.getSliceTexts(vals, fracs)

    def testSliceTexts(self):
        ci = self.ci
        # no labels: percentages
        self.assertEqual(self.texts(), ['35%', '25%', '20%', '12%', '8%'])
        ci.Set('labels', 'labs')
        self.assertEqual(self.texts()[0], 'W\\\\35%')
        ci.Set('labeltype', 'label')
        self.assertEqual(self.texts(), ['W', 'E', 'A', 'T', 'O'])
        ci.Set('labeltype', 'value')
        self.assertEqual(self.texts()[:2], ['35', '25'])
        ci.Set('labeltype', 'label-value')
        self.assertEqual(self.texts()[4], 'O\\\\8')
        ci.Set('labeltype', 'percent')
        ci.Set('percentformat', '%.1f')
        ci.Set('minpercent', 10.)
        self.assertEqual(
            self.texts(), ['35.0%', '25.0%', '20.0%', '12.0%', ''])
        ci.Set('labeltype', 'none')
        self.assertEqual(self.texts(), ['']*5)

    def testDraws(self):
        ci = self.ci
        render(ci)
        ci.Set('labels', 'labs')
        ci.Set('explode', [0., 0.2])
        for posn in ('outside', 'inside'):
            for hole in (0., 0.5):
                for direction in ('clockwise', 'anticlockwise'):
                    ci.Set('labelposn', posn)
                    ci.Set('hole', hole)
                    ci.Set('direction', direction)
                    render(ci)

    def testOddData(self):
        ci = self.ci
        for vals in ([5.], [0., 0.], [], [1., N.nan, -1., 3.]):
            ci.Set('values', vals)
            ci.Set('hole', 0.)
            render(ci)
            ci.Set('hole', 0.4)
            render(ci)
        ci.Set('values', 'nosuchdataset')
        render(ci)

    def testInGridAndSaveLoad(self):
        ci = self.ci
        ci.To('/page1')
        ci.To(ci.Add('grid'))
        ci.To(ci.Add('pie'))
        ci.Set('values', [1., 2., 3.])
        ci.Set('hole', 0.3)
        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'pie.vsz')
            ci.Save(fname)
            doc2 = document.Document()
            ci2 = document.CommandInterface(doc2)
            doc2.load(fname)
            self.assertEqual(ci2.Get('/page1/grid1/pie1/hole'), 0.3)
            self.assertEqual(
                ci2.Get('/page1/grid1/pie1/values'), [1., 2., 3.])
            self.assertEqual(ci2.Get('/page1/pie1/values'), 'vals')
            render(ci2)

class StatsTableTest(unittest.TestCase):
    """The Lab statistics table tool."""

    def testDescribe(self):
        st = labstats.describeData([2., 4., 4., 4., 5., 5., 7., 9., N.nan])
        self.assertEqual(st['n'], 8)
        self.assertAlmostEqual(st['mean'], 5.)
        self.assertAlmostEqual(st['sd'], N.sqrt(32./7.))
        self.assertAlmostEqual(st['sem'], N.sqrt(32./7.)/N.sqrt(8.))
        self.assertAlmostEqual(st['median'], 4.5)
        self.assertEqual((st['min'], st['max']), (2., 9.))

    def testDescribeSmall(self):
        st = labstats.describeData([3.])
        self.assertEqual(st['n'], 1)
        self.assertEqual(st['mean'], 3.)
        self.assertTrue(N.isnan(st['sd']) and N.isnan(st['sem']))
        st = labstats.describeData([])
        self.assertEqual(st['n'], 0)
        self.assertTrue(N.isnan(st['mean']))

    def testTableLines(self):
        stats = [labstats.describeData([1., 2., 3.]),
                 labstats.describeData([10.])]
        lines = labstats.makeTableLines(['x', 'longer'], stats, digits=3)
        self.assertEqual(len(lines), 3)
        self.assertEqual(len(set(len(l) for l in lines)), 1)
        self.assertEqual(lines[0].split(), [
            'Dataset', 'N', 'Mean', 'SD', 'SEM', 'Median', 'Min', 'Max'])
        self.assertEqual(lines[1].split(), [
            'x', '3', '2', '1', '0.577', '2', '1', '3'])
        self.assertEqual(lines[2].split(), [
            'longer', '1', '10', '-', '-', '10', '10', '10'])

    def run_plugin(self, doc, **fields):
        allfields = {
            'datasets': ('a', 'b'), 'digits': 4, 'makelabel': True,
            'makedatasets': False, 'prefix': 'stats_',
            'currentwidget': '/',
        }
        allfields.update(fields)
        doc.applyOperation(operations.OperationToolsPlugin(
            labstats.StatsTablePlugin(), allfields))

    def testRegistered(self):
        from veusz import plugins
        self.assertIn(labstats.StatsTablePlugin, plugins.toolspluginregistry)
        self.assertEqual(labstats.StatsTablePlugin.menu[0], labdeps.LAB_MENU)

    def testLabelOnPage(self):
        doc, ci = makeDoc()
        ci.SetData('my_data', [1., 2., 3.])
        ci.Add('page')
        ci.To(ci.Add('page'))
        ci.Add('graph')
        self.run_plugin(
            doc, datasets=('a', 'my_data'),
            currentwidget='/page2/graph1/x')
        # goes on the page of the selected widget, as its first child
        self.assertEqual(ci.GetChildren('/page1'), [])
        self.assertEqual(ci.GetChildren('/page2')[0], 'label1')
        text = ci.Get('/page2/label1/label')
        lines = text.split('\\\\')
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith('Dataset'))
        # underscore escaped so it is not read as a subscript
        self.assertTrue(lines[2].startswith('my\\_data'))
        self.assertEqual(lines[2].split()[1:], [
            '3', '2', '1', '0.5774', '2', '1', '3'])
        # a font name other computers have too
        self.assertIn(ci.Get('/page2/label1/Text/font'),
                      labstats.PORTABLE_FIXED_FONTS)
        render(ci)
        # one undo step removes it again
        doc.undoOperation()
        self.assertEqual(ci.GetChildren('/page2'), ['graph1'])

    def testDatasets(self):
        doc, ci = makeDoc()
        self.run_plugin(
            doc, datasets=('a', 'c'), makelabel=False, makedatasets=True,
            prefix='s_')
        self.assertEqual(
            list(doc.data['s_dataset'].data), ['a', 'c'])
        N.testing.assert_allclose(
            doc.data['s_n'].data, [80., 40.])
        N.testing.assert_allclose(
            doc.data['s_mean'].data[0], N.mean(doc.data['a'].data))
        for key in ('sd', 'sem', 'median', 'min', 'max'):
            self.assertIn('s_'+key, doc.data)

    def testErrors(self):
        from veusz.plugins import ToolsPluginException
        doc, ci = makeDoc()
        ci.Add('page')
        for fields in (
                {'datasets': ()},
                {'datasets': ('nosuchdataset',)},
                {'datasets': ('names',)},
                {'makelabel': False},
                {'makelabel': False, 'makedatasets': True, 'prefix': ' '},
        ):
            allfields = {
                'datasets': ('a',), 'digits': 4, 'makelabel': True,
                'makedatasets': False, 'prefix': 'stats_',
                'currentwidget': '/'}
            allfields.update(fields)
            with self.assertRaises(ToolsPluginException):
                labstats.StatsTablePlugin().apply(
                    document.CommandInterface(doc), allfields)
        # no page in the document
        doc2, ci2 = makeDoc()
        with self.assertRaises(ToolsPluginException):
            labstats.StatsTablePlugin().apply(
                document.CommandInterface(doc2), {
                    'datasets': ('a',), 'digits': 4, 'makelabel': True,
                    'makedatasets': False, 'prefix': 'stats_',
                    'currentwidget': '/'})

class MenuTest(unittest.TestCase):
    """The new widgets are offered in the main window."""

    def testAddActions(self):
        from veusz.windows.mainwindow import MainWindow
        app.clipboard().setMimeData(qt.QMimeData())
        win = MainWindow()
        try:
            for name in ('add.violin', 'add.pie'):
                self.assertIn(name, win.vzactions)
                self.assertFalse(win.vzactions[name].icon().isNull())
        finally:
            win.close()

if __name__ == '__main__':
    unittest.main()
