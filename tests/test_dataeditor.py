#!/usr/bin/env python3
"""Tests for the data editor and Data panel (paste, column tools, housekeeping).

They cover pasting a table of text into the data editor, pasting as
new datasets, clearing cells, deleting and inserting several rows,
sorting, filling, going to a row, new datasets and columns from a
formula, and in the Data panel the case-insensitive filter, the
Delete key with its warning, Used by, Select unused datasets and
Rename.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_dataeditor.py
"""

import os
import sys
import tempfile
import unittest

# keep the real settings store out of the tests
_home = tempfile.mkdtemp(prefix='veusz-dataedit-home-')
os.environ['HOME'] = _home
os.environ['XDG_CONFIG_HOME'] = os.path.join(_home, '.config')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as N

import veusz.qtall as qt
from PyQt6.QtTest import QTest
app = qt.QApplication.instance() or qt.QApplication(sys.argv)
app.clipboard().setMimeData(qt.QMimeData())

from veusz import document, datasets
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.document import labdatapaste as ldp
from veusz.windows.mainwindow import MainWindow

def process():
    for _ in range(3):
        app.processEvents()

def nanlist(a):
    return ['nan' if (isinstance(v, float) and N.isnan(v)) else v
            for v in list(a)]

class SetValuesOperationTest(unittest.TestCase):
    """OperationDatasetSetValues and OperationDatasetsSortRows."""

    def setUp(self):
        self.doc = document.Document()
        self.ifc = document.CommandInterface(self.doc)
        self.ifc.SetData('a', [1., 2., 3.], symerr=[.1, .2, .3])
        self.ifc.SetDataText('t', ['x', 'y', 'z'])

    def testOverwriteAndExtend(self):
        op = document.OperationDatasetSetValues('a', 'data', 2, [7., 8., 9.])
        self.doc.applyOperation(op)
        a = self.doc.data['a']
        self.assertEqual(list(a.data), [1., 2., 7., 8., 9.])
        # new rows have no error value
        self.assertEqual(nanlist(a.serr), [.1, .2, .3, 'nan', 'nan'])
        self.doc.undoOperation()
        a = self.doc.data['a']
        self.assertEqual(list(a.data), [1., 2., 3.])
        self.assertEqual(list(a.serr), [.1, .2, .3])
        self.doc.redoOperation()
        self.assertEqual(list(self.doc.data['a'].data), [1., 2., 7., 8., 9.])

    def testNewErrorColumn(self):
        self.ifc.SetData('b', [1., 2.])
        self.doc.applyOperation(
            document.OperationDatasetSetValues('b', 'perr', 0, [.5]))
        self.assertEqual(list(self.doc.data['b'].perr), [.5, 0.])
        self.doc.undoOperation()
        self.assertIsNone(self.doc.data['b'].perr)

    def testText(self):
        self.doc.applyOperation(
            document.OperationDatasetSetValues('t', 'data', 1, ['q', 'r', 's']))
        self.assertEqual(self.doc.data['t'].data, ['x', 'q', 'r', 's'])
        self.doc.undoOperation()
        self.assertEqual(self.doc.data['t'].data, ['x', 'y', 'z'])

    def testSortRows(self):
        self.ifc.SetData('k', [3., N.nan, 1.])
        op = document.OperationDatasetsSortRows(['k', 'a', 't'], 'k')
        self.doc.applyOperation(op)
        self.assertEqual(nanlist(self.doc.data['k'].data), [1., 3., 'nan'])
        self.assertEqual(list(self.doc.data['a'].data), [3., 1., 2.])
        self.assertEqual(list(self.doc.data['a'].serr), [.3, .1, .2])
        self.assertEqual(self.doc.data['t'].data, ['z', 'x', 'y'])
        self.doc.undoOperation()
        self.assertEqual(list(self.doc.data['a'].data), [1., 2., 3.])
        self.assertEqual(self.doc.data['t'].data, ['x', 'y', 'z'])

        # descending keeps NaN last
        self.doc.applyOperation(document.OperationDatasetsSortRows(
            ['k', 'a'], 'k', descending=True))
        self.assertEqual(nanlist(self.doc.data['k'].data), [3., 1., 'nan'])

        # text key
        self.doc.undoOperation()
        self.doc.applyOperation(document.OperationDatasetsSortRows(
            ['t', 'a'], 't', descending=True))
        self.assertEqual(self.doc.data['t'].data, ['z', 'y', 'x'])

    def testSortLengthMismatch(self):
        self.ifc.SetData('short', [1., 2.])
        with self.assertRaises(RuntimeError):
            self.doc.applyOperation(
                document.OperationDatasetsSortRows(['a', 'short'], 'a'))
        self.assertEqual(list(self.doc.data['short'].data), [1., 2.])

class PastePlanTest(unittest.TestCase):
    """Splitting and converting pasted text."""

    def setUp(self):
        self.doc = document.Document()
        self.ifc = document.CommandInterface(self.doc)
        self.ifc.SetData('x', [0., 0.])
        self.ifc.SetData('y', [0., 0.])

    def testSplit(self):
        self.assertEqual(ldp.splitTable('1\t2\r\n3\t4\r\n\r\n'),
                         [['1', '2'], ['3', '4']])
        self.assertEqual(ldp.splitTable('1;2\n3;4\n'), [['1', '2'], ['3', '4']])
        self.assertEqual(ldp.splitTable('5\n6\n'), [['5'], ['6']])

    def testHeaderAndNewColumns(self):
        plan = ldp.PastePlan(
            self.doc, [('x', 'data'), ('y', 'data')], 0,
            'time\tsignal\tlabel\tother\n1\t10\ta\t5\n2\t20\tb\t6\n3\t\tc\t7\n')
        self.assertEqual(plan.header, ['time', 'signal', 'label', 'other'])
        self.assertEqual(plan.extraColumns, 2)
        self.assertEqual(plan.newNames(), ['label', 'other'])
        self.doc.applyOperation(plan.operation(createnew=True))
        self.assertEqual(list(self.doc.data['x'].data), [1., 2., 3.])
        self.assertEqual(nanlist(self.doc.data['y'].data), [10., 20., 'nan'])
        self.assertEqual(self.doc.data['label'].data, ['a', 'b', 'c'])
        self.assertEqual(list(self.doc.data['other'].data), [5., 6., 7.])
        # one undo removes it all
        self.doc.undoOperation()
        self.assertNotIn('label', self.doc.data)
        self.assertEqual(list(self.doc.data['x'].data), [0., 0.])

    def testNoNewColumns(self):
        plan = ldp.PastePlan(self.doc, [('y', 'data')], 1, '7\t8\n9\t10\n')
        self.assertIsNone(plan.header)
        self.doc.applyOperation(plan.operation(createnew=False))
        self.assertEqual(list(self.doc.data['y'].data), [0., 7., 9.])
        self.assertNotIn('pasted', self.doc.data)

    def testBadCell(self):
        plan = ldp.PastePlan(self.doc, [('x', 'data')], 0, '1\nabc\n3\n')
        with self.assertRaisesRegex(ldp.PasteError, 'abc'):
            plan.operation()

    def testReadOnly(self):
        self.ifc.SetDataExpression('e', 'x*2', linked=True)
        plan = ldp.PastePlan(self.doc, [('e', 'data')], 0, '1\n')
        with self.assertRaises(ldp.PasteError):
            plan.operation()

    def testPasteAsNew(self):
        op, names = ldp.pasteAsNewDatasets(
            self.doc, 'Time (s)\tAbs\tAbs_err\n0\t0,5\t0,1\n1\t0,7\t0,1\n')
        self.doc.applyOperation(op)
        self.assertIn('Abs', names)
        self.assertEqual(list(self.doc.data['Abs'].data), [.5, .7])
        with self.assertRaises(ldp.PasteError):
            ldp.pasteAsNewDatasets(self.doc, '   ')
        # names never clash
        op, names2 = ldp.pasteAsNewDatasets(self.doc, 'Abs\n1\n2\n')
        self.assertEqual(names2, ['Abs_2'])

class UsesTest(unittest.TestCase):
    """Which widgets and datasets use a dataset."""

    def testUses(self):
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.SetData('x', [1., 2., 3.])
        ifc.SetData('y', [1., 4., 9.])
        ifc.SetData('spare', [1., 2.])
        ifc.SetDataExpression('y2', 'y*2', linked=True)
        ifc.SetData('my data', [1., 2., 3.])
        ifc.SetDataExpression('z', '`my data`+1', linked=True)
        ifc.DatasetPlugin('Add Datasets', {
            'ds_in': ('x', 'y'), 'ds_out': 'sum'})
        ifc.Add('page', name='page1')
        ifc.To('page1')
        ifc.Add('graph', name='graph1')
        ifc.To('graph1')
        ifc.Add('xy', name='xy1', xData='x', yData='y2')
        ifc.Add('bar', name='bar1', lengths=('sum',))

        w, d = ldp.datasetUses(doc, 'x')
        self.assertEqual([x.path for x in w], ['/page1/graph1/xy1'])
        self.assertEqual(d, ['sum'])
        w, d = ldp.datasetUses(doc, 'y')
        self.assertEqual(w, [])
        self.assertEqual(sorted(d), ['sum', 'y2'])
        w, d = ldp.datasetUses(doc, 'my data')
        self.assertEqual(d, ['z'])
        w, d = ldp.datasetUses(doc, 'sum')
        self.assertEqual([x.path for x in w], ['/page1/graph1/bar1'])
        self.assertEqual(ldp.unusedDatasets(doc), ['spare', 'z'])

    def testFitOutputsUnused(self):
        """A plugin's outputs do not count as using each other."""
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.SetData('x', [1., 2., 3.])
        ifc.DatasetPlugin('Extremes', {
            'ds_in': ('x',), 'ds_min': 'lo', 'ds_max': 'hi'})
        self.assertEqual(ldp.unusedDatasets(doc), ['hi', 'lo'])

class WindowCase(unittest.TestCase):
    """Main window and data editor with datasets a, b (length 4)."""

    def setUp(self):
        self.win = win = MainWindow()
        win.setupDefaultDoc('graph')
        win.show()
        process()
        self.doc = win.document
        self.ifc = ifc = document.CommandInterface(self.doc)
        ifc.SetData('a', [4., 2., 3., 1.], symerr=[.4, .2, .3, .1])
        ifc.SetData('b', [40., 20., 30., 10.])
        ifc.SetDataText('c', ['d', 'b', 'c', 'a'])
        win.treeedit.doInitialWidgetSelect()
        process()

    def tearDown(self):
        for dlg in list(getattr(self, 'dialogs', [])):
            dlg.close()
        self.win.document.setModified(False)
        self.win.close()
        self.win.deleteLater()
        process()

    def editor(self, names):
        from veusz.dialogs.dataeditdialog import DataEditDialog
        dlg = DataEditDialog(self.win, self.doc)
        self.dialogs = [dlg]
        dlg.show()
        process()
        nav = dlg.dsbrowser.navtree
        sm = nav.selectionModel()
        sm.clearSelection()
        for name in names:
            idx = nav.model.match(
                nav.model.index(0, 0, qt.QModelIndex()),
                qt.Qt.ItemDataRole.DisplayRole, name, -1,
                qt.Qt.MatchFlag.MatchFixedString |
                qt.Qt.MatchFlag.MatchCaseSensitive |
                qt.Qt.MatchFlag.MatchRecursive)[0]
            sm.select(idx, qt.QItemSelectionModel.SelectionFlag.Select |
                      qt.QItemSelectionModel.SelectionFlag.Rows)
        process()
        dlg.slotDatasetsSelected(names)
        process()
        return dlg

    def setCurrent(self, dlg, row, col):
        view = dlg.datatableview
        view.setCurrentIndex(view.model().index(row, col))

    def selectCells(self, dlg, cells):
        view = dlg.datatableview
        sm = view.selectionModel()
        sm.clearSelection()
        for r, c in cells:
            sm.select(view.model().index(r, c),
                      qt.QItemSelectionModel.SelectionFlag.Select)

class EditorPasteTest(WindowCase):

    def testPasteIntoMulti(self):
        dlg = self.editor(['a', 'b'])
        # columns: a data, a serr, b data
        self.setCurrent(dlg, 2, 0)
        nundo = len(self.doc.historyundo)
        self.assertTrue(dlg.pasteText('7\t0.7\t70\n8\t0.8\t80\n9\t0.9\t90\n'))
        self.assertEqual(len(self.doc.historyundo), nundo+1)
        self.assertEqual(list(self.doc.data['a'].data), [4., 2., 7., 8., 9.])
        self.assertEqual(list(self.doc.data['a'].serr), [.4, .2, .7, .8, .9])
        self.assertEqual(list(self.doc.data['b'].data), [40., 20., 70., 80., 90.])
        self.doc.undoOperation()
        self.assertEqual(list(self.doc.data['a'].data), [4., 2., 3., 1.])
        self.assertEqual(list(self.doc.data['b'].data), [40., 20., 30., 10.])

    def testPasteKeyAndWider(self):
        dlg = self.editor(['b'])
        self.setCurrent(dlg, 0, 0)
        app.clipboard().setText('5\t6\n7\t8\n')
        # the editor asks; answer No: only the shown columns are filled
        orig = qt.QMessageBox.question
        qt.QMessageBox.question = staticmethod(
            lambda *a, **k: qt.QMessageBox.StandardButton.No)
        try:
            dlg.activateWindow()
            dlg.datatableview.setFocus()
            process()
            QTest.keyClick(dlg.datatableview, qt.Qt.Key.Key_V,
                           qt.Qt.KeyboardModifier.ControlModifier)
            process()
        finally:
            qt.QMessageBox.question = orig
        # b has data and three (empty) error columns: 6 and 8 go to
        # b's symmetric errors
        self.assertEqual(list(self.doc.data['b'].data), [5., 7., 30., 10.])
        self.assertEqual(list(self.doc.data['b'].serr), [6., 8., 0., 0.])
        self.assertNotIn('pasted', self.doc.data)

    def testPasteMakesNewDatasets(self):
        dlg = self.editor(['c'])
        self.setCurrent(dlg, 0, 0)
        self.assertTrue(dlg.pasteText(
            'name\tval\nq\t1\nr\t2\n', createnew=True))
        self.assertEqual(self.doc.data['c'].data, ['q', 'r', 'c', 'a'])
        self.assertEqual(list(self.doc.data['val'].data), [1., 2.])

    def testPasteIn2DRefused(self):
        self.ifc.SetData2D('img', [[1., 2.], [3., 4.]])
        dlg = self.editor(['img'])
        shown = []
        orig = qt.QMessageBox.warning
        qt.QMessageBox.warning = staticmethod(lambda *a: shown.append(a[2]))
        try:
            self.assertFalse(dlg.pasteText('1\n'))
        finally:
            qt.QMessageBox.warning = orig
        self.assertTrue(shown)

class EditorToolsTest(WindowCase):

    def testClearCells(self):
        dlg = self.editor(['a', 'c'])
        # columns: a data, a serr, c data
        self.selectCells(dlg, [(0, 0), (1, 1), (2, 2), (9, 0)])
        dlg.slotClearCells()
        self.assertEqual(nanlist(self.doc.data['a'].data), ['nan', 2., 3., 1.])
        self.assertEqual(nanlist(self.doc.data['a'].serr), [.4, 'nan', .3, .1])
        self.assertEqual(self.doc.data['c'].data, ['d', 'b', '', 'a'])
        self.doc.undoOperation()
        self.assertEqual(list(self.doc.data['a'].data), [4., 2., 3., 1.])
        self.assertEqual(self.doc.data['c'].data, ['d', 'b', 'c', 'a'])

    def testDeleteKeyClears(self):
        dlg = self.editor(['b'])
        self.selectCells(dlg, [(1, 0)])
        self.setCurrent(dlg, 1, 0)
        self.selectCells(dlg, [(1, 0)])
        dlg.activateWindow()
        dlg.datatableview.setFocus()
        process()
        QTest.keyClick(dlg.datatableview, qt.Qt.Key.Key_Delete)
        process()
        self.assertEqual(nanlist(self.doc.data['b'].data), [40., 'nan', 30., 10.])

    def testDeleteInsertRows(self):
        dlg = self.editor(['a', 'b'])
        self.selectCells(dlg, [(0, 0), (2, 2), (3, 0)])
        dlg.slotDeleteRow()
        self.assertEqual(list(self.doc.data['a'].data), [2.])
        self.assertEqual(list(self.doc.data['b'].data), [20.])
        self.doc.undoOperation()
        self.assertEqual(list(self.doc.data['a'].data), [4., 2., 3., 1.])

        self.selectCells(dlg, [(1, 0), (2, 0)])
        dlg.slotInsertRow()
        self.assertEqual(len(self.doc.data['a'].data), 6)
        self.assertEqual(list(self.doc.data['a'].data[:4]), [4., 0., 0., 2.])

    def testSort(self):
        dlg = self.editor(['a', 'b', 'c'])
        dlg.sortRows(0)
        self.assertEqual(list(self.doc.data['a'].data), [1., 2., 3., 4.])
        self.assertEqual(list(self.doc.data['a'].serr), [.1, .2, .3, .4])
        self.assertEqual(list(self.doc.data['b'].data), [10., 20., 30., 40.])
        self.assertEqual(self.doc.data['c'].data, ['a', 'b', 'c', 'd'])
        self.doc.undoOperation()
        self.assertEqual(self.doc.data['c'].data, ['d', 'b', 'c', 'a'])
        # by the text column, descending
        dlg.sortRows(3, descending=True)
        self.assertEqual(self.doc.data['c'].data, ['d', 'c', 'b', 'a'])
        self.assertEqual(list(self.doc.data['b'].data), [40., 30., 20., 10.])

    def testSortLeavesOtherLengths(self):
        self.ifc.SetData('longer', [5., 6., 7., 8., 9.])
        dlg = self.editor(['a', 'longer'])
        dlg.sortRows(0)
        self.assertEqual(list(self.doc.data['longer'].data),
                         [5., 6., 7., 8., 9.])

    def testFill(self):
        dlg = self.editor(['a', 'b'])
        self.selectCells(dlg, [(1, 0), (2, 0), (3, 0), (1, 2), (2, 2)])
        self.assertTrue(dlg.fillCells('0; 0.5'))
        self.assertEqual(list(self.doc.data['a'].data), [4., 0., .5, 1.])
        self.assertEqual(list(self.doc.data['b'].data), [40., 0., .5, 10.])
        self.doc.undoOperation()
        self.assertTrue(dlg.fillCells('7'))
        self.assertEqual(list(self.doc.data['a'].data), [4., 7., 7., 7.])

    def testGoToRowAndFormula(self):
        dlg = self.editor(['b'])
        dlg.goToRow(3)
        self.assertEqual(dlg.datatableview.currentIndex().row(), 2)
        dlg.goToRow(99)
        self.assertEqual(dlg.datatableview.currentIndex().row(), 4)
        cdlg = dlg.slotFormula()
        self.dialogs.append(cdlg)
        self.assertTrue(cdlg.expressionradio.isChecked())
        self.assertEqual(cdlg.dsedits['data'].text(), '`b`')
        self.assertEqual(cdlg.nameedit.text(), 'b_new')
        self.assertEqual(self.win.vzactions['data.pasteasnew'].text().replace('&', ''),
                         'Paste as new datasets')

    def testNewDatasetName(self):
        dlg = self.editor(['b'])
        dlg.newDataset(datasets.Dataset(data=[0.]), name='')
        self.assertIn('new_dataset', self.doc.data)
        dlg.newDataset(datasets.Dataset(data=[0.]), name='mine')
        self.assertIn('mine', self.doc.data)

class DataPanelTest(WindowCase):

    def nav(self):
        return self.win.datadock.nav

    def testCaseInsensitiveFilter(self):
        self.ifc.SetData('Absorbance', [1.])
        nav = self.nav()
        nav.filteredit.setText('absor')
        process()
        model = nav.navtree.model
        names = []
        def walk(parent):
            for r in range(model.rowCount(parent)):
                idx = model.index(r, 0, parent)
                names.append(idx.data())
                walk(idx)
        walk(qt.QModelIndex())
        self.assertIn('Absorbance', names)
        self.assertNotIn('a', names)

    def testDeleteWarnsWhenUsed(self):
        self.ifc.To('/page1/graph1')
        self.ifc.Add('xy', name='xy1', xData='a', yData='b')
        navtree = self.nav().navtree
        asked = []
        orig = qt.QMessageBox.question
        qt.QMessageBox.question = staticmethod(
            lambda *a: (asked.append(a[2]),
                        qt.QMessageBox.StandardButton.No)[1])
        try:
            self.assertFalse(navtree.deleteDatasets(['b']))
            self.assertIn('b', self.doc.data)
            self.assertIn('/page1/graph1/xy1', asked[0])
            # unused: no question
            self.assertTrue(navtree.deleteDatasets(['c']))
            self.assertEqual(len(asked), 1)
            self.assertNotIn('c', self.doc.data)
        finally:
            qt.QMessageBox.question = orig

    def testDeleteKey(self):
        navtree = self.nav().navtree
        navtree.selectDataset('c')
        self.win.activateWindow()
        navtree.setFocus()
        process()
        QTest.keyClick(navtree, qt.Qt.Key.Key_Delete)
        process()
        self.assertNotIn('c', self.doc.data)

    def testUsedByAndUnused(self):
        self.ifc.To('/page1/graph1')
        self.ifc.Add('xy', name='xy1', xData='a', yData='b')
        navtree = self.nav().navtree
        widgets = navtree.showUses(['a'])
        self.assertEqual([w.path for w in widgets], ['/page1/graph1/xy1'])
        self.assertEqual(
            [w.path for w in self.win.treeedit.selwidgets],
            ['/page1/graph1/xy1'])
        self.assertEqual(navtree.selectUnusedDatasets(), ['c'])
        self.assertEqual(navtree.selectedDatasetNames(), ['c'])

    def testRename(self):
        self.ifc.To('/page1/graph1')
        self.ifc.Add('xy', name='xy1', xData='a', yData='b')
        navtree = self.nav().navtree
        self.assertEqual(navtree.renameDataset('b', 'signal'), '')
        self.assertIn('signal', self.doc.data)
        self.assertNotIn('b', self.doc.data)
        # the curve follows the new name
        xy1 = self.doc.resolveWidgetPath(None, '/page1/graph1/xy1')
        self.assertEqual(xy1.settings.yData, 'signal')
        self.assertIn('exists', navtree.renameDataset('signal', 'a'))
        self.assertIn('not an allowed', navtree.renameDataset('a', ''))
        self.doc.undoOperation()
        self.assertIn('b', self.doc.data)
        self.assertEqual(xy1.settings.yData, 'b')

    def testPasteAsNewFromMenu(self):
        app.clipboard().setText('u\tv\n1\t2\n3\t4\n')
        names = self.win.slotDataPasteAsNew()
        self.assertEqual(names, ['u', 'v'])
        self.assertEqual(list(self.doc.data['v'].data), [2., 4.])

if __name__ == '__main__':
    unittest.main()
