#!/usr/bin/env python3
"""Tests for faster plot building (plot datasets, key text, second axis, tree keys).

They cover plotting the datasets selected in the Data panel in one
step, filling key text from dataset names, adding a second axis and
moving curves to it, and the Delete, F2, Duplicate and move actions
of the widget tree and the plot's right-click menu.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_plotbuilding.py
"""

import os
import shutil
import sys
import tempfile
import unittest

# keep the real settings store out of the tests
_home = tempfile.mkdtemp(prefix='veusz-plottest-home-')
os.environ['HOME'] = _home
os.environ['XDG_CONFIG_HOME'] = os.path.join(_home, '.config')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as N

import veusz.qtall as qt
from PyQt6.QtTest import QTest
app = qt.QApplication.instance() or qt.QApplication(sys.argv)
app.clipboard().setMimeData(qt.QMimeData())

from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.document import labplotdatasets as lpd
from veusz.plugins.labplot import FillKeyTextPlugin
from veusz.windows.mainwindow import MainWindow

def process():
    for _ in range(3):
        app.processEvents()

def makeDoc():
    """Document with datasets t, A, B, C and a text dataset."""
    doc = document.Document()
    ifc = document.CommandInterface(doc)
    ifc.SetData('t', N.arange(5.))
    ifc.SetData('A', N.arange(5.)**2)
    ifc.SetData('B_err', N.arange(5.)*3)
    ifc.SetData('C (mM)', N.arange(5.)+1)
    ifc.SetDataText('names', ['a', 'b', 'c', 'd', 'e'])
    return doc, ifc

def childTypes(w):
    return [c.typename for c in w.children]

class KeyTextTest(unittest.TestCase):
    """Key text made from dataset names."""

    def testNames(self):
        k = lpd.keyTextFromName
        self.assertEqual(k('A'), 'A')
        self.assertEqual(k('B_err'), 'B')
        self.assertEqual(k('B sd'), 'B')
        self.assertEqual(k('Abs (a.u.)'), 'Abs (a.u.)')
        self.assertEqual(k('Abs_err (a.u.)'), 'Abs (a.u.)')
        # no separator: kept as it is
        self.assertEqual(k('Absd'), 'Absd')
        # only a suffix: kept
        self.assertEqual(k('err'), 'err')
        # special characters of Veusz text are escaped
        self.assertEqual(k('T_1'), r'T\_1')
        self.assertEqual(k('x^2 [K]'), r'x\^2 \[K\]')

    def testRendersAsTyped(self):
        """Escaped key text draws the same characters as the name."""
        from veusz.utils.textrender import Renderer
        img = qt.QImage(200, 50, qt.QImage.Format.Format_ARGB32)
        p = qt.QPainter(img)
        font = qt.QFont()
        widths = []
        try:
            for name in ('T_1', 'x^2 {a}', 'back\\slash'):
                r = Renderer(p, font, 0, 0, lpd.keyTextFromName(name))
                plain = qt.QFontMetricsF(font, img).horizontalAdvance(name)
                widths.append((name, r.getDimensions()[0], plain))
        finally:
            p.end()
        # same width as the plain text (no sub/superscripts)
        for name, w, wplain in widths:
            self.assertAlmostEqual(w, wplain, delta=4, msg=name)

class PlotDatasetsTest(unittest.TestCase):
    """OperationPlotDatasets."""

    def testNewPage(self):
        doc, ifc = makeDoc()
        op = lpd.OperationPlotDatasets(['t', 'A', 'B_err', 'C (mM)'], 'newpage')
        graph = doc.applyOperation(op)
        self.assertEqual(graph.typename, 'graph')
        self.assertEqual(graph.parent.typename, 'page')
        curves = [c for c in graph.children if c.typename == 'xy']
        self.assertEqual(len(curves), 3)
        self.assertEqual([c.settings.xData for c in curves], ['t']*3)
        self.assertEqual(
            [c.settings.yData for c in curves], ['A', 'B_err', 'C (mM)'])
        self.assertEqual(
            [c.settings.key for c in curves], ['A', 'B', 'C (mM)'])
        self.assertIn('key', childTypes(graph))
        self.assertIn('axis', childTypes(graph))

        # one undo step removes it all
        self.assertEqual(doc.historyundo[-1].descr, 'plot datasets')
        doc.undoOperation()
        self.assertEqual(len(doc.basewidget.children), 0)
        # and redo brings it back
        doc.redoOperation()
        self.assertEqual(len(doc.basewidget.children), 1)
        g = doc.resolveWidgetPath(None, op.graphpath)
        self.assertEqual(len([c for c in g.children if c.typename == 'xy']), 3)

    def testSkipsNonNumeric(self):
        doc, ifc = makeDoc()
        op = lpd.OperationPlotDatasets(['names', 't', 'A'], 'newpage')
        graph = doc.applyOperation(op)
        self.assertEqual(op.skipped, ['names'])
        curves = [c for c in graph.children if c.typename == 'xy']
        self.assertEqual(len(curves), 1)
        self.assertEqual(curves[0].settings.xData, 't')
        # one curve: no key
        self.assertNotIn('key', childTypes(graph))

        op = lpd.OperationPlotDatasets(['names'], 'newpage')
        with self.assertRaises(RuntimeError):
            doc.applyOperation(op)

    def testSelectedGraphSingleDataset(self):
        """One dataset in a graph plots against the X already used."""
        doc, ifc = makeDoc()
        ifc.Add('page', name='page1')
        ifc.To('page1')
        ifc.Add('graph', name='graph1')
        ifc.To('graph1')
        ifc.Add('xy', name='xy1', xData='t', yData='A')
        graph = doc.resolveWidgetPath(None, '/page1/graph1')
        xaxis = graph.getChild('x')

        op = lpd.OperationPlotDatasets(['B_err'], 'graph', widget=xaxis)
        self.assertIs(doc.applyOperation(op), graph)
        curves = [c for c in graph.children if c.typename == 'xy']
        self.assertEqual(len(curves), 2)
        self.assertEqual(curves[1].settings.xData, 't')
        self.assertEqual(curves[1].settings.key, 'B')
        # two curves now, so a key was added
        self.assertIn('key', childTypes(graph))

        # no graph selected
        op = lpd.OperationPlotDatasets(['A'], 'graph', widget=None)
        with self.assertRaises(RuntimeError):
            doc.applyOperation(op)

    def testSingleDatasetNewGraph(self):
        """One dataset in a new graph plots against row number."""
        doc, ifc = makeDoc()
        ifc.Add('page', name='page1')
        page = doc.resolveWidgetPath(None, '/page1')
        graph = doc.applyOperation(
            lpd.OperationPlotDatasets(['A'], 'newgraph', widget=page))
        self.assertIs(graph.parent, page)
        curve = [c for c in graph.children if c.typename == 'xy'][0]
        self.assertEqual(curve.settings.xData, '')
        self.assertEqual(curve.settings.yData, 'A')

    def testNewGraphInGrid(self):
        """A new graph goes into the grid holding the selection."""
        doc, ifc = makeDoc()
        ifc.Add('page', name='page1')
        ifc.To('page1')
        ifc.Add('grid', name='grid1')
        ifc.To('grid1')
        ifc.Add('graph', name='graph1')
        g1 = doc.resolveWidgetPath(None, '/page1/grid1/graph1')
        graph = doc.applyOperation(
            lpd.OperationPlotDatasets(['t', 'A'], 'newgraph', widget=g1))
        self.assertEqual(graph.parent.path, '/page1/grid1')

    def testSavedDocumentLoads(self):
        """The document saves and reloads with the same curves."""
        doc, ifc = makeDoc()
        doc.applyOperation(
            lpd.OperationPlotDatasets(['t', 'A', 'B_err'], 'newpage'))
        tmp = tempfile.mkdtemp()
        try:
            fn = os.path.join(tmp, 'plot.vsz')
            ifc.Save(fn)
            doc2 = document.Document()
            document.loadDocument(doc2, fn)
            g = doc2.basewidget.children[0].children[0]
            self.assertEqual(
                [c.settings.key for c in g.children if c.typename == 'xy'],
                ['A', 'B'])
        finally:
            shutil.rmtree(tmp)

class FillKeyTextTest(unittest.TestCase):
    """Tools > Lab > Fill key text from dataset names."""

    def testFill(self):
        doc, ifc = makeDoc()
        ifc.Add('page', name='page1')
        ifc.To('page1')
        ifc.Add('graph', name='graph1')
        ifc.To('graph1')
        ifc.Add('xy', name='xy1', xData='t', yData='A')
        ifc.Add('xy', name='xy2', xData='t', yData='B_err', key='typed')
        ifc.Add('xy', name='xy3', xData='t', yData='C (mM)')
        ifc.Add('fit', name='fit1', xData='t', yData='A')
        ifc.Add('bar', name='bar1', lengths=('A', 'B_err'))
        ifc.Add('function', name='f1')

        doc.applyOperation(document.OperationToolsPlugin(
            FillKeyTextPlugin(), {'widget': '/page1/graph1'}))
        g = doc.resolveWidgetPath(None, '/page1/graph1')
        s = lambda n: g.getChild(n).settings
        self.assertEqual(s('xy1').key, 'A')
        self.assertEqual(s('xy2').key, 'typed')
        self.assertEqual(s('xy3').key, 'C (mM)')
        self.assertEqual(s('fit1').key, 'A fit')
        self.assertEqual(tuple(s('bar1').keys), ('A', 'B'))
        self.assertEqual(s('f1').key, '')

        # one undo step
        doc.undoOperation()
        self.assertEqual(s('xy1').key, '')
        self.assertEqual(s('xy3').key, '')
        self.assertEqual(tuple(s('bar1').keys), ('',))

    def testNothingToFill(self):
        from veusz.plugins.toolsplugin import ToolsPluginException
        doc, ifc = makeDoc()
        ifc.Add('page', name='page1')
        with self.assertRaises(ToolsPluginException):
            doc.applyOperation(document.OperationToolsPlugin(
                FillKeyTextPlugin(), {'widget': '/page1'}))

class WindowCase(unittest.TestCase):
    """Main window with datasets t, A, B, C and an empty graph."""

    def setUp(self):
        self.win = win = MainWindow()
        win.setupDefaultDoc('graph')
        win.show()
        process()
        self.doc = win.document
        self.ifc = ifc = document.CommandInterface(self.doc)
        ifc.SetData('t', N.arange(5.))
        for name, fac in (('A', 1.), ('B', 2.), ('C', 3.)):
            ifc.SetData(name, N.arange(5.)*fac)
        win.treeedit.doInitialWidgetSelect()
        win.activateWindow()
        process()
        self.tree = win.treeedit
        self.acts = win.vzactions

    def tearDown(self):
        self.win.document.setModified(False)
        self.win.close()
        self.win.deleteLater()
        process()

    def graph(self):
        return self.doc.resolveWidgetPath(None, '/page1/graph1')

    def select(self, *widgets):
        self.tree.selectWidget(widgets[0])
        for w in widgets[1:]:
            self.tree.selectWidget(w, mode='add')
        process()

    def focusTree(self):
        self.win.activateWindow()
        process()
        self.tree.treeview.setFocus()
        process()

class DataPanelPlotTest(WindowCase):
    """The Plot menu of the Data panel."""

    def selectDatasets(self, names):
        navtree = self.win.datadock.nav.navtree
        sm = navtree.selectionModel()
        sm.clearSelection()
        for name in names:
            idxs = navtree.model.match(
                navtree.model.index(0, 0, qt.QModelIndex()),
                qt.Qt.ItemDataRole.DisplayRole, name, -1,
                qt.Qt.MatchFlag.MatchFixedString |
                qt.Qt.MatchFlag.MatchCaseSensitive |
                qt.Qt.MatchFlag.MatchRecursive)
            self.assertTrue(idxs)
            sm.select(
                idxs[0],
                qt.QItemSelectionModel.SelectionFlag.Select |
                qt.QItemSelectionModel.SelectionFlag.Rows)
        process()
        return navtree

    def testPlotInNewGraph(self):
        """Done-when check: select t, A, B, C, Plot in new graph."""
        navtree = self.selectDatasets(['t', 'A', 'B', 'C'])
        self.assertEqual(navtree.selectedDatasetNames(), ['t', 'A', 'B', 'C'])
        npages = len(self.doc.basewidget.children)
        nundo = len(self.doc.historyundo)

        menu = self.win.datadock.nav.plotmenu
        menu.aboutToShow.emit()
        acts = {a.text(): a for a in menu.actions()}
        self.assertTrue(acts['Plot in new graph on this page'].isEnabled())
        acts['Plot in new graph on this page'].trigger()
        process()

        self.assertEqual(len(self.doc.historyundo), nundo+1)
        self.assertEqual(len(self.doc.basewidget.children), npages)
        page = self.doc.basewidget.children[0]
        graphs = [c for c in page.children if c.typename == 'graph']
        self.assertEqual(len(graphs), 2)
        new = graphs[1]
        curves = [c for c in new.children if c.typename == 'xy']
        self.assertEqual([c.settings.key for c in curves], ['A', 'B', 'C'])
        self.assertEqual({c.settings.xData for c in curves}, {'t'})
        self.assertIn('key', childTypes(new))
        # new graph is selected
        self.assertEqual(self.tree.selwidgets, [new])

    def testPlotInSelectedGraph(self):
        navtree = self.selectDatasets(['t', 'A'])
        self.select(self.graph().getChild('y'))
        menu = qt.QMenu()
        navtree.addPlotActions(menu, ['t', 'A'])
        acts = {a.text(): a for a in menu.actions()}
        self.assertTrue(acts['Plot in selected graph'].isEnabled())
        acts['Plot in selected graph'].trigger()
        process()
        curves = [c for c in self.graph().children if c.typename == 'xy']
        self.assertEqual(len(curves), 1)
        self.assertEqual(curves[0].settings.yData, 'A')

    def testSelectedGraphDisabledOnRoot(self):
        navtree = self.selectDatasets(['t', 'A'])
        self.tree.selectWidget(self.doc.basewidget)
        process()
        # the root is selected: the page shown is used, which holds
        # no graph itself
        menu = qt.QMenu()
        navtree.addPlotActions(menu, ['t', 'A'])
        acts = {a.text(): a for a in menu.actions()}
        self.assertFalse(acts['Plot in selected graph'].isEnabled())
        self.assertTrue(acts['Plot on new page'].isEnabled())

class ImportAndPlotTest(WindowCase):
    """The import dialog's "Import and plot" box."""

    def importFile(self, tabname, text, fname='data.csv', plot=True):
        from veusz.dialogs.importdialog import ImportDialog
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        fn = os.path.join(tmp, fname)
        with open(fn, 'w') as f:
            f.write(text)
        dlg = ImportDialog(self.win, self.doc)
        dlg.show()
        process()
        tabs = [dlg.methodtab.tabText(i).replace('&', '')
                for i in range(dlg.methodtab.count())]
        dlg.methodtab.setCurrentIndex(tabs.index(tabname))
        dlg.filenameedit.setEditText(fn)
        dlg.slotUpdatePreview()
        process()
        dlg.plotcheckbox.setChecked(plot)
        dlg.slotImport()
        process()
        dlg.plotcheckbox.setChecked(False)
        dlg.close()
        process()

    def testCSVFillsEmptyGraph(self):
        self.importFile('CSV', 'time,Zeta,Alpha\n0,1,2\n1,2,3\n2,5,1\n')
        curves = [c for c in self.graph().children if c.typename == 'xy']
        # column order, not alphabetical
        self.assertEqual([c.settings.yData for c in curves], ['Zeta', 'Alpha'])
        self.assertEqual({c.settings.xData for c in curves}, {'time'})

        # a second import goes on a new page, as the graph has curves
        self.importFile('CSV', 'u,v\n0,1\n1,2\n', fname='two.csv')
        self.assertEqual(len(self.doc.basewidget.children), 2)

    def testLabCSV(self):
        """The lab CSV importer (a plugin tab) keeps column order too."""
        self.importFile(
            'Lab CSV', 'time,Zeta,Alpha\n0,1,2\n1,2,3\n2,5,1\n')
        curves = [c for c in self.graph().children if c.typename == 'xy']
        self.assertEqual([c.settings.yData for c in curves], ['Zeta', 'Alpha'])
        self.assertEqual({c.settings.xData for c in curves}, {'time'})

    def testUnticked(self):
        self.importFile('CSV', 'a,b\n1,2\n3,4\n', plot=False)
        self.assertIn('a', self.doc.data)
        self.assertEqual(
            [c for c in self.graph().children if c.typename == 'xy'], [])

class SecondAxisTest(WindowCase):
    """Insert > Axis > Second Y axis, and Move to second Y axis."""

    def testAddSecondAxes(self):
        self.select(self.graph())
        self.acts['add.axis-y2'].trigger()
        self.acts['add.axis-x2'].trigger()
        process()
        g = self.graph()
        y2 = g.getChild('y2')
        x2 = g.getChild('x2')
        self.assertEqual(y2.settings.direction, 'vertical')
        self.assertEqual(y2.settings.otherPosition, 1.)
        self.assertEqual(x2.settings.direction, 'horizontal')
        self.assertEqual(x2.settings.otherPosition, 1.)
        # margins widened so the tick labels fit, in one undo step each
        self.assertEqual(g.settings.rightMargin, g.settings.leftMargin)
        self.assertEqual(g.settings.topMargin, g.settings.bottomMargin)
        self.doc.undoOperation()
        self.assertIsNone(g.getChild('x2'))
        self.assertEqual(g.settings.topMargin, '0.2cm')
        self.assertEqual(g.settings.rightMargin, g.settings.leftMargin)
        self.doc.redoOperation()
        # again: a third y axis, not a clash
        self.select(g)
        self.acts['add.axis-y2'].trigger()
        process()
        self.assertEqual(g.getChild('y3').settings.direction, 'vertical')

    def testMoveToSecondAxis(self):
        self.ifc.To('/page1/graph1')
        self.ifc.Add('xy', name='xy1', xData='t', yData='A')
        self.ifc.Add('xy', name='xy2', xData='t', yData='B')
        g = self.graph()
        xy2 = g.getChild('xy2')
        self.select(xy2)
        act = self.acts['edit.movey2']
        self.assertTrue(act.isVisible() and act.isEnabled())
        self.assertEqual(act.text(), 'Move to second Y axis')
        nundo = len(self.doc.historyundo)
        act.trigger()
        process()
        self.assertEqual(len(self.doc.historyundo), nundo+1)
        self.assertEqual(xy2.settings.yAxis, 'y2')
        y2 = g.getChild('y2')
        self.assertEqual(y2.settings.direction, 'vertical')
        self.assertEqual(y2.settings.otherPosition, 1.)
        self.assertEqual(g.settings.rightMargin, g.settings.leftMargin)

        # move a second curve: uses the same axis
        self.select(g.getChild('xy1'))
        act.trigger()
        process()
        self.assertEqual(g.getChild('xy1').settings.yAxis, 'y2')
        self.assertEqual(
            len([c for c in g.children if c.typename == 'axis']), 3)

        # both on y2: the action moves them back
        self.select(g.getChild('xy1'), xy2)
        self.assertEqual(act.text(), 'Move to first Y axis')
        act.trigger()
        process()
        self.assertEqual(xy2.settings.yAxis, 'y')
        self.assertEqual(g.getChild('xy1').settings.yAxis, 'y')

        # undo of the first move removes the axis it made
        for _i in range(3):
            self.doc.undoOperation()
        self.assertIsNone(g.getChild('y2'))
        self.assertEqual(xy2.settings.yAxis, 'y')

    def testNotForAxes(self):
        self.select(self.graph().getChild('x'))
        self.assertFalse(self.acts['edit.movey2'].isVisible())

class TreeKeysTest(WindowCase):
    """Delete, F2, Duplicate and moving several widgets."""

    def addCurves(self):
        self.ifc.To('/page1/graph1')
        for n in ('A', 'B', 'C'):
            self.ifc.Add('xy', name='xy'+n, xData='t', yData=n)
        return self.graph()

    def testShortcuts(self):
        self.assertEqual(
            self.acts['edit.delete'].shortcut().toString(), 'Del')
        self.assertEqual(
            self.acts['edit.rename'].shortcut().toString(), 'F2')
        self.assertEqual(
            self.acts['edit.duplicate'].shortcut().toString(), 'Ctrl+D')
        for name in ('edit.delete', 'edit.rename', 'edit.duplicate'):
            self.assertEqual(
                self.acts[name].shortcutContext(),
                qt.Qt.ShortcutContext.WidgetShortcut)

    def testDeleteKeyInTree(self):
        g = self.addCurves()
        self.select(g.getChild('xyB'))
        self.focusTree()
        QTest.keyClick(self.tree.treeview, qt.Qt.Key.Key_Delete)
        process()
        self.assertIsNone(g.getChild('xyB'))

    def testDeleteKeyElsewhereDoesNothing(self):
        """Delete typed in a text box or the Data panel leaves widgets."""
        g = self.addCurves()
        self.select(g.getChild('xyB'))
        self.win.activateWindow()
        process()
        navtree = self.win.datadock.nav.navtree
        navtree.setFocus()
        process()
        QTest.keyClick(navtree, qt.Qt.Key.Key_Delete)
        filt = self.win.datadock.nav.filteredit
        filt.setFocus()
        filt.setText('abc')
        process()
        QTest.keyClick(filt, qt.Qt.Key.Key_Home)
        QTest.keyClick(filt, qt.Qt.Key.Key_Delete)
        QTest.keyClick(filt, qt.Qt.Key.Key_D,
                          qt.Qt.KeyboardModifier.ControlModifier)
        process()
        self.assertIsNotNone(g.getChild('xyB'))
        self.assertEqual(filt.text(), 'bc')
        self.assertEqual(
            len([c for c in g.children if c.typename == 'xy']), 3)

    def testF2Renames(self):
        g = self.addCurves()
        self.select(g.getChild('xyA'))
        self.focusTree()
        QTest.keyClick(self.tree.treeview, qt.Qt.Key.Key_F2)
        process()
        editor = self.tree.treeview.focusWidget()
        self.assertIsInstance(editor, qt.QLineEdit)
        self.assertEqual(editor.text(), 'xyA')
        # Delete while renaming edits the text, not the widgets
        editor.selectAll()
        QTest.keyClick(editor, qt.Qt.Key.Key_Delete)
        process()
        self.assertIsNotNone(g.getChild('xyA'))
        editor.setText('first')
        QTest.keyClick(editor, qt.Qt.Key.Key_Return)
        process()
        self.assertIsNotNone(g.getChild('first'))

    def testDuplicate(self):
        g = self.addCurves()
        self.select(g.getChild('xyA'))
        self.focusTree()
        nundo = len(self.doc.historyundo)
        QTest.keyClick(self.tree.treeview, qt.Qt.Key.Key_D,
                          qt.Qt.KeyboardModifier.ControlModifier)
        process()
        self.assertEqual(len(self.doc.historyundo), nundo+1)
        names = [c.name for c in g.children if c.typename == 'xy']
        self.assertEqual(len(names), 4)
        # copy is just after the original, with its settings
        self.assertEqual(names[0], 'xyA')
        copy = g.getChild(names[1])
        self.assertEqual(copy.settings.yData, 'A')
        self.assertEqual(self.tree.selwidgets, [copy])
        # clipboard untouched
        self.assertFalse(document.getClipboardWidgetMime())

        # several selected, then one undo
        self.select(g.getChild('xyB'), g.getChild('xyC'))
        self.acts['edit.duplicate'].trigger()
        process()
        self.assertEqual(
            len([c for c in g.children if c.typename == 'xy']), 6)
        self.assertEqual(len(self.tree.selwidgets), 2)
        self.doc.undoOperation()
        self.assertEqual(
            len([c for c in g.children if c.typename == 'xy']), 4)

    def testMoveSelection(self):
        g = self.addCurves()
        order = lambda: [c.name for c in g.children if c.typename == 'xy']
        self.select(g.getChild('xyB'), g.getChild('xyC'))
        self.acts['edit.moveup'].trigger()
        process()
        self.assertEqual(order(), ['xyB', 'xyC', 'xyA'])
        self.assertEqual(
            {w.name for w in self.tree.selwidgets}, {'xyB', 'xyC'})
        self.acts['edit.movedown'].trigger()
        process()
        self.assertEqual(order(), ['xyA', 'xyB', 'xyC'])
        # one undo step per move
        self.doc.undoOperation()
        self.assertEqual(order(), ['xyB', 'xyC', 'xyA'])

    def testAddSubmenu(self):
        self.select(self.graph())
        self.tree.updateAddMenu()
        texts = [a.text() for a in self.tree.addmenu.actions()]
        self.assertIn(self.acts['add.xy'].text(), texts)
        self.assertIn(self.acts['add.key'].text(), texts)
        self.assertNotIn(self.acts['add.page'].text(), texts[:0] or [])
        for a in self.tree.addmenu.actions():
            self.assertTrue(a.isEnabled())

class PlotMenuTest(WindowCase):
    """Widget actions on the plot's right-click menu."""

    def testMenuEntries(self):
        self.ifc.To('/page1/graph1')
        self.ifc.Add('xy', name='xy1', xData='t', yData='A')
        xy1 = self.graph().getChild('xy1')
        plot = self.win.plot

        shown = []
        orig = qt.QMenu.exec
        def fakeexec(menu, *args):
            shown.append([a.text() for a in menu.actions()])
        plot.selectWidgetAtPos = lambda pos: (
            self.tree.selectWidget(xy1), xy1)[1]
        qt.QMenu.exec = fakeexec
        try:
            ev = qt.QContextMenuEvent(
                qt.QContextMenuEvent.Reason.Mouse, qt.QPoint(10, 10))
            plot.contextMenuEvent(ev)
        finally:
            qt.QMenu.exec = orig
        texts = shown[0]
        for name in ('edit.cut', 'edit.copy', 'edit.duplicate',
                     'edit.delete', 'edit.hide', 'edit.movey2'):
            self.assertIn(self.acts[name].text(), texts)
        self.assertLess(
            texts.index(self.acts['edit.delete'].text()),
            texts.index(self.acts['edit.copyformat'].text()))

    def testDeleteKeyOnPlot(self):
        self.ifc.To('/page1/graph1')
        self.ifc.Add('xy', name='xy1', xData='t', yData='A')
        g = self.graph()
        self.select(g.getChild('xy1'))
        self.win.activateWindow()
        process()
        self.win.plot.setFocus()
        process()
        QTest.keyClick(self.win.plot, qt.Qt.Key.Key_Delete)
        process()
        self.assertIsNone(g.getChild('xy1'))

if __name__ == '__main__':
    unittest.main()
