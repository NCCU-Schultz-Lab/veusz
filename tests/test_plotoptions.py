#!/usr/bin/env python3
"""Tests for the contour, image and colorbar options, page background
and transparent export.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_plotoptions.py
"""

import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz.widgets import image as imagemod
import veusz.widgets  # noqa: F401 (registers widget types)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

def makeDoc():
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.To(ci.Add('page', width='6cm', height='6cm'))
    ci.To(ci.Add('graph', name='graph1'))
    return doc, ci

def export(ci, **args):
    with tempfile.TemporaryDirectory() as tmp:
        fn = os.path.join(tmp, 'p.png')
        ci.Export(fn, dpi=40, antialias=False, **args)
        img = qt.QImage(fn)
        return img.copy()

class PageBackgroundTest(unittest.TestCase):
    """The page background and transparent export."""

    def test_background_drawn(self):
        doc, ci = makeDoc()
        ci.Set('/pageBackground', 'red')
        img = export(ci, backcolor='#ffffff')
        c = img.pixelColor(1, 1)
        self.assertEqual((c.red(), c.green(), c.blue()), (255, 0, 0))

    def test_transparent(self):
        doc, ci = makeDoc()
        ci.Set('/pageBackground', 'red')
        img = export(ci, transparent=True)
        self.assertEqual(img.pixelColor(1, 1).alpha(), 0)
        # inside the graph too (no graph background)
        self.assertEqual(
            img.pixelColor(img.width()//2, img.height()//2).alpha(), 0)

class CellLabelTest(unittest.TestCase):
    """Cell labels are skipped for very large images."""

    def test_limit(self):
        doc, ci = makeDoc()
        logged = []
        doc.sigLog.connect(logged.append)
        n = int(N.sqrt(imagemod.MAX_CELL_LABELS)) + 5
        ci.SetData2D('big', N.arange(n*n, dtype=float).reshape(n, n))
        ci.Add('image', name='im', data='big')
        ci.Set('im/CellLabels/hide', False)
        export(ci)
        self.assertTrue(any('cell labels are only drawn' in m
                            for m in logged), logged)

    def test_small_drawn(self):
        doc, ci = makeDoc()
        ci.SetData2D('m', N.array([[1., 2.], [3., 4.]]))
        ci.Add('image', name='im', data='m', colorMap='grey')
        plain = export(ci)
        ci.Set('im/CellLabels/hide', False)
        labelled = export(ci)
        self.assertNotEqual(plain, labelled)

class ColorbarScaleTest(unittest.TestCase):
    """A colorbar of a non-linear image knows its scale before it is
    first drawn."""

    def test_before_draw(self):
        doc, ci = makeDoc()
        ci.SetData2D('m', N.array([[-5., 0.], [2., 10.]]))
        ci.Add('image', name='im', data='m', colorScaling='symlog',
               scaleLinWidth=0.5)
        ci.Add('colorbar', name='cb', widgetName='im')
        cb = doc.resolveWidgetPath(None, '/page1/graph1/cb')
        self.assertEqual(cb._cbscale, ('symlog', 0., 0.5))
        self.assertFalse(cb.isLinear())
        ci.Set('im/colorScaling', 'linear')
        self.assertIsNone(cb._cbscale)

if __name__ == '__main__':
    unittest.main()
