#!/usr/bin/env python3
"""Tests for the lab plugin groundwork: optional packages, the Lab
submenu, and fixture-driven plugin tests.

Fixture files live in tests/data/ and are tiny invented examples made by
tests/data/make_fixtures.py.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labplugins.py
"""

import os
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import plugins
from veusz.plugins import labdeps
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

DATADIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
REPODIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def fixture(name):
    """Path to a fixture file in tests/data."""
    return os.path.join(DATADIR, name)

class BlockModules:
    """Context manager making imports of the given modules fail."""

    def __init__(self, *names):
        self.names = names

    def __enter__(self):
        self.saved = {n: sys.modules.get(n) for n in self.names}
        for n in self.names:
            # None in sys.modules makes "import n" raise ImportError
            sys.modules[n] = None
        labdeps.resetCache()
        return self

    def __exit__(self, *args):
        for n, mod in self.saved.items():
            if mod is None:
                del sys.modules[n]
            else:
                sys.modules[n] = mod
        labdeps.resetCache()

class OptionalPackageTest(unittest.TestCase):
    """The helper for packages Veusz does not depend on."""

    def tearDown(self):
        labdeps.resetCache()

    def testPresent(self):
        self.assertIs(labdeps.optional('json'), __import__('json'))
        self.assertTrue(labdeps.available('json', 'math'))
        self.assertEqual(labdeps.missing('json'), [])
        self.assertIs(labdeps.require('json'), __import__('json'))
        self.assertEqual(labdeps.describe('Text', 'json'), 'Text')

    def testMissing(self):
        with BlockModules('openpyxl'):
            self.assertIsNone(labdeps.optional('openpyxl'))
            self.assertFalse(labdeps.available('json', 'openpyxl'))
            self.assertEqual(labdeps.missing('json', 'openpyxl'),
                             ['openpyxl'])

            with self.assertRaises(plugins.DatasetPluginException) as cm:
                labdeps.require('openpyxl', 'Excel import',
                                plugins.DatasetPluginException)
            msg = str(cm.exception)
            self.assertIn('Excel import needs package openpyxl', msg)
            self.assertIn('pip install openpyxl', msg)

            desc = labdeps.describe('Read Excel files', 'openpyxl')
            self.assertTrue(desc.startswith('Read Excel files ('))
            self.assertIn('pip install openpyxl', desc)

    def testUnknownPackage(self):
        name = 'no_such_package_for_veusz_tests'
        self.assertIsNone(labdeps.optional(name))
        self.assertIn('pip install %s' % name, labdeps.missingMessage(name))

class LabMenuTest(unittest.TestCase):
    """Lab plugins register and sit in their own submenu."""

    def testRegistered(self):
        from veusz.plugins.labtools import ScaleToRangePlugin
        self.assertIn(ScaleToRangePlugin, plugins.datasetpluginregistry)
        self.assertEqual(ScaleToRangePlugin.menu[0], labdeps.LAB_MENU)

    def testMenuBuilt(self):
        from veusz.windows.mainwindow import MainWindow
        win = qt.QMainWindow()
        actions = {}
        menu = MainWindow.definePlugins(
            win, plugins.datasetpluginregistry, actions, 'data.ops')
        lab = [m for m in menu if m[0] == 'data.ops.Lab']
        self.assertEqual(len(lab), 1)
        self.assertEqual(lab[0][1], 'Lab')
        self.assertIn('data.ops.Lab.Scale to range', lab[0][2])
        self.assertIn('data.ops.Lab.Scale to range', actions)

class StartupWithoutPackagesTest(unittest.TestCase):
    """Veusz must load its plugins and main window with no optional
    packages installed."""

    def testStartup(self):
        code = (
            'import sys\n'
            'for n in ("openpyxl", "scipy", "pzfx"):\n'
            '    sys.modules[n] = None\n'
            'import veusz.qtall as qt\n'
            'app = qt.QApplication(sys.argv)\n'
            'from veusz import plugins\n'
            'import veusz.windows.mainwindow\n'
            'from veusz.plugins import labdeps\n'
            'assert labdeps.missing("openpyxl", "scipy", "pzfx") == '
            '["openpyxl", "scipy", "pzfx"]\n'
            'print("started", len(plugins.datasetpluginregistry))\n'
        )
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [REPODIR] + [p for p in [env.get('PYTHONPATH')] if p])
        env.setdefault('QT_QPA_PLATFORM', 'offscreen')
        res = subprocess.run(
            [sys.executable, '-c', code], env=env, cwd=REPODIR,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('started', res.stdout)

class ScaleToRangeFixtureTest(unittest.TestCase):
    """Import the three-header-row CSV fixture and scale a column."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = document.CommandInterface(self.doc)
        # row 1 names the columns; skip the units and comment rows
        self.ci.ImportFileCSV(
            fixture('lab_header_rows.csv'), headerignore=2, linked=False)

    def testImported(self):
        self.assertEqual(
            sorted(self.doc.data), ['Sample A', 'Sample B', 'Time'])
        self.assertEqual(len(self.doc.data['Time'].data), 6)

    def testScaleDefault(self):
        self.ci.DatasetPlugin('Lab scale to range', {
            'ds_in': 'Sample B', 'ds_out': 'B scaled'})
        out = self.doc.data['B scaled'].data
        self.assertAlmostEqual(out.min(), 0.)
        self.assertAlmostEqual(out.max(), 1.)
        N.testing.assert_allclose(
            out, (N.array([0.2, 0.3, 0.45, 0.55, 0.62, 0.65]) - 0.2) / 0.45)

    def testScaleReversedWithErrors(self):
        self.ci.SetData('y', [1., 2., 3.], negerr=[-0.1, -0.2, -0.3],
                        poserr=[0.4, 0.5, 0.6])
        self.ci.DatasetPlugin('Lab scale to range', {
            'ds_in': 'y', 'ds_out': 'yr', 'newmin': 10., 'newmax': 0.})
        ds = self.doc.data['yr']
        N.testing.assert_allclose(ds.data, [10., 5., 0.])
        # factor is -5: error bars grow by 5 and swap sides
        N.testing.assert_allclose(ds.perr, [0.5, 1.0, 1.5])
        N.testing.assert_allclose(ds.nerr, [-2.0, -2.5, -3.0])

    def testConstantFails(self):
        # from a script the error is logged and the output left empty;
        # the plugin dialog shows the same message in a box
        self.ci.SetData('c', [2., 2., 2.])
        self.ci.DatasetPlugin('Lab scale to range', {
            'ds_in': 'c', 'ds_out': 'cs'})
        self.assertEqual(len(self.doc.data['cs'].data), 0)

class FixtureFilesTest(unittest.TestCase):
    """The other fixtures are readable, for M1 and M2 to build on."""

    def testPZFX(self):
        root = ET.parse(fixture('lab_table.pzfx')).getroot()
        table = root.find('Table')
        self.assertEqual(table.findtext('Title'), 'Invented kinetics')
        ycols = table.findall('YColumn')
        self.assertEqual([c.findtext('Title') for c in ycols],
                         ['Sample A', 'Sample B'])
        vals = [float(d.text) for d in table.find('XColumn').iter('d')]
        self.assertEqual(vals, [0, 1, 2, 3, 4, 5])

    @unittest.skipUnless(labdeps.available('openpyxl'),
                         'needs openpyxl')
    def testXLSX(self):
        openpyxl = labdeps.require('openpyxl')
        wb = openpyxl.load_workbook(
            fixture('lab_three_sheets.xlsx'), read_only=True)
        self.assertEqual(wb.sheetnames, ['Kinetics', 'Notes', 'Empty'])
        rows = list(wb['Kinetics'].iter_rows(values_only=True))
        self.assertEqual(rows[0], ('Time', 'Sample A', 'Sample B'))
        self.assertEqual(rows[1], ('s', 'a.u.', 'a.u.'))
        self.assertEqual(len(rows), 8)
        wb.close()

if __name__ == '__main__':
    unittest.main()
