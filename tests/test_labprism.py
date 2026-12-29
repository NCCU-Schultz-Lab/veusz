#!/usr/bin/env python3
"""Tests for the Lab Prism .pzfx import plugin.

Fixtures: the invented tests/data/labprism_tables.pzfx (made by
tests/data/make_prism_fixtures.py) and tests/data/lab_table.pzfx.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labprism.py
"""

import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.plugins import labprism

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

DATADIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')

def fixture(name):
    return os.path.join(DATADIR, name)

def importFile(fn, **args):
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.ImportFilePlugin('Lab Prism pzfx', fn, **args)
    return doc

class PrismTest(unittest.TestCase):

    def testSimpleTable(self):
        doc = importFile(fixture('lab_table.pzfx'))
        self.assertEqual(sorted(doc.data), ['Sample A', 'Sample B', 'Time'])
        N.testing.assert_allclose(doc.data['Time'].data, [0, 1, 2, 3, 4, 5])

    def testAllTables(self):
        doc = importFile(fixture('labprism_tables.pzfx'))
        self.assertEqual(sorted(doc.data), [
            'Asymmetric/x', 'Asymmetric/y', 'Binding/Conc (nM)',
            'Binding/Control', 'Binding/Row titles', 'Binding/Signal',
            'Groups/KO', 'Groups/WT', 'Summary/Growth', 'Summary/Time'])

    def testReplicatesMeanSD(self):
        doc = importFile(fixture('labprism_tables.pzfx'), table='Binding')
        ds = doc.data['Signal']
        # the blank and the excluded value (70) are left out
        N.testing.assert_allclose(ds.data, [2, 2.5, 5.5, 9.5])
        N.testing.assert_allclose(
            ds.serr, [1, N.sqrt(0.5), N.sqrt(0.5), 0.5])
        self.assertEqual(
            list(doc.data['Row titles'].data), ['r1', 'r2', 'r3', 'r4'])

    def testReplicatesSEM(self):
        doc = importFile(fixture('labprism_tables.pzfx'), table='Binding',
                         replicates='mean and SEM')
        N.testing.assert_allclose(
            doc.data['Signal'].serr,
            [1/N.sqrt(3), 0.5, 0.5, 0.5/N.sqrt(3)])

    def testEachReplicateKeepExcluded(self):
        doc = importFile(fixture('labprism_tables.pzfx'), table='Binding',
                         replicates='each replicate', keep_excluded=True)
        self.assertIn('Signal_3', doc.data)
        N.testing.assert_allclose(
            doc.data['Signal_3'].data, [3, N.nan, 70, 10])

    def testEnteredErrors(self):
        doc = importFile(fixture('labprism_tables.pzfx'))
        g = doc.data['Summary/Growth']
        N.testing.assert_allclose(g.data, [1, 2, 4])
        N.testing.assert_allclose(g.serr, [0.1, 0.2, 0.4])
        a = doc.data['Asymmetric/y']
        N.testing.assert_allclose(a.perr, [1, 2])
        N.testing.assert_allclose(a.nerr, [-3, -4])

    def testColumnTable(self):
        doc = importFile(fixture('labprism_tables.pzfx'), table='Groups')
        N.testing.assert_allclose(doc.data['WT'].data, [5.1, 4.9, 5.3])
        self.assertIsNone(doc.data['WT'].serr)

    def testFormats(self):
        tab = labprism.Table('t', 'XY', 'numbers', 'CV', 1)
        col = labprism.Column('YColumn', 'y', [
            [('10', False), ('20', False)], [('10', False), ('5', False)]])
        out = labprism._ycolumn(col, 'CV', 2, 'mean and SD', False)
        N.testing.assert_allclose(out[0].serr, [1, 1])
        out = labprism._ycolumn(col, 'upper-lower-limits', 2,
                                'mean and SD', False)
        N.testing.assert_allclose(out[0].perr, [0, -15])
        self.assertTrue(N.isnan(labprism.parseValue('1.5*', False)))
        self.assertEqual(labprism.parseValue('1.5*', False, True), 1.5)

    def testBadFile(self):
        fd, fn = tempfile.mkstemp(suffix='.pzfx')
        with os.fdopen(fd, 'w') as f:
            f.write('not xml <<')
        try:
            doc = document.Document()
            ci = document.CommandInterface(doc)
            with self.assertRaises(Exception):
                ci.ImportFilePlugin('Lab Prism pzfx', fn)
        finally:
            os.unlink(fn)

    def testEntitiesRefused(self):
        import io
        bomb = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">'
                b'<!ENTITY b "&a;&a;&a;&a;">]><GraphPadPrismFile>&b;'
                b'</GraphPadPrismFile>')
        with self.assertRaises(Exception) as cm:
            labprism.readTables(io.BytesIO(bomb))
        self.assertIn('entities', str(cm.exception))

    def testPreview(self):
        from veusz.plugins.importplugin import ImportPluginParams
        p = labprism.ImportPluginPrism()
        res = {f.name: f.default for f in p.fields}
        text, ok = p.getPreview(ImportPluginParams(
            fixture('labprism_tables.pzfx'), 'utf_8', res))
        self.assertTrue(ok)
        self.assertIn('Binding (XY, replicates, 3 replicates)', text)
        self.assertIn('Asymmetric/y [numeric with +/- errors]', text)

if __name__ == '__main__':
    unittest.main()
