#!/usr/bin/env python3
"""Tests for copying a page as a picture, export presets and batch export.

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_figureexport.py
"""

import os
import shutil
import sys
import tempfile
import unittest

import veusz.qtall as qt
from veusz import document
from veusz import setting
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)
from veusz.document import batchexport, exportpresets, pageclipboard

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

def makeDoc(npages=1):
    """Document with a simple graph on each page."""
    doc = document.Document()
    ci = document.CommandInterface(doc)
    ci.SetData('x', [1, 2, 3])
    ci.SetData('y', [1, 4, 9])
    for i in range(npages):
        ci.To('/')
        ci.Add('page', name='page%i' % (i+1))
        ci.To('page%i' % (i+1))
        ci.Add('graph', name='graph1', autoadd=True)
        ci.To('graph1')
        ci.Add('xy', name='xy1', xData='x', yData='y')
    return doc, ci

DOC_TEXT = '''\
SetData('x', [1, 2, 3])
SetData('y', [1, 4, 9])
%s
'''
PAGE_TEXT = '''\
Add('page', name='%s', autoadd=False)
To('%s')
Add('graph', name='graph1', autoadd=False)
To('graph1')
Add('axis', name='x', autoadd=False)
Add('axis', name='y', autoadd=False)
Set('y/direction', 'vertical')
Add('xy', name='xy1', autoadd=False)
To('..')
To('..')
'''

def writeDoc(filename, pagenames=('page1',), extra=''):
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(DOC_TEXT % ''.join(PAGE_TEXT % (n, n) for n in pagenames))
        f.write(extra)

def preset(**args):
    base = {'name': 'test', 'width': '', 'height': '', 'format': '', 'dpi': 0}
    base.update(args)
    return exportpresets.cleanPreset(base)

class SettingsGuard(unittest.TestCase):
    """Put the settings touched by a test back afterwards."""

    keys = (
        exportpresets.SETTING_KEY, 'copy_picture_formats',
        'copy_picture_DPI', 'export_DPI', 'export_format',
        'export_preset_last', 'export_overwrite')

    def setUp(self):
        db = setting.settingdb.database
        self._saved = {k: db[k] for k in self.keys if k in db}
        db.pop(exportpresets.SETTING_KEY, None)

    def tearDown(self):
        db = setting.settingdb.database
        for k in self.keys:
            db.pop(k, None)
        db.update(self._saved)

class PresetTest(SettingsGuard):

    def testDefaults(self):
        presets = exportpresets.getPresets()
        self.assertEqual(
            [p['name'] for p in presets],
            ['ACS single column', 'ACS double column',
             'RSC single column', 'RSC double column', 'Slide 16:9'])
        for p in presets:
            self.assertIsNone(exportpresets.validatePreset(p))
        acs = exportpresets.findPreset('ACS single column')
        self.assertEqual((acs['width'], acs['format'], acs['dpi']),
                         ('8.25cm', 'tiff', 600))
        self.assertAlmostEqual(
            exportpresets.distanceToPoints(acs['width']), 3.25*72, delta=0.2)
        # a 16:9 slide
        slide = exportpresets.findPreset('Slide 16:9')
        self.assertAlmostEqual(
            exportpresets.distanceToPoints(slide['width']) /
            exportpresets.distanceToPoints(slide['height']), 16/9, places=3)

    def testValidate(self):
        ok = preset(width='3.25in', format='PNG', dpi='300')
        self.assertIsNone(exportpresets.validatePreset(ok))
        self.assertEqual(ok['format'], 'png')
        self.assertEqual(ok['dpi'], 300)
        self.assertIsNone(exportpresets.validatePreset(preset()))
        for bad in (
                preset(name=''),
                preset(width='10%'),
                preset(width='wide'),
                preset(width='0cm'),
                preset(height='5cm'),
                preset(format='docx'),
                preset(dpi=5),
                preset(dpi='lots'),
        ):
            self.assertIsNotNone(exportpresets.validatePreset(bad), bad)

    def testStore(self):
        mine = [preset(name='Thesis', width='15cm', height='10cm',
                       format='pdf')]
        exportpresets.setPresets(mine)
        self.assertEqual(exportpresets.getPresets(), mine)
        # broken entries in the settings are dropped
        setting.settingdb[exportpresets.SETTING_KEY] = [
            {'name': 'bad', 'width': 'x'}, 'junk', mine[0]]
        self.assertEqual(exportpresets.getPresets(), mine)

    def testPageSizeKeepsAspect(self):
        doc, ci = makeDoc()
        ci.Set('/width', '20cm')
        ci.Set('/height', '15cm')
        op = exportpresets.pageSizeOperation(doc, preset(width='8.25cm'))
        doc.applyOperation(op)
        self.assertEqual(ci.Get('/width'), '8.25cm')
        self.assertEqual(ci.Get('/height'), '6.188cm')
        self.assertEqual(ci.Get('/page1/width'), '8.25cm')
        # one undo puts both back
        doc.undoOperation()
        self.assertEqual(ci.Get('/width'), '20cm')
        self.assertEqual(ci.Get('/height'), '15cm')

    def testPageSizeFixedHeightAndOwnPageSize(self):
        doc, ci = makeDoc(npages=2)
        # second page has a size of its own
        ci.Set('/page2/width', '30cm')
        ci.Set('/page2/height', '10cm')
        doc.applyOperation(exportpresets.pageSizeOperation(
            doc, preset(width='4in', height='3in')))
        for path in '/', '/page1/', '/page2/':
            self.assertEqual(ci.Get(path+'width'), '4in')
            self.assertEqual(ci.Get(path+'height'), '3in')

        # keep aspect: each sized page keeps its own shape
        doc, ci = makeDoc(npages=2)
        ci.Set('/page2/width', '30cm')
        ci.Set('/page2/height', '10cm')
        doc.applyOperation(exportpresets.pageSizeOperation(
            doc, preset(width='9cm')))
        self.assertEqual(ci.Get('/height'), '9cm')
        self.assertEqual(ci.Get('/page2/width'), '9cm')
        self.assertEqual(ci.Get('/page2/height'), '3cm')

    def testNoPageSize(self):
        doc, ci = makeDoc()
        self.assertIsNone(
            exportpresets.pageSizeOperation(doc, preset(format='png')))

    def testExactBitmapSize(self):
        """A preset gives a TIFF at the width and resolution asked for."""
        doc, ci = makeDoc()
        tmpdir = tempfile.mkdtemp()
        try:
            for name, pixels in (
                    ('ACS single column', 1949),   # 3.25 in at 600 dpi
                    ('ACS double column', 4200),   # 7 in at 600 dpi
                    ('RSC single column', 1961),   # 8.3 cm at 600 dpi
                    ('RSC double column', 4039)):  # 17.1 cm at 600 dpi
                p = exportpresets.findPreset(name)
                doc.applyOperation(exportpresets.pageSizeOperation(doc, p))
                fname = os.path.join(tmpdir, 'out.'+p['format'])
                ci.Export(fname, dpi=p['dpi'], backcolor='white')
                reader = qt.QImageReader(fname)
                self.assertEqual(bytes(reader.format()), b'tiff')
                image = reader.read()
                self.assertEqual(image.width(), pixels, name)
                self.assertAlmostEqual(
                    image.dotsPerMeterX()*0.0254, 600, delta=0.05)
        finally:
            shutil.rmtree(tmpdir)

class ClipboardTest(SettingsGuard):

    def testFormatsForMode(self):
        f = pageclipboard.formatsForMode
        self.assertEqual(f('bitmap'), ['png'])
        self.assertEqual(f('vector', 'linux')[0], 'svg')
        self.assertNotIn('png', f('vector', 'win32'))
        both = f('both', 'win32')
        self.assertEqual((both[0], both[-1]), ('svg', 'png'))
        self.assertEqual('emf' in both, document.export.hasemf)
        self.assertIn('pdf', f('both', 'darwin'))
        self.assertNotIn('pdf', f('both', 'win32'))

    def testRender(self):
        doc, ci = makeDoc()
        ci.Set('/width', '10cm')
        ci.Set('/height', '5cm')
        exts = ['svg', 'png'] + (['emf'] if document.export.hasemf else [])
        out = pageclipboard.renderPage(doc, 0, exts, dpi=254)
        self.assertEqual(set(out), set(exts))
        self.assertIn(b'<svg', out['svg'])
        image = qt.QImage.fromData(out['png'], 'PNG')
        self.assertEqual((image.width(), image.height()), (1000, 500))
        if 'emf' in out:
            # ENHMETAHEADER: record type 1, signature " EMF" at byte 40
            self.assertEqual(out['emf'][:4], b'\x01\x00\x00\x00')
            self.assertEqual(out['emf'][40:44], b' EMF')

    def testMimeData(self):
        doc, ci = makeDoc()
        out = pageclipboard.renderPage(doc, 0, ['svg', 'png'], dpi=100)
        mime = pageclipboard.makeMimeData(out)
        self.assertEqual(bytes(mime.data('image/svg+xml')), out['svg'])
        self.assertEqual(bytes(mime.data('image/png')), out['png'])
        self.assertTrue(mime.hasImage())
        vec = pageclipboard.makeMimeData({'svg': out['svg']})
        self.assertFalse(vec.hasImage())

    def testWindowsItems(self):
        doc, ci = makeDoc()
        out = pageclipboard.renderPage(doc, 0, ['svg', 'png'], dpi=50)
        out['emf'] = b'fake'
        items = pageclipboard.windowsClipboardItems(out)
        # vector formats come first so they are preferred
        self.assertEqual(
            [i[0] for i in items],
            ['image/svg+xml', 'emf', 'PNG', 'image/png', 8])
        dib = items[-1][1]
        # BITMAPINFOHEADER: 40 byte header, then width and height
        self.assertEqual(int.from_bytes(dib[0:4], 'little'), 40)
        image = qt.QImage.fromData(out['png'], 'PNG')
        self.assertEqual(int.from_bytes(dib[4:8], 'little'), image.width())
        # no bitmap offered in vector only mode
        items = pageclipboard.windowsClipboardItems({'svg': out['svg']})
        self.assertEqual([i[0] for i in items], ['image/svg+xml'])

    @unittest.skipIf(sys.platform == 'win32', 'uses the Qt clipboard')
    def testCopy(self):
        doc, ci = makeDoc()
        names = pageclipboard.copyPageToClipboard(
            doc, 0, mode='both', dpi=72)
        self.assertEqual(names[0], 'SVG')
        self.assertEqual(names[-1], 'PNG')
        mime = app.clipboard().mimeData()
        if mime is not None and mime.formats():
            self.assertIn('image/svg+xml', mime.formats())
            self.assertIn('image/png', mime.formats())

        setting.settingdb['copy_picture_formats'] = 'vector'
        names = pageclipboard.copyPageToClipboard(doc, 0)
        self.assertNotIn('PNG', names)
        setting.settingdb['copy_picture_formats'] = 'bitmap'
        self.assertEqual(
            pageclipboard.copyPageToClipboard(doc, 0, dpi=72), ['PNG'])

class BatchTest(SettingsGuard):

    def setUp(self):
        SettingsGuard.setUp(self)
        self.tmpdir = tempfile.mkdtemp()
        self.indir = os.path.join(self.tmpdir, 'in')
        self.outdir = os.path.join(self.tmpdir, 'out')
        os.mkdir(self.indir)
        self.one = os.path.join(self.indir, 'one.vsz')
        self.three = os.path.join(self.indir, 'three.vsz')
        writeDoc(self.one)
        writeDoc(self.three, ('first', 'second', 'third'))

    def tearDown(self):
        shutil.rmtree(self.tmpdir)
        SettingsGuard.tearDown(self)

    def names(self, dirname=None):
        return sorted(os.listdir(dirname or self.outdir))

    def testFindDocuments(self):
        open(os.path.join(self.indir, 'notes.txt'), 'w').close()
        sub = os.path.join(self.indir, 'sub')
        os.mkdir(sub)
        writeDoc(os.path.join(sub, 'deep.vsz'))
        self.assertEqual(
            batchexport.findDocuments(self.indir), [self.one, self.three])
        self.assertEqual(
            len(batchexport.findDocuments(self.indir, recursive=True)), 3)

    def testOneFilePerPage(self):
        results = batchexport.batchExport(
            [self.one, self.three], 'png', outdir=self.outdir)
        self.assertEqual([r.error for r in results], [None, None])
        self.assertEqual(self.names(), [
            'one.png', 'three_01.png', 'three_02.png', 'three_03.png'])
        self.assertEqual(len(results[1].written), 3)
        for name in self.names():
            self.assertFalse(
                qt.QImage(os.path.join(self.outdir, name)).isNull())

    def testBesideDocument(self):
        results = batchexport.batchExport([self.one], 'svg')
        self.assertEqual(
            results[0].written, [os.path.join(self.indir, 'one.svg')])
        self.assertTrue(os.path.exists(results[0].written[0]))

    def testSingleFilePDF(self):
        batchexport.batchExport(
            [self.one, self.three], 'pdf', outdir=self.outdir,
            singlefile=True)
        self.assertEqual(self.names(), ['one.pdf', 'three.pdf'])
        # without it each page gets a file
        shutil.rmtree(self.outdir)
        batchexport.batchExport([self.three], 'pdf', outdir=self.outdir)
        self.assertEqual(len(self.names()), 3)
        # bitmaps cannot hold several pages
        shutil.rmtree(self.outdir)
        batchexport.batchExport(
            [self.three], 'png', outdir=self.outdir, singlefile=True)
        self.assertEqual(len(self.names()), 3)

    def testHiddenPagesLeftOut(self):
        hidden = os.path.join(self.indir, 'hidden.vsz')
        writeDoc(hidden, ('a', 'b'), extra="Set('/b/hide', True)\n")
        results = batchexport.batchExport([hidden], 'png', outdir=self.outdir)
        self.assertEqual(self.names(), ['hidden.png'])
        self.assertIsNone(results[0].error)

    def testOverwrite(self):
        os.mkdir(self.outdir)
        existing = os.path.join(self.outdir, 'one.png')
        with open(existing, 'w') as f:
            f.write('keep')
        results = batchexport.batchExport(
            [self.one], 'png', outdir=self.outdir, overwrite=False)
        self.assertEqual(results[0].skipped, [existing])
        self.assertEqual(results[0].written, [])
        with open(existing) as f:
            self.assertEqual(f.read(), 'keep')
        results = batchexport.batchExport(
            [self.one], 'png', outdir=self.outdir, overwrite=True)
        self.assertEqual(results[0].written, [existing])
        self.assertFalse(qt.QImage(existing).isNull())

    def testFailedOverwriteKeepsOldFile(self):
        os.mkdir(self.outdir)
        existing = os.path.join(self.outdir, 'one.png')
        with open(existing, 'w') as f:
            f.write('keep')
        from veusz.document import export as exportmod
        orig = exportmod.AsyncExport.finish
        def failing(self):
            orig(self)
            raise RuntimeError('disk full')
        exportmod.AsyncExport.finish = failing
        try:
            results = batchexport.batchExport(
                [self.one], 'png', outdir=self.outdir, overwrite=True)
        finally:
            exportmod.AsyncExport.finish = orig
        self.assertEqual(results[0].error, 'disk full')
        self.assertEqual(results[0].written, [])
        with open(existing) as f:
            self.assertEqual(f.read(), 'keep')
        self.assertEqual(self.names(), ['one.png'])

    def testSameNameTwice(self):
        other = os.path.join(self.tmpdir, 'other')
        os.mkdir(other)
        writeDoc(os.path.join(other, 'one.vsz'))
        batchexport.batchExport(
            [self.one, os.path.join(other, 'one.vsz')], 'png',
            outdir=self.outdir)
        self.assertEqual(self.names(), ['one.png', 'one_2.png'])

    def testErrorsDoNotStopBatch(self):
        broken = os.path.join(self.indir, 'broken.vsz')
        with open(broken, 'w') as f:
            f.write("Add('nosuchwidget')\n")
        missing = os.path.join(self.indir, 'missing.vsz')
        empty = os.path.join(self.indir, 'empty.vsz')
        open(empty, 'w').close()
        results = batchexport.batchExport(
            [broken, missing, empty, self.one], 'png', outdir=self.outdir)
        self.assertTrue(all(r.error for r in results[:3]))
        self.assertIsNone(results[3].error)
        self.assertEqual(self.names(), ['one.png'])

    def testUnsafeDocument(self):
        unsafe = os.path.join(self.indir, 'unsafe.vsz')
        writeDoc(unsafe, extra="import os\n")
        old = setting.transient_settings['unsafe_mode']
        olddirs = setting.settingdb['secure_dirs']
        setting.transient_settings['unsafe_mode'] = False
        setting.settingdb['secure_dirs'] = []
        try:
            results = batchexport.batchExport(
                [unsafe], 'png', outdir=self.outdir)
            self.assertIsNotNone(results[0].error)
            self.assertEqual(results[0].written, [])
            asked = []
            results = batchexport.batchExport(
                [unsafe], 'png', outdir=self.outdir,
                callbackunsafe=lambda: asked.append(1) or True)
            self.assertEqual(asked, [1])
            self.assertIsNone(results[0].error)
            self.assertEqual(self.names(), ['unsafe.png'])
        finally:
            setting.transient_settings['unsafe_mode'] = old
            setting.settingdb['secure_dirs'] = olddirs

    def testPresetResize(self):
        p = exportpresets.findPreset('RSC single column')
        results = batchexport.batchExport(
            [self.one], p['format'], outdir=self.outdir, preset=p,
            resize=True)
        image = qt.QImage(results[0].written[0])
        self.assertEqual(image.width(), 1961)
        # the default page is square
        self.assertEqual(image.height(), 1961)
        # the document on disk is untouched
        with open(self.one) as f:
            self.assertNotIn('8.3cm', f.read())

        # without resizing only the resolution is taken
        results = batchexport.batchExport(
            [self.one], 'png', outdir=self.outdir, preset=p)
        image = qt.QImage(results[0].written[0])
        self.assertEqual(image.width(), round(15/2.54*600))

    def testProgressCanStop(self):
        seen = []
        def progress(idx, filename):
            seen.append(filename)
            return idx < 1
        results = batchexport.batchExport(
            [self.one, self.three], 'png', outdir=self.outdir,
            progress=progress)
        self.assertEqual(seen, [self.one, self.three])
        self.assertEqual(len(results), 1)

    def testTemplate(self):
        e = batchexport.expandTemplate
        self.assertEqual(e('%DOCNAME%_%PAGE00%', 'fig', 2, 'spec'), 'fig_03')
        self.assertEqual(e('%DOCNAME%-%PAGENAME%', 'fig', 0, 'spec'), 'fig-spec')
        self.assertEqual(e('%DOCNAME%_%PAGE000%', 'fig'), 'fig')
        # a multi template without a page part cannot overwrite pages
        plan = batchexport.planOutputs(
            'a.vsz', [0, 1], {0: 'p', 1: 'q'}, 'out', 'png',
            template_single='%DOCNAME%', template_multi='%DOCNAME%')
        self.assertEqual(len({f for f, pages in plan}), 2)

class DialogTest(SettingsGuard):
    """The dialogs, driven without showing them."""

    @classmethod
    def setUpClass(cls):
        from veusz.windows.mainwindow import MainWindow
        # widget mime checks need something on the clipboard
        app.clipboard().setMimeData(qt.QMimeData())
        cls.win = MainWindow()
        ci = document.CommandInterface(cls.win.document)
        ci.SetData('x', [1, 2, 3])
        ci.SetData('y', [1, 4, 9])
        ci.Add('page', name='page1')
        ci.To('page1')
        ci.Add('graph', name='graph1', autoadd=True)
        cls.ci = ci

    def testMenuEntries(self):
        acts = self.win.vzactions
        self.assertIn('file.batchexport', acts)
        self.assertIn('edit.copy_as_image', acts)
        self.assertIn(
            acts['edit.copy_as_image'], self.win.menus['edit'].actions())
        self.assertIn(
            acts['file.batchexport'], self.win.menus['file'].actions())

    @unittest.skipIf(sys.platform == 'win32', 'uses the Qt clipboard')
    def testCopyAction(self):
        # works with the document itself selected in the tree
        self.win.treeedit.selectWidget(self.win.document.basewidget)
        self.assertTrue(self.win.vzactions['edit.copy_as_image'].isEnabled())
        self.win.vzactions['edit.copy_as_image'].trigger()
        self.assertIn('SVG', self.win.statusBar().currentMessage())

    def testExportDialogPreset(self):
        from veusz.dialogs.export import ExportDialog
        ci = self.ci
        ci.Set('/width', '20cm')
        ci.Set('/height', '10cm')
        dialog = ExportDialog(self.win, self.win.document, 'doc.vsz')
        try:
            self.assertEqual(dialog.presetCombo.count(), 5)
            idx = [p['name'] for p in dialog.presets].index(
                'ACS double column')
            dialog.presetCombo.setCurrentIndex(idx)
            dialog.presetApply.click()
            self.assertEqual(ci.Get('/width'), '17.78cm')
            self.assertEqual(ci.Get('/height'), '8.89cm')
            self.assertEqual(dialog.formatselected, 'tiff')
            self.assertEqual(dialog.exportDPI.currentText(), '600')
            self.assertTrue(dialog.editFileName.text().endswith('.tiff'))
            # the page size is one undo away
            self.win.document.undoOperation()
            self.assertEqual(ci.Get('/width'), '20cm')
        finally:
            dialog.close()

    def testPreferencesTab(self):
        from veusz.dialogs.preferences import PreferencesDialog
        dialog = PreferencesDialog(self.win)
        tab = dialog.figureExportTab
        self.assertEqual(tab.presetTable.rowCount(), 5)
        self.assertIsNone(tab.validate())

        # saving the untouched list stores nothing
        tab.save()
        self.assertNotIn(exportpresets.SETTING_KEY, setting.settingdb)

        tab.addClicked()
        row = tab.presetTable.rowCount()-1
        for col, text in enumerate(('Poster', '30cm', '', 'pdf', '')):
            tab.presetTable.item(row, col).setText(text)
        self.assertIsNone(tab.validate())
        tab.copyModeCombo.setCurrentIndex(tab.copyModeCombo.findData('vector'))
        tab.copyDPISpin.setValue(600)
        tab.save()
        self.assertEqual(
            exportpresets.findPreset('Poster'),
            {'name': 'Poster', 'width': '30cm', 'height': '',
             'format': 'pdf', 'dpi': 0})
        self.assertEqual(len(exportpresets.getPresets()), 6)
        self.assertEqual(setting.settingdb['copy_picture_formats'], 'vector')
        self.assertEqual(setting.settingdb['copy_picture_DPI'], 600)

        # mistakes are caught
        tab.presetTable.item(row, 1).setText('wide')
        self.assertIsNotNone(tab.validate())
        tab.presetTable.item(row, 1).setText('30cm')
        tab.presetTable.item(row, 0).setText('Slide 16:9')
        self.assertIsNotNone(tab.validate())

        # restoring the defaults goes back to following the shipped list
        tab.defaultsClicked()
        tab.save()
        self.assertNotIn(exportpresets.SETTING_KEY, setting.settingdb)
        dialog.reject()

    def testBatchDialog(self):
        from veusz.dialogs.batchexport import BatchExportDialog
        tmpdir = tempfile.mkdtemp()
        try:
            writeDoc(os.path.join(tmpdir, 'a.vsz'))
            writeDoc(os.path.join(tmpdir, 'b.vsz'), ('p', 'q'))
            outdir = os.path.join(tmpdir, 'figs')
            dialog = BatchExportDialog(self.win)
            self.assertFalse(dialog.buttonExport.isEnabled())
            dialog.addFiles(batchexport.findDocuments(tmpdir))
            dialog.addFiles([os.path.join(tmpdir, 'a.vsz')])
            self.assertEqual(dialog.fileList.count(), 2)
            self.assertTrue(dialog.buttonExport.isEnabled())

            dialog.radioFolder.setChecked(True)
            dialog.editFolder.setText(outdir)
            # choosing a preset fills in the format and resolution
            dialog.presetCombo.setCurrentIndex(
                1 + [p['name'] for p in dialog.presets].index(
                    'RSC single column'))
            self.assertEqual(dialog.formatCombo.currentData(), 'tiff')
            self.assertEqual(dialog.dpiCombo.currentText(), '600')
            dialog.dpiCombo.setEditText('100')
            dialog.checkResize.setChecked(True)
            dialog.checkOverwrite.setChecked(True)
            dialog.exportClicked()

            self.assertEqual(
                sorted(os.listdir(outdir)),
                ['a.tiff', 'b_01.tiff', 'b_02.tiff'])
            image = qt.QImage(os.path.join(outdir, 'a.tiff'))
            self.assertEqual(image.width(), round(8.3/2.54*100))
            self.assertIn('Wrote 3 file', dialog.log.toPlainText())
            self.assertFalse(dialog.running)
            dialog.close()
        finally:
            shutil.rmtree(tmpdir)

if __name__ == '__main__':
    unittest.main()
