#!/usr/bin/env python3
"""Tests for copying and pasting widget formatting.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_formatcopy.py
"""

import sys
import unittest

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

def makeDoc():
    """Two graphs, each with axes, an xy plot and a function."""
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.SetData('x1', [1, 2, 3])
    ci.SetData('y1', [1, 4, 9])
    ci.SetData('x2', [0, 1])
    ci.SetData('y2', [5, 6])
    ci.Add('page', name='page1')
    ci.To('page1')
    ci.Add('grid', name='grid1', rows=1, columns=2)
    ci.To('grid1')
    for g, xd, yd in (('g1', 'x1', 'y1'), ('g2', 'x2', 'y2')):
        ci.Add('graph', name=g, autoadd=True)
        ci.To(g)
        ci.Add('xy', name='xy1', xData=xd, yData=yd)
        ci.Add('function', name='f1', function='x')
        ci.To('..')
    return doc, ci

def w(doc, path):
    return doc.resolveWidgetPath(None, path)

class FormatCopyTest(unittest.TestCase):

    def setUp(self):
        self.doc, self.ci = makeDoc()
        ci = self.ci
        # style the source graph
        ci.Set('/page1/grid1/g1/leftMargin', '2.5cm')
        ci.Set('/page1/grid1/g1/Background/color', 'lightyellow')
        ci.Set('/page1/grid1/g1/x/Label/size', '18pt')
        ci.Set('/page1/grid1/g1/x/label', 'Time (s)')
        ci.Set('/page1/grid1/g1/x/min', 0.)
        ci.Set('/page1/grid1/g1/x/log', True)
        ci.Set('/page1/grid1/g1/y/TickLabels/color', 'red')
        ci.Set('/page1/grid1/g1/xy1/marker', 'square')
        ci.Set('/page1/grid1/g1/xy1/markerSize', '6pt')
        ci.Set('/page1/grid1/g1/xy1/PlotLine/color', 'blue')
        ci.Set('/page1/grid1/g1/xy1/PlotLine/width', '2pt')
        ci.Set('/page1/grid1/g1/xy1/hide', True)
        ci.Set('/page1/grid1/g1/f1/Line/style', 'dashed')
        ci.Set('/page1/grid1/g1/f1/function', 'x**2')

    def paste(self, src, dests, children=True):
        fmt = document.formatcopy.collectFormat(w(self.doc, src))
        op = document.formatcopy.OperationFormatPaste(
            fmt, [w(self.doc, d) for d in dests], children=children)
        self.doc.applyOperation(op)
        return fmt

    def test_graph_with_children(self):
        self.paste('/page1/grid1/g1', ['/page1/grid1/g2'])
        g = lambda p: self.ci.Get('/page1/grid1/g2/' + p)
        self.assertEqual(g('leftMargin'), '2.5cm')
        self.assertEqual(g('Background/color'), 'lightyellow')
        self.assertEqual(g('x/Label/size'), '18pt')
        self.assertEqual(g('y/TickLabels/color'), 'red')
        self.assertEqual(g('xy1/marker'), 'square')
        self.assertEqual(g('xy1/markerSize'), '6pt')
        self.assertEqual(g('xy1/PlotLine/color'), 'blue')
        self.assertEqual(g('xy1/PlotLine/width'), '2pt')
        self.assertEqual(g('f1/Line/style'), 'dashed')

    def test_data_not_copied(self):
        self.paste('/page1/grid1/g1', ['/page1/grid1/g2'])
        g = lambda p: self.ci.Get('/page1/grid1/g2/' + p)
        self.assertEqual(g('xy1/xData'), 'x2')
        self.assertEqual(g('xy1/yData'), 'y2')
        self.assertEqual(g('f1/function'), 'x')
        self.assertEqual(g('x/label'), '')
        self.assertEqual(g('x/min'), 'Auto')
        self.assertFalse(g('x/log'))
        # visibility is not formatting
        self.assertFalse(g('xy1/hide'))

    def test_undo_redo(self):
        before = w(self.doc, '/page1/grid1/g2').getSaveText()
        self.paste('/page1/grid1/g1', ['/page1/grid1/g2'])
        after = w(self.doc, '/page1/grid1/g2').getSaveText()
        self.assertNotEqual(before, after)
        self.doc.undoOperation()
        self.assertEqual(w(self.doc, '/page1/grid1/g2').getSaveText(), before)
        self.doc.redoOperation()
        self.assertEqual(w(self.doc, '/page1/grid1/g2').getSaveText(), after)

    def test_no_children(self):
        self.paste('/page1/grid1/g1', ['/page1/grid1/g2'], children=False)
        self.assertEqual(self.ci.Get('/page1/grid1/g2/leftMargin'), '2.5cm')
        self.assertNotEqual(
            self.ci.Get('/page1/grid1/g2/xy1/marker'), 'square')

    def test_single_plotter_multiple_targets(self):
        self.ci.To('/page1/grid1/g2')
        self.ci.Add('xy', name='other', xData='x1', yData='y1')
        self.paste('/page1/grid1/g1/xy1',
                   ['/page1/grid1/g2/xy1', '/page1/grid1/g2/other'])
        for name in ('xy1', 'other'):
            self.assertEqual(
                self.ci.Get('/page1/grid1/g2/%s/PlotLine/color' % name),
                'blue')

    def test_match_by_type_when_names_differ(self):
        self.ci.Rename('/page1/grid1/g2/xy1', 'data')
        self.paste('/page1/grid1/g1', ['/page1/grid1/g2'])
        self.assertEqual(
            self.ci.Get('/page1/grid1/g2/data/marker'), 'square')

    def test_references_preserved(self):
        # default line colour links to stylesheet; make sure it stays
        # a link when the source is unchanged and the target was changed
        self.ci.Set('/page1/grid1/g2/x/Line/color', 'green')
        self.paste('/page1/grid1/g1', ['/page1/grid1/g2'])
        setn = self.doc.resolveSettingPath(None, '/page1/grid1/g2/x/Line/color')
        src = self.doc.resolveSettingPath(None, '/page1/grid1/g1/x/Line/color')
        self.assertEqual(setn.isReference(), src.isReference())
        self.assertEqual(setn.get(), src.get())

    def test_mime_roundtrip(self):
        fmt = document.formatcopy.collectFormat(w(self.doc, '/page1/grid1/g1'))
        mime = document.formatcopy.formatToMime(fmt)
        self.assertEqual(document.formatcopy.formatFromMime(mime), fmt)
        self.assertIsNone(document.formatcopy.formatFromMime(qt.QMimeData()))

    def test_malformed_clipboard(self):
        """Clipboard data of the right type but the wrong shape is
        ignored, not pasted part way."""
        import json
        fc = document.formatcopy
        good = fc.collectFormat(w(self.doc, '/page1/grid1/g1'))
        bad = [
            {'widgettype': 'graph'},
            {'widgettype': 'graph', 'settings': {}, 'children': 'x'},
            {'widgettype': 'graph', 'settings': {'a': {}}, 'children': []},
            {'widgettype': 'graph', 'settings': {'a': {'ref': 'R'}},
             'children': []},
            dict(good, children=[{'widgettype': 'axis'}]),
            [1, 2],
        ]
        for fmt in bad:
            mime = qt.QMimeData()
            mime.setData(fc.formatmime, qt.QByteArray(
                json.dumps(fmt).encode('utf-8')))
            self.assertIsNone(fc.formatFromMime(mime), fmt)

    def test_can_paste(self):
        fmt = document.formatcopy.collectFormat(w(self.doc, '/page1/grid1/g1'))
        cp = document.formatcopy.canPasteFormat
        self.assertTrue(cp(fmt, w(self.doc, '/page1/grid1/g2')))
        self.assertFalse(cp(fmt, w(self.doc, '/page1/grid1/g2/xy1')))
        self.assertFalse(cp(None, w(self.doc, '/page1/grid1/g2')))

if __name__ == '__main__':
    unittest.main()
