#    Copyright (C) 2026 Schultz Lab, NCCU
#
#    This file is part of Veusz.
#
#    Veusz is free software: you can redistribute it and/or modify it
#    under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 2 of the License, or
#    (at your option) any later version.
#
#    Veusz is distributed in the hope that it will be useful, but
#    WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
#    General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with Veusz. If not, see <https://www.gnu.org/licenses/>.
#
##############################################################################

"""Dialog to export the pages of many saved documents."""

import os
import os.path

from .. import qtall as qt
from .. import setting
from .. import utils
from .. import document
from ..document import batchexport, exportpresets

def _(text, disambiguation=None, context='BatchExportDialog', n=-1):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation, n)

bitmapformats = ('png', 'bmp', 'jpg', 'tiff', 'xpm', 'webp')

class BatchExportDialog(qt.QDialog):
    """Choose a set of saved documents and export every page of each."""

    dialogFinished = qt.pyqtSignal(qt.QDialog)

    def __init__(self, mainwindow):
        qt.QDialog.__init__(self, mainwindow)
        self.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(_('Batch export - Veusz'))
        self.mainwindow = mainwindow
        self.running = False
        self.cancelled = False
        self.trustall = False

        setdb = setting.settingdb
        layout = qt.QVBoxLayout(self)

        # documents to export
        docgrp = qt.QGroupBox(_('Documents'))
        dlayout = qt.QHBoxLayout(docgrp)
        self.fileList = qt.QListWidget()
        self.fileList.setSelectionMode(
            qt.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.fileList.setToolTip(_(
            'Every visible page of each of these documents is exported'))
        dlayout.addWidget(self.fileList, 1)
        blayout = qt.QVBoxLayout()
        self.buttonAddFiles = qt.QPushButton(_('Add files…'))
        self.buttonAddFolder = qt.QPushButton(_('Add folder…'))
        self.buttonRemove = qt.QPushButton(_('Remove'))
        self.buttonClear = qt.QPushButton(_('Clear'))
        for button, slot in (
                (self.buttonAddFiles, self.addFilesClicked),
                (self.buttonAddFolder, self.addFolderClicked),
                (self.buttonRemove, self.removeClicked),
                (self.buttonClear, self.fileList.clear)):
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            blayout.addWidget(button)
        blayout.addStretch(1)
        dlayout.addLayout(blayout)
        layout.addWidget(docgrp, 1)

        # where the output goes
        outgrp = qt.QGroupBox(_('Write to'))
        olayout = qt.QGridLayout(outgrp)
        self.radioBeside = qt.QRadioButton(
            _('The folder of each document'))
        self.radioFolder = qt.QRadioButton(_('This folder:'))
        self.editFolder = qt.QLineEdit(
            setdb.get('dirname_batchexport', ''))
        self.buttonBrowse = qt.QPushButton(_('Browse…'))
        self.buttonBrowse.setAutoDefault(False)
        self.buttonBrowse.clicked.connect(self.browseClicked)
        olayout.addWidget(self.radioBeside, 0, 0, 1, 3)
        olayout.addWidget(self.radioFolder, 1, 0)
        olayout.addWidget(self.editFolder, 1, 1)
        olayout.addWidget(self.buttonBrowse, 1, 2)
        if setdb.get('batchexport_beside', True):
            self.radioBeside.setChecked(True)
        else:
            self.radioFolder.setChecked(True)
        self.radioFolder.toggled.connect(self.updateEnabled)
        layout.addWidget(outgrp)

        # how to export
        optgrp = qt.QGroupBox(_('Options'))
        form = qt.QFormLayout(optgrp)

        self.presetCombo = qt.QComboBox()
        self.presetCombo.addItem(_('None'), None)
        self.presets = exportpresets.getPresets()
        for preset in self.presets:
            self.presetCombo.addItem('%s (%s)' % (
                preset['name'], exportpresets.describePreset(preset)))
        self.presetCombo.setToolTip(_(
            'Take the format and resolution from an export preset'))
        self.presetCombo.currentIndexChanged.connect(self.presetChanged)
        form.addRow(_('Preset'), self.presetCombo)

        self.checkResize = qt.QCheckBox(
            _('Resize pages to the size of the preset'))
        self.checkResize.setToolTip(_(
            'Export each page at the page size of the preset. The saved '
            'documents are not changed.'))
        self.checkResize.setChecked(setdb.get('batchexport_resize', True))
        form.addRow('', self.checkResize)

        self.formatCombo = qt.QComboBox()
        for exts, descr in document.AsyncExport.getFormats():
            self.formatCombo.addItem(
                '%s (%s)' % (descr, exts[0].upper()), exts[0])
        idx = self.formatCombo.findData(setdb.get('export_format', 'pdf'))
        self.formatCombo.setCurrentIndex(max(idx, 0))
        self.formatCombo.currentIndexChanged.connect(self.updateEnabled)
        form.addRow(_('Format'), self.formatCombo)

        self.dpiCombo = qt.QComboBox()
        self.dpiCombo.setEditable(True)
        self.dpiCombo.addItems(
            ('72', '75', '90', '96', '100', '150', '200', '300', '600',
             '1200'))
        self.dpiCombo.setValidator(qt.QIntValidator(10, 10000, self))
        self.dpiCombo.setEditText(str(setdb['export_DPI']))
        self.dpiLabel = qt.QLabel(_('Bitmap resolution (dpi)'))
        form.addRow(self.dpiLabel, self.dpiCombo)

        self.checkSingleFile = qt.QCheckBox(
            _('Put all the pages of a document in one file (PDF or PS)'))
        self.checkSingleFile.setChecked(
            setdb.get('batchexport_singlefile', False))
        form.addRow('', self.checkSingleFile)

        self.checkOverwrite = qt.QCheckBox(_('Overwrite existing files'))
        self.checkOverwrite.setChecked(
            setdb.get('export_overwrite', False))
        form.addRow('', self.checkOverwrite)

        note = qt.QLabel(_(
            'Other options (background, antialiasing, quality) and the '
            'names of the files follow the export dialog and the '
            'preferences.'))
        note.setWordWrap(True)
        form.addRow(note)
        layout.addWidget(optgrp)

        # progress and results
        self.progress = qt.QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        self.log = qt.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setPlaceholderText(_('Results are listed here'))
        layout.addWidget(self.log, 1)

        self.buttonBox = qt.QDialogButtonBox(
            qt.QDialogButtonBox.StandardButton.Close)
        self.buttonExport = self.buttonBox.addButton(
            _('Export'), qt.QDialogButtonBox.ButtonRole.ActionRole)
        self.buttonExport.clicked.connect(self.exportClicked)
        self.buttonBox.rejected.connect(self.reject)
        layout.addWidget(self.buttonBox)

        self.resize(640, 680)
        self.updateEnabled()

    def hideEvent(self, event):
        """Emits dialogFinished if hidden."""
        if not event.spontaneous():
            self.dialogFinished.emit(self)
        return qt.QDialog.hideEvent(self, event)

    def reject(self):
        """Close, or stop an export which is running."""
        if self.running:
            self.cancelled = True
        else:
            qt.QDialog.reject(self)

    def closeEvent(self, event):
        if self.running:
            self.cancelled = True
            event.ignore()
        else:
            qt.QDialog.closeEvent(self, event)

    # list of documents

    def filenames(self):
        """Documents listed."""
        return [
            self.fileList.item(i).text()
            for i in range(self.fileList.count())]

    def addFiles(self, filenames):
        """Add documents to the list, leaving out any there already."""
        have = {os.path.normcase(f) for f in self.filenames()}
        for filename in filenames:
            filename = os.path.abspath(filename)
            if os.path.normcase(filename) not in have:
                have.add(os.path.normcase(filename))
                self.fileList.addItem(filename)
        self.updateEnabled()

    def startDirectory(self):
        return getattr(self.mainwindow, 'dirname', qt.QDir.homePath())

    def addFilesClicked(self):
        filenames, filt = qt.QFileDialog.getOpenFileNames(
            self, _('Add documents'), self.startDirectory(),
            _('Veusz documents (*.vsz *.vszh5)'))
        if filenames:
            self.addFiles(filenames)

    def addFolderClicked(self):
        dirname = qt.QFileDialog.getExistingDirectory(
            self, _('Add every document in a folder'),
            self.startDirectory())
        if dirname:
            found = batchexport.findDocuments(dirname)
            if not found:
                self.log.appendPlainText(
                    _('No Veusz documents in %s') % dirname)
            self.addFiles(found)

    def removeClicked(self):
        for item in self.fileList.selectedItems():
            self.fileList.takeItem(self.fileList.row(item))
        self.updateEnabled()

    def browseClicked(self):
        dirname = qt.QFileDialog.getExistingDirectory(
            self, _('Folder to write to'),
            self.editFolder.text() or self.startDirectory())
        if dirname:
            self.editFolder.setText(dirname)
            self.radioFolder.setChecked(True)

    # options

    def currentPreset(self):
        idx = self.presetCombo.currentIndex()-1
        if 0 <= idx < len(self.presets):
            return self.presets[idx]
        return None

    def presetChanged(self):
        """Take over the format and resolution of the preset."""
        preset = self.currentPreset()
        if preset is not None:
            if preset['format']:
                idx = self.formatCombo.findData(preset['format'])
                if idx >= 0:
                    self.formatCombo.setCurrentIndex(idx)
            if preset['dpi']:
                self.dpiCombo.setEditText(str(preset['dpi']))
        self.updateEnabled()

    def updateEnabled(self):
        fmt = self.formatCombo.currentData()
        preset = self.currentPreset()
        for c in self.editFolder, self.buttonBrowse:
            c.setEnabled(self.radioFolder.isChecked() and not self.running)
        self.checkResize.setEnabled(
            preset is not None and bool(preset['width']))
        for c in self.dpiCombo, self.dpiLabel:
            c.setEnabled(fmt in bitmapformats)
        self.checkSingleFile.setEnabled(
            fmt in batchexport.multipage_formats)
        self.buttonExport.setEnabled(
            self.fileList.count() > 0 and not self.running)

    # running the export

    def askUnsafe(self, filename):
        """Ask whether a document with unsafe commands can be loaded."""
        if self.trustall:
            return True
        SB = qt.QMessageBox.StandardButton
        retn = qt.QMessageBox.warning(
            self, _('Unsafe code in document'),
            _("The document '%s' contains potentially unsafe code which "
              "may damage your computer or data. Only load it if it "
              "comes from a trusted source.\n\nLoad and export it?") %
            os.path.basename(filename),
            SB.Yes | SB.YesToAll | SB.No, SB.No)
        if retn == SB.YesToAll:
            self.trustall = True
        return retn in (SB.Yes, SB.YesToAll)

    def waitForExport(self, exporter):
        """Keep the dialog alive while pages are written."""
        while not exporter.haveDone():
            qt.QCoreApplication.processEvents(
                qt.QEventLoop.ProcessEventsFlag.AllEvents, 50)
        exporter.finish()

    def exportClicked(self):
        """Do the export."""
        if self.running:
            return
        setdb = setting.settingdb
        filenames = self.filenames()
        if not filenames:
            return

        fmt = self.formatCombo.currentData()
        outdir = None
        if self.radioFolder.isChecked():
            outdir = self.editFolder.text().strip()
            if not outdir:
                qt.QMessageBox.warning(
                    self, _('Error - Veusz'),
                    _('Choose a folder to write to'))
                return
            try:
                os.makedirs(outdir, exist_ok=True)
            except EnvironmentError as e:
                qt.QMessageBox.warning(
                    self, _('Error - Veusz'),
                    _("Cannot make folder '%s'\n\n%s") % (
                        outdir, e.strerror))
                return
            setdb['dirname_batchexport'] = outdir

        options = {}
        try:
            dpi = int(self.dpiCombo.currentText())
            if 10 <= dpi <= 10000:
                options['bitmapdpi'] = dpi
        except ValueError:
            pass

        preset = self.currentPreset()
        if preset is not None:
            # the dialog holds the format and resolution to use
            preset = dict(preset, dpi=0)
        resize = self.checkResize.isChecked() and self.checkResize.isEnabled()

        setdb['batchexport_beside'] = self.radioBeside.isChecked()
        setdb['batchexport_resize'] = self.checkResize.isChecked()
        setdb['batchexport_singlefile'] = self.checkSingleFile.isChecked()
        setdb['export_overwrite'] = self.checkOverwrite.isChecked()

        self.running = True
        self.cancelled = False
        self.trustall = False
        self.buttonBox.button(
            qt.QDialogButtonBox.StandardButton.Close).setText(_('Stop'))
        self.updateEnabled()
        self.progress.setRange(0, len(filenames))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.log.clear()

        usednames = set()
        nwritten = nskipped = nfailed = 0
        for idx, filename in enumerate(filenames):
            qt.QCoreApplication.processEvents()
            if self.cancelled:
                self.log.appendPlainText(_('Stopped'))
                break
            self.fileList.setCurrentRow(idx)

            result = batchexport.exportDocumentFile(
                filename, fmt, outdir=outdir, options=options,
                preset=preset, resize=resize,
                singlefile=self.checkSingleFile.isChecked(),
                overwrite=self.checkOverwrite.isChecked(),
                callbackunsafe=lambda: self.askUnsafe(filename),
                usednames=usednames, waitfn=self.waitForExport)

            name = os.path.basename(filename)
            for out in result.written:
                self.log.appendPlainText('%s -> %s' % (name, out))
                ext = os.path.splitext(out)[1]
                if ext:
                    utils.feedback.exportcts[ext] += 1
            for out in result.skipped:
                self.log.appendPlainText(
                    _('%s: skipped, %s exists') % (name, out))
            if result.error:
                nfailed += 1
                self.log.appendPlainText(
                    _('%s: FAILED: %s') % (name, result.error))
            nwritten += len(result.written)
            nskipped += len(result.skipped)
            self.progress.setValue(idx+1)

        self.running = False
        self.buttonBox.button(
            qt.QDialogButtonBox.StandardButton.Close).setText(_('Close'))
        self.updateEnabled()

        summary = _('Wrote %n file(s)', n=nwritten)
        if nskipped:
            summary += _(', skipped %n existing', n=nskipped)
        if nfailed:
            summary += _(', %n document(s) failed', n=nfailed)
        self.log.appendPlainText(summary)
