#!/usr/bin/env python3
"""Tests that data are not changed by saving, reloading, CSV import or
PDF export.

They cover four things:
 - a saved .vsz document holds every number of its datasets exactly
 - a linked import keeps options which are off, zero or empty when
   the document is saved and loaded again
 - a blank cell in a CSV file does not move the later values of its
   column up a row
 - a PDF is drawn at full size whatever resolution is asked for

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_datafidelity.py
"""

import os
import re
import shutil
import sys
import tempfile
import unittest
import zlib

import numpy as N

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.document import loader

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

try:
    import openpyxl
except ImportError:
    openpyxl = None

def newDoc():
    doc = document.Document()
    return doc, document.CommandInterface(doc)

class TempDirCase(unittest.TestCase):
    """Test case with a temporary directory to write files in."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix='veusz-fidelity-')

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def path(self, name):
        return os.path.join(self.tmpdir, name)

    def write(self, name, text, encoding='utf-8'):
        filename = self.path(name)
        with open(filename, 'w', encoding=encoding, newline='') as f:
            f.write(text)
        return filename

    def saveAndLoad(self, ci, name='doc.vsz'):
        """Save the document of ci, and return the saved text and a
        new document loaded from it."""
        filename = self.path(name)
        ci.Save(filename)
        with open(filename, encoding='utf-8') as f:
            text = f.read()
        newdoc = document.Document()
        loader.loadDocument(newdoc, filename, callbackunsafe=lambda: True)
        return text, newdoc

    def assertSameValues(self, a, b, msg=None):
        """Are the values identical, bit for bit (nan equal to nan)?"""
        a = N.asarray(a, dtype=N.float64)
        b = N.asarray(b, dtype=N.float64)
        self.assertEqual(a.shape, b.shape, msg)
        self.assertTrue(N.array_equal(a, b, equal_nan=True), msg)
        self.assertTrue(N.array_equal(N.signbit(a), N.signbit(b)), msg)

##############################################################################

# values which need more than the 7 figures which used to be kept
AWKWARD = [
    1000000.1, 1000000.2, 632.8162345, 1.23456789012e-7, 1700000123.,
    0.1, 1/3., -2/3., 1e22, 1.7976931348623157e308, 5e-324,
    2.2250738585072014e-308, 123456789012345.67, 0., -0.,
    N.nan, N.inf, -N.inf,
]

class SavePrecisionTest(TempDirCase):
    """Datasets come back from a saved .vsz exactly as they were."""

    def test1D(self):
        doc, ci = newDoc()
        n = len(AWKWARD)
        ci.SetData('plain', AWKWARD)
        ci.SetData(
            'sym', AWKWARD, symerr=[0.1+i*1e-12 for i in range(n)])
        ci.SetData(
            'asym', AWKWARD,
            poserr=[1/7.+i for i in range(n)],
            negerr=[-1/9.-i for i in range(n)])
        text, newdoc = self.saveAndLoad(ci)
        for name in ('plain', 'sym', 'asym'):
            for col in ('data', 'serr', 'perr', 'nerr'):
                old = getattr(doc.data[name], col)
                new = getattr(newdoc.data[name], col)
                if old is None:
                    self.assertIsNone(new, (name, col))
                else:
                    self.assertSameValues(old, new, (name, col))

    def testCloseValuesStayDifferent(self):
        doc, ci = newDoc()
        ci.SetData('x', [1000000.1, 1000000.2])
        text, newdoc = self.saveAndLoad(ci)
        new = newdoc.data['x'].data
        self.assertNotEqual(new[0], new[1])
        self.assertEqual(new.tolist(), [1000000.1, 1000000.2])

    def testShortNumbersAreWrittenShort(self):
        """The text is the shortest which gives the number back."""
        doc, ci = newDoc()
        ci.SetData('x', [0.1, 2.5, 1000., 1e-7], symerr=[0.5, 0.5, 0.5, 0.5])
        text, newdoc = self.saveAndLoad(ci)
        self.assertIn(
            "ImportString('x(numeric),+-','''\n"
            "0.1 0.5\n2.5 0.5\n1000.0 0.5\n1e-07 0.5\n''')\n", text)

    def test2D(self):
        doc, ci = newDoc()
        data = N.array([[1/3., 2e10+0.5, 1e-9], [N.nan, 4., 1000000.1]])
        ci.SetData2D(
            'ranges', data, xrange=(1000.0001, 1000.0002), yrange=(-1/3., 7))
        ci.SetData2D(
            'cents', data, xcent=[0.1, 0.7, 12345.678901234],
            ycent=[1e-5, 2.123456789012])
        ci.SetData2D(
            'edges', data, xedge=[0.1, 0.25, 0.7, 12345.678901234],
            yedge=[1e-5, 2.123456789012, 9.])
        text, newdoc = self.saveAndLoad(ci)
        for name in ('ranges', 'cents', 'edges'):
            old, new = doc.data[name], newdoc.data[name]
            self.assertSameValues(old.data, new.data, name)
            for attr in ('xrange', 'yrange', 'xcent', 'ycent',
                         'xedge', 'yedge'):
                oldv, newv = getattr(old, attr), getattr(new, attr)
                if oldv is None:
                    self.assertIsNone(newv, (name, attr))
                else:
                    self.assertSameValues(oldv, newv, (name, attr))
        # the case in the audit: a narrow range must not collapse
        self.assertEqual(
            tuple(newdoc.data['ranges'].xrange), (1000.0001, 1000.0002))

    def testND(self):
        doc, ci = newDoc()
        cube = N.arange(24.).reshape(2, 3, 4)/7. + 1000000.
        flat = N.arange(6.).reshape(1, 6)/7.
        ci.SetDataND('cube', cube)
        ci.SetDataND('flat', flat)
        text, newdoc = self.saveAndLoad(ci)
        self.assertSameValues(cube, newdoc.data['cube'].data)
        self.assertSameValues(flat, newdoc.data['flat'].data)

    def testOldFilesStillLoad(self):
        """A document written in the old 7 figure form loads as before."""
        filename = self.write(
            'old.vsz',
            "ImportString('x(numeric),+-','''\n"
            "1.000000e+06 1.000000e-01\n"
            "6.328162e+02 nan\n"
            "inf inf\n"
            "''')\n"
            "ImportString2D('img', '''\n"
            "xrange 1.000000e+00 2.000000e+00\n"
            "yrange 0.000000e+00 1.000000e+00\n"
            "1.000000e+00 2.000000e+00\n"
            "3.000000e+00 4.000000e+00\n"
            "''')\n")
        doc = document.Document()
        loader.loadDocument(doc, filename, callbackunsafe=lambda: True)
        self.assertSameValues(doc.data['x'].data, [1e6, 632.8162, N.inf])
        self.assertSameValues(doc.data['x'].serr, [0.1, N.nan, N.inf])
        # the first row of the text is the last row of the data
        self.assertSameValues(doc.data['img'].data, [[3, 4], [1, 2]])
        self.assertEqual(tuple(doc.data['img'].xrange), (1., 2.))

    def testSavedTwiceIsIdentical(self):
        """Saving a reloaded document writes the same data text."""
        doc, ci = newDoc()
        ci.SetData('x', AWKWARD, symerr=AWKWARD)
        ci.SetData2D('img', N.array([[1/3., 2.], [3., N.nan]]))
        text1, newdoc = self.saveAndLoad(ci, 'one.vsz')
        text2, newdoc2 = self.saveAndLoad(
            document.CommandInterface(newdoc), 'two.vsz')
        strip = lambda t: [
            line for line in t.split('\n') if not line.startswith('#')]
        self.assertEqual(strip(text1), strip(text2))

##############################################################################

class LinkedImportOptionsTest(TempDirCase):
    """Options of a linked import survive saving and loading."""

    def dataOf(self, doc):
        out = {}
        for name, ds in doc.data.items():
            data = ds.data
            out[name] = data.tolist() if hasattr(data, 'tolist') else list(data)
        return out

    def testPluginBooleanOff(self):
        """Lab CSV with a tick box unticked (units not put in names)."""
        filename = self.write(
            'units.csv', 'time,signal\ns,mV\n1,10\n2,20\n3,30\n')
        doc, ci = newDoc()
        ci.ImportFilePlugin(
            'Lab CSV', filename, linked=True,
            header_rows='2', units_in_name=False)
        self.assertEqual(sorted(doc.data), ['signal', 'time'])
        text, newdoc = self.saveAndLoad(ci)
        self.assertIn('units_in_name=False', text)
        self.assertEqual(self.dataOf(newdoc), self.dataOf(doc))

    def testPluginZeroAndEmpty(self):
        """Lab CSV with a number set to 0 and a text option emptied."""
        filename = self.write('plain.csv', '1,10\n2,20\n3,30\n')
        doc, ci = newDoc()
        ci.ImportFilePlugin(
            'Lab CSV', filename, linked=True,
            header_rows='0', skip_lines=0, header_roles='',
            detect_dates=False, import_text=False)
        before = self.dataOf(doc)
        self.assertEqual(len(before), 2)
        text, newdoc = self.saveAndLoad(ci)
        for arg in ("skip_lines=0", "header_roles=''",
                    "detect_dates=False", "import_text=False"):
            self.assertIn(arg, text)
        self.assertEqual(self.dataOf(newdoc), before)

    @unittest.skipIf(openpyxl is None, 'openpyxl is not installed')
    def testExcelNoHeaderRow(self):
        """The case in the audit: a sheet without a header row."""
        filename = self.path('nohdr.xlsx')
        wb = openpyxl.Workbook()
        for row in ((1, 10), (2, 20), (3, 30)):
            wb.active.append(row)
        wb.save(filename)

        doc, ci = newDoc()
        ci.ImportFilePlugin(
            'Lab Excel workbook (.xlsx)', filename, linked=True, namerow=0)
        before = self.dataOf(doc)
        self.assertEqual(before, {'A': [1., 2., 3.], 'B': [10., 20., 30.]})
        text, newdoc = self.saveAndLoad(ci)
        self.assertIn('namerow=0', text)
        self.assertEqual(self.dataOf(newdoc), before)

    def testPluginReloadKeepsOptions(self):
        """Reloading linked data uses the same options too."""
        filename = self.write(
            'units.csv', 'time,signal\ns,mV\n1,10\n2,20\n')
        doc, ci = newDoc()
        ci.ImportFilePlugin(
            'Lab CSV', filename, linked=True,
            header_rows='2', units_in_name=False)
        text, newdoc = self.saveAndLoad(ci)
        self.write('units.csv', 'time,signal\ns,mV\n1,10\n2,20\n3,30\n')
        document.CommandInterface(newdoc).ReloadData()
        self.assertEqual(
            self.dataOf(newdoc),
            {'time': [1., 2., 3.], 'signal': [10., 20., 30.]})

    def testStandardImportLinesUnchanged(self):
        """Imports with default options are saved as they always were."""
        csvname = self.write('a.csv', 'x,y\n1,2\n3,4\n')
        txtname = self.write('a.txt', '1 2\n3 4\n')
        doc, ci = newDoc()
        ci.ImportFileCSV(csvname, linked=True)
        ci.ImportFile(txtname, 'p q', linked=True, renames={})
        text, newdoc = self.saveAndLoad(ci)
        self.assertIn("ImportFileCSV('a.csv', linked=True)\n", text)
        self.assertIn("ImportFile('a.txt', 'p q', linked=True)\n", text)
        self.assertEqual(self.dataOf(newdoc), self.dataOf(doc))

    def testStandardImportNonDefaults(self):
        """Options changed from their default are written and kept."""
        csvname = self.write('b.csv', 'junk\nx;y\n1;\n3;4\n')
        doc, ci = newDoc()
        ci.ImportFileCSV(
            csvname, linked=True, delimiter=';', rowsignore=1,
            blanksaredata=True, headermode='1st', dsprefix='p_')
        text, newdoc = self.saveAndLoad(ci)
        for arg in ("delimiter=';'", 'rowsignore=1', 'blanksaredata=True',
                    "headermode='1st'", "dsprefix='p_'"):
            self.assertIn(arg, text)
        self.assertEqual(sorted(newdoc.data), ['p_x', 'p_y'])
        self.assertSameValues(newdoc.data['p_y'].data, [N.nan, 4.])

##############################################################################

class CSVBlankCellTest(TempDirCase):
    """Blank cells in the standard CSV import keep the rows in step."""

    def read(self, text, **args):
        filename = self.write('blank.csv', text)
        doc, ci = newDoc()
        ci.ImportFileCSV(filename, **args)
        return doc.data

    def testBlankInsideColumn(self):
        """The case in the audit."""
        data = self.read('x,y\n1,10\n2,\n3,30\n4,40\n')
        self.assertSameValues(data['x'].data, [1, 2, 3, 4])
        self.assertSameValues(data['y'].data, [10, N.nan, 30, 40])

    def testBlankAtTopOfColumn(self):
        data = self.read('x,y\n1,\n2,\n3,30\n4,40\n')
        self.assertSameValues(data['x'].data, [1, 2, 3, 4])
        self.assertSameValues(data['y'].data, [N.nan, N.nan, 30, 40])

    def testBlanksAtEndAreLeftOut(self):
        """Columns of different lengths are not padded."""
        data = self.read('x,y\n1,10\n2,20\n3,\n4,\n')
        self.assertSameValues(data['x'].data, [1, 2, 3, 4])
        self.assertSameValues(data['y'].data, [10, 20])

    def testShortRows(self):
        """A row with too few cells counts as blank in the others."""
        data = self.read('x,y,z\n1,10,100\n2\n3,30,300\n')
        self.assertSameValues(data['x'].data, [1, 2, 3])
        self.assertSameValues(data['y'].data, [10, N.nan, 30])
        self.assertSameValues(data['z'].data, [100, N.nan, 300])

    def testWholeBlankRowsAreLeftOut(self):
        """A spacer row does not add a point, as before."""
        data = self.read('x,y\n1,10\n,\n2,20\n\n3,30\n')
        self.assertSameValues(data['x'].data, [1, 2, 3])
        self.assertSameValues(data['y'].data, [10, 20, 30])

    def testErrorColumns(self):
        """An error bar stays with its own point."""
        data = self.read(
            'x,+-,y,+,-\n'
            '1,0.1,10,1,-1\n'
            '2,,20,2,-2\n'
            '3,0.3,30,,-3\n'
            '4,0.4,40,4,-4\n')
        self.assertSameValues(data['x'].data, [1, 2, 3, 4])
        self.assertSameValues(data['x'].serr, [0.1, N.nan, 0.3, 0.4])
        self.assertSameValues(data['y'].data, [10, 20, 30, 40])
        self.assertSameValues(data['y'].perr, [1, 2, N.nan, 4])
        self.assertSameValues(data['y'].nerr, [-1, -2, -3, -4])

    def testSingleHeaderMode(self):
        data = self.read(
            'x,y,t(text)\n1,10,a\n2,,\n3,bad,c\n4,40,d\n', headermode='1st')
        self.assertSameValues(data['x'].data, [1, 2, 3, 4])
        self.assertSameValues(data['y'].data, [10, N.nan, N.nan, 40])
        self.assertEqual(list(data['t'].data), ['a', '', 'c', 'd'])

    def testNoHeaderMode(self):
        data = self.read('1,10\n2,\n3,30\n', headermode='none')
        names = sorted(data)
        self.assertSameValues(data[names[0]].data, [1, 2, 3])
        self.assertSameValues(data[names[1]].data, [10, N.nan, 30])

    def testDateColumn(self):
        data = self.read(
            'd(date),y\n2020-01-01,1\n,2\n2020-01-03,3\n')
        dates = data['d'].data
        self.assertEqual(len(dates), 3)
        self.assertTrue(N.isnan(dates[1]))
        self.assertEqual(dates[2]-dates[0], 2*86400.)
        self.assertSameValues(data['y'].data, [1, 2, 3])

    def testBlocksBelowEachOther(self):
        """A new header starts a new dataset, without leftover blanks."""
        data = self.read('a,b\n1,2\n3,\n,\nc,d\n5,6\n')
        self.assertSameValues(data['a'].data, [1, 3])
        self.assertSameValues(data['b'].data, [2])
        self.assertSameValues(data['c'].data, [5])
        self.assertSameValues(data['d'].data, [6])

    def testDataInRows(self):
        data = self.read('x,1,2,,4\ny,10,,30,40\n', readrows=True)
        self.assertSameValues(data['x'].data, [1, 2, N.nan, 4])
        self.assertSameValues(data['y'].data, [10, N.nan, 30, 40])

    def testBlanksAreDataUnchanged(self):
        """The 'treat blanks as data values' option works as before:
        every blank cell below the header is a value."""
        data = self.read(
            'x,y\n1,\n2,20\n,\n3,30\n4,\n', blanksaredata=True)
        self.assertSameValues(data['x'].data, [1, 2, N.nan, 3, 4])
        self.assertSameValues(data['y'].data, [N.nan, 20, N.nan, 30, N.nan])

    def testNoBlanksUnchanged(self):
        data = self.read('x,y\n1,10\n2,20\n')
        self.assertSameValues(data['x'].data, [1, 2])
        self.assertSameValues(data['y'].data, [10, 20])

##############################################################################

def pdfPageTransforms(filename):
    """Return the first coordinate transform (six numbers) of each
    drawing stream in a PDF file written by Qt."""
    with open(filename, 'rb') as f:
        raw = f.read()
    out = []
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, re.S):
        try:
            stream = zlib.decompress(m.group(1))
        except zlib.error:
            continue
        cm = re.search(
            rb'(-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) '
            rb'(-?[\d.]+) (-?[\d.]+) cm\b', stream)
        if cm:
            out.append(tuple(float(v) for v in cm.groups()))
    return out

def pdfPageSize(filename):
    """Return width and height in points of the first page."""
    with open(filename, 'rb') as f:
        raw = f.read()
    m = re.search(rb'/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+'
                  rb'([-\d.]+)\s+([-\d.]+)\s*\]', raw)
    vals = [float(v) for v in m.groups()]
    return vals[2]-vals[0], vals[3]-vals[1]

class PDFExportScaleTest(TempDirCase):
    """A PDF is drawn at full size at any resolution asked for."""

    def makeDoc(self):
        doc, ci = newDoc()
        ci.SetData('x', N.arange(10.))
        ci.SetData('y', N.arange(10.)**2)
        ci.Set('width', '10cm')
        ci.Set('height', '8cm')
        ci.To(ci.Add('page'))
        ci.To(ci.Add('graph'))
        ci.Add('xy', xData='x', yData='y')
        return doc, ci

    def checkPDF(self, filename, pages=1):
        width, height = pdfPageSize(filename)
        self.assertAlmostEqual(width, 10/2.54*72, delta=1.)
        self.assertAlmostEqual(height, 8/2.54*72, delta=1.)
        transforms = pdfPageTransforms(filename)
        self.assertEqual(len(transforms), pages)
        for a, b, c, d, e, f in transforms:
            # one unit of the drawing is one point of the page
            self.assertAlmostEqual(a, 1., places=6)
            self.assertAlmostEqual(d, -1., places=6)
            self.assertEqual((b, c, e), (0., 0., 0.))
            self.assertAlmostEqual(f, height, delta=1.)

    def testDefaultResolution(self):
        """Export() with no resolution given (150 dpi is the default)."""
        doc, ci = self.makeDoc()
        filename = self.path('default.pdf')
        ci.Export(filename)
        self.checkPDF(filename)

    def testResolutions(self):
        doc, ci = self.makeDoc()
        for dpi in (72, 100, 150, 300, 600, 1200):
            filename = self.path('dpi%i.pdf' % dpi)
            ci.Export(filename, pdfdpi=dpi)
            self.checkPDF(filename)

    def testSameDrawingAtAnyResolution(self):
        """The drawing itself does not depend on the resolution."""
        doc, ci = self.makeDoc()

        def drawing(dpi):
            filename = self.path('same%i.pdf' % dpi)
            ci.Export(filename, pdfdpi=dpi)
            with open(filename, 'rb') as f:
                raw = f.read()
            streams = []
            for m in re.finditer(
                    rb'stream\r?\n(.*?)\r?\nendstream', raw, re.S):
                try:
                    stream = zlib.decompress(m.group(1))
                except zlib.error:
                    continue
                if b' cm' in stream:
                    streams.append(stream)
            return streams

        self.assertEqual(drawing(72), drawing(300))

    def testMultiplePages(self):
        doc, ci = self.makeDoc()
        ci.To('/')
        ci.To(ci.Add('page'))
        ci.To(ci.Add('graph'))
        ci.Add('xy', xData='y', yData='x')
        filename = self.path('pages.pdf')
        ci.Export(filename, page=[0, 1], pdfdpi=300)
        self.checkPDF(filename, pages=2)

if __name__ == '__main__':
    unittest.main(verbosity=2)
