#!/usr/bin/env python3
"""Tests for building a 2D dataset from x, y and z columns
(Data > Create 2D > from x, y, z, or SetData2DExpressionXYZ).

No point may be lost by merging distinct coordinates.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_xyzgrid.py
"""

import sys
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz.datasets import expression
import veusz.widgets  # noqa: F401 (registers widget types)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

def grid2d(xv, yv, noise=0., seed=1):
    """Build a 2D dataset from the grid xv by yv; z = x + 10*y."""
    xg, yg = N.meshgrid(N.asarray(xv, float), N.asarray(yv, float))
    z = (xg + 10*yg).ravel()
    x = xg.ravel()
    y = yg.ravel()
    if noise:
        rng = N.random.default_rng(seed)
        x = x + rng.uniform(-noise, noise, x.shape)
        y = y + rng.uniform(-noise, noise, y.shape)
    doc = document.Document()
    ifc = document.CommandInterface(doc)
    ifc.SetData('x', x)
    ifc.SetData('y', y)
    ifc.SetData('z', z)
    ifc.SetData2DExpressionXYZ('g', 'x', 'y', 'z', linked=True)
    return doc, doc.data['g'], z

class XYZGridTest(unittest.TestCase):

    def assertAllKept(self, ds, z):
        d = ds.data
        self.assertEqual(int(N.isfinite(d).sum()), len(z))
        self.assertEqual(sorted(d[N.isfinite(d)]), sorted(z))

    def testRegular(self):
        doc, ds, z = grid2d(N.arange(5.), N.arange(4.))
        self.assertEqual(ds.data.shape, (4, 5))
        self.assertAllKept(ds, z)
        self.assertEqual(ds.xrange, (-0.5, 4.5))

    def testWideGap(self):
        # regular steps of 0.1 with a wide gap: wide grid, nothing lost
        xv = N.concatenate([N.arange(5)*0.1, 6.5 + N.arange(6)*0.1])
        doc, ds, z = grid2d(xv, N.arange(3.))
        self.assertEqual(ds.data.shape, (3, 71))
        self.assertAllKept(ds, z)

    def testOutlierColumn(self):
        doc, ds, z = grid2d([0., 1., 2., 100.], [0., 1.])
        self.assertEqual(ds.data.shape, (2, 101))
        self.assertAllKept(ds, z)

    def testCloseColumns(self):
        # two close but distinct columns are not merged
        doc, ds, z = grid2d([0., 0.001, 1., 2., 3.], [0., 1.])
        self.assertEqual(ds.data.shape, (2, 3001))
        self.assertAllKept(ds, z)

    def testNoisyCoordinates(self):
        # instrument noise is still merged when no point is lost
        doc, ds, z = grid2d(N.arange(6.)*0.1, N.arange(4.), noise=1e-5)
        self.assertEqual(ds.data.shape, (4, 6))
        self.assertAllKept(ds, z)

    def testIrregular(self):
        # steps that are not multiples of each other: irregular grid
        doc, ds, z = grid2d([0., 1., 2.5, 7.], [0., 1., 3.3])
        self.assertEqual(ds.data.shape, (3, 4))
        self.assertAllKept(ds, z)
        self.assertEqual(list(ds.xcent), [0., 1., 2.5, 7.])

    def testDuplicatePointsWarn(self):
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        logged = []
        doc.sigLog.connect(logged.append)
        ifc.SetData('x', [0., 1., 0., 1., 1.])
        ifc.SetData('y', [0., 0., 1., 1., 1.])
        ifc.SetData('z', [1., 2., 3., 4., 5.])
        ifc.SetData2DExpressionXYZ('g', 'x', 'y', 'z', linked=True)
        d = doc.data['g'].data
        self.assertEqual(d.shape, (2, 2))
        self.assertEqual(d[1, 1], 5.)
        self.assertTrue(any('1 points' in m for m in logged), logged)

    def testGridAxisStrict(self):
        c, idx, reg = expression.getGridAxis(
            [0., 0.001, 1.], tolerant=False)
        self.assertEqual(len(N.unique(idx)), 3)

if __name__ == '__main__':
    unittest.main()
