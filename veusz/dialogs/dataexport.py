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

"""Dialog for exporting datasets to data files."""

import os.path

from .. import qtall as qt
from .. import setting
from ..document import dataexport
from ..qtwidgets.datasetbrowser import DatasetBrowser
from .veuszdialog import VeuszDialog

def _(text, disambiguation=None, context="DataExportDialog"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class DataExportDialog(VeuszDialog):
    """Choose datasets and write them to a CSV, TSV or Excel file."""

    # file dialog filters for each format
    filters = {
        'csv': _('Comma-separated values (*.csv)'),
        'tsv': _('Tab-separated values (*.tsv)'),
        'xlsx': _('Excel workbook (*.xlsx)'),
    }

    def __init__(self, parent, doc, datasets=None):
        """Setup dialog.
        datasets: optional list of names of datasets to tick
        """
        VeuszDialog.__init__(self, parent, "dataexport.ui")
        self.document = doc

        self.dsbrowser = DatasetBrowser(
            doc, parent, None, readonly=True, checkable=True)
        grplayout = qt.QVBoxLayout()
        grplayout.addWidget(self.dsbrowser)
        self.datasetgroup.setLayout(grplayout)

        # output formats
        available = dataexport.availableFormats()
        for fmt in available:
            self.formatcombo.addItem(
                self.filters[fmt].split(' (')[0], fmt)
        default = setting.settingdb.get('dataexport_format', 'csv')
        if default in available:
            self.formatcombo.setCurrentIndex(available.index(default))
        if 'xlsx' not in available:
            self.notelabel.setText(_(
                "Install the openpyxl Python package to export "
                "Excel .xlsx workbooks."))
        else:
            self.notelabel.hide()

        # naming of error bar columns
        self.errorcombo.addItem(
            _('Named: "y err", "y +err", "y -err"'), 'names')
        self.errorcombo.addItem(
            _('Veusz CSV: "+-", "+", "-"'), 'veusz')
        idx = self.errorcombo.findData(
            setting.settingdb.get('dataexport_errorstyle', 'names'))
        self.errorcombo.setCurrentIndex(max(idx, 0))
        self.protectcheck.setChecked(
            bool(setting.settingdb.get('dataexport_protect', False)))

        self.savebutton = self.buttonBox.button(
            qt.QDialogButtonBox.StandardButton.Save)
        self.savebutton.setText(_('E&xport…'))
        self.savebutton.clicked.connect(self.exportClicked)
        self.selectallbutton.clicked.connect(self.selectAll)
        self.selectnonebutton.clicked.connect(self.dsbrowser.reset)

        if datasets:
            self.setDatasets(datasets)

    def exportableNames(self):
        """Names of datasets which can be exported."""
        return [
            n for n, ds in self.document.data.items()
            if dataexport.exportableDataset(ds)]

    def setDatasets(self, datasets):
        """Tick the datasets given."""
        ok = set(self.exportableNames())
        self.dsbrowser.setCheckedDatasets([d for d in datasets if d in ok])

    def selectAll(self):
        """Tick all the datasets which can be exported."""
        self.dsbrowser.setCheckedDatasets(self.exportableNames())

    def updateStatus(self, text):
        """Show message in dialog."""
        self.statuslabel.setText(text)

    def exportTo(self, filename, datasets, fmt, errorstyle, protect=False):
        """Write the datasets, showing the result in the dialog.
        Returns list of files written, or None if failed."""
        try:
            qt.QApplication.setOverrideCursor(
                qt.QCursor(qt.Qt.CursorShape.WaitCursor))
            try:
                files = dataexport.exportDatasets(
                    self.document, filename, datasetnames=datasets,
                    format=fmt, errorstyle=errorstyle,
                    protectformulas=protect)
            finally:
                qt.QApplication.restoreOverrideCursor()
        except dataexport.DataExportError as e:
            self.updateStatus(str(e))
            return None

        if len(files) == 1:
            self.updateStatus(
                _("Exported %i dataset(s) to %s") % (
                    len(datasets), os.path.basename(files[0])))
        else:
            self.updateStatus(
                _("Exported %i dataset(s) to %i files: %s") % (
                    len(datasets), len(files),
                    ', '.join(os.path.basename(f) for f in files)))
        return files

    def exportClicked(self):
        """Ask for a filename and write the ticked datasets."""

        # write columns in the order the datasets were added to the
        # document (usually x before y), ignoring ticked datasets
        # which have since been deleted
        checked = set(self.dsbrowser.checkedDatasets())
        datasets = [d for d in self.document.data if d in checked]
        bad = [
            d for d in datasets
            if not dataexport.exportableDataset(self.document.data[d])]
        if bad:
            self.updateStatus(
                _("Cannot export dataset '%s': only one and two "
                  "dimensional datasets are supported") % bad[0])
            return
        if not datasets:
            self.updateStatus(_("Choose at least one dataset to export"))
            return

        fmt = self.formatcombo.currentData()
        errorstyle = self.errorcombo.currentData()

        filename = self.mainwindow.fileSaveDialog(
            [self.filters[fmt]], _('Export datasets'))
        if not filename:
            return

        # the file dialog asked about the main file only: check the
        # extra files that 2D datasets go to as well
        extra = [
            f for f in dataexport.outputFilenames(
                self.document, filename, datasets, fmt)[1:]
            if os.path.exists(f)]
        if extra:
            answer = qt.QMessageBox.question(
                self, _('Replace files? - Veusz'),
                _('These files already exist and will be replaced:\n\n%s'
                  '\n\nReplace them?') % '\n'.join(
                      os.path.basename(f) for f in extra))
            if answer != qt.QMessageBox.StandardButton.Yes:
                self.updateStatus(_('Export cancelled'))
                return

        protect = self.protectcheck.isChecked()
        setting.settingdb['dataexport_format'] = fmt
        setting.settingdb['dataexport_errorstyle'] = errorstyle
        setting.settingdb['dataexport_protect'] = protect
        self.exportTo(filename, datasets, fmt, errorstyle, protect)
