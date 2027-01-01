#!/usr/bin/env python3
"""Tests for interface fixes (several widgets selected, undo, data editor).

They cover editing several widgets at once, undo of reload and of failed
dataset tools, the data editor, preferences, file names and renaming.

Each test is named after the defect it covers (GB1 to GB17 in the
interface review of 2027-01-01).

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_guidefects.py
"""

import os
import shutil
import sys
import tempfile
import unittest

# keep the real settings store out of the tests
_home = tempfile.mkdtemp(prefix='veusz-guitest-home-')
os.environ['HOME'] = _home
os.environ['XDG_CONFIG_HOME'] = os.path.join(_home, '.config')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as N

import veusz.qtall as qt
app = qt.QApplication.instance() or qt.QApplication(sys.argv)
app.clipboard().setMimeData(qt.QMimeData())

from veusz import document, setting, plugins
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.dataimport import capture, simpleread
from veusz.windows.mainwindow import MainWindow
from veusz.setting import controls
from veusz.dialogs import plugin as plugindialog
from veusz.dialogs import dataeditdialog, datacreate, preferences
from veusz.dialogs import capturedialog, exceptiondialog
from veusz.qtwidgets.historygroupbox import HistoryGroupBox
from veusz.windows import plotwindow

def process():
    for _ in range(3):
        app.processEvents()

def makeWindow():
    """Main window with a page, graph and two xy widgets that differ."""
    win = MainWindow()
    win.setupDefaultDoc('graph')
    win.show()
    process()
    ifc = document.CommandInterface(win.document)
    ifc.SetData('x', N.arange(5.))
    ifc.SetData('y', N.arange(5.)**2)
    ifc.SetData('y2', N.arange(5.)*3)
    ifc.To('/page1/graph1')
    ifc.Add('xy', name='xy1', autoadd=False)
    ifc.Set('xy1/yData', 'y')
    ifc.Set('xy1/marker', 'circle')
    ifc.Add('xy', name='xy2', autoadd=False)
    ifc.Set('xy2/yData', 'y2')
    ifc.Set('xy2/marker', 'square')
    ifc.Set('xy2/markerSize', '5pt')
    ifc.Set('xy2/PlotLine/width', '2pt')
    ifc.Set('xy2/PlotLine/style', 'dashed')
    win.treeedit.doInitialWidgetSelect()
    win.activateWindow()
    process()
    return win, ifc

def closeWindow(win):
    win.document.setModified(False)
    win.close()
    win.deleteLater()
    process()

class WindowCase(unittest.TestCase):
    def setUp(self):
        self.win, self.ifc = makeWindow()
        self.doc = self.win.document

    def tearDown(self):
        closeWindow(self.win)

    def selectBoth(self):
        w1 = self.doc.resolveWidgetPath(None, '/page1/graph1/xy1')
        w2 = self.doc.resolveWidgetPath(None, '/page1/graph1/xy2')
        self.win.treeedit.selectWidget(w1)
        self.win.treeedit.selectWidget(w2, mode='add')
        process()
        # rebuilding the panels can take window activation away
        self.win.activateWindow()
        process()

    def panelControls(self, types):
        """Visible controls of the properties and formatting panels."""
        found = []
        for panel in (self.win.propdock, self.win.formatdock):
            for c in panel.findChildren(qt.QWidget):
                if isinstance(c, types) and c.isVisibleTo(panel) and \
                   c.isEnabled():
                    found.append(c)
        return found

class TestMultiSelectFocus(WindowCase):
    """GB1, GB11: visiting controls with several widgets selected."""

    SETTINGS = ('yData', 'marker', 'markerSize', 'PlotLine/width',
                'PlotLine/style', 'scalePoints', 'Color/points')

    def values(self, name):
        return {s: self.ifc.Get('/page1/graph1/%s/%s' % (name, s))
                for s in self.SETTINGS}

    def test_focus_changes_nothing(self):
        before1, before2 = self.values('xy1'), self.values('xy2')
        self.selectBoth()
        nundo = len(self.doc.historyundo)
        self.doc.setModified(False)

        # formatting panel tabs each hold their own controls
        tabs = self.win.formatdock.findChildren(qt.QTabWidget)
        visited = 0
        focused = False
        for tabidx in range(max(1, tabs[0].count() if tabs else 1)):
            if tabs:
                tabs[0].setCurrentIndex(tabidx)
                process()
            for c in self.panelControls(
                    (qt.QComboBox, qt.QTextEdit, qt.QLineEdit)):
                if isinstance(c, qt.QLineEdit) and isinstance(
                        c.parent(), qt.QComboBox):
                    continue
                c.setFocus()
                process()
                focused = focused or c.hasFocus()
                self.win.treeedit.treeview.setFocus()
                process()
                visited += 1

        self.assertGreater(visited, 10)
        self.assertTrue(focused)
        self.assertEqual(self.values('xy1'), before1)
        self.assertEqual(self.values('xy2'), before2)
        self.assertEqual(len(self.doc.historyundo), nundo)
        self.assertFalse(self.doc.isModified())

    def test_typed_change_reaches_all(self):
        self.selectBoth()
        ctrl = None
        for c in self.panelControls((controls.Choice,)):
            if c.setting.name == 'markerSize':
                ctrl = c
        self.assertIsNotNone(ctrl)
        ctrl.setFocus()
        process()
        ctrl.setEditText('7pt')
        self.win.treeedit.treeview.setFocus()
        process()
        self.assertEqual(self.ifc.Get('/page1/graph1/xy1/markerSize'), '7pt')
        self.assertEqual(self.ifc.Get('/page1/graph1/xy2/markerSize'), '7pt')

class TestFontNotInstalled(WindowCase):
    """GB4: visiting the font box keeps a font that is not installed."""

    def test_missing_font_kept(self):
        self.ifc.Set('/StyleSheet/Font/font', 'No Such Font Family XYZ')
        w = self.doc.resolveWidgetPath(None, '/page1/graph1/xy1')
        self.win.treeedit.selectWidget(w)
        process()
        self.win.activateWindow()
        process()
        setn = self.doc.resolveSettingPath(None, '/page1/graph1/xy1/Label/font')
        self.assertTrue(setn.isReference())
        nundo = len(self.doc.historyundo)

        fonts = []
        tabs = self.win.formatdock.findChildren(qt.QTabWidget)
        for tabidx in range(tabs[0].count()):
            tabs[0].setCurrentIndex(tabidx)
            process()
            for c in self.win.formatdock.findChildren(controls.FontFamily):
                if c.isVisibleTo(self.win.formatdock) and c not in fonts:
                    fonts.append(c)
        self.assertTrue(fonts)
        for c in fonts:
            self.assertEqual(c.currentText(), 'No Such Font Family XYZ')
            c.setFocus()
            process()
            self.win.treeedit.treeview.setFocus()
            process()

        setn = self.doc.resolveSettingPath(None, '/page1/graph1/xy1/Label/font')
        self.assertTrue(setn.isReference())
        self.assertEqual(len(self.doc.historyundo), nundo)

class TestFilenameCancel(unittest.TestCase):
    """GB9: Browse then Cancel keeps the file name."""

    def test_cancel(self):
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.Add('page')
        ifc.To('page1')
        ifc.Add('imagefile', name='img')
        ifc.Set('img/filename', '/some/where/picture.png')
        setn = doc.resolveSettingPath(None, '/page1/img/filename')
        ctrl = controls.Filename(setn, 'image', None)
        sent = []
        ctrl.sigSettingChanged.connect(lambda c, s, v: sent.append(v))
        orig = qt.QFileDialog.getOpenFileName
        try:
            qt.QFileDialog.getOpenFileName = staticmethod(
                lambda *a, **k: ('', ''))
            ctrl.buttonClicked()
            self.assertEqual(sent, [])
            qt.QFileDialog.getOpenFileName = staticmethod(
                lambda *a, **k: ('/new/pic.png', 'Images'))
            ctrl.buttonClicked()
            self.assertEqual(sent, ['/new/pic.png'])
        finally:
            qt.QFileDialog.getOpenFileName = orig

class _FailingPlugin(plugins.DatasetPlugin):
    name = 'Failing test plugin'
    menu = ('Test', 'Failing')

    def __init__(self):
        self.fields = [plugins.FieldDataset('ds_out', 'Output')]

    def getDatasets(self, fields):
        self.out = plugins.Dataset1D(fields['ds_out'])
        return [self.out]

    def updateDatasets(self, fields, helper):
        raise plugins.DatasetPluginException('deliberate failure')

class TestFailedDatasetTool(unittest.TestCase):
    """GB2: a failing dataset tool is reported and leaves no trace."""

    def check(self, doc, window):
        warnings = []
        orig = qt.QMessageBox.warning
        qt.QMessageBox.warning = staticmethod(
            lambda *a, **k: warnings.append(a))
        nundo = len(doc.historyundo)
        try:
            text = plugindialog.runPlugin(
                window, doc, plugins.SortPlugin(),
                {'ds_in': 'xtypo', 'ds_out': 'sorted', 'ds_sort': '',
                 'reverse': False, 'currentwidget': '/'})
            self.assertEqual(text, '')
            self.assertEqual(len(warnings), 1)
            self.assertNotIn('sorted', doc.data)

            text = plugindialog.runPlugin(
                window, doc, _FailingPlugin(),
                {'ds_out': 'out', 'currentwidget': '/'})
            self.assertEqual(text, '')
            self.assertEqual(len(warnings), 2)
            self.assertNotIn('out', doc.data)
        finally:
            qt.QMessageBox.warning = orig
        self.assertEqual(len(doc.historyundo), nundo)
        self.assertEqual(doc.historyredo, [])
        # earlier steps can still be undone
        doc.undoOperation()

    def test_with_window(self):
        win, ifc = makeWindow()
        try:
            self.check(win.document, win)
        finally:
            closeWindow(win)

    def test_without_window(self):
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.SetData('a', [3, 1, 2])
        self.check(doc, None)

    def test_success_still_works(self):
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.SetData('a', [3., 1., 2.])
        text = plugindialog.runPlugin(
            None, doc, plugins.SortPlugin(),
            {'ds_in': 'a', 'ds_out': 'sorted', 'ds_sort': '',
             'reverse': False, 'currentwidget': '/'})
        self.assertIn('sorted', text)
        self.assertEqual(list(doc.data['sorted'].data), [1., 2., 3.])
        doc.undoOperation()
        self.assertNotIn('sorted', doc.data)

class TestReloadUndo(unittest.TestCase):
    """GB3: reloading linked data can be undone."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix='veusz-guitest-')

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reload_undo(self):
        fn = os.path.join(self.tmpdir, 'd.csv')
        with open(fn, 'w') as f:
            f.write('a,b\n1,2\n3,4\n')
        doc = document.Document()
        ifc = document.CommandInterface(doc)
        ifc.ImportFileCSV(fn, linked=True)
        ifc.Add('page')
        nundo = len(doc.historyundo)

        with open(fn, 'w') as f:
            f.write('a,c\n5,6\n7,8\n9,10\n')
        read, errors = doc.reloadLinkedDatasets()
        self.assertEqual(sorted(read), ['a', 'c'])
        self.assertEqual(sorted(doc.data), ['a', 'c'])
        self.assertEqual(len(doc.historyundo), nundo+1)

        doc.undoOperation()   # the reload
        self.assertEqual(sorted(doc.data), ['a', 'b'])
        self.assertEqual(list(doc.data['a'].data), [1., 3.])
        doc.redoOperation()
        self.assertEqual(sorted(doc.data), ['a', 'c'])
        self.assertEqual(list(doc.data['a'].data), [5., 7., 9.])
        doc.undoOperation()   # the reload
        doc.undoOperation()   # the page
        doc.undoOperation()   # the import
        self.assertEqual(doc.data, {})

    def test_nothing_linked(self):
        doc = document.Document()
        self.assertEqual(doc.reloadLinkedDatasets(), ([], {}))
        self.assertEqual(doc.historyundo, [])

class TestDataEditor(unittest.TestCase):
    """GB5, GB10: data editor with 2D datasets, copying empty cells."""

    def setUp(self):
        self.win, self.ifc = makeWindow()
        self.doc = self.win.document
        self.ifc.SetData2D('img', N.arange(12.).reshape(3, 4))
        self.ifc.SetData('short', [1., 2., 3.])

    def tearDown(self):
        closeWindow(self.win)

    def test_2d_in_selection(self):
        model = dataeditdialog.DatasetTableModelMulti(
            None, self.doc, ['img', 'short', 'x'])
        nrows = model.rowCount(qt.QModelIndex())
        ncols = model.columnCount(qt.QModelIndex())
        self.assertEqual(ncols, 2)
        self.assertEqual(nrows, 6)
        vals = [[model.data(model.index(r, c),
                            qt.Qt.ItemDataRole.DisplayRole)
                 for c in range(ncols)] for r in range(nrows)]
        self.assertEqual(vals[2][0], 3.)
        self.assertIsNone(vals[3][0])
        self.assertEqual(vals[4][1], 4.)

    def test_copy_empty_cells(self):
        dlg = dataeditdialog.DataEditDialog(self.win, self.doc)
        dlg.slotDatasetsSelected(['short', 'x'])
        process()
        view = dlg.datatableview
        model = view.model()
        sel = qt.QItemSelection(model.index(2, 0), model.index(3, 1))
        view.selectionModel().select(
            sel, qt.QItemSelectionModel.SelectionFlag.Select)
        dlg.slotCopy()
        text = app.clipboard().text()
        self.assertNotIn('None', text)
        self.assertEqual(text.split('\n')[1].split('\t')[0], '')
        dlg.close()

class TestReEditRange(unittest.TestCase):
    """GB6: editing a range dataset again keeps its values and steps."""

    def test_range(self):
        win, ifc = makeWindow()
        try:
            ifc.SetDataRange('r', 1001, (0.123456789, 1234.56789012),
                             linked=True)
            dlg = datacreate.DataCreateDialog(win, win.document)
            dlg.reEditDataset(win.document.data['r'], 'r')
            self.assertEqual(dlg.numstepsedit.text(), '1001')
            self.assertEqual(
                dlg.dsedits['data'].text(), '0.123456789:1234.56789012')
            dlg.close()
        finally:
            closeWindow(win)

class TestRenderThreads(WindowCase):
    """GB7: drawing threads come back after minimising."""

    def test_minimise(self):
        rc = self.win.plot.rendercontrol
        if setting.settingdb['plot_numthreads'] == 0:
            self.skipTest('no drawing threads configured')
        self.assertTrue(rc.threads)
        self.win.showMinimized()
        process()
        self.win.showNormal()
        process()
        self.assertTrue(rc.threads)
        self.win.hide()
        process()
        self.win.show()
        process()
        self.assertTrue(rc.threads)

class TestPreferences(unittest.TestCase):
    """GB8: OK in preferences keeps version check and feedback values."""

    def test_accept(self):
        win, ifc = makeWindow()
        db = setting.settingdb
        try:
            for vc, fb in ((True, True), (True, False), (False, True),
                           (False, False)):
                db['vercheck_disabled'] = vc
                db['feedback_disabled'] = fb
                dlg = preferences.PreferencesDialog(win)
                dlg.accept()
                self.assertEqual(
                    (db['vercheck_disabled'], db['feedback_disabled']),
                    (vc, fb))
        finally:
            closeWindow(win)

class TestSaveAsAndDrop(WindowCase):
    """GB12, GB13: Save As and Open Recent, dropping files."""

    def test_save_as_recent(self):
        tmpdir = tempfile.mkdtemp(prefix='veusz-guitest-')
        try:
            fn = os.path.join(tmpdir, 'saved as.vsz')
            self.win.fileSaveDialog = lambda *a: fn
            setting.settingdb['main_recentfiles'] = []
            self.assertTrue(self.win.slotFileSaveAs())
            self.assertEqual(
                setting.settingdb['main_recentfiles'][0],
                os.path.abspath(fn))
            self.assertEqual(self.win.filename, fn)

            # a failed save keeps the old name
            bad = os.path.join(tmpdir, 'no such dir', 'x.vsz')
            self.win.fileSaveDialog = lambda *a: bad
            orig = qt.QMessageBox.critical
            qt.QMessageBox.critical = staticmethod(lambda *a, **k: None)
            try:
                self.assertFalse(self.win.slotFileSaveAs())
            finally:
                qt.QMessageBox.critical = orig
            self.assertEqual(self.win.filename, fn)
            self.assertNotIn(
                os.path.abspath(bad), setting.settingdb['main_recentfiles'])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_drop_names(self):
        class Event:
            def __init__(self, names):
                self.mime = qt.QMimeData()
                self.mime.setUrls(
                    [qt.QUrl.fromLocalFile(n) for n in names])
            def mimeData(self):
                return self.mime
        from veusz.windows import mainwindow
        names = ['/t/a.vsz', '/t/b.VSZ', '/t/c.vszh5', '/t/d.csv']
        got = self.win._getVeuszDropFiles(Event(names))
        expect = ['/t/a.vsz', '/t/b.VSZ']
        if mainwindow.h5py is not None:
            expect.append('/t/c.vszh5')
        self.assertEqual(got, expect)

class TestRename(WindowCase):
    """GB14: a refused rename says why."""

    def test_refused(self):
        model = self.win.treeedit.treemodel
        w2 = self.doc.resolveWidgetPath(None, '/page1/graph1/xy2')
        idx = model.getWidgetIndex(w2)
        reasons = []
        model.sigRenameRefused.connect(lambda i, n, r: reasons.append(r))
        for name in ('xy1', 'a/b', ''):
            self.assertFalse(
                model.setData(idx, name, qt.Qt.ItemDataRole.EditRole))
        self.assertEqual(len(reasons), 3)
        process()
        self.assertTrue(self.win.statusBar().currentMessage())
        # same name is accepted and does nothing
        nundo = len(self.doc.historyundo)
        self.assertTrue(model.setData(idx, 'xy2', qt.Qt.ItemDataRole.EditRole))
        self.assertEqual(len(self.doc.historyundo), nundo)
        self.assertTrue(model.setData(idx, 'new', qt.Qt.ItemDataRole.EditRole))
        self.assertEqual(w2.name, 'new')

class TestEncoding(unittest.TestCase):
    """GB15: stylesheets and custom definitions are saved as UTF-8."""

    def test_sources_pass_encoding(self):
        import veusz.dialogs.stylesheet as m1
        import veusz.dialogs.custom as m2
        import veusz.dialogs.exceptiondialog as m3
        import inspect
        for mod in (m1, m2, m3):
            src = inspect.getsource(mod)
            for line in src.splitlines():
                if "open(" in line and "'w'" in line:
                    self.assertIn("encoding='utf8'", line, mod.__name__)

class _Stream(capture.CaptureStream):
    name = 'test stream'
    def __init__(self):
        capture.CaptureStream.__init__(self)
        self.closed = False
        self.data = '1\n2\n3\n'
    def getMoreData(self):
        d, self.data = self.data, ''
        return d
    def close(self):
        self.closed = True

class TestCaptureClose(WindowCase):
    """GB16: closing the capture window counts as Cancel."""

    def test_close(self):
        stream = _Stream()
        simprd = simpleread.SimpleRead('captured')
        dlg = capturedialog.CapturingDialog(
            self.doc, simprd, stream, self.win, updateinterval=0.01)
        dlg.show()
        for _ in range(20):
            process()
            qt.QThread.msleep(5)
        dlg.close()
        process()
        self.assertTrue(stream.closed)
        self.assertNotIn('captured', self.doc.data)

class TestSmallPoints(WindowCase):
    """GB17: history box, zoom guards, paint errors, delete."""

    def test_history_box_signal_once(self):
        dlg = qt.QDialog()
        dlg.setObjectName('testdlg')
        box = HistoryGroupBox(dlg)
        box.setObjectName('box')
        r1 = qt.QRadioButton('a', box)
        r1.setObjectName('a')
        r2 = qt.QRadioButton('b', box)
        r2.setObjectName('b')
        clicks = []
        box.radioClicked.connect(lambda w: clicks.append(w))
        for _ in range(3):
            dlg.show()
            process()
            dlg.hide()
            process()
        del clicks[:]
        r2.click()
        self.assertEqual(len(clicks), 1)
        # nothing ticked does not fail
        box2 = HistoryGroupBox(dlg)
        box2.setObjectName('box2')
        box2.saveHistory()

    def test_zoom_zero_size(self):
        plot = self.win.plot
        plot.pixmapitem.setPixmap(qt.QPixmap())
        plot.slotViewZoomWidth()
        plot.slotViewZoomHeight()
        plot.slotViewZoomPage()

    def test_paint_helper_error(self):
        plot = self.win.plot
        origph = document.PaintHelper
        origexec = exceptiondialog.ExceptionDialog.exec
        def broken(*a, **k):
            raise RuntimeError('deliberate')
        try:
            plotwindow.document.PaintHelper = broken
            exceptiondialog.ExceptionDialog.exec = lambda self: 0
            self.ifc.Set('/page1/graph1/xy1/marker', 'square')
            plot.checkPlotUpdate()
        finally:
            plotwindow.document.PaintHelper = origph
            exceptiondialog.ExceptionDialog.exec = origexec

    def test_delete(self):
        w = self.doc.resolveWidgetPath(None, '/page1/graph1/xy2')
        self.win.treeedit.selectWidget(w)
        process()
        self.win.treeedit.slotWidgetDelete()
        self.assertIsNone(
            self.doc.resolveWidgetPath(None, '/page1/graph1').getChild('xy2'))

if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_home, ignore_errors=True)
