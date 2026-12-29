#!/usr/bin/env python3
"""Tests for exporting datasets to CSV, TSV and Excel files.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_dataexport.py
"""

import csv
import datetime
import os
import shutil
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.document import dataexport

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

try:
    import openpyxl
except ImportError:
    openpyxl = None

DATES = ['2024-03-01T08:30:00', '2024-03-02T09:45:10', '2025-12-31T23:59:59']

def makeDoc():
    """Document with one dataset of each kind (invented numbers)."""
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.SetData('x', [1., 2.5, 3., 4e-7, 1/3.])
    ci.SetData(
        'y', [10., 20., N.nan, 40., 50.],
        symerr=[1., 2., 3., 4., 5.])
    ci.SetData(
        'z', [0.1, 0.2, 0.3],
        poserr=[0.01, 0.02, 0.03], negerr=[-0.03, -0.02, -0.01])
    ci.SetDataText('label', ['first', 'has, comma', 'has "quote"', 'ünïcode'])
    ci.SetDataDateTime(
        'when', [datetime.datetime.fromisoformat(d) for d in DATES])
    ci.SetDataExpression('ysq', 'y**2')
    ci.SetData2D(
        'img', N.arange(12, dtype=N.float64).reshape(3, 4)*1.5,
        xrange=(0, 8), yrange=(10, 40))
    ci.SetData2D(
        'grid', N.array([[1., 2.], [3., 4.], [5., N.pi]]),
        xcent=[1., 10.], ycent=[2., 3., 7.])
    ci.SetDataND('cube', N.zeros((2, 2, 2)))
    return doc, ci

def readRows(filename, delimiter=','):
    with open(filename, newline='', encoding='utf-8') as f:
        return list(csv.reader(f, delimiter=delimiter))

class ExportTestBase(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.doc, self.ci = makeDoc()

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def path(self, name):
        return os.path.join(self.tmpdir, name)

    def assertSame(self, a, b):
        """Arrays are identical, nans included."""
        N.testing.assert_array_equal(N.array(a), N.array(b))

class CSVExportTest(ExportTestBase):

    def testColumnsAndPadding(self):
        fn = self.path('out.csv')
        files = self.ci.ExportDatasets(fn, ['x', 'y', 'z', 'label'])
        self.assertEqual(files, [fn])
        rows = readRows(fn)
        self.assertEqual(rows[0], [
            'x', 'y', 'y err', 'z', 'z +err', 'z -err', 'label'])
        # header and five rows of data
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[1], [
            '1', '10', '1', '0.1', '0.01', '-0.03', 'first'])
        # nan is written, shorter columns are padded with blanks
        self.assertEqual(rows[3][1], 'nan')
        self.assertEqual(rows[5], ['0.3333333333333333', '50', '5'] + ['']*4)
        self.assertEqual(rows[2][6], 'has, comma')
        self.assertEqual(rows[3][6], 'has "quote"')
        self.assertEqual(rows[4][6], 'ünïcode')

    def testFullPrecision(self):
        fn = self.path('out.csv')
        self.ci.ExportDatasets(fn, 'x')
        vals = [float(r[0]) for r in readRows(fn)[1:]]
        self.assertSame(vals, self.doc.data['x'].data)

    def testTSV(self):
        fn = self.path('out.tsv')
        self.ci.ExportDatasets(fn, ['x', 'when'])
        rows = readRows(fn, delimiter='\t')
        self.assertEqual(rows[0], ['x', 'when'])
        self.assertEqual([r[1] for r in rows[1:4]], DATES)
        # extension .txt is tab separated too
        fn = self.path('out.txt')
        self.ci.ExportDatasets(fn, ['x', 'when'])
        self.assertEqual(readRows(fn, delimiter='\t'), rows)

    def testFormatOverridesExtension(self):
        fn = self.path('out.data')
        self.ci.ExportDatasets(fn, ['x', 'y'], format='csv')
        self.assertEqual(readRows(fn)[0], ['x', 'y', 'y err'])

    def testExpressionDataset(self):
        fn = self.path('out.csv')
        self.ci.ExportDatasets(fn, ['ysq'])
        rows = readRows(fn)
        self.assertEqual(
            [r[0] for r in rows], ['ysq', '100', '400', 'nan', '1600', '2500'])

    def testRoundTrip1D(self):
        """Standard CSV import gives back the same datasets."""
        fn = self.path('out.csv')
        names = ['x', 'y', 'z', 'label', 'when']
        self.ci.ExportDatasets(fn, names, errorstyle='veusz')
        self.assertEqual(readRows(fn)[0], [
            'x', 'y', '+-', 'z', '+', '-', 'label', 'when'])

        doc2 = document.Document()
        ci2 = document.CommandInterface(doc2)
        ci2.ImportFileCSV(fn, blanksaredata=True)
        for name in names:
            self.assertIn(name, doc2.data)
        orig, new = self.doc.data, doc2.data

        self.assertSame(new['x'].data, orig['x'].data)
        self.assertSame(new['y'].data, orig['y'].data)
        self.assertSame(new['y'].serr, orig['y'].serr)
        # shorter datasets come back padded to the table length
        self.assertSame(new['z'].data[:3], orig['z'].data)
        self.assertSame(new['z'].perr[:3], orig['z'].perr)
        self.assertSame(new['z'].nerr[:3], orig['z'].nerr)
        self.assertTrue(N.all(N.isnan(new['z'].data[3:])))
        self.assertEqual(new['label'].datatype, 'text')
        self.assertEqual(list(new['label'].data[:4]), orig['label'].data)
        self.assertEqual(new['when'].displaytype, 'date')
        self.assertSame(new['when'].data[:3], orig['when'].data)

    def test2D(self):
        fn = self.path('img.csv')
        files = self.ci.ExportDatasets(fn, ['img'])
        self.assertEqual(files, [fn])
        rows = readRows(fn)
        # x centres along the top, y centres down the side, highest first
        self.assertEqual(rows[0], ['', '1', '3', '5', '7'])
        self.assertEqual([r[0] for r in rows[1:]], ['35', '25', '15'])
        self.assertEqual(rows[1][1:], ['12', '13.5', '15', '16.5'])
        self.assertEqual(rows[3][1:], ['0', '1.5', '3', '4.5'])

    def testRoundTrip2D(self):
        """Standard 2D import gives back the same data and positions."""
        for name in 'img', 'grid':
            fn = self.path(name + '.csv')
            self.ci.ExportDatasets(fn, name)
            doc2 = document.Document()
            ci2 = document.CommandInterface(doc2)
            ci2.ImportFile2D(fn, [name], mode='csv', gridatedge=True)
            orig, new = self.doc.data[name], doc2.data[name]
            self.assertSame(new.data, orig.data)
            xc, yc = orig.getPixelCentres()
            xc2, yc2 = new.getPixelCentres()
            self.assertSame(xc2, xc)
            self.assertSame(yc2, yc)

    def testMixedMakesSeparateFiles(self):
        fn = self.path('all.csv')
        files = self.ci.ExportDatasets(fn, ['x', 'img', 'y', 'grid'])
        self.assertEqual(files, [
            fn, self.path('all_img.csv'), self.path('all_grid.csv')])
        for f in files:
            self.assertTrue(os.path.exists(f))
        self.assertEqual(readRows(fn)[0], ['x', 'y', 'y err'])
        self.assertEqual(readRows(files[2])[0], ['', '1', '10'])

        # two 2D datasets and no table of columns
        files = self.ci.ExportDatasets(self.path('two.tsv'), ['img', 'grid'])
        self.assertEqual(files, [
            self.path('two_img.tsv'), self.path('two_grid.tsv')])

    def testProtectFormulas(self):
        self.ci.SetDataText('txt', ['=1+1', '@SUM(A1)', '-x', 'plain', '+-'])
        fn = self.path('f.csv')
        self.ci.ExportDatasets(fn, ['txt'])
        self.assertEqual(
            [r[0] for r in readRows(fn)[1:]],
            ['=1+1', '@SUM(A1)', '-x', 'plain', '+-'])
        self.ci.ExportDatasets(fn, ['txt', 'y'], protectformulas=True,
                               errorstyle='veusz')
        rows = readRows(fn)
        # error column names made of + and - are left alone
        self.assertEqual(rows[0], ['txt', 'y', '+-'])
        self.assertEqual(
            [r[0] for r in rows[1:]],
            ["'=1+1", "'@SUM(A1)", "'-x", 'plain', '+-'])
        # numbers are never changed
        self.assertEqual(rows[1][1], '10')

    def testOutputFilenames(self):
        fn = self.path('all.csv')
        self.assertEqual(
            dataexport.outputFilenames(self.doc, fn, ['x', 'img'], 'csv'),
            [fn, self.path('all_img.csv')])
        self.assertEqual(
            dataexport.outputFilenames(self.doc, fn, ['x', 'img'], 'xlsx'),
            [fn])
        self.assertEqual(
            dataexport.outputFilenames(self.doc, fn, ['img'], 'csv'), [fn])

    def testDefaultIsAllDatasets(self):
        fn = self.path('all.csv')
        files = self.ci.ExportDatasets(fn)
        # cube (3D) is left out, 2D datasets are in files of their own
        self.assertEqual(len(files), 3)
        self.assertEqual(readRows(fn)[0], [
            'x', 'y', 'y err', 'z', 'z +err', 'z -err', 'label', 'when',
            'ysq'])

    def testErrors(self):
        E = dataexport.DataExportError
        with self.assertRaises(E):
            self.ci.ExportDatasets(self.path('a.csv'), ['nothere'])
        with self.assertRaises(E):
            self.ci.ExportDatasets(self.path('a.csv'), ['cube'])
        with self.assertRaises(E):
            self.ci.ExportDatasets(self.path('a.csv'), [])
        with self.assertRaises(E):
            self.ci.ExportDatasets(self.path('a.unknown'), ['x'])
        with self.assertRaises(E):
            self.ci.ExportDatasets(self.path('a.csv'), ['x'], format='ods')
        with self.assertRaises(E):
            self.ci.ExportDatasets(
                self.path('a.csv'), ['x'], errorstyle='other')
        with self.assertRaises(E):
            self.ci.ExportDatasets(
                os.path.join(self.tmpdir, 'no', 'such', 'dir', 'a.csv'), ['x'])
        self.assertEqual(os.listdir(self.tmpdir), [])

    def testUnsafeCommand(self):
        """Writing files needs the user's permission in loaded documents."""
        self.assertIn(
            'ExportDatasets', document.CommandInterface.unsafe_commands)

@unittest.skipIf(openpyxl is None, 'openpyxl is not installed')
class XLSXExportTest(ExportTestBase):

    def export(self, names, **args):
        fn = self.path('out.xlsx')
        files = self.ci.ExportDatasets(fn, names, **args)
        self.assertEqual(files, [fn])
        return openpyxl.load_workbook(fn)

    def testRoundTrip(self):
        wb = self.export(['x', 'y', 'z', 'label', 'when', 'img', 'grid'])
        self.assertEqual(wb.sheetnames, ['Datasets', 'img', 'grid'])
        rows = list(wb['Datasets'].iter_rows(values_only=True))
        self.assertEqual(rows[0], (
            'x', 'y', 'y err', 'z', 'z +err', 'z -err', 'label', 'when'))
        self.assertEqual(len(rows), 6)
        cols = list(zip(*rows[1:]))
        orig = self.doc.data

        self.assertSame(cols[0], orig['x'].data)
        # nan is a blank cell
        self.assertEqual(cols[1], (10, 20, None, 40, 50))
        self.assertSame(cols[2], orig['y'].serr)
        self.assertSame(cols[3][:3], orig['z'].data)
        self.assertEqual(cols[3][3:], (None, None))
        self.assertSame(cols[4][:3], orig['z'].perr)
        self.assertSame(cols[5][:3], orig['z'].nerr)
        self.assertEqual(list(cols[6][:4]), orig['label'].data)
        # dates are real date cells
        self.assertEqual(
            list(cols[7][:3]),
            [datetime.datetime.fromisoformat(d) for d in DATES])

        for name in 'img', 'grid':
            rows = list(wb[name].iter_rows(values_only=True))
            xc, yc = orig[name].getPixelCentres()
            self.assertIsNone(rows[0][0])
            self.assertSame(rows[0][1:], xc)
            self.assertSame([r[0] for r in rows[1:]], yc[::-1])
            self.assertSame(
                [r[1:] for r in rows[1:]], orig[name].data[::-1])

    def testTextNeverFormula(self):
        self.ci.SetDataText(
            'labels', ['=1+1', '=HYPERLINK("http://example.invalid","x")'])
        self.ci.SetData('=evilname', [1., 2.])
        wb = self.export(['labels', '=evilname'])
        cells = [c for row in wb['Datasets'].iter_rows() for c in row]
        types = {c.value: c.data_type for c in cells if c.value is not None}
        self.assertEqual(types['=1+1'], 's')
        self.assertEqual(types['=evilname'], 's')
        self.assertEqual(
            types['=HYPERLINK("http://example.invalid","x")'], 's')
        self.assertEqual(types[1], 'n')

    def testInfinity(self):
        self.ci.SetData('odd', [1., N.inf, -N.inf, N.nan, 2.])
        wb = self.export(['odd'])
        rows = list(wb['Datasets'].iter_rows(values_only=True))
        self.assertEqual(
            [r[0] for r in rows], ['odd', 1, 'inf', '-inf', None, 2])

    def testSheetNames(self):
        data = N.ones((2, 2))
        long1 = 'a/very:long*dataset?name[with]odd\\characters 1'
        long2 = 'a/very:long*dataset?name[with]odd\\characters 2'
        for name in long1, long2, 'Datasets':
            self.ci.SetData2D(name, data)
        wb = self.export(['x', long1, long2, 'Datasets'])
        names = wb.sheetnames
        self.assertEqual(len(names), 4)
        self.assertEqual(len(set(n.lower() for n in names)), 4)
        self.assertEqual(names[0], 'Datasets')
        self.assertEqual(names[1], 'a_very_long_dataset_name_with_o')
        self.assertEqual(names[2], 'a_very_long_dataset_name_wi (2)')
        self.assertEqual(names[3], 'Datasets (2)')

class MissingPackageTest(ExportTestBase):

    def testNoOpenpyxl(self):
        """Without openpyxl the format is hidden and export says why."""
        saved = sys.modules.get('openpyxl', False)
        sys.modules['openpyxl'] = None
        try:
            self.assertFalse(dataexport.haveXLSX())
            self.assertEqual(dataexport.availableFormats(), ['csv', 'tsv'])
            with self.assertRaises(dataexport.DataExportError) as cm:
                self.ci.ExportDatasets(self.path('a.xlsx'), ['x'])
            self.assertIn('openpyxl', str(cm.exception))
        finally:
            if saved is False:
                del sys.modules['openpyxl']
            else:
                sys.modules['openpyxl'] = saved

class DialogTest(ExportTestBase):

    def setUp(self):
        ExportTestBase.setUp(self)
        from veusz.dialogs.dataexport import DataExportDialog

        class FakeMainWindow(qt.QMainWindow):
            documentOpened = qt.pyqtSignal()
            filename = None
            def fileSaveDialog(self, filters, title):
                self.filters = filters
                return self.filename

        self.mainwin = FakeMainWindow()
        self.dialog = DataExportDialog(
            self.mainwin, self.doc, datasets=['x', 'y', 'cube', 'gone'])

    def tearDown(self):
        self.dialog.close()
        self.mainwin.close()
        ExportTestBase.tearDown(self)

    def testPreselected(self):
        # datasets which cannot be exported are not ticked
        self.assertEqual(self.dialog.dsbrowser.checkedDatasets(), ['x', 'y'])
        self.dialog.selectAll()
        self.assertEqual(
            self.dialog.dsbrowser.checkedDatasets(),
            ['grid', 'img', 'label', 'when', 'x', 'y', 'ysq', 'z'])
        self.assertEqual(self.dialog.exportableNames()[:3], ['x', 'y', 'z'])
        self.dialog.selectnonebutton.click()
        self.assertEqual(self.dialog.dsbrowser.checkedDatasets(), [])

    def testFormats(self):
        combo = self.dialog.formatcombo
        fmts = [combo.itemData(i) for i in range(combo.count())]
        self.assertEqual(fmts, dataexport.availableFormats())

    def testExport(self):
        fn = self.path('gui.tsv')
        self.mainwin.filename = fn
        d = self.dialog
        d.formatcombo.setCurrentIndex(d.formatcombo.findData('tsv'))
        d.errorcombo.setCurrentIndex(d.errorcombo.findData('veusz'))
        d.savebutton.click()
        self.assertEqual(
            self.mainwin.filters, ['Tab-separated values (*.tsv)'])
        # columns are in document order, not alphabetical
        d.selectAll()
        d.savebutton.click()
        self.assertEqual(readRows(fn, delimiter='\t')[0], [
            'x', 'y', '+-', 'z', '+', '-', 'label', 'when', 'ysq'])
        self.assertIn('gui.tsv', d.statuslabel.text())

    def testAsksBeforeReplacingExtraFiles(self):
        fn = self.path('mix.csv')
        extra = self.path('mix_img.csv')
        with open(extra, 'w') as f:
            f.write('keep')
        self.mainwin.filename = fn
        d = self.dialog
        d.formatcombo.setCurrentIndex(d.formatcombo.findData('csv'))
        d.dsbrowser.setCheckedDatasets(['x', 'img'])
        orig = qt.QMessageBox.question
        try:
            qt.QMessageBox.question = staticmethod(
                lambda *a, **k: qt.QMessageBox.StandardButton.No)
            d.savebutton.click()
            with open(extra) as f:
                self.assertEqual(f.read(), 'keep')
            self.assertFalse(os.path.exists(fn))
            qt.QMessageBox.question = staticmethod(
                lambda *a, **k: qt.QMessageBox.StandardButton.Yes)
            d.savebutton.click()
        finally:
            qt.QMessageBox.question = orig
        with open(extra) as f:
            self.assertNotEqual(f.read(), 'keep')

    def testNothingChosenOrCancelled(self):
        d = self.dialog
        # cancelled file dialog
        d.savebutton.click()
        self.assertEqual(d.statuslabel.text(), '')
        self.assertEqual(os.listdir(self.tmpdir), [])
        # nothing ticked
        d.dsbrowser.reset()
        self.mainwin.filename = self.path('never.csv')
        d.savebutton.click()
        self.assertIn('at least one', d.statuslabel.text())
        self.assertEqual(os.listdir(self.tmpdir), [])

    def testDeletedDataset(self):
        """A ticked dataset deleted while the dialog is open is skipped."""
        self.doc.applyOperation(document.OperationDatasetDelete('y'))
        fn = self.path('gui.csv')
        self.mainwin.filename = fn
        d = self.dialog
        d.formatcombo.setCurrentIndex(d.formatcombo.findData('csv'))
        d.savebutton.click()
        self.assertEqual(readRows(fn)[0], ['x'])

if __name__ == '__main__':
    unittest.main()
