#!/usr/bin/env python3
"""Tests for the Lab JCAMP-DX import plugin.

Fixture files are the invented tests/data/labjcamp_*.jdx, made by
tests/data/make_jcamp_fixtures.py, whose encoder is also used here.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labjcamp.py
"""

import os
import random
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.plugins import labjcamp

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

DATADIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
sys.path.insert(0, DATADIR)
import make_jcamp_fixtures as fixtures  # noqa: E402

def fixture(name):
    return os.path.join(DATADIR, name)

def importFile(fn, **args):
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.ImportFilePlugin('Lab JCAMP-DX', fn, **args)
    return doc

def importText(text, **args):
    fd, fn = tempfile.mkstemp(suffix='.jdx')
    with os.fdopen(fd, 'w') as f:
        f.write(text)
    try:
        return importFile(fn, **args)
    finally:
        os.unlink(fn)

class DecodeTest(unittest.TestCase):

    def testASDFExamples(self):
        # examples in the style of the JCAMP-DX papers
        self.assertEqual(
            labjcamp.decodeASDF('1000@A1B2C3')[0], [1000, 0, 11, 22, 33])
        self.assertEqual(
            labjcamp.decodeASDF('1000+12-34+56')[0], [1000, 12, -34, 56])
        vals, lastdif = labjcamp.decodeASDF('1000A1J0K0%T')
        self.assertEqual(vals, [1000, 11, 21, 41, 41, 41])
        self.assertTrue(lastdif)
        # DUP after DIF repeats the difference
        self.assertEqual(
            labjcamp.decodeASDF('5A0JU')[0], [5, 10, 11, 12, 13])
        self.assertEqual(labjcamp.decodeASDF('5A0S0')[0][:2], [5, 10])
        self.assertEqual(len(labjcamp.decodeASDF('5A0S0')[0]), 11)
        # E is SQZ +5 here, not an exponent
        self.assertEqual(labjcamp.decodeASDF('7E5@')[0], [7, 55, 0])

    def testAFFN(self):
        self.assertEqual(
            labjcamp.decodeAFFN('1.5e2, -3 4.25E-1;?')[:3],
            [150., -3., 0.425])
        self.assertTrue(N.isnan(labjcamp.decodeAFFN('1 ?')[1]))

    def testRoundTrip(self):
        rnd = random.Random(1)
        for trial in range(20):
            n = rnd.randint(2, 80)
            ys = [rnd.choice([0, 0, 5, -5, rnd.randint(-99999, 99999)])
                  for i in range(n)]
            xs = list(range(100, 100 + n))
            for enc in (fixtures.encodeDIFDUP, fixtures.encodeSQZ,
                        fixtures.encodeAFFN):
                lines = enc(xs, ys)
                dec = labjcamp.decodeXppYY('\n'.join(lines))
                got = [y for x, yy in dec for y in yy]
                self.assertEqual(got, ys, enc.__name__)

    def testLabels(self):
        self.assertEqual(labjcamp.normLabel('Peak table'), 'PEAKTABLE')
        self.assertEqual(labjcamp.normLabel('.OBSERVE_FREQUENCY'),
                         '.OBSERVEFREQUENCY')

class FixtureTest(unittest.TestCase):

    def expected(self):
        xs, ys = fixtures.irSpectrum()
        return N.array(xs, float), N.array(ys, float)*1e-4

    def testAffnAndDifdupAgree(self):
        ex, ey = self.expected()
        for fn, title in (('labjcamp_ir_affn.jdx', 'Invented IR AFFN'),
                          ('labjcamp_ir_difdup.jdx', 'Invented IR DIFDUP')):
            doc = importFile(fixture(fn))
            self.assertEqual(sorted(doc.data), [
                title + '_x (1/CM)', title + '_y (ABSORBANCE)'])
            N.testing.assert_allclose(doc.data[title + '_x (1/CM)'].data, ex)
            N.testing.assert_allclose(
                doc.data[title + '_y (ABSORBANCE)'].data, ey)

    def testMultiBlock(self):
        doc = importFile(fixture('labjcamp_multiblock.jdx'),
                         units_in_name=False)
        self.assertEqual(sorted(doc.data), [
            'Invented sample IR_x', 'Invented sample IR_y',
            'Invented sample peaks_w', 'Invented sample peaks_x',
            'Invented sample peaks_y'])
        N.testing.assert_allclose(
            doc.data['Invented sample IR_y'].data, self.expected()[1])
        N.testing.assert_allclose(
            doc.data['Invented sample peaks_x'].data, [3950, 3905])
        N.testing.assert_allclose(
            doc.data['Invented sample peaks_w'].data, [20, 10])

    def testNoPeaksAndName(self):
        doc = importFile(fixture('labjcamp_multiblock.jdx'),
                         units_in_name=False, peaks=False, name='s')
        self.assertEqual(sorted(doc.data), ['s_x', 's_y'])

    def testNTuplesPpm(self):
        doc = importFile(fixture('labjcamp_nmr_ntuples.jdx'))
        names = sorted(doc.data)
        self.assertEqual(names, [
            'Invented NMR_imag_x (ppm)', 'Invented NMR_imag_y (ARBITRARY UNITS)',
            'Invented NMR_real_x (ppm)', 'Invented NMR_real_y (ARBITRARY UNITS)'])
        x = doc.data['Invented NMR_real_x (ppm)'].data
        N.testing.assert_allclose(x[[0, -1]], [10.0, 6.9])
        y = doc.data['Invented NMR_real_y (ARBITRARY UNITS)'].data
        self.assertEqual(len(y), 32)
        self.assertAlmostEqual(y.max(), 500.)   # 1000 * FACTOR 0.5

    def testNTuplesHz(self):
        doc = importFile(fixture('labjcamp_nmr_ntuples.jdx'), nmr_ppm=False)
        x = doc.data['Invented NMR_imag_x (HZ)'].data
        N.testing.assert_allclose(x[[0, -1]], [1000, 690])

class EdgeTest(unittest.TestCase):

    def testXYPointsAndFactors(self):
        doc = importText(
            '##TITLE=pts\n##XUNITS=NM\n##YUNITS=A\n##XFACTOR=0.1\n'
            '##YFACTOR=2\n##XYPOINTS=(XY..XY)\n4000, 1; 4010, 2\n'
            '4020,3 $$ comment\n##END=\n')
        N.testing.assert_allclose(doc.data['pts_x (NM)'].data,
                                  [400, 401, 402])
        N.testing.assert_allclose(doc.data['pts_y (A)'].data, [2, 4, 6])

    def testExtraCheckLineDropped(self):
        # a writer that ends with a lone check point line
        doc = importText(
            '##TITLE=t\n##FIRSTX=1\n##LASTX=4\n##NPOINTS=4\n'
            '##XYDATA=(X++(Y..Y))\n1A0J0S\n3C0J0\n5D0\n##END=\n')
        N.testing.assert_allclose(doc.data['t_x'].data, [1, 2, 3, 4])
        N.testing.assert_allclose(doc.data['t_y'].data, [10, 20, 30, 40])

    def testNoNPoints(self):
        doc = importText(
            '##TITLE=t\n##XYDATA=(X++(Y..Y))\n10 1 2 3\n16 4 5\n##END=\n')
        N.testing.assert_allclose(doc.data['t_x'].data, [10, 12, 14, 16, 18])

    def testExponentWithMissingValue(self):
        # plain numbers with exponents and a ? are not compressed data
        doc = importText(
            '##TITLE=t\n##XFACTOR=1\n##YFACTOR=1\n##FIRSTX=100\n'
            '##LASTX=105\n##NPOINTS=6\n##XYDATA=(X++(Y..Y))\n'
            '100 1.5E3 2.5E3 ?\n103 4.5E3 5.5E3 6.5E3\n##END=\n')
        N.testing.assert_allclose(
            doc.data['t_y'].data, [1500, 2500, N.nan, 4500, 5500, 6500])

    def testPeakTableMultiplicity(self):
        doc = importText(
            '##TITLE=p\n##DATA TYPE=NMR PEAK TABLE\n##XUNITS=PPM\n'
            '##YUNITS=ARBITRARY UNITS\n##NPOINTS=3\n'
            '##PEAK TABLE=(XYM)\n1.20,100.0,T\n2.50,50.0,S\n'
            '3.70,66.0,Q\n##END=\n')
        N.testing.assert_allclose(doc.data['p_x (PPM)'].data, [1.2, 2.5, 3.7])
        N.testing.assert_allclose(
            doc.data['p_y (ARBITRARY UNITS)'].data, [100, 50, 66])
        self.assertEqual(doc.data['p_m'].data, ['T', 'S', 'Q'])

    def testPeakTableGroupsOnOneLine(self):
        doc = importText(
            '##TITLE=p\n##PEAK TABLE=(XY..XY)\n'
            '1.2,100; 2.5,50 3.7, 66\n4.1,1,5.2,2\n##END=\n')
        N.testing.assert_allclose(doc.data['p_x'].data, [1.2, 2.5, 3.7, 4.1, 5.2])
        N.testing.assert_allclose(doc.data['p_y'].data, [100, 50, 66, 1, 2])

    def testPeakTableWidths(self):
        doc = importText(
            '##TITLE=p\n##PEAK TABLE=(XYW..XYW)\n'
            '1.2,100,0.5\n2.5,50,0.25\n##END=\n')
        N.testing.assert_allclose(doc.data['p_w'].data, [0.5, 0.25])

    def testNoData(self):
        doc = document.Document()
        ci = document.CommandInterface(doc)
        with self.assertRaises(Exception):
            ci.ImportFilePlugin('Lab JCAMP-DX', fixture('labcsv_dates.csv'))

    def testPreview(self):
        from veusz.plugins.importplugin import ImportPluginParams
        p = labjcamp.ImportPluginJCAMP()
        res = {f.name: f.default for f in p.fields}
        text, ok = p.getPreview(ImportPluginParams(
            fixture('labjcamp_multiblock.jdx'), 'utf_8', res))
        self.assertTrue(ok)
        self.assertIn('60 points', text)
        self.assertIn('INFRARED PEAK TABLE', text)

if __name__ == '__main__':
    unittest.main()
