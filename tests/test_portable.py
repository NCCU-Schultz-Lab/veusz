#!/usr/bin/env python3
"""Tests for File > Save a Copy for Standard Veusz.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_portable.py
"""

import io
import json
import os
import re
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import plugins
from veusz import setting
from veusz.document import portable
from veusz.document import widgetfactory
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(
        HERE, 'data', 'standard-veusz-4.2.1-settings.json')) as _f:
    STANDARD = json.load(_f)

def walk(settings, prefix=''):
    for name in settings.setnames:
        item = settings.setdict[name]
        if isinstance(item, setting.Settings):
            yield from walk(item, prefix + name + '/')
        else:
            yield prefix + name, item

def settingsOf(cls):
    s = setting.Settings('x')
    cls.addSettings(s)
    return dict(walk(s))

class ListsTest(unittest.TestCase):
    """The lists of what standard Veusz lacks are complete and real."""

    def test_widget_types(self):
        types = set(widgetfactory.thefactory.regwidgets)
        self.assertEqual(
            types - set(STANDARD['widgets']), portable.FORK_WIDGETS)

    def test_settings(self):
        for wtype, cls in widgetfactory.thefactory.regwidgets.items():
            if wtype in portable.FORK_WIDGETS:
                continue
            new = set(settingsOf(cls)) - set(STANDARD['widgets'][wtype])
            self.assertEqual(
                new, portable.FORK_SETTINGS.get(wtype, set()), wtype)

    def test_choices(self):
        found = {}
        for wtype, cls in widgetfactory.thefactory.regwidgets.items():
            if wtype in portable.FORK_WIDGETS:
                continue
            for path, sett in settingsOf(cls).items():
                key = '%s:%s' % (wtype, path)
                if isinstance(sett, setting.Choice) and key in STANDARD['choices']:
                    extra = (
                        set(str(v) for v in sett.vallist) -
                        set(STANDARD['choices'][key]))
                    if extra:
                        found[(wtype, path)] = extra
        self.assertEqual(found, portable.FORK_CHOICES)

    def test_plugins(self):
        self.assertEqual(
            set(p.name for p in plugins.datasetpluginregistry) -
            set(STANDARD['datasetplugins']),
            portable.FORK_DATASET_PLUGINS)
        self.assertEqual(
            set(p.name for p in plugins.importpluginregistry) -
            set(STANDARD['importplugins']),
            portable.FORK_IMPORT_PLUGINS)

class SaveCopyTest(unittest.TestCase):

    def makeDoc(self):
        doc = document.Document()
        ci = document.CommandInterface(doc)
        x = N.linspace(0, 10, 30)
        ci.SetData('x', x)
        ci.SetData('y', 2 + 3*x)
        ci.DatasetPlugin(
            'Lab derivative', {'ds_y': 'y', 'ds_x': 'x', 'ds_out': 'dy'})
        ci.ImportFilePlugin(
            'Lab CSV', os.path.join(HERE, 'data', 'labcsv_dates.csv'),
            linked=True)
        ci.Set('pageBackground', 'yellow')
        ci.To(ci.Add('page'))
        ci.To(ci.Add('graph'))
        ci.Add('xy', name='xy1', xData='x', yData='dy')
        ci.Set('xy1/FillBelow/fillto', 'dataset')
        ci.Set('xy1/FillBelow/fillData', 'y')
        ci.Set('xy1/marker', 'square')
        ci.Add('fit', name='fit1', xData='x', yData='y',
               bounds={'a': {'min': 0.}})
        ci.Add('violin', name='v1', values=['y'])
        ci.Add('image', name='img', colorScaling='diverging')
        return doc, ci

    def test_copy(self):
        doc, ci = self.makeDoc()
        out = io.StringIO()
        removed = portable.standardCopyText(doc, out)
        text = out.getvalue()

        # nothing standard Veusz lacks
        for word in ('pageBackground', 'fillData', "'dataset'",
                     'violin', 'bounds', 'diverging', 'DatasetPlugin',
                     'Lab CSV'):
            self.assertNotIn(word, text)
        # the rest is kept
        self.assertIn("Set('marker', 'square')", text)
        self.assertIn("SetDataText('Notes'", text)
        self.assertIn("ImportString('dy(numeric)'", text)
        self.assertIn("Add('fit', name='fit1'", text)

        joined = '\n'.join(removed)
        for word in ('pageBackground', 'fillData', 'violin', 'bounds',
                     'diverging', 'dataset dy', 'Lab CSV'):
            self.assertIn(word, joined)

        # the document itself is untouched
        self.assertIn('Lab derivative', doc.data['dy'].dstype)
        self.assertEqual(doc.basewidget.settings.pageBackground, 'yellow')

        # and the copy loads back with the same derived values
        with tempfile.TemporaryDirectory() as tmp:
            fname = os.path.join(tmp, 'copy.vsz')
            portable.saveStandardCopy(doc, fname)
            doc2 = document.Document()
            document.loadDocument(doc2, fname, callbackunsafe=lambda: True)
        N.testing.assert_allclose(doc2.data['dy'].data, doc.data['dy'].data)
        self.assertIsNone(
            doc2.resolveWidgetPath(None, '/page1/graph1').getChild('v1'))

    def test_only_known_commands(self):
        doc, ci = self.makeDoc()
        out = io.StringIO()
        portable.standardCopyText(doc, out)
        cmds = set(re.findall(r'^([A-Za-z0-9]+)\(', out.getvalue(), re.M))
        self.assertTrue(cmds <= {
            'SetCompatLevel', 'AddImportPath', 'ImportFile', 'SetData',
            'SetDataText', 'SetDataDateTime', 'Set', 'Add', 'To',
            'TagDatasets', 'ImportString'}, cmds)

if __name__ == '__main__':
    unittest.main()
