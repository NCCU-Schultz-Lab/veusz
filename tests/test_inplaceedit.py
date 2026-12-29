#!/usr/bin/env python3
"""Tests for editing plot text in place by double clicking it.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_inplaceedit.py
"""

import sys
import unittest

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401
from veusz import setting

app = qt.QApplication.instance() or qt.QApplication(sys.argv)
app.clipboard().setMimeData(qt.QMimeData())

from PyQt6.QtTest import QTest
from veusz.windows.mainwindow import MainWindow

B = qt.Qt.MouseButton.LeftButton
M = qt.Qt.KeyboardModifier.NoModifier

def process(n=10):
    for i in range(n):
        app.processEvents()
        QTest.qWait(20)

class InPlaceEditTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        setting.settingdb['plot_updatepolicy'] = -1
        cls.win = MainWindow()
        cls.win.resize(1200, 800)
        cls.win.show()
        doc = cls.doc = cls.win.document
        ci = document.CommandInterface(doc)
        ci.SetData('x', [0, 1, 2, 3])
        ci.SetData('y', [1, 3, 2, 4])
        ci.SetData('l', [1, 2, 3])
        ci.Add('page', name='page1', autoadd=False)
        ci.To('page1')
        ci.Add('graph', name='graph1', autoadd=False)
        ci.To('graph1')
        ci.Add('axis', name='x', direction='horizontal', label='Time (s)')
        ci.Add('axis', name='y', direction='vertical', label='Signal')
        ci.Add('xy', name='xy1', xData='x', yData='y', key='data')
        ci.Add('bar', name='bar1', lengths=('l',), keys=('', 'bars'))
        ci.Add('key', name='key1', title='Legend')
        ci.Add('label', name='label1', label='Note', xPos=0.5, yPos=0.9)
        cls.pw = cls.win.plot
        cls.pw.actionForceUpdate()
        process(20)

    def find(self, path, setn):
        for et in self.pw.painthelper.editabletext:
            if et.widget.path == path and et.setn == setn:
                return et
        self.fail('no editable text for %s/%s' % (path, setn))

    def openEditor(self, path, setn):
        # wait so clicks are not merged with those of the last test
        QTest.qWait(qt.QApplication.doubleClickInterval() + 100)
        et = self.find(path, setn)
        b = et.bounds
        s = self.pw.painthelper.cgscale
        pos = self.pw.mapFromScene(qt.QPointF(
            0.5*(b[0]+b[2])*s, 0.5*(b[1]+b[3])*s))
        vp = self.pw.viewport()
        QTest.mousePress(vp, B, M, pos)
        QTest.mouseRelease(vp, B, M, pos)
        QTest.mouseDClick(vp, B, M, pos)
        QTest.mouseRelease(vp, B, M, pos)
        process(3)
        self.assertIsNotNone(self.pw.textedit)
        return self.pw.textedit

    def val(self, path):
        return self.doc.resolveSettingPath(None, path).get()

    def testRegistered(self):
        got = {(e.widget.path, e.setn, e.listindex)
               for e in self.pw.painthelper.editabletext}
        for item in (
                ('/page1/graph1/x', 'label', None),
                ('/page1/graph1/y', 'label', None),
                ('/page1/graph1/xy1', 'key', None),
                ('/page1/graph1/bar1', 'keys', 1),
                ('/page1/graph1/key1', 'title', None),
                ('/page1/graph1/label1', 'label', None)):
            self.assertIn(item, got)

    def testEnterCommitsAndUndo(self):
        ed = self.openEditor('/page1/graph1/y', 'label')
        self.assertEqual(ed.text(), 'Signal')
        self.assertTrue(ed.hasFocus())
        ed.setText(r'Absorbance \alpha_{max}')
        QTest.keyClick(ed, qt.Qt.Key.Key_Return)
        process()
        self.assertIsNone(self.pw.textedit)
        self.assertEqual(self.val('/page1/graph1/y/label'),
                         r'Absorbance \alpha_{max}')
        self.doc.undoOperation()
        self.assertEqual(self.val('/page1/graph1/y/label'), 'Signal')
        self.doc.redoOperation()
        self.assertEqual(self.val('/page1/graph1/y/label'),
                         r'Absorbance \alpha_{max}')
        process()

    def testDeletedWhileEditing(self):
        """Committing after the widget was deleted changes nothing and
        adds no undo step."""
        ed = self.openEditor('/page1/graph1/label1', 'label')
        info = self.pw.texteditinfo
        label = self.doc.resolveWidgetPath(None, '/page1/graph1/label1')
        self.doc.applyOperation(document.OperationWidgetDelete(label))
        self.assertFalse(info.isAlive(self.doc))
        nundo = len(self.doc.historyundo)
        self.pw.slotTextEditCommit('changed')
        process()
        self.assertEqual(len(self.doc.historyundo), nundo)
        self.assertEqual(label.settings.label, 'Note')
        self.doc.undoOperation()   # put the label back
        self.pw.actionForceUpdate()
        process(5)
        self.assertTrue(self.find('/page1/graph1/label1', 'label')
                        .isAlive(self.doc))

    def testEscapeCancels(self):
        ed = self.openEditor('/page1/graph1/x', 'label')
        ed.setText('changed')
        QTest.keyClick(ed, qt.Qt.Key.Key_Escape)
        process()
        self.assertIsNone(self.pw.textedit)
        self.assertEqual(self.val('/page1/graph1/x/label'), 'Time (s)')

    def testFocusOutCommits(self):
        ed = self.openEditor('/page1/graph1/xy1', 'key')
        ed.setText('fit^{2}')
        self.win.treeedit.setFocus()
        process()
        self.assertIsNone(self.pw.textedit)
        self.assertEqual(self.val('/page1/graph1/xy1/key'), 'fit^{2}')

    def testListKeyAndOthers(self):
        for path, setn, new in (
                ('/page1/graph1/bar1', 'keys', 'new bars'),
                ('/page1/graph1/key1', 'title', 'My legend'),
                ('/page1/graph1/label1', 'label', r'\textbf{Note}')):
            ed = self.openEditor(path, setn)
            ed.setText(new)
            QTest.keyClick(ed, qt.Qt.Key.Key_Return)
            process()
        self.assertEqual(
            tuple(self.val('/page1/graph1/bar1/keys')), ('', 'new bars'))
        self.assertEqual(self.val('/page1/graph1/key1/title'), 'My legend')
        self.assertEqual(self.val('/page1/graph1/label1/label'),
                         r'\textbf{Note}')

if __name__ == '__main__':
    unittest.main()
