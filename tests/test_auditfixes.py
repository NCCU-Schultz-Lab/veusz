#!/usr/bin/env python3
"""Tests for import, dataset tool, fit, plotting and document fixes.

Each test is named after the finding of the code audit that it guards
(FM for medium, FL for low findings).

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_auditfixes.py
"""

import datetime
import os
import pickle
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.dom.minidom

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import utils
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.document import loader, mime, operations

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

try:
    import h5py
except ImportError:
    h5py = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

def newDoc():
    doc = document.Document()
    return doc, document.CommandInterface(doc)

def values(ds):
    return N.asarray(ds.data, dtype=N.float64).tolist()

class Case(unittest.TestCase):
    """Test case with a temporary directory and a fresh document."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix='veusz-auditfixes-')
        self.doc, self.ci = newDoc()
        self.log = []
        self.doc.sigLog.connect(self.log.append)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmpdir, name)

    def write(self, name, text, encoding='utf-8'):
        filename = self.path(name)
        with open(filename, 'w', encoding=encoding, newline='') as f:
            f.write(text)
        return filename

    def assertNumbers(self, got, expected, places=7):
        got = N.asarray(got, dtype=N.float64)
        expected = N.asarray(expected, dtype=N.float64)
        self.assertEqual(got.shape, expected.shape, (got, expected))
        with N.errstate(invalid='ignore'):
            same = (N.isnan(got) & N.isnan(expected)) | (got == expected) | (
                N.abs(got - expected) < 10**-places)
        self.assertTrue(N.all(same), (got.tolist(), expected.tolist()))

    def graph(self):
        self.ci.To(self.ci.Add('page'))
        self.ci.To(self.ci.Add('graph'))

##############################################################################
# import

class ImportTests(Case):

    def csv(self, text, **kw):
        self.ci.ImportFileCSV(self.write('t.csv', text), **kw)
        return self.doc.data

    def testFM1RepeatedNames(self):
        data = self.csv('x,y,x,y\n1,10,2,20\n3,30,4,40\n')
        self.assertEqual(values(data['x']), [1, 3])
        self.assertEqual(values(data['x_2']), [2, 4])
        self.assertEqual(values(data['y_2']), [20, 40])
        self.assertTrue(any('x_2' in m for m in self.log))

    def testFM1ErrorColumnsFollowRename(self):
        data = self.csv('x,+-,x,+-\n1,0.1,5,0.5\n2,0.2,6,0.6\n')
        self.assertEqual(values(data['x_2']), [5, 6])
        self.assertNumbers(data['x_2'].serr, [0.5, 0.6])
        self.assertNumbers(data['x'].serr, [0.1, 0.2])

    def testFM2TextCellIsMissing(self):
        data = self.csv('x,y\n1,10\n2,N/A\n3,30\n4,40\n')
        self.assertNumbers(data['y'].data, [10, N.nan, 30, 40])
        self.assertNotIn('N/A', data)

    def testFL2HugeNumberAndBadDate(self):
        data = self.csv('x,y\n1,10\n2,1e400\n3,30\n')
        self.assertNumbers(data['y'].data, [10, N.nan, 30])

    def testFM2WholeTextRowStillStartsDatasets(self):
        data = self.csv('x,y\n1,10\n2,20\na,b\n3,30\n')
        self.assertEqual(values(data['a']), [3])
        self.assertEqual(values(data['b']), [30])

    def testFM3AmbiguousGroupSeparator(self):
        data = self.csv('x;y\n1,234;5\n2,500;6\n', delimiter=';')
        # not read as 1234 and 2500
        self.assertNotIn(1234., list(getattr(data['x'], 'data', [])))
        data = self.csv('x\t\n"1,500.5"\n"1,234,567"\n', delimiter='\t')
        self.assertEqual(values(data['x']), [1500.5, 1234567.])

    def testFM3DecimalCommaLocale(self):
        data = self.csv(
            'x;y\n1,234;5,5\n2,500;6,25\n', delimiter=';',
            numericlocale='de_DE')
        self.assertNumbers(data['x'].data, [1.234, 2.5])

    def testFM4ShortRowsPadded(self):
        self.ci.ImportFile(self.write('r.txt', '1 10 100\n2 20\n3 30 300\n'),
                           'a b c')
        self.assertNumbers(self.doc.data['c'].data, [100, N.nan, 300])
        self.assertTrue(any('fewer values' in m for m in self.log))

    def testFM4CommentCharacters(self):
        self.ci.ImportFile(
            self.write('r.txt', '1 50% 3\n2;60;4\n3 70 5\n'), 'a b c')
        self.assertNumbers(self.doc.data['b'].data, [50, N.nan, 70])
        self.assertNumbers(self.doc.data['c'].data, [N.nan, N.nan, 5])

    def testFM4TextPaddingIsEmptyText(self):
        self.ci.ImportFile(self.write('s.txt', '1\n2 b\n3 c\n'), 'p q')
        self.assertEqual(list(self.doc.data['q'].data), ['', 'b', 'c'])

    def testFL3IgnoreTextKeepsNanAndInf(self):
        self.ci.ImportFile(
            self.write('n.txt', '1 10\nNaN 20\n3 30\nInf 40\nhello 3\n'),
            'x y', ignoretext=True)
        self.assertNumbers(self.doc.data['x'].data, [1, N.nan, 3, N.inf])

    @unittest.skipIf(h5py is None, 'needs h5py')
    def testFM8FL7NetCDFAttributes(self):
        fn = self.path('f.h5')
        with h5py.File(fn, 'w') as f:
            d = f.create_dataset('t', data=N.array([100., -9999., 300.]))
            d.attrs['_FillValue'] = N.array([-9999.])
            d.attrs['scale_factor'] = 0.01
            d.attrs['add_offset'] = 273.15
            f.create_dataset('c', data=N.array([1+2j, 3j]))
            f.create_dataset('big', data=N.array([2**60+1, 3], dtype=N.int64))
        self.ci.ImportFileHDF5(fn, ['/'])
        self.assertNumbers(self.doc.data['t'].data, [274.15, N.nan, 276.15])
        self.assertTrue(any('/c was skipped' in m for m in self.log))
        self.assertTrue(any('/big' in m and 'rounded' in m for m in self.log))

    def testFL1UndecodableCharactersReplaced(self):
        fn = self.path('l.csv')
        with open(fn, 'wb') as f:
            f.write('x,\xb5V\n1,2\n'.encode('latin-1'))
        self.ci.ImportFileCSV(fn)
        self.assertTrue(any('\ufffd' in n for n in self.doc.data))

    def testFL4NpyDates(self):
        from veusz.plugins.importplugin import cnvtImportNumpyArray
        ds = cnvtImportNumpyArray(
            'd', N.array(['2020-01-01T00:00:00.250'], dtype='datetime64[ms]'))
        self.assertAlmostEqual(ds.data[0] % 1, 0.25)
        ds = cnvtImportNumpyArray('b', N.array([b'abc']))
        self.assertEqual(list(ds.data), ['abc'])

    def testFL5GnuplotPixelRange(self):
        lines = []
        for y in (0., 1.):
            for x in (0., 1., 2.):
                lines.append('%g %g %g' % (x, y, x+y))
            lines.append('')
        fn = self.write('g.data', '\n'.join(lines))
        self.ci.ImportFilePlugin(
            'Gnuplot 2D data import plugin', fn, name='g')
        ds = self.doc.data['g']
        self.assertNumbers(ds.xrange, [-0.5, 2.5])
        self.assertNumbers(ds.yrange, [-0.5, 1.5])

    def testFL6ExampleNotRegistered(self):
        from veusz.plugins import importpluginregistry
        self.assertNotIn(
            'Example import plugin', [p.name for p in importpluginregistry])

    def testFL8TimeZones(self):
        conv = utils.dateStringToDate
        base = conv('2024-05-06T07:08:09')
        self.assertEqual(conv('2024-05-06T07:08:09Z'), base)
        self.assertEqual(conv('2024-05-06T09:08:09+02:00'), base)
        self.assertEqual(conv('2024-05-06T02:08:09-0500'), base)
        self.assertTrue(N.isnan(conv('2024-05-06T07:08:09+25:00')))
        v = conv('2024-05-06 07:08:09.123456')
        self.assertTrue(
            utils.dateFloatToString(v).endswith('.123456'))

##############################################################################
# expression datasets

class ExpressionTests(Case):

    def testFM14FullNameWins(self):
        self.ci.SetData('peak', [100, 200])
        self.ci.SetData('peak_data', [1, 2])
        self.ci.SetDataExpression('e', 'peak_data*2', linked=True)
        self.assertEqual(values(self.doc.data['e']), [2, 4])

    def testFM14ErrorSigns(self):
        self.ci.SetData('y', [1, 2, 3])
        self.ci.SetDataExpression(
            'e', 'y*2', negerr='0.5', poserr='-0.5', linked=True)
        self.assertNumbers(self.doc.data['e'].nerr, [-0.5]*3)
        self.assertNumbers(self.doc.data['e'].perr, [0.5]*3)

    def testFM15FunctionGrid(self):
        self.ci.SetData2DXYFunc('f', (1, 1.3, 0.1), (0, 1, 1), 'x',
                                linked=True)
        ds = self.doc.data['f']
        self.assertEqual(ds.data.shape, (2, 4))
        self.assertNumbers(ds.getPixelCentres()[0], [1, 1.1, 1.2, 1.3])
        self.assertNumbers(ds.data[0], [1, 1.1, 1.2, 1.3])

    def testFM9FunctionChecked(self):
        fn = self.write('u.vsz',
            "SetData2DXYFunc('b', (0,1,1), (0,1,1), 'len(dir())+0*x', "
            "linked=True)\n")
        doc, ci = newDoc()
        loader.loadDocument(doc, fn, callbackunsafe=lambda: False)
        self.assertEqual(doc.data['b'].data.size, 0)
        self.assertFalse(doc.evaluate.inSecureMode())

    def testFL9XYZNonFiniteAndSingleRow(self):
        self.ci.SetData('xx', [1, 2, N.nan, 1, 2])
        self.ci.SetData('yy', [5, 5, 5, 6, 6])
        self.ci.SetData('zz', [1, 2, 3, 4, 5])
        self.ci.SetData2DExpressionXYZ('g', 'xx', 'yy', 'zz', linked=True)
        self.assertNumbers(self.doc.data['g'].data, [[1, 2], [4, 5]])
        self.ci.SetData('row', [3, 3])
        self.ci.SetData('rx', [1, 2])
        self.ci.SetData('rz', [7, 8])
        self.ci.SetData2DExpressionXYZ('r', 'rx', 'row', 'rz', linked=True)
        self.assertNumbers(self.doc.data['r'].data, [[7, 8]])

##############################################################################
# dataset tools

class DatasetToolTests(Case):

    def plugin(self, name, fields):
        self.ci.DatasetPlugin(name, fields)

    def testFM11RebinSum(self):
        self.ci.SetData('v', [10]*4, symerr=[1]*4)
        self.plugin('RebinXY', {'ds_y': 'v', 'ds_x': '', 'binsize': 2,
                                'mode': 'sum', 'ds_yout': 'o', 'ds_xout': ''})
        self.assertNumbers(self.doc.data['o'].serr, [2**0.5]*2)

    def testFM11RebinNegativeErrors(self):
        self.ci.SetData('w', [10]*4, poserr=[1]*4, negerr=[-2]*4)
        self.plugin('RebinXY', {'ds_y': 'w', 'ds_x': '', 'binsize': 2,
                                'mode': 'average', 'ds_yout': 'o',
                                'ds_xout': ''})
        self.assertNumbers(self.doc.data['o'].nerr, [-2**0.5]*2)
        self.assertNumbers(self.doc.data['o'].perr, [0.5**0.5]*2)

    def testFM11SubtractMeanScalesErrors(self):
        self.ci.SetData('q', [1, 2, 3], symerr=[0.3, 0.4, 0.5])
        self.plugin('Subtract Mean',
                    {'ds_in': 'q', 'divstddev': True, 'ds_out': 'o'})
        std = N.std([1, 2, 3])
        self.assertNumbers(self.doc.data['o'].serr,
                           N.array([0.3, 0.4, 0.5])/std)

    def testFM12InterpolationDescending(self):
        self.ci.SetData('x', [4000, 3000, 2000, 1000])
        self.ci.SetData('y', [4, 3, 2, 1])
        self.ci.SetData('xn', [1500, 2500, 3500])
        self.plugin('LinearInterpolation', {
            'ds_x': 'x', 'ds_y': 'y', 'ds_xprime': 'xn', 'edgenan': False,
            'ds_out': 'o'})
        self.assertNumbers(self.doc.data['o'].data, [1.5, 2.5, 3.5])

    def testFM13MissingValues(self):
        self.ci.SetData('a', [2, N.nan, 4], symerr=[1, 1, 1])
        self.ci.SetData('b', [3, 4, 5], symerr=[1, 1, 1])
        self.plugin('Add Datasets', {'ds_in': ['a', 'b'], 'ds_out': 's'})
        self.plugin('Multiply Datasets', {'ds_in': ['a', 'b'], 'ds_out': 'm'})
        self.plugin('Mean', {'ds_in': ['a', 'b'], 'ds_out': 'mn'})
        self.assertNumbers(self.doc.data['s'].data, [5, N.nan, 9])
        self.assertNumbers(self.doc.data['m'].data, [6, N.nan, 20])
        # only b's error counts at the second point
        self.assertNumbers(self.doc.data['mn'].serr, [0.5**0.5, 1, 0.5**0.5])

    def testFL15FL16Multiply(self):
        self.ci.SetData('z', [0, 2, 3], symerr=[0.1]*3)
        self.ci.SetData('c', [5, 5], symerr=[1]*2)
        self.plugin('Multiply Datasets', {'ds_in': ['z', 'c'], 'ds_out': 'm'})
        ds = self.doc.data['m']
        self.assertNumbers(ds.data, [0, 10, N.nan])
        # at zero: error is 0.1*5
        self.assertNumbers(ds.serr[:2], [0.5, (0.5**2 + 2**2)**0.5])

    def testFL15OtherTools(self):
        self.ci.SetData('b', [3, 4, 5])
        self.ci.SetData('short', [1, 2])
        self.plugin('Extremes', {'ds_in': ['b', 'short'], 'ds_min': 'mi',
                                 'ds_max': '', 'ds_errorbar': '',
                                 'errorbars': False})
        self.assertNumbers(self.doc.data['mi'].data, [1, 2, 5])
        self.plugin('Chop', {'ds_in': 'b', 'start': 0, 'num': 2,
                             'ds_out': 'ch'})
        self.assertEqual(values(self.doc.data['ch']), [3, 4])
        self.ci.SetDataText('t', ['b', 'a', 'c'])
        self.plugin('Sort Text', {'ds_in': 't', 'reverse': True,
                                  'ds_out': 'ts'})
        self.assertEqual(list(self.doc.data['ts'].data), ['c', 'b', 'a'])
        self.ci.SetDataDateTime(
            'd', [datetime.datetime(2020, 1, i) for i in (1, 2, 3)])
        self.plugin('Chop', {'ds_in': 'd', 'start': 1, 'num': 2,
                             'ds_out': 'dc'})
        self.assertEqual(len(self.doc.data['dc'].data), 2)

    def testFL18FilterNan(self):
        self.ci.SetData('v', [1, 2, 3])
        self.ci.SetData('cond', [1, N.nan, 0])
        self.ci.FilterDatasets('cond', ['v'], prefix='f_')
        self.ci.FilterDatasets('cond', ['v'], prefix='g_', invert=True)
        self.assertEqual(values(self.doc.data['f_v']), [1])
        self.assertEqual(values(self.doc.data['g_v']), [3])

    def testFL19MovingAverageKeepsGaps(self):
        self.ci.SetData('v', [1, N.nan, 3, 4])
        self.plugin('MovingAverage', {'ds_in': 'v', 'width': 1,
                                      'weighterrors': False, 'ds_out': 'o'})
        self.assertTrue(N.isnan(self.doc.data['o'].data[1]))

    def testFL17HistogramLogBins(self):
        self.ci.SetData('v', [0, 1, 10, 100])
        self.ci.CreateHistogram('v', 'hb', 'hv', binparams=(3, 'Auto', 'Auto',
                                                            True))
        edges = self.doc.data['hb'].data
        self.assertGreaterEqual(N.min(edges), 0.5)

##############################################################################
# fit widget

class FitTests(Case):

    def setUp(self):
        Case.setUp(self)
        import veusz.widgets.fit as F
        self.fitmodule = F
        self.savedminuit = F.minuit
        F.minuit = None

    def tearDown(self):
        self.fitmodule.minuit = self.savedminuit
        Case.tearDown(self)

    def setup(self, x, y, **kw):
        self.doc, self.ci = newDoc()
        self.doc.sigLog.connect(self.log.append)
        self.ci.SetData('x', x)
        self.ci.SetData('y', y)
        self.graph()
        self.ci.Add('fit', name='fit', **kw)
        self.ci.To('fit')
        self.fit = self.doc.resolveWidgetPath(None, '/page1/graph1/fit')

    def run_fit(self):
        self.ci.Action('fit')
        return self.ci.Get('values')

    def testFM16LimitsOnFitVariable(self):
        yd = N.arange(10.)
        xd = N.where(yd <= 4, 2*yd + 1, 100.)
        self.setup(xd, yd, variable='y', function='a+b*y', fitMax=4.0)
        vals = self.run_fit()
        self.assertAlmostEqual(vals['a'], 1.)
        self.assertAlmostEqual(vals['b'], 2.)

    def testFM17ReversedAxis(self):
        x = N.arange(10.)
        self.setup(x, 3*x + 2, fitRange=True)
        self.ci.Set('/page1/graph1/x/min', 8.0)
        self.ci.Set('/page1/graph1/x/max', 1.0)
        vals = self.run_fit()
        self.assertAlmostEqual(vals['b'], 3.)
        self.assertTrue(any('Fitting x from 1 to 8' in m for m in self.log))

    def testFM18OutputExpression(self):
        x = N.arange(10.)
        self.setup(x, 9*x, function='a**2*x', values={'a': -2.0})
        self.run_fit()
        expr = self.ci.Get('outExpr')
        self.assertAlmostEqual(eval(expr, {'x': 1.0}), 9.0)
        self.setup(x, 3*x+2, function='a_1 + a*x',
                   values={'a': 1.0, 'a_1': 0.})
        self.run_fit()
        self.assertNotIn('_1', self.ci.Get('outExpr'))

    def testFM23StaleReport(self):
        x = N.arange(10.)
        self.setup(x, 3*x + 2 + N.array([0.1, -0.1]*5))
        self.run_fit()
        self.assertFalse(self.fit.isFitStale())
        self.assertNotIn('have changed', self.fit.getFitReport())
        self.ci.Set('values', {'a': 100.0, 'b': -7.0})
        self.assertTrue(self.fit.isFitStale())
        self.assertIn('have changed', self.fit.getFitReport())
        self.run_fit()
        self.ci.SetData('y', 50*x)
        self.assertTrue(self.fit.isFitStale())

    def testFL23ZeroErrorsAndMissingData(self):
        x = N.arange(10.)
        self.setup(x, 3*x + 2)
        self.ci.SetData('y', 3*x + 2, symerr=N.where(x == 3, 0, 1.))
        vals = self.run_fit()
        self.assertAlmostEqual(vals['b'], 3.)
        self.assertTrue(any('zero error' in m for m in self.log))
        self.ci.Set('yData', 'nosuch')
        self.run_fit()
        self.assertTrue(any('missing' in m for m in self.log))

##############################################################################
# plotting and export

class PlotTests(Case):

    def testFM19EndTicks(self):
        from veusz.widgets.axisticks import AxisTicks
        for lo, hi in [(0, 0.6), (-0.3, 0.3), (0, 1.2), (0.1, 0.35)]:
            t = AxisTicks(lo, hi, 6, 20)
            t.getTicks()
            self.assertAlmostEqual(t.tickvals[0], lo)
            self.assertAlmostEqual(t.tickvals[-1], hi)
        # but no tick outside an exact data range
        t = AxisTicks(N.cos(3.141592), 1, 8, 20)
        t.getTicks()
        self.assertGreaterEqual(t.tickvals[0], N.cos(3.141592))

    def testFM22BoxWhiskers(self):
        from veusz.widgets.boxplot import _Stats
        s = _Stats()
        s.calculate(N.array([1, 1, 1, 1, 5.]), '1.5IQR')
        self.assertEqual((s.botwhisker, s.topwhisker), (1, 1))
        self.assertEqual(s.outliers.tolist(), [5])
        s.calculate(N.array([-5, 1, 1, 1, 1.]), '1.5IQR')
        self.assertEqual((s.botwhisker, s.topwhisker), (1, 1))
        self.assertEqual(s.outliers.tolist(), [-5])

    def testFM20ExportErrors(self):
        self.graph()
        for ext in ('png', 'pdf'):
            with self.assertRaises(RuntimeError):
                self.ci.Export(self.path('nosuchdir/a.' + ext))

    def testFM21EmfWithoutPackage(self):
        from veusz.document import export
        if export.hasemf:
            self.skipTest('pyemf3 is installed')
        self.graph()
        with self.assertRaises(RuntimeError):
            self.ci.Export(self.path('a.emf'))

    def testFL27TifAndSvgText(self):
        self.graph()
        self.ci.Export(self.path('a.tif'))
        self.assertTrue(os.path.exists(self.path('a.tif')))
        self.ci.Add('label', label='x\x02y')
        self.ci.Export(self.path('a.svg'), svgtextastext=True)
        xml.dom.minidom.parse(self.path('a.svg'))

    def testFL20NanData(self):
        self.ci.SetData('r', [N.nan]*3)
        self.ci.SetData('th', [1, 2, 3.])
        self.ci.To(self.ci.Add('page'))
        self.ci.To(self.ci.Add('polar'))
        self.ci.Add('nonorthpoint', data1='r', data2='th')
        self.ci.Export(self.path('p.png'))
        doc, ci = newDoc()
        ci.SetData2D('img', N.full((3, 3), N.nan))
        ci.To(ci.Add('page'))
        ci.To(ci.Add('graph'))
        ci.Add('image', data='img', name='im')
        ci.Add('colorbar', widgetName='im')
        ci.Export(self.path('i.png'))

    def testFL21BezierExtremeValues(self):
        script = (
            "import veusz.qtall as qt\n"
            "app = qt.QApplication([])\n"
            "import veusz.widgets, veusz.dataimport\n"
            "from veusz import document\n"
            "d = document.Document(); i = document.CommandInterface(d)\n"
            "i.SetData('x', [1e300, -1e300, 0]); i.SetData('y', [1e300, -1e300, 0])\n"
            "i.To(i.Add('page')); i.To(i.Add('graph'))\n"
            "i.Add('xy', xData='x', yData='y')\n"
            "i.Set('xy1/PlotLine/interpType', 'loose-Bezier')\n"
            "i.Export(%r)\n" % self.path('b.png'))
        env = dict(os.environ, PYTHONPATH=ROOT, QT_QPA_PLATFORM='offscreen')
        r = subprocess.run([sys.executable, '-c', script], env=env,
                           capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])

    def testFL22InfiniteValue(self):
        self.ci.SetData('x', [N.inf, 1, 2])
        self.ci.SetData('y', [1, 2, 3])
        self.graph()
        self.ci.Add('xy', xData='x', yData='y')
        self.ci.Export(self.path('a.png'))
        axis = self.doc.resolveWidgetPath(None, '/page1/graph1/x')
        self.assertLess(axis.plottedrange[1], 10)

    def testFL25Engineering(self):
        fmt = utils.formatNumber
        self.assertEqual(fmt(float('nan'), '%VE'), 'nan')
        self.assertEqual(fmt(float('inf'), '%VE'), 'inf')
        self.assertEqual(fmt(0.3, '%.2VE'), '300m')

##############################################################################
# documents

class DocumentTests(Case):

    @unittest.skipIf(h5py is None, 'needs h5py')
    def testFM6FM7HDF5(self):
        self.ci.SetCompatLevel(1)
        self.ci.SetDataND('cube', N.arange(8.).reshape(2, 2, 2))
        fn = self.path('nd.vszh5')
        self.ci.Save(fn, mode='hdf5')
        doc, ci = newDoc()
        loader.loadDocument(doc, fn, mode='hdf5')
        self.assertEqual(doc.data['cube'].data.shape, (2, 2, 2))
        self.assertEqual(doc.compatlevel, 1)

    def testFL10EmptyDatasets(self):
        self.ci.SetData('empty', [])
        self.ci.SetData('emperr', [], symerr=[])
        self.ci.SetDataDateTime('edate', [])
        fn = self.path('e.vsz')
        self.ci.Save(fn)
        doc, ci = newDoc()
        loader.loadDocument(doc, fn)
        for name in ('empty', 'emperr', 'edate'):
            self.assertIn(name, doc.data)
        self.assertIsNotNone(doc.data['emperr'].serr)

    def testFL11Pickle(self):
        interp = document.CommandInterpreter(self.doc)
        interp.interface.SetData('a', [1, 2])
        ret = pickle.loads(interp.runPickle(
            pickle.dumps(('GetDatasets', [], {}))))
        self.assertEqual(ret, ['a'])

    def testFL12UndoRedo(self):
        self.ci.SetData('v', [1, 2, 3, 3, 4])
        self.ci.CreateHistogram('v', '', 'hv')
        self.doc.undoOperation()
        self.assertNotIn('hv', self.doc.data)
        self.ci.To(self.ci.Add('page'))
        for n in 'abcd':
            self.ci.Add('graph', name=n)
        page = self.doc.resolveWidgetPath(None, '/page1')
        names = lambda: [c.name for c in page.children]
        self.doc.applyOperation(
            operations.OperationWidgetMove('/page1/a', '/page1', 3))
        after = names()
        self.doc.undoOperation()
        self.doc.redoOperation()
        self.assertEqual(names(), after)

    def testFL14EditorText(self):
        from veusz.dialogs.dataeditdialog import ViewDelegate
        v = 1.23456789012345
        self.assertEqual(float(ViewDelegate.exactText(v)), v)
        self.assertEqual(float(ViewDelegate.exactText(0.1)), 0.1)
        self.assertEqual(ViewDelegate.exactText(0.1), '0.1')

    def testFL28ExportControlCharacters(self):
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            self.skipTest('needs openpyxl')
        self.ci.SetDataText('t', ['a\x01b'])
        self.ci.ExportDatasets(self.path('a.xlsx'), ['t'])
        self.assertTrue(os.path.exists(self.path('a.xlsx')))

    def testFL28NoOverwrite(self):
        self.ci.SetData('a', [1, 2])
        fn = self.path('a.csv')
        self.ci.ExportDatasets(fn, ['a'])
        with self.assertRaises(Exception):
            self.ci.ExportDatasets(fn, ['a'], overwrite=False)

##############################################################################
# checks for unsafe code

class SafetyTests(Case):

    UNSAFE = "import platform\nSetDataText('marker', [platform.system()])\n"

    def testFM10StyleSheetChecked(self):
        fn = self.write('sty.vsz', self.UNSAFE)
        with self.assertRaises(loader.LoadError):
            self.doc.applyOperation(document.OperationLoadStyleSheet(fn))
        self.assertNotIn('marker', self.doc.data)
        self.doc.applyOperation(document.OperationLoadStyleSheet(
            fn, callbackunsafe=lambda: True))
        self.assertIn('marker', self.doc.data)

    def testFM10SafeCustomDefinitions(self):
        fn = self.write('c.vsz', "AddCustom('constant', 'k', '2')\n")
        self.doc.applyOperation(document.OperationLoadCustom(fn))
        self.assertIn(['k', '2'], self.doc.evaluate.def_definitions)
        self.doc.undoOperation()
        self.assertNotIn(['k', '2'], self.doc.evaluate.def_definitions)

    def testFM10Paste(self):
        self.graph()
        self.ci.Add('xy')
        w = self.doc.resolveWidgetPath(None, '/page1/graph1/xy1')
        text = mime.generateWidgetsMime([w]).data(
            mime.widgetmime).data().decode('utf-8')
        graph = self.doc.resolveWidgetPath(None, '/page1/graph1')
        self.doc.applyOperation(mime.OperationWidgetPaste(graph, text))
        self.assertEqual(len(graph.children), 4)
        with self.assertRaises(RuntimeError):
            self.doc.applyOperation(
                mime.OperationWidgetPaste(graph, text + '\nimport os\n'))
        with self.assertRaises(RuntimeError):
            self.doc.applyOperation(mime.OperationWidgetPaste(
                graph, text + "\nExport('x.png')\n"))

    def testFM10CommandLineExport(self):
        fn = self.write('plain.vsz', self.UNSAFE + (
            "SetData('x',[1,2]);To(Add('page'));To(Add('graph'))\n"
            "Add('xy',xData='x',yData='x')\n"))
        out = self.path('cli.png')
        env = dict(os.environ, PYTHONPATH=ROOT, QT_QPA_PLATFORM='offscreen')
        cmd = [sys.executable, '-m', 'veusz.veusz_main']
        r = subprocess.run(cmd + ['--export', out, fn], env=env,
                           capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('--unsafe-mode', r.stderr)
        self.assertFalse(os.path.exists(out))
        r = subprocess.run(cmd + ['--unsafe-mode', '--export', out, fn],
                           env=env, capture_output=True, text=True,
                           timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(out))

##############################################################################
# lab modules

class LabTests(Case):

    def testFL29SignalGaps(self):
        from veusz.plugins import labsignal
        self.assertNumbers(
            labsignal.derivative(N.array([0, 1, N.nan, 3, 4.])),
            [1, 1, N.nan, 1, 1])
        self.assertNumbers(
            labsignal.cumulativeIntegral(N.array([1, 1, N.nan, 1, 1.])),
            [0, 1, N.nan, 3, 4])
        self.assertIn('not carried',
                      labsignal.DerivativePlugin.description_full)

    def testFL30WidthCut(self):
        from veusz.plugins import labpeaks
        x = N.linspace(0, 20, 401)
        # two overlapping peaks: the valley between them stays above
        # half height of the first
        y = N.exp(-0.5*((x-8)/1.2)**2) + N.exp(-0.5*((x-11.5)/1.2)**2)
        res = labpeaks.measurePeaks(x, y, [8., 11.5])
        self.assertEqual(len(res['position']), 2)
        self.assertTrue(N.all(res['widthcut'] == 1))
        rows = labpeaks.formatTable(res)
        self.assertIn('*', rows[1])
        y = N.exp(-0.5*((x-5)/0.5)**2) + N.exp(-0.5*((x-15)/0.5)**2)
        res = labpeaks.measurePeaks(x, y, [5., 15.])
        self.assertTrue(N.all(res['widthcut'] == 0))

if __name__ == '__main__':
    unittest.main()
