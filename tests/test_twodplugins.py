#!/usr/bin/env python3
"""Tests for the 2D dataset tools: median smoothing and the KDE limits.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_twodplugins.py
"""

import sys
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.plugins  # noqa: F401 (registers plugins)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

try:
    import scipy.ndimage  # noqa: F401
    havescipy = True
except ImportError:
    havescipy = False

def makeDoc(data):
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.SetData2D('grid', data, xrange=(0, 1), yrange=(0, 1))
    return doc, ci

@unittest.skipUnless(havescipy, 'needs scipy')
class MedianTest(unittest.TestCase):

    def median(self, data, wx, wy):
        doc, ci = makeDoc(data)
        ci.DatasetPlugin('Smooth 2D', {
            'ds_in': 'grid', 'filter': 'Median', 'widthx': wx,
            'widthy': wy, 'ds_out': 'out'})
        return N.array(doc.data['out'].data)

    def reference(self, data, wx, wy):
        from scipy.ndimage import generic_filter
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', RuntimeWarning)
            return generic_filter(
                data, N.nanmedian, size=(wy, wx), mode='nearest')

    def testOddAndEvenWindows(self):
        data = N.random.default_rng(1).random((30, 40))
        for wx, wy in ((3, 3), (4, 4), (2, 3), (5, 1)):
            out = self.median(data, wx, wy)
            self.assertTrue(
                N.allclose(out, self.reference(data, wx, wy)), (wx, wy))

    def testGapsAreSkipped(self):
        data = N.random.default_rng(2).random((20, 20))
        data[5, 5] = N.nan
        out = self.median(data, 3, 3)
        ref = self.reference(data, 3, 3)
        # the gap itself stays a gap (Keep NaN is on by default)
        self.assertTrue(N.isnan(out[5, 5]))
        ok = N.isfinite(data)
        self.assertTrue(N.allclose(out[ok], ref[ok]))

@unittest.skipUnless(havescipy, 'needs scipy')
class KDELimitTest(unittest.TestCase):

    def kde(self, n, nx, ny):
        doc = document.Document()
        ci = document.CommandInterface(doc)
        rng = N.random.default_rng(3)
        ci.SetData('x', rng.normal(size=n))
        ci.SetData('y', rng.normal(size=n))
        ci.DatasetPlugin('KDE density 2D', {
            'ds_x': 'x', 'ds_y': 'y', 'nx': nx, 'ny': ny,
            'ds_out': 'dens'})
        return doc.data['dens'].data

    def testSmallGridWorks(self):
        self.assertEqual(self.kde(100, 20, 30).shape, (30, 20))

    def testHugeGridRefused(self):
        # the plugin refuses at once instead of using up the memory
        self.assertEqual(N.size(self.kde(100, 5000, 5000)), 0)

    def testTooMuchWorkRefused(self):
        self.assertEqual(N.size(self.kde(20000, 2000, 2000)), 0)

if __name__ == '__main__':
    unittest.main()
