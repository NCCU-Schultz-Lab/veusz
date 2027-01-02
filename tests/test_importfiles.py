#!/usr/bin/env python3
"""Tests for the import dialog (summary, many files, drops, options, time zones).

They cover the import summary (rows, empty and unreadable cells) for
the CSV and Lab CSV importers, importing a list of files as one undo
step, dropping data files on the main window and on the import
dialog, remembering the options of the lab import tabs, choosing the
tab from a typed file name, and dates with a time zone or in another
layout.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_importfiles.py
"""

import os
import shutil
import sys
import tempfile
import unittest

# keep the real settings store out of the tests
_home = tempfile.mkdtemp(prefix='veusz-importfiles-home-')
os.environ['HOME'] = _home
os.environ['XDG_CONFIG_HOME'] = os.path.join(_home, '.config')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as N

import veusz.qtall as qt
app = qt.QApplication.instance() or qt.QApplication(sys.argv)
app.clipboard().setMimeData(qt.QMimeData())

from veusz import document, utils, setting
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
import veusz.plugins  # noqa: F401 (registers import plugins)
from veusz.dataimport import defn_csv, defn_plugin, labimportsummary
from veusz.plugins import labcsv
from veusz.dialogs import labimportfiles
from veusz.windows.mainwindow import MainWindow

def process():
    for _ in range(3):
        app.processEvents()

class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='veusz-importfiles-')
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, name, text):
        fn = os.path.join(self.tmp, name)
        with open(fn, 'w') as f:
            f.write(text)
        return fn

GAPPY = 'x,y\n1,2\n2,\n3,foo\n4,5\n5,6\n6,7\n7,8\n8,9\n'

class SummaryTest(TempDirCase):
    """The import summary and the counts behind it."""

    def testCSV(self):
        fn = self.write('g.csv', GAPPY)
        doc = document.Document()
        op = defn_csv.OperationDataImportCSV(
            defn_csv.ImportParamsCSV(filename=fn))
        doc.applyOperation(op)
        self.assertEqual(op.outinvalids, {'y': 1})
        lines = labimportsummary.operationSummaryLines(doc, op)
        self.assertEqual(lines[0], 'Summary: 2 datasets, 8 rows')
        self.assertEqual(lines[1], 'Empty cells: 1, in y (1)')
        self.assertIn('Unreadable cells (not numbers, imported as NaN): 1',
                      lines[2])

    def testLabCSV(self):
        fn = self.write('g.csv', GAPPY)
        doc = document.Document()
        op = defn_plugin.OperationDataImportPlugin(
            defn_plugin.ImportParamsPlugin(
                plugin='Lab CSV', filename=fn, prefix='p_'))
        doc.applyOperation(op)
        # the odd cell does not push the rows above it into the header
        self.assertEqual(len(doc.data['p_x'].data), 8)
        self.assertEqual(op.outinvalids, {'p_y': 1})
        lines = labimportsummary.operationSummaryLines(doc, op)
        self.assertEqual(lines[0], 'Summary: 2 datasets, 8 rows')
        self.assertEqual(lines[1], 'Empty cells: 1, in p_y (1)')

    def testNoProblems(self):
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.SetData('a', [1., 2.])
        ifc.SetData('b', [1., 2., 3.])
        ifc.SetDataText('t', ['x', ''])
        lines = labimportsummary.summaryLines(doc, ['a', 'b', 't'])
        self.assertEqual(lines, [
            'Summary: 3 datasets, 2 to 3 rows',
            'Empty cells: 1, in t (1)',
            'Unreadable cells: none'])
        lines = labimportsummary.summaryLines(
            doc, ['a'], warnings=['renamed a column'])
        self.assertEqual(lines[-2:], ['Warnings:', '  renamed a column'])

    def testFindTableOddRow(self):
        rows = [r.split(',') for r in GAPPY.splitlines()]
        h, s, e, w = labcsv.findTable(rows, '.')
        self.assertEqual((h, s, e), (0, 1, 9))
        # a header row of numbers is still kept out of the data
        rows = [r.split(',') for r in
                'T,10,20\n1,2,3\n2,3,4\n3,4,5\n'.splitlines()]
        h, s, e, w = labcsv.findTable(rows, '.')
        self.assertEqual((h, s), (0, 1))

class DatesTest(TempDirCase):
    """Time zones and other date layouts."""

    def testZoneInFormat(self):
        import re
        rexp = re.compile(utils.dateStrToRegularExpression(
            'YYYY-MM-DD|T|hh:mm:ss'))
        vals = [utils.dateREMatchToDate(rexp.match(s)) for s in (
            '2026-03-01T12:00:00Z', '2026-03-01T14:00:00+02:00',
            '2026-03-01T07:00:00-0500', '2026-03-01T12:00:00')]
        self.assertEqual(len(set(vals)), 1)
        # a date without a time takes no offset
        self.assertIsNone(rexp.match('2026-03-01-05'))

    def testCSVZones(self):
        fn = self.write('tz.csv', 't,y\n2026-03-01T12:00:00Z,1\n'
                        '2026-03-01T14:00:00+02:00,2\n')
        doc = document.Document()
        doc.applyOperation(defn_csv.OperationDataImportCSV(
            defn_csv.ImportParamsCSV(filename=fn)))
        t = doc.data['t']
        self.assertEqual(t.datatype, 'numeric')
        self.assertEqual(t.data[0], t.data[1])
        self.assertEqual(utils.dateFloatToString(t.data[0]),
                         '2026-03-01T12:00:00')

    def testLabCSVDateFormat(self):
        fn = self.write('dmy.csv', 'when,y\n01/03/2026 12:00,1\n'
                        '02/03/2026 14:30,2\n')
        doc = document.Document()
        doc.applyOperation(defn_plugin.OperationDataImportPlugin(
            defn_plugin.ImportParamsPlugin(
                plugin='Lab CSV', filename=fn,
                date_format='DD/MM/YYYY| |hh:mm')))
        self.assertEqual(
            [utils.dateFloatToString(v) for v in doc.data['when'].data],
            ['2026-03-01T12:00:00', '2026-03-02T14:30:00'])
        # without the format the column is text
        doc = document.Document()
        doc.applyOperation(defn_plugin.OperationDataImportPlugin(
            defn_plugin.ImportParamsPlugin(plugin='Lab CSV', filename=fn)))
        self.assertEqual(doc.data['when'].datatype, 'text')

class WindowCase(TempDirCase):
    def setUp(self):
        TempDirCase.setUp(self)
        self.win = win = MainWindow()
        win.setupDefaultDoc('graph')
        win.show()
        process()
        self.doc = win.document
        win.treeedit.doInitialWidgetSelect()
        process()
        self.dialogs = []

    def tearDown(self):
        for dlg in self.dialogs + list(self.win.dialogs):
            try:
                dlg.close()
            except RuntimeError:
                # already deleted on close
                pass
        process()
        self.win.document.setModified(False)
        self.win.close()
        self.win.deleteLater()
        process()

    def dialog(self):
        from veusz.dialogs.importdialog import ImportDialog
        dlg = ImportDialog(self.win, self.doc)
        self.dialogs.append(dlg)
        dlg.show()
        process()
        return dlg

    def selectTab(self, dlg, name):
        tabs = [dlg.methodtab.tabText(i).replace('&', '')
                for i in range(dlg.methodtab.count())]
        dlg.methodtab.setCurrentIndex(tabs.index(name))
        process()

    def tabName(self, dlg):
        return dlg.methodtab.tabText(
            dlg.methodtab.currentIndex()).replace('&', '')

    def mime(self, files):
        m = qt.QMimeData()
        m.setUrls([qt.QUrl.fromLocalFile(f) for f in files])
        return m

    def dropOn(self, widget, files):
        m = self.mime(files)
        pos = qt.QPointF(5, 5)
        enter = qt.QDragEnterEvent(
            qt.QPoint(5, 5), qt.Qt.DropAction.CopyAction, m,
            qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier)
        widget.dragEnterEvent(enter)
        drop = qt.QDropEvent(
            pos, qt.Qt.DropAction.CopyAction, m,
            qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier)
        widget.dropEvent(drop)
        process()
        return enter.isAccepted()

class ManyFilesTest(WindowCase):
    """Importing a list of files."""

    def makeFiles(self, n=3):
        return [self.write('run%i.csv' % i,
                           'x,y\n1,%i\n2,%i\n3,\n' % (i, 2*i))
                for i in range(1, n+1)]

    def testImportList(self):
        files = self.makeFiles(3)
        dlg = self.dialog()
        self.selectTab(dlg, 'CSV')
        dlg.setImportFiles(files)
        process()
        self.assertTrue(dlg.filelist.isVisible())
        self.assertEqual(dlg.prefixcombo.currentText(), '$FILENAME_')
        self.assertEqual(dlg.filenameedit.text(), files[0])
        # the preview follows the highlighted file
        dlg.filelist.listwidget.setCurrentRow(2)
        process()
        self.assertEqual(dlg.filenameedit.text(), files[2])

        nundo = len(self.doc.historyundo)
        dlg.slotUpdatePreview()
        dlg.slotImport()
        process()
        for i in (1, 2, 3):
            self.assertEqual(
                list(self.doc.data['run%i.csv_y' % i].data[:2]),
                [float(i), 2.*i])
        # one undo step removes every file's datasets
        self.assertEqual(len(self.doc.historyundo), nundo + 1)
        text = dlg.filelist.resultedit.toPlainText()
        self.assertIn('run2.csv (imported)', text)
        self.assertIn('Empty cells: 1, in run2.csv_y (1)', text)
        self.doc.undoOperation()
        self.assertNotIn('run1.csv_y', self.doc.data)
        self.assertNotIn('run3.csv_x', self.doc.data)
        self.doc.redoOperation()
        self.assertIn('run3.csv_x', self.doc.data)

    def testFailureReported(self):
        files = self.makeFiles(2)
        files.insert(1, os.path.join(self.tmp, 'missing.csv'))
        dlg = self.dialog()
        self.selectTab(dlg, 'CSV')
        dlg.setImportFiles(files)
        dlg.slotUpdatePreview()
        dlg.slotImport()
        process()
        text = dlg.filelist.resultedit.toPlainText()
        self.assertIn('missing.csv (FAILED)', text)
        self.assertIn('run2.csv_y', self.doc.data)

    def testPlotList(self):
        files = self.makeFiles(2)
        dlg = self.dialog()
        self.selectTab(dlg, 'CSV')
        dlg.setImportFiles(files)
        dlg.plotcheckbox.setChecked(True)
        dlg.slotUpdatePreview()
        dlg.slotImport()
        dlg.plotcheckbox.setChecked(False)
        process()
        graph = self.doc.resolveWidgetPath(None, '/page1/graph1')
        xys = [c for c in graph.children if c.typename == 'xy']
        self.assertEqual([c.settings.yData for c in xys],
                         ['run1.csv_y', 'run2.csv_y'])
        self.assertEqual(xys[1].settings.xData, 'run2.csv_x')
        # import and plot are one undo step
        self.doc.undoOperation()
        self.assertFalse(
            [c for c in graph.children if c.typename == 'xy'])
        self.assertNotIn('run1.csv_y', self.doc.data)

    def testSingleFileClearsList(self):
        files = self.makeFiles(2)
        dlg = self.dialog()
        dlg.setImportFiles(files)
        dlg.setImportFiles(files[:1])
        self.assertFalse(dlg.filelist.isActive())
        self.assertFalse(dlg.filelist.isVisible())

class DropTest(WindowCase):
    """Dropping files on the main window and the import dialog."""

    def testDroppedFiles(self):
        a = self.write('a.csv', 'x\n1\n')
        v = self.write('b.VSZ', '')
        docs, data = labimportfiles.droppedFiles(self.mime([a, v]))
        self.assertEqual(docs, [v])
        self.assertEqual(data, [a])

    def testDropOnWindow(self):
        a = self.write('spec.csv', 'x,y\n1,2\n2,3\n')
        self.assertTrue(self.dropOn(self.win, [a]))
        dlgs = [d for d in self.win.dialogs
                if type(d).__name__ == 'ImportDialog']
        self.assertEqual(len(dlgs), 1)
        dlg = dlgs[0]
        self.assertEqual(dlg.filenameedit.text(), a)
        self.assertEqual(self.tabName(dlg), 'Lab CSV')
        # a second drop goes to the same dialog, as a list
        b = self.write('spec2.csv', 'x,y\n1,2\n')
        self.dropOn(self.win, [a, b])
        dlgs2 = [d for d in self.win.dialogs
                 if type(d).__name__ == 'ImportDialog']
        self.assertEqual(dlgs2, [dlg])
        self.assertTrue(dlg.filelist.isActive())

    def testDropOnDialog(self):
        a = self.write('d.csv', 'x,y\n1,2\n')
        dlg = self.dialog()
        self.assertTrue(dlg.acceptDrops())
        self.assertTrue(self.dropOn(dlg, [a]))
        self.assertEqual(dlg.filenameedit.text(), a)

    def testTypedNameGuessesTab(self):
        a = self.write('typed.csv', 'x,y\n1,2\n')
        dlg = self.dialog()
        self.selectTab(dlg, 'Standard')
        dlg.filenameedit.setEditText(a)
        dlg.filenameedit.lineEdit().editingFinished.emit()
        process()
        self.assertEqual(self.tabName(dlg), 'Lab CSV')
        # not guessed again for the same name, so a tab chosen by hand
        # stays
        self.selectTab(dlg, 'CSV')
        dlg.filenameedit.lineEdit().editingFinished.emit()
        self.assertEqual(self.tabName(dlg), 'CSV')

class OptionsTest(WindowCase):
    """Remembered options of the lab import tabs."""

    def labTab(self, dlg):
        self.selectTab(dlg, 'Lab CSV')
        return dlg.methodtab.currentWidget()

    def control(self, tab, name):
        plugin = tab.getSelectedPlugin()
        i = [f.name for f in plugin.fields].index(name)
        return plugin.fields[i], tab.fields[i]

    def testRemembered(self):
        setting.settingdb['import_plugin_fields'] = {}
        dlg = self.dialog()
        tab = self.labTab(dlg)
        field, cntrls = self.control(tab, 'skip_lines')
        field.setControlVal(cntrls, 2)
        dlg.close()
        process()

        dlg2 = self.dialog()
        tab2 = self.labTab(dlg2)
        field, cntrls = self.control(tab2, 'skip_lines')
        self.assertEqual(field.getControlResults(cntrls), 2)

        # Reset goes back to the defaults and forgets them
        dlg2.slotReset()
        process()
        self.assertEqual(field.getControlResults(cntrls), 0)
        self.assertNotIn(
            'Lab CSV', setting.settingdb['import_plugin_fields'])

    def testBadSavedValue(self):
        setting.settingdb['import_plugin_fields'] = {
            'Lab CSV': {'skip_lines': 'not a number', 'unknown': 1}}
        dlg = self.dialog()
        tab = self.labTab(dlg)
        field, cntrls = self.control(tab, 'skip_lines')
        self.assertEqual(field.getControlResults(cntrls), 0)

    def testPreviewGetsHeight(self):
        dlg = self.dialog()
        tab = self.labTab(dlg)
        lay = tab.layout()
        self.assertGreater(
            lay.stretch(lay.indexOf(tab.groupBox_2)),
            lay.stretch(lay.indexOf(tab.paramscroll)))
        self.assertIs(tab.paramscroll.widget(), tab.pluginParams)

    def testResultSummaryInPluginTab(self):
        fn = self.write('g.csv', GAPPY)
        dlg = self.dialog()
        tab = self.labTab(dlg)
        dlg.filenameedit.setEditText(fn)
        dlg.slotUpdatePreview()
        process()
        dlg.slotImport()
        process()
        text = tab.pluginPreview.toPlainText()
        self.assertIn('Summary: 2 datasets, 8 rows', text)
        self.assertIn('Unreadable cells (not numbers, imported as NaN): 1',
                      text)
        self.assertIn('Imported data for datasets:', text)

if __name__ == '__main__':
    unittest.main()
