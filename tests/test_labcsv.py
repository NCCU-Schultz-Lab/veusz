#!/usr/bin/env python3
"""Tests for the Lab CSV import plugin and the shared header-row helper.

Fixture files live in tests/data/ (labcsv_*): tiny invented tables.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labcsv.py
"""

import io
import os
import sys
import tempfile
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.plugins import labcsv, labheaders

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

DATADIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')

def fixture(name):
    return os.path.join(DATADIR, name)

def importText(text, encoding='utf-8', **args):
    """Import text through the plugin into a new document."""
    fd, fn = tempfile.mkstemp(suffix='.csv')
    with os.fdopen(fd, 'wb') as f:
        f.write(text.encode(encoding) if isinstance(text, str) else text)
    try:
        return importFile(fn, **args)
    finally:
        os.unlink(fn)

def importFile(fn, **args):
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.ImportFilePlugin('Lab CSV', fn, **args)
    return doc

def data(doc, name):
    return doc.data[name].data

class HeaderHelperTest(unittest.TestCase):

    def testRoles(self):
        self.assertEqual(
            labheaders.parseRoles('Names, units ,comment, skip'),
            ['names', 'units', 'comments', 'ignore'])
        with self.assertRaises(ValueError):
            labheaders.parseRoles('names, colour')

    def testNames(self):
        rows = [['Time', 'Abs', '', 'Abs'],
                ['s', 'a.u.', None, 'a.u.'],
                ['run 1', '', '', 'x`y']]
        roles = ['names', 'units', 'comments']
        self.assertEqual(
            labheaders.datasetNames(rows, roles, 5),
            ['Time (s)', 'Abs (a.u.)', 'col3', 'Abs (a.u.)_2', 'col5'])
        self.assertEqual(
            labheaders.datasetNames(
                rows, roles, 4, unitsinname=False, commentsinname=True),
            ['Time run 1', 'Abs', 'col3', 'Abs x_y'])

    def testTypedCellsAndFallback(self):
        rows = [[25, 30.5, None], ['K', ' ', 'K']]
        letters = lambda i: 'ABC'[i]
        self.assertEqual(
            labheaders.datasetNames(
                rows, ['names', 'units'], 3, fallback=letters),
            ['25 (K)', '30.5', 'C (K)'])

    def testUnique(self):
        self.assertEqual(
            labheaders.makeUnique(['a', 'a', 'a_2', 'b', 'a']),
            ['a', 'a_3', 'a_2', 'b', 'a_4'])

class ParsingTest(unittest.TestCase):

    def testNumbers(self):
        p = labcsv.parseNumber
        self.assertEqual(p('1.5'), 1.5)
        self.assertEqual(p('1,5', ','), 1.5)
        self.assertEqual(p('1.234,5', ','), 1234.5)
        self.assertEqual(p('1,234.5'), 1234.5)
        self.assertEqual(p('\u22122e-3'), -2e-3)
        self.assertTrue(N.isnan(p('#N/A')))
        self.assertTrue(N.isnan(p('')))
        self.assertIsNone(p('abc'))
        self.assertIsNone(p('1_000'))
        self.assertIsNone(p('1.5', ','))

    def testDecode(self):
        text = 'a,b\n1,2\n'
        for enc, name in (('utf-8-sig', 'utf-8-sig'), ('utf-16', 'utf-16'),
                          ('utf-16-le', 'utf-16-le'), ('utf-8', 'utf-8')):
            out, used = labcsv.decodeBytes(text.encode(enc))
            self.assertEqual(out, text)
            self.assertEqual(used, name)
        out, used = labcsv.decodeBytes('\u00b5W\n'.encode('cp1252'))
        self.assertEqual((out, used), ('\u00b5W\n', 'cp1252'))

    def testSniff(self):
        self.assertEqual(labcsv.sniffDelimiter(['a\tb', '1\t2']), '\t')
        self.assertEqual(labcsv.sniffDelimiter(['1,5;2,5', '3,5;4']), ';')
        self.assertEqual(labcsv.sniffDelimiter(['a,b', '1,2']), ',')
        self.assertEqual(labcsv.sniffDelimiter(['1  2', ' 3 4']), ' ')
        self.assertEqual(labcsv.sniffDecimal(['1,5;2,5'], ';'), ',')
        self.assertEqual(labcsv.sniffDecimal(['1.5;2'], ';'), '.')

    def testQuotes(self):
        self.assertEqual(
            labcsv.splitLine('"a, b",2,\'c\'', ','), ['a, b', '2', 'c'])
        self.assertEqual(
            labcsv.splitLine('"long name" 2', ' '), ['long name', '2'])

class FixtureTest(unittest.TestCase):

    def testThreeHeaderRows(self):
        doc = importFile(fixture('labcsv_three_header.csv'))
        self.assertEqual(
            sorted(doc.data),
            ['Absorbance (a.u.)', 'Sample', 'Temperature (degC)', 'Time (s)'])
        ds = doc.data['Absorbance (a.u.)']
        N.testing.assert_allclose(
            ds.data, [0.1, 0.15, 0.21, N.nan, 0.3])
        N.testing.assert_allclose(
            ds.serr, [0.01, 0.01, 0.02, 0.02, 0.03])
        self.assertEqual(
            list(doc.data['Sample'].data), ['A', 'A', 'B', 'B', 'C'])
        self.assertTrue(N.isnan(data(doc, 'Temperature (degC)')[2]))

    def testCommentsInName(self):
        doc = importFile(
            fixture('labcsv_three_header.csv'),
            units_in_name=False, comments_in_name=True)
        self.assertIn('Time run 1', doc.data)
        self.assertIn('Absorbance blank corrected', doc.data)

    def testPreambleSemicolonDecimalComma(self):
        doc = importFile(
            fixture('labcsv_preamble_semicolon.csv'),
            error_suffixes='SD, _err')
        self.assertEqual(
            sorted(doc.data), ['Intensity (\u00b5W)', 'Wavelength (nm)'])
        N.testing.assert_allclose(
            data(doc, 'Wavelength (nm)'), [400.5, 401, 401.5, 402])
        N.testing.assert_allclose(
            doc.data['Intensity (\u00b5W)'].serr, [0.05, 0.06, 0.05, 0.07])

    def testPreambleWithoutSuffix(self):
        doc = importFile(fixture('labcsv_preamble_semicolon.csv'))
        self.assertIn('Intensity SD (\u00b5W)', doc.data)

    def testUTF16NumericHeader(self):
        doc = importFile(fixture('labcsv_utf16_tab.txt'))
        self.assertEqual(sorted(doc.data), ['25', '30', '35', 'Wavelength'])
        N.testing.assert_allclose(data(doc, 'Wavelength'), [500, 510, 520])

    def testWhitespaceCommentHeader(self):
        doc = importFile(fixture('labcsv_whitespace.dat'))
        self.assertEqual(sorted(doc.data), ['x', 'y'])
        N.testing.assert_allclose(data(doc, 'y'), [2, 4.5, -1e-3])

    def testDatesAndTrailingDelimiter(self):
        doc = importFile(fixture('labcsv_dates.csv'))
        self.assertEqual(sorted(doc.data), ['Date', 'Notes', 'Value'])
        self.assertEqual(doc.data['Date'].displaytype, 'date')
        self.assertEqual(list(doc.data['Notes'].data), ['ok', '', 'check'])

    def testDatesOff(self):
        doc = importFile(
            fixture('labcsv_dates.csv'), detect_dates=False,
            import_text=False)
        self.assertEqual(sorted(doc.data), ['Date', 'Notes', 'Value'])
        self.assertTrue(N.all(N.isnan(data(doc, 'Date'))))

class OptionsTest(unittest.TestCase):

    def testNoHeader(self):
        doc = importText('1,2\n3,4\n')
        self.assertEqual(sorted(doc.data), ['col1', 'col2'])

    def testExplicitHeaderRows(self):
        # all-numeric names row: only found when the count is given
        text = 'meta line\n10,20\n1,2\n3,4\n'
        doc = importText(text, skip_lines=1, header_rows='1')
        self.assertEqual(sorted(doc.data), ['10', '20'])
        N.testing.assert_allclose(data(doc, '10'), [1, 3])

    def testRoles(self):
        text = 'a,b\nignored,row\nV,A\n1,2\n'
        doc = importText(text, header_roles='names, ignore, units')
        self.assertEqual(sorted(doc.data), ['a (V)', 'b (A)'])

    def testForcedDelimiterAndDecimal(self):
        text = 'x:y\n1,5:2\n'
        doc = importText(text, delimiter=':', decimal=',')
        N.testing.assert_allclose(data(doc, 'x'), [1.5])

    def testPlusMinusErrors(self):
        text = 'x,y,+,-\n1,2,0.1,0.2\n2,3,0.3,0.4\n'
        doc = importText(text)
        ds = doc.data['y']
        N.testing.assert_allclose(ds.perr, [0.1, 0.3])
        N.testing.assert_allclose(ds.nerr, [-0.2, -0.4])
        self.assertEqual(sorted(doc.data), ['x', 'y'])

    def testFooterAndRaggedRows(self):
        text = 'x,y,z\n1,2,3\n2,4\n\n3,6,9\nTotal rows: 3\n'
        doc = importText(text)
        N.testing.assert_allclose(data(doc, 'x'), [1, 2, 3])
        N.testing.assert_allclose(data(doc, 'z'), [3, N.nan, 9])

    def testDuplicateNames(self):
        doc = importText('a,a,a\n1,2,3\n')
        self.assertEqual(sorted(doc.data), ['a', 'a_2', 'a_3'])

    def testBadRole(self):
        doc = document.Document()
        ci = document.CommandInterface(doc)
        with self.assertRaises(Exception):
            ci.ImportFilePlugin(
                'Lab CSV', fixture('labcsv_dates.csv'), header_roles='nope')

class DocumentTest(unittest.TestCase):

    def testLinkedSaveAndReload(self):
        fd, fn = tempfile.mkstemp(suffix='.csv')
        os.close(fd)
        try:
            with open(fn, 'w') as f:
                f.write('t,v\ns,V\n0,1\n1,2\n')
            doc = document.Document()
            ci = document.CommandInterface(doc)
            ci.ImportFilePlugin('Lab CSV', fn, linked=True)
            out = io.StringIO()
            doc.saveToFile(out)
            self.assertIn("ImportFilePlugin('Lab CSV'", out.getvalue())

            with open(fn, 'w') as f:
                f.write('t,v\ns,V\n0,1\n1,2\n2,5\n')
            doc.reloadLinkedDatasets()
            N.testing.assert_allclose(data(doc, 'v (V)'), [1, 2, 5])
        finally:
            os.unlink(fn)

    def testPreview(self):
        from veusz.plugins.importplugin import ImportPluginParams
        p = labcsv.ImportPluginLabCSV()
        res = {f.name: f.default for f in p.fields}
        text, ok = p.getPreview(ImportPluginParams(
            fixture('labcsv_three_header.csv'), 'utf_8', res))
        self.assertTrue(ok)
        self.assertIn('units:', text)
        self.assertIn('Absorbance (a.u.) [numeric with errors from +-]', text)

    def testPreviewWarnsOfTextInNumbers(self):
        from veusz.plugins.importplugin import ImportPluginParams
        fd, fn = tempfile.mkstemp(suffix='.csv')
        with os.fdopen(fd, 'w') as f:
            f.write('x,y\n' + ''.join('%i,%i\n' % (i, i) for i in range(9))
                    + '9,oops\n')
        try:
            p = labcsv.ImportPluginLabCSV()
            res = {f.name: f.default for f in p.fields}
            text, ok = p.getPreview(ImportPluginParams(fn, 'utf_8', res))
            # the same file again comes from the cache
            text2, ok = p.getPreview(ImportPluginParams(fn, 'utf_8', res))
        finally:
            os.unlink(fn)
        self.assertIn('1 cell(s) of y are not numbers', text)
        self.assertEqual(text, text2)

if __name__ == '__main__':
    unittest.main()
