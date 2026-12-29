#!/usr/bin/env python3
"""Tests for the lab Excel importer (veusz/plugins/labimport.py).

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labimport.py
"""

import datetime
import os
import shutil
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import plugins
from veusz import utils
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.plugins import labdeps, labimport

from test_labplugins import BlockModules

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, 'data', 'lab_excel_import.xlsx')
PLUGIN = labimport.ImportPluginExcel.name
HAVE_OPENPYXL = labdeps.available('openpyxl')

def nanlist(arr):
    """List with NaN as None, for comparisons."""
    return [None if N.isnan(v) else float(v) for v in arr]

class TableTest(unittest.TestCase):
    """columnsFromRows on plain lists; needs no extra packages."""

    def cols(self, rows, **kw):
        return {c.name: c for c in labimport.columnsFromRows(rows, **kw)}

    def testNamesUnitsComments(self):
        rows = [
            ['Time', 'Signal', None],
            ['s', 'mV', 'K'],
            ['', 'run 1', 'oven'],
            [0, 1.5, 300],
            [1, 2.5, 301],
        ]
        c = self.cols(rows, namerow=1, unitsrow=2, commentrow=3)
        self.assertEqual(sorted(c), ['C (K)', 'Signal (mV)', 'Time (s)'])
        self.assertEqual(c['Signal (mV)'].values, [1.5, 2.5])
        c = self.cols(rows, namerow=1, unitsrow=2, commentrow=3,
                      comments=labimport.COMMENTS_NAME)
        self.assertIn('Signal run 1 (mV)', c)
        self.assertIn('C oven (K)', c)

    def testNoNameRow(self):
        c = self.cols([[1, 2], [3, 4]], namerow=0, firstcol=27)
        self.assertEqual(sorted(c), ['AA', 'AB'])
        self.assertEqual(c['AA'].values, [1., 3.])

    def testDuplicateNames(self):
        c = labimport.columnsFromRows([['a', 'a', 'a'], [1, 2, 3]])
        self.assertEqual([x.name for x in c], ['a', 'a_2', 'a_3'])

    def testBlanksNaNAndTrailingTrim(self):
        rows = [['x', 'y'], [1, 10], [2, None], [3, '#N/A'], [4, 40],
                [5, None], [6, '']]
        c = self.cols(rows)
        self.assertEqual(c['x'].values, [1., 2., 3., 4., 5., 6.])
        self.assertEqual(nanlist(c['y'].values), [10., None, None, 40.])

    def testBlanksSkipRow(self):
        # y is blank on row 2 and ends after row 4: row 2 is dropped
        # from every column, rows past the end of y are kept in x
        rows = [['x', 'y'], [1, 10], [2, None], [3, 30], [4, 40],
                [5, None], [6, None]]
        c = self.cols(rows, blanks=labimport.BLANKS_SKIP)
        self.assertEqual(c['x'].values, [1., 3., 4., 5., 6.])
        self.assertEqual(c['y'].values, [10., 30., 40.])

    def testKinds(self):
        rows = [['n', 't', 'd', 's', 'empty'],
                [1, 'a', datetime.datetime(2026, 1, 2), '1.5', None],
                [2, 'b', datetime.date(2026, 1, 3), ' 2 ', None]]
        c = self.cols(rows)
        self.assertEqual(c['n'].kind, 'numeric')
        self.assertEqual(c['t'].kind, 'text')
        self.assertEqual(c['d'].kind, 'date')
        self.assertEqual(c['s'].kind, 'numeric')
        self.assertEqual(c['s'].values, [1.5, 2.])
        self.assertNotIn('empty', c)
        self.assertEqual(c['d'].values[1] - c['d'].values[0], 86400.)

    def testMixedIsText(self):
        c = self.cols([['v'], [1], ['high'], [2.5]])
        self.assertEqual(c['v'].kind, 'text')
        self.assertEqual(c['v'].values, ['1', 'high', '2.5'])

    def testColumnLetter(self):
        self.assertEqual(labimport.columnLetter(1), 'A')
        self.assertEqual(labimport.columnLetter(26), 'Z')
        self.assertEqual(labimport.columnLetter(28), 'AB')
        self.assertEqual(labimport.columnLetter(703), 'AAA')

@unittest.skipUnless(HAVE_OPENPYXL, 'needs openpyxl')
class ExcelImportTest(unittest.TestCase):
    """Import the fixture workbook through the document."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = document.CommandInterface(self.doc)

    def imp(self, filename=FIXTURE, **args):
        names, customs = self.ci.ImportFilePlugin(PLUGIN, filename, **args)
        return sorted(names)

    def data(self, name):
        return self.doc.data[name].data

    def testFirstSheetDefaults(self):
        names = self.imp()
        # without units or comment rows, those rows are data, so columns
        # holding them become text
        self.assertEqual(
            names, ['Absorbance', 'Reference', 'Sample', 'Wavelength'])
        self.assertEqual(self.doc.data['Wavelength'].dimensions, 1)

    def testUnitsAndComments(self):
        names = self.imp(unitsrow=2, commentrow=3)
        self.assertEqual(names, [
            'Absorbance (a.u.)', 'Reference (a.u.)', 'Sample',
            'Wavelength (nm)'])
        self.assertEqual(
            list(self.data('Wavelength (nm)')),
            [400, 410, 420, 430, 440, 450, 460, 470])
        # blank cell and #DIV/0! become NaN
        self.assertEqual(
            nanlist(self.data('Absorbance (a.u.)')),
            [0.1, 0.25, None, 0.61, None, 0.42, 0.3, 0.2])
        self.assertEqual(len(self.data('Reference (a.u.)')), 5)
        self.assertEqual(
            list(self.data('Sample')), list('AABBCCDD'))
        self.assertEqual(self.doc.data['Sample'].datatype, 'text')

        names = self.imp(unitsrow=2, commentrow=3, comments='Add to name')
        self.assertIn('Absorbance baseline corrected (a.u.)', names)

    def testSkipRows(self):
        self.imp(unitsrow=2, commentrow=3, blanks='Skip row')
        self.assertEqual(
            list(self.data('Wavelength (nm)')),
            [400, 410, 430, 450, 460, 470])
        self.assertEqual(
            list(self.data('Absorbance (a.u.)')),
            [0.1, 0.25, 0.61, 0.42, 0.3, 0.2])
        # rows 420 and 440 dropped; Reference ends at 440
        self.assertEqual(
            list(self.data('Reference (a.u.)')), [0., 0.05, 0.15])

    def testDatesAndNames(self):
        names = self.imp(sheet='Kinetics')
        self.assertEqual(
            names, ['D', 'Elapsed', 'Signal', 'Signal_2', 'Time'])
        ds = self.doc.data['Time']
        self.assertEqual(ds.displaytype, 'date')
        self.assertEqual(
            list(N.diff(ds.data)), [900., 900., 900., 900.])
        self.assertEqual(
            utils.floatToDateTime(ds.data[0]),
            datetime.datetime(2026, 3, 14, 9, 0))
        # numbers stored as text, and durations in seconds
        self.assertEqual(list(self.data('Signal_2')), [0, 2, 4, 6, 8])
        self.assertEqual(
            list(self.data('Elapsed')), [0, 900, 1800, 2700, 3600])

    def testRange(self):
        names = self.imp(sheet='Offset', range='C3:D7')
        self.assertEqual(names, ['x', 'y'])
        self.assertEqual(list(self.data('y')), [0, 10, 20, 30])
        # a longer range takes in the stray cell further down, so x
        # becomes text
        names = self.imp(sheet='Offset', range='$C$3:D100')
        self.assertEqual(names, ['x', 'y'])
        self.assertEqual(self.doc.data['x'].datatype, 'text')
        # whole columns
        names = self.imp(sheet='Offset', range='D:D', namerow=3)
        self.assertEqual(names, ['y'])
        # no name row: columns are named by their letters
        names = self.imp(sheet='Offset', range='C4:D7', namerow=0)
        self.assertIn('C', names)
        self.assertEqual(list(self.data('D')), [0, 10, 20, 30])

    def testAllSheets(self):
        names = self.imp(sheet='All sheets')
        self.assertIn('Spectra/Wavelength', names)
        self.assertIn('Kinetics/Time', names)
        self.assertIn('Offset/C', names)

    def testErrors(self):
        with self.assertRaisesRegex(
                plugins.ImportPluginException, 'No sheet called'):
            self.imp(sheet='Nope')
        with self.assertRaisesRegex(
                plugins.ImportPluginException, 'not understood'):
            self.imp(range='A3:?')
        with self.assertRaisesRegex(
                plugins.ImportPluginException, 'No data'):
            self.imp(sheet='Offset', range='Z1:Z5')

    def testNotAWorkbook(self):
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as f:
            f.write(b'not a zip file')
        try:
            with self.assertRaisesRegex(
                    plugins.ImportPluginException, 'Could not read'):
                self.imp(f.name)
        finally:
            os.unlink(f.name)

    def testReloadAndSave(self):
        import openpyxl
        tmpdir = tempfile.mkdtemp()
        try:
            fname = os.path.join(tmpdir, 'book.xlsx')
            shutil.copy(FIXTURE, fname)
            self.imp(fname, sheet='Offset', range='C3:D7', linked=True)
            self.assertEqual(list(self.data('y')), [0, 10, 20, 30])

            # edit the workbook, then reload
            wb = openpyxl.load_workbook(fname)
            wb['Offset']['D5'] = 99
            wb.save(fname)
            self.doc.reloadLinkedDatasets()
            self.assertEqual(list(self.data('y')), [0, 99, 20, 30])

            # the link survives saving and loading the document
            vsz = os.path.join(tmpdir, 'doc.vsz')
            self.doc.save(vsz)
            with open(vsz) as f:
                text = f.read()
            self.assertIn("ImportFilePlugin('Lab Excel workbook", text)
            self.assertIn("range='C3:D7'", text)
            doc2 = document.Document()
            doc2.load(vsz)
            self.assertEqual(list(doc2.data['y'].data), [0, 99, 20, 30])
        finally:
            shutil.rmtree(tmpdir)

    def testPreview(self):
        p = labimport.ImportPluginExcel()
        fields = {f.name: f.default for f in p.fields}
        fields.update(unitsrow=2, commentrow=3)
        text, ok = p.getPreview(plugins.ImportPluginParams(
            FIXTURE, 'utf_8', fields))
        self.assertTrue(ok)
        self.assertIn('Sheets: Spectra, Kinetics, Offset', text)
        self.assertIn('Wavelength (nm): numeric, 8 values', text)
        self.assertIn('Sample: text, 8 values', text)

    def makeWorkbook(self, build):
        import openpyxl
        wb = openpyxl.Workbook()
        build(wb)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        fn = os.path.join(tmp, 'w.xlsx')
        wb.save(fn)
        return fn

    def testUncachedFormulasWarned(self):
        def build(wb):
            ws = wb.active
            ws.append(['x', 'y'])
            for i in range(3):
                ws.append([i, '=A%i*2' % (i+2)])
        fn = self.makeWorkbook(build)
        p = labimport.ImportPluginExcel()
        fields = {f.name: f.default for f in p.fields}
        text, ok = p.getPreview(plugins.ImportPluginParams(
            fn, 'utf_8', fields))
        self.assertIn('3 formula cell(s) have no saved result', text)

    def testBacktickSheetName(self):
        def build(wb):
            ws = wb.active
            ws.title = 'a`b'
            ws.append(['x'])
            ws.append([1.])
            ws2 = wb.create_sheet('c')
            ws2.append(['x'])
            ws2.append([2.])
        fn = self.makeWorkbook(build)
        names = self.imp(fn, sheet=labimport.ALL_SHEETS)
        self.assertIn('a_b/x', names)
        self.ci.SetDataExpression('twice', '`a_b/x`*2')
        self.assertEqual(list(self.data('twice')), [2.])

class CellParsingTest(unittest.TestCase):
    def testOddCells(self):
        self.assertEqual(labimport._cellText(float('inf')), 'inf')
        self.assertIsNone(labimport._toNumber('1_000'))
        self.assertEqual(labimport._toNumber(' 2.5 '), 2.5)

class MissingPackageTest(unittest.TestCase):
    """Without openpyxl the importer says what to install."""

    def testMessage(self):
        p = labimport.ImportPluginExcel()
        fields = {f.name: f.default for f in p.fields}
        params = plugins.ImportPluginParams(FIXTURE, 'utf_8', fields)
        with BlockModules('openpyxl'):
            for func in (p.getPreview, p.doImport):
                with self.assertRaisesRegex(
                        plugins.ImportPluginException,
                        'needs package openpyxl: pip install openpyxl'):
                    func(params)

@unittest.skipUnless(HAVE_OPENPYXL, 'needs openpyxl')
class DialogTest(unittest.TestCase):
    """The Excel tab of the import dialog."""

    def testCompressedName(self):
        """A name ending in .gz picks the tab of the extension before it
        (this used to hang the dialog)."""
        from veusz.dialogs.importdialog import ImportDialog
        doc = document.Document()
        dlg = ImportDialog(None, doc)
        dlg.show()
        app.processEvents()
        dlg.filenameedit.setEditText('/nowhere/data.csv.gz')
        dlg.guessImportTab()
        self.assertIn('CSV', dlg.methodtab.tabText(
            dlg.methodtab.currentIndex()))
        dlg.close()

    def testTab(self):
        from veusz.dialogs.importdialog import ImportDialog
        doc = document.Document()
        dlg = ImportDialog(None, doc)
        dlg.show()
        app.processEvents()
        tabs = [dlg.methodtab.tabText(i)
                for i in range(dlg.methodtab.count())]
        self.assertIn('Excel', tabs)

        dlg.filenameedit.setEditText(FIXTURE)
        dlg.guessImportTab()
        tab = dlg.methodtab.currentWidget()
        self.assertEqual(dlg.methodtab.tabText(
            dlg.methodtab.currentIndex()), 'Excel')
        self.assertIn('.xlsx', tab.filetypes)
        dlg.slotUpdatePreview()
        self.assertIn('Sheets: Spectra', tab.pluginPreview.toPlainText())

        # the sheet list comes from the workbook
        sheetcombo = tab.fields[0][1]
        items = [sheetcombo.itemText(i) for i in range(sheetcombo.count())]
        self.assertEqual(items, [
            'First sheet', 'All sheets', 'Spectra', 'Kinetics', 'Offset'])

        # choosing another sheet refreshes the preview
        sheetcombo.setCurrentIndex(items.index('Kinetics'))
        self.assertTrue(tab.previewtimer.isActive())
        tab.previewtimer.stop()
        tab.previewtimer.timeout.emit()
        self.assertIn('Sheet "Kinetics"', tab.pluginPreview.toPlainText())

        # and importing makes the datasets
        dlg.slotImport()
        self.assertIn('Time', doc.data)
        self.assertEqual(doc.data['Time'].displaytype, 'date')
        dlg.close()

if __name__ == '__main__':
    unittest.main()
