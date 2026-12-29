#!/usr/bin/env python3
"""Tests for the plotting conveniences: filling between two curves,
the size of the undo history and the tool offsetting curves for
waterfall plots.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_plotconveniences.py
"""

import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import plugins
from veusz import setting
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

def makeDoc():
    """Return document and interface with an empty graph."""
    doc = document.Document()
    ifc = document.CommandInterface(doc)
    ifc.To(ifc.Add('page', width='10cm', height='10cm'))
    ifc.To(ifc.Add('graph', leftMargin='0cm', rightMargin='0cm',
                   topMargin='0cm', bottomMargin='0cm'))
    return doc, ifc

def render(ifc):
    """Render first page to a QImage."""
    with tempfile.TemporaryDirectory() as tmpdir:
        fname = os.path.join(tmpdir, 'out.png')
        ifc.Export(fname, backcolor='#ffffff', dpi=50, antialias=False)
        img = qt.QImage(fname)
        img.load(fname)
        return img.copy()

def isRed(img, fx, fy):
    """Is the pixel at this fraction of the image red?

    Fractions are measured from the left and from the bottom.
    """
    col = img.pixelColor(
        int(fx*(img.width()-1)), int((1-fy)*(img.height()-1)))
    return col.red() > 200 and col.green() < 100 and col.blue() < 100

class FillBetweenTest(unittest.TestCase):
    """Filling between the plot line and a second curve."""

    def makeBand(self, filldata, **xyargs):
        doc, ifc = makeDoc()
        ifc.Set('x/min', 0.)
        ifc.Set('x/max', 10.)
        ifc.Set('y/min', 0.)
        ifc.Set('y/max', 10.)
        ifc.SetData('x', [0., 2.5, 5., 7.5, 10.])
        ifc.SetData('hi', [8., 8., 8., 8., 8.])
        ifc.SetData('lo', [4., 4., 4., 4., 4.])
        ifc.SetData('gap', [4., 4., N.nan, 4., 4.])
        ifc.Add('xy', name='band', xData='x', yData='hi', marker='none',
                **xyargs)
        ifc.To('band')
        ifc.Set('PlotLine/hide', True)
        ifc.Set('FillBelow/hide', False)
        ifc.Set('FillBelow/color', 'red')
        ifc.Set('FillBelow/fillto', 'dataset')
        ifc.Set('FillBelow/fillData', filldata)
        return doc, ifc

    def testBand(self):
        """Region between the curves is filled, and nothing else."""
        doc, ifc = self.makeBand('lo')
        img = render(ifc)
        for fx in 0.1, 0.5, 0.9:
            self.assertTrue(isRed(img, fx, 0.6))
            self.assertFalse(isRed(img, fx, 0.2))
            self.assertFalse(isRed(img, fx, 0.9))

    def testEdgeFillUnchanged(self):
        """Filling to an edge still works."""
        doc, ifc = self.makeBand('lo')
        ifc.Set('FillBelow/fillto', 'bottom')
        img = render(ifc)
        self.assertTrue(isRed(img, 0.5, 0.6))
        self.assertTrue(isRed(img, 0.5, 0.2))
        self.assertFalse(isRed(img, 0.5, 0.9))

    def testExpressionAndValue(self):
        """Fill dataset can be an expression or a single value."""
        doc, ifc = self.makeBand('lo-2')
        img = render(ifc)
        self.assertTrue(isRed(img, 0.5, 0.3))
        self.assertFalse(isRed(img, 0.5, 0.1))

        ifc.Set('FillBelow/fillData', [6.])
        img = render(ifc)
        self.assertTrue(isRed(img, 0.5, 0.7))
        self.assertFalse(isRed(img, 0.5, 0.5))

    def testGap(self):
        """A gap in the second curve leaves a gap in the fill only."""
        doc, ifc = self.makeBand('gap')
        img = render(ifc)
        self.assertTrue(isRed(img, 0.1, 0.6))
        self.assertFalse(isRed(img, 0.5, 0.6))
        self.assertTrue(isRed(img, 0.9, 0.6))

    def testNoData(self):
        """Missing or unsuitable fill data draws nothing, without error."""
        for val in '', 'doesnotexist', 'sin(':
            doc, ifc = self.makeBand(val)
            img = render(ifc)
            self.assertFalse(isRed(img, 0.5, 0.6))

    def testStepsAndBezier(self):
        """Stepped and curved lines fill too."""
        for args in (
                {'PlotLine__steps': 'centre'},
                {'PlotLine__steps': 'left'},
                {'PlotLine__interpType': 'loose-Bezier'}):
            doc, ifc = self.makeBand('lo')
            for key, val in args.items():
                ifc.Set(key.replace('__', '/'), val)
            img = render(ifc)
            self.assertTrue(isRed(img, 0.5, 0.6), args)
            self.assertFalse(isRed(img, 0.5, 0.2), args)

    def testAxisRange(self):
        """Automatic axis range includes the second curve."""
        doc, ifc = makeDoc()
        ifc.SetData('x', [0., 1., 2.])
        ifc.SetData('y', [5., 6., 5.])
        ifc.SetData('lo', [-20., 1., 2.])
        ifc.Add('xy', name='band', xData='x', yData='y')
        ifc.Set('band/FillBelow/fillData', 'lo')
        ifc.Set('band/FillBelow/fillto', 'dataset')
        ifc.Set('y/log', False)

        def yrange():
            render(ifc)
            return doc.resolveWidgetPath(
                None, '/page1/graph1/y').getPlottedRange()

        # fill is hidden, so curve is not included
        self.assertGreaterEqual(yrange()[0], 0.)
        ifc.Set('band/FillBelow/hide', False)
        self.assertLessEqual(yrange()[0], -20.)

    def testSaveLoad(self):
        """Settings are saved and loaded."""
        doc, ifc = self.makeBand('lo')
        with tempfile.TemporaryDirectory() as tmpdir:
            fname = os.path.join(tmpdir, 'out.vsz')
            ifc.Save(fname)
            doc2 = document.Document()
            doc2.load(fname)
        ifc2 = document.CommandInterface(doc2)
        self.assertEqual(
            ifc2.Get('/page1/graph1/band/FillBelow/fillto'), 'dataset')
        self.assertEqual(
            ifc2.Get('/page1/graph1/band/FillBelow/fillData'), 'lo')
        self.assertTrue(isRed(render(ifc2), 0.5, 0.6))

class UndoDepthTest(unittest.TestCase):
    """Size of undo history is a preference."""

    def setUp(self):
        self.saved = setting.settingdb['undo_depth']

    def tearDown(self):
        setting.settingdb['undo_depth'] = self.saved

    def edit(self, num):
        doc, ifc = makeDoc()
        doc.clearHistory()
        for i in range(num):
            ifc.Set('leftMargin', '%dcm' % i)
        return doc, ifc

    def testDefault(self):
        """More than the old limit of 10 operations are kept."""
        self.assertEqual(setting.settingdb['undo_depth'], 50)
        doc, ifc = self.edit(60)
        self.assertEqual(len(doc.historyundo), 50)

        # and they can all be undone
        while doc.canUndo():
            doc.undoOperation()
        self.assertEqual(ifc.Get('leftMargin'), '9cm')

    def testPreference(self):
        """Changing the preference changes the size."""
        setting.settingdb['undo_depth'] = 3
        doc, ifc = self.edit(10)
        self.assertEqual(len(doc.historyundo), 3)

        setting.settingdb['undo_depth'] = 200
        for i in range(150):
            ifc.Set('leftMargin', '%dcm' % i)
        self.assertEqual(len(doc.historyundo), 153)

    def testBadValue(self):
        """A broken preference does not stop editing."""
        for bad in 0, -5, 'lots', None:
            setting.settingdb['undo_depth'] = bad
            doc, ifc = self.edit(5)
            self.assertGreaterEqual(len(doc.historyundo), 1)

    def testRedo(self):
        """Redo still works after trimming."""
        setting.settingdb['undo_depth'] = 4
        doc, ifc = self.edit(8)
        doc.undoOperation()
        doc.undoOperation()
        self.assertEqual(ifc.Get('leftMargin'), '5cm')
        doc.redoOperation()
        self.assertEqual(ifc.Get('leftMargin'), '6cm')
        self.assertEqual(len(doc.historyundo), 3)

class OffsetCurvesTest(unittest.TestCase):
    """The tool offsetting curves for waterfall plots."""

    def getPlugin(self):
        for kls in plugins.toolspluginregistry:
            if kls.name == 'Lab offset curves':
                return kls
        self.fail('plugin not registered')

    def makeSpectra(self, num=10):
        doc, ifc = makeDoc()
        x = N.linspace(400., 700., 31)
        ifc.SetData('wl', x)
        for i in range(num):
            y = N.exp(-0.5*((x-(450+20*i))/30.)**2)
            ifc.SetData(
                'A%02d' % i, y,
                symerr=N.full(len(x), 0.05) if i == 3 else None)
            ifc.Add('xy', name='s%02d' % i, xData='wl',
                    yData='A%02d' % i, key='run %d' % i)
        return doc, ifc

    def run_(self, doc, **fields):
        f = {
            'widget': '/page1/graph1', 'names': '*', 'ystep': 'Auto',
            'xstep': 0., 'labels': False,
        }
        f.update(fields)
        doc.applyOperation(
            document.OperationToolsPlugin(self.getPlugin()(), f))

    def offsets(self, doc, ifc, num=10, axis='y'):
        """Offsets of the data plotted from the original data."""
        out = []
        for i in range(num):
            name = ifc.Get('/page1/graph1/s%02d/%sData' % (i, axis))
            orig = 'wl' if axis == 'x' else 'A%02d' % i
            diff = doc.data[name].data - doc.data[orig].data
            self.assertAlmostEqual(float(N.ptp(diff)), 0.)
            out.append(float(diff[0]))
        return out

    def testMenu(self):
        self.assertEqual(self.getPlugin().menu[0], plugins.labdeps.LAB_MENU)

    def testTenSpectra(self):
        """Ten spectra are offset in one step, which can be undone."""
        doc, ifc = self.makeSpectra()
        before = len(doc.historyundo)
        self.run_(doc, ystep=0.5)
        N.testing.assert_allclose(
            self.offsets(doc, ifc), [0.5*i for i in range(10)])
        # original data are untouched
        self.assertAlmostEqual(float(doc.data['A09'].data.max()), 1., 2)
        # first curve still plots the original
        self.assertEqual(ifc.Get('/page1/graph1/s00/yData'), 'A00')
        # error bars come along
        N.testing.assert_allclose(doc.data['A03_offset'].serr, 0.05)
        self.assertIsNone(doc.data['A04_offset'].serr)

        self.assertEqual(len(doc.historyundo), before+1)
        doc.undoOperation()
        self.assertEqual(ifc.Get('/page1/graph1/s05/yData'), 'A05')
        self.assertNotIn('A05_offset', doc.data)

    def testReload(self):
        """Offsets are kept in a saved document."""
        doc, ifc = self.makeSpectra()
        self.run_(doc, ystep=0.5, xstep=10., labels=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            fname = os.path.join(tmpdir, 'out.vsz')
            ifc.Save(fname)
            doc2 = document.Document()
            doc2.load(fname)
        ifc2 = document.CommandInterface(doc2)
        N.testing.assert_allclose(
            self.offsets(doc2, ifc2), [0.5*i for i in range(10)])
        N.testing.assert_allclose(
            self.offsets(doc2, ifc2, axis='x'), [10.*i for i in range(10)])
        self.assertIn('offsetlabel_s04', ifc2.GetChildren('/page1/graph1'))

        # and follow changes to the original data
        ifc2.SetData('A02', doc2.data['A02'].data*2)
        N.testing.assert_allclose(
            self.offsets(doc2, ifc2), [0.5*i for i in range(10)])

    def testAuto(self):
        """Auto step is the height of the tallest curve."""
        doc, ifc = self.makeSpectra(num=4)
        ifc.SetData('A02', doc.data['A02'].data*3)
        self.run_(doc)
        N.testing.assert_allclose(
            self.offsets(doc, ifc, num=4), [0., 3., 6., 9.], rtol=0.02)

    def testRerunAndReset(self):
        """Running again replaces the offsets; zero steps remove them."""
        doc, ifc = self.makeSpectra()
        self.run_(doc, ystep=0.5, xstep=5., labels=True)
        self.run_(doc, ystep=-2., xstep=0.)
        N.testing.assert_allclose(
            self.offsets(doc, ifc), [-2.*i for i in range(10)])
        # x offsets and labels have gone, with no datasets left behind
        self.assertEqual(ifc.Get('/page1/graph1/s07/xData'), 'wl')
        self.assertEqual(
            sorted(doc.data),
            sorted(['wl'] + ['A%02d' % i for i in range(10)] +
                   ['A%02d_offset' % i for i in range(1, 10)]))
        self.assertFalse(any(
            n.startswith('offsetlabel')
            for n in ifc.GetChildren('/page1/graph1')))

        self.run_(doc, ystep=0., xstep=0.)
        self.assertEqual(
            sorted(doc.data),
            sorted(['wl'] + ['A%02d' % i for i in range(10)]))
        self.assertEqual(ifc.Get('/page1/graph1/s07/yData'), 'A07')

    def testLabels(self):
        """Labels sit at the right-hand ends of the shifted curves."""
        doc, ifc = self.makeSpectra()
        self.run_(doc, ystep=0.5, xstep=10., labels=True)
        path = '/page1/graph1/offsetlabel_s04'
        self.assertEqual(ifc.Get(path + '/label'), 'run 4')
        self.assertEqual(ifc.Get(path + '/positioning'), 'axes')
        N.testing.assert_allclose(ifc.Get(path + '/xPos'), [740.])
        # just above the end of the curve
        yend = float(doc.data['A04'].data[-1]) + 2.
        ypos = ifc.Get(path + '/yPos')[0]
        self.assertGreater(ypos, yend)
        self.assertLess(ypos, yend + 0.2)

        # with no key text, the dataset name is used
        ifc.Set('/page1/graph1/s04/key', '')
        self.run_(doc, ystep=0.5, labels=True)
        self.assertEqual(ifc.Get(path + '/label'), 'A04')

    def testSelection(self):
        """Curves can be picked by name; hidden ones are skipped; a
        curve given as the widget means its graph."""
        doc, ifc = self.makeSpectra(num=6)
        ifc.Set('/page1/graph1/s01/hide', True)
        self.run_(doc, widget='/page1/graph1/s03', names='s00, s01, s0[2-4]',
                  ystep=1.)
        vals = [ifc.Get('/page1/graph1/s%02d/yData' % i) for i in range(6)]
        self.assertEqual(
            vals, ['A00', 'A01', 'A02_offset', 'A03_offset', 'A04_offset',
                   'A05'])
        self.assertAlmostEqual(
            float((doc.data['A04_offset'].data-doc.data['A04'].data)[0]), 3.)

    def testExpressionsAndIndex(self):
        """Curves plotting expressions, lists of values or with no x
        data can be shifted and put back."""
        doc, ifc = makeDoc()
        ifc.SetData('a', [1., 2., 3.])
        ifc.Add('xy', name='c0', yData='a')
        ifc.Add('xy', name='c1', yData='a*2')
        ifc.Add('xy', name='c2', xData=[1., 2., 4.], yData='a')
        self.run_(doc, ystep=10., xstep=1.)
        g = '/page1/graph1/'
        N.testing.assert_allclose(
            doc.data[ifc.Get(g+'c1/yData')].data, [12., 14., 16.])
        N.testing.assert_allclose(
            doc.data[ifc.Get(g+'c1/xData')].data, [2., 3., 4.])
        N.testing.assert_allclose(
            doc.data[ifc.Get(g+'c2/yData')].data, [21., 22., 23.])
        N.testing.assert_allclose(
            doc.data[ifc.Get(g+'c2/xData')].data, [3., 4., 6.])

        self.run_(doc, ystep=0., xstep=0.)
        self.assertEqual(ifc.Get(g+'c1/yData'), 'a*2')
        self.assertEqual(ifc.Get(g+'c1/xData'), '')
        self.assertEqual(ifc.Get(g+'c2/xData'), [1., 2., 4.])
        self.assertEqual(sorted(doc.data), ['a'])

    def testNothingToDo(self):
        doc, ifc = makeDoc()
        with self.assertRaises(plugins.ToolsPluginException):
            self.run_(doc)

if __name__ == '__main__':
    unittest.main()
