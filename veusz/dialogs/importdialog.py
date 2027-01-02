# data import dialog

#    Copyright (C) 2004 Jeremy S. Sanders
#    Email: Jeremy Sanders <jeremy@jeremysanders.net>
#    Changed by the NCCU Schultz Lab in 2026 (see the git history for details).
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

"""Module for implementing dialog boxes for importing data in Veusz."""

import os.path
import sys

from .. import qtall as qt
from .. import setting
from .. import utils
from .. import plugins
from . import exceptiondialog
from .veuszdialog import VeuszDialog
from ..qtwidgets.historycheck import HistoryCheck

def _(text, disambiguation=None, context="ImportDialog"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class ImportTab(qt.QWidget):
    """Tab for a particular import type."""

    resource = ''
    filetypes = ()       # list of file types handled
    filefilter = None    # name of filter for types for open dialog

    def __init__(self, importdialog, *args):
        """Initialise dialog. importdialog is the import dialog itself."""
        qt.QWidget.__init__(self, *args)
        self.dialog = importdialog
        self.uiloaded = False

    def loadUi(self):
        """Load up UI file."""
        qt.loadUi(os.path.join(
            utils.resourceDirectory, 'ui', self.resource), self)
        self.uiloaded = True

    def reset(self):
        """Reset controls to initial conditions."""
        pass

    def doPreview(self, filename, encoding):
        """Update the preview window, returning whether import
        should be attempted."""
        pass

    def doImport(self, doc, filename, linked, encoding, prefix, suffix, tags):
        """Do the import iteself."""
        pass

    def okToImport(self):
        """Secondary check (after preview) for enabling import button."""
        return True

    def isFiletypeSupported(self, ftype):
        """Is the filetype supported by this tab?"""
        return ftype in self.filetypes

    def useFiletype(self, ftype):
        """If the tab can do something with the selected filetype,
        update itself."""
        pass

importtabs = []
def registerImportTab(name, klass):
    """Register an import tab for the dialog."""
    importtabs.append((name, klass))

class ImportDialog(VeuszDialog):
    """Dialog box for importing data.
    See ImportTab classes above which actually do the work of importing
    """

    dirname = '.'

    def __init__(self, parent, document):

        VeuszDialog.__init__(self, parent, 'import.ui')
        self.document = document

        # whether file import looks likely to work
        self.filepreviewokay = False

        # tabs loaded currently in dialog
        self.tabs = {}
        for tabname, tabclass in importtabs:
            w = tabclass(self)
            self.methodtab.addTab(w, tabname)

        # add promoted plugins
        for p in plugins.importpluginregistry:
            if p.promote_tab is not None:
                from ..dataimport.dialog_plugin import ImportTabPlugins
                w = ImportTabPlugins(self, promote=p.name)
                self.methodtab.addTab(w, p.promote_tab)

        self.methodtab.currentChanged.connect(self.slotTabChanged)
        self.browsebutton.clicked.connect(self.slotBrowseClicked)
        self.filenameedit.editTextChanged.connect(self.slotUpdatePreview)

        self.importbutton = self.buttonBox.addButton(
            _("&Import"), qt.QDialogButtonBox.ButtonRole.ApplyRole)
        self.importbutton.clicked.connect(self.slotImport)

        self.buttonBox.button(
            qt.QDialogButtonBox.StandardButton.Reset).clicked.connect(
                self.slotReset)
        self.encodingcombo.currentIndexChanged.connect(self.slotUpdatePreview)

        # change to tab last used
        self.methodtab.setCurrentIndex(
            setting.settingdb.get('import_lasttab', 0))

        # defaults for prefix and suffix
        self.prefixcombo.default = self.suffixcombo.default = ['', '$FILENAME']

        # default state for check boxes
        # add completion for filename
        c = self.filenamecompleter = qt.QCompleter(self.filenameedit)
        self.filenameedit.setCompleter(c)

        self.linkcheckbox.default = True

        # plot the imported datasets straight away (as the Data
        # panel's Plot menu does)
        self.plotcheckbox = HistoryCheck(_('Import and &plot'), self)
        self.plotcheckbox.setObjectName('plotcheckbox')
        self.plotcheckbox.setToolTip(_(
            'After importing, plot the new datasets: the first column is '
            'X and each other column becomes one curve, in the selected '
            'graph if it has none yet, otherwise on a new page'))
        self.gridLayout_4.addWidget(self.plotcheckbox, 2, 0)

        # further defaults
        self.encodingcombo.defaultlist = utils.encodings
        self.encodingcombo.defaultval = 'utf_8'

        # load icon for clipboard
        self.clipbutton.setIcon( utils.getIcon('kde-clipboard') )
        qt.QApplication.clipboard().dataChanged.connect(
            self.updateClipPreview)
        self.clipbutton.clicked.connect(self.slotClipButtonClicked)
        self.updateClipPreview()

        # several files at once, dropped files, and choosing the tab
        # from a typed file name
        from . import labimportfiles
        self.filelist = labimportfiles.FileListPanel(self)
        self.verticalLayout_4.insertWidget(1, self.filelist)
        self.setAcceptDrops(True)
        self._guessedfor = None
        self.filenameedit.lineEdit().editingFinished.connect(
            self.slotFilenameEdited)

    def slotBrowseClicked(self):
        """Browse for a data file."""

        fd = qt.QFileDialog(self, _('Browse data files'))
        fd.setFileMode( qt.QFileDialog.FileMode.ExistingFiles )

        # collect filters from tabs
        filters = [_('All files (*)')]
        for i in range(self.methodtab.count()):
            w = self.methodtab.widget(i)
            if w.filefilter:
                ftypes = ' '.join(['*'+t for t in w.filetypes])
                f = '%s (%s)' % (w.filefilter, ftypes)
                filters.append(f)
        fd.setNameFilters(filters)

        lastfilt = setting.settingdb.get('import_filterbrowse')
        if lastfilt in filters:
            fd.selectNameFilter(lastfilt)

        # use filename to guess a path if possible
        filename = self.filenameedit.text()
        if os.path.isdir(filename):
            ImportDialog.dirname = filename
        elif os.path.isdir( os.path.dirname(filename) ):
            ImportDialog.dirname = os.path.dirname(filename)

        fd.setDirectory(ImportDialog.dirname)

        # update filename if changed
        if fd.exec() == qt.QDialog.DialogCode.Accepted:
            ImportDialog.dirname = fd.directory().absolutePath()
            setting.settingdb['import_filterbrowse'] = fd.selectedNameFilter()
            self.setImportFiles(fd.selectedFiles())

    def setImportFiles(self, files):
        """Choose the file (or files) to import, as Browse or a drop
        does: the first goes in the file name box and the tab is
        guessed from it. With several files, they are listed and the
        prefix is set to keep their datasets apart."""
        files = list(files)
        if not files:
            return
        self.filelist.setFiles(files if len(files) > 1 else [])
        if len(files) > 1 and not self.prefixcombo.currentText().strip():
            self.prefixcombo.setEditText('$FILENAME_')
        self.filenameedit.replaceAndAddHistory(files[0])
        self.guessImportTab()

    def slotFilenameEdited(self):
        """Choose the tab from the extension of a typed file name."""
        filename = self.filenameedit.text()
        if filename != self._guessedfor and os.path.isfile(filename):
            self.guessImportTab()

    def dragEnterEvent(self, event):
        """Accept dropped files."""
        from . import labimportfiles
        docs, data = labimportfiles.droppedFiles(event.mimeData())
        if data:
            event.acceptProposedAction()

    def dropEvent(self, event):
        """Use dropped files as the files to import."""
        from . import labimportfiles
        docs, data = labimportfiles.droppedFiles(event.mimeData())
        if data:
            event.acceptProposedAction()
            self.setImportFiles(data)

    def guessImportTab(self):
        """Guess import tab based on filename."""
        filename = self.filenameedit.text()
        self._guessedfor = filename

        base, ftype = os.path.splitext(filename)
        # strip off any gz, bz2 extensions to get real extension
        while ftype.lower() in ('.gz', '.bz2'):
            base, ftype = os.path.splitext(base)
        ftype = ftype.lower()

        # examine from left to right
        # promoted plugins come after plugins
        idx = -1
        for i in range(self.methodtab.count()):
            w = self.methodtab.widget(i)
            if w.isFiletypeSupported(ftype):
                idx = i

        if idx >= 0:
            self.methodtab.setCurrentIndex(idx)
            self.methodtab.widget(idx).useFiletype(ftype)

    def slotUpdatePreview(self, *args):
        """Update preview window when filename or tab changed."""

        # save so we can restore later
        tab = self.methodtab.currentIndex()
        setting.settingdb['import_lasttab'] = tab
        filename = self.filenameedit.text()
        encoding = str(self.encodingcombo.currentText())
        importtab = self.methodtab.currentWidget()

        if encoding == '':
            return

        if isinstance(importtab, ImportTab):
            if not importtab.uiloaded:
                importtab.loadUi()
            self.filepreviewokay = importtab.doPreview(
                filename, encoding)

        # enable or disable import button
        self.enableDisableImport()

    def slotTabChanged(self, tabindex):
        """Change completer depending on tab."""
        self.slotUpdatePreview()
        w = self.methodtab.widget(tabindex)

        if w.filetypes is None:
            filters = ['*.*']
        else:
            filters = ['*'+t for t in w.filetypes]

        # FIXME: doesn't seem to work
        model = qt.QFileSystemModel()
        model.setRootPath(ImportDialog.dirname)
        model.setNameFilters(filters)
        completer = qt.QCompleter()
        completer.setModel(model)
        self.filenameedit.setCompleter(completer)

    def enableDisableImport(self, *args):
        """Disable or enable import button if allowed."""

        importtab = self.methodtab.currentWidget()
        enabled = self.filepreviewokay and importtab.okToImport()

        # actually enable or disable import button
        self.importbutton.setEnabled( enabled )

    def slotImport(self):
        """Do the importing"""

        filename = self.filenameedit.text()
        linked = self.linkcheckbox.isChecked()
        encoding = str(self.encodingcombo.currentText())

        if filename == '{clipboard}':
            linked = False
        else:
            # normalise filename
            filename = os.path.abspath(filename)

        # import according to tab selected
        importtab = self.methodtab.currentWidget()
        prefix, suffix = self.getPrefixSuffix(filename)
        tags = self.tagcombo.currentText().split()

        if self.filelist.isActive() and filename != '{clipboard}':
            self.importFileList(importtab, linked, encoding, tags)
            return

        nundo = len(self.document.historyundo)
        try:
            with utils.OverrideCursor():
                with self.document.suspend():
                    importtab.doImport(
                        self.document, filename, linked, encoding,
                        prefix, suffix, tags)
            if self.plotcheckbox.isChecked():
                self.plotImported(nundo)
        except IOError as e:
            qt.QMessageBox.warning(
                self, _("Veusz"),
                _("Could not read file '%s':\n%s") % (
                    filename, e.strerror or str(e)))
        except Exception:
            # show exception dialog
            d = exceptiondialog.ExceptionDialog(sys.exc_info(), self)
            d.exec()

    def importFileList(self, importtab, linked, encoding, tags):
        """Import every file in the list with the current tab."""
        from . import labimportfiles
        treeedit = getattr(self.mainwindow, 'treeedit', None)
        widget = treeedit.selwidgets[0] if (
            treeedit is not None and treeedit.selwidgets) else None
        with utils.OverrideCursor():
            with self.document.suspend():
                op, results = labimportfiles.importFiles(
                    self, importtab, self.filelist.files, linked,
                    encoding, tags, plot=self.plotcheckbox.isChecked(),
                    widget=widget)
        self.filelist.showResults(results)
        graph = getattr(op, 'result', None) if op is not None else None
        if graph is not None and treeedit is not None:
            treeedit.selectWidget(graph)
        return op, results

    def plotImported(self, nundo):
        """Plot the datasets made by the import, if it added an
        operation to the undo history after position nundo."""

        from ..document import labplotdatasets

        hist = self.document.historyundo
        if len(hist) <= nundo:
            return
        # datasets in the order the import made them (columns)
        names = list(getattr(hist[-1], 'outdatasets', None) or [])
        treeedit = getattr(self.mainwindow, 'treeedit', None)
        widget = treeedit.selwidgets[0] if (
            treeedit is not None and treeedit.selwidgets) else None
        graph = labplotdatasets.plotAfterImport(
            self.document, names, widget)
        if graph is not None and treeedit is not None:
            treeedit.selectWidget(graph)

    def retnDatasetInfo(self, dsnames, linked, filename, op=None):
        """Return a list of information for the dataset names given.

        If the import operation op is given, the list starts with a
        summary of rows, empty and unreadable cells and warnings."""

        lines = []
        if op is not None:
            from ..dataimport import labimportsummary
            lines += labimportsummary.operationSummaryLines(
                self.document, op)
            if lines:
                lines.append('')
        lines.append(_('Imported data for datasets:'))
        dsnames.sort()
        for name in dsnames:
            ds = self.document.getData(name)
            # build up description
            lines.append(_('%s: %s') % (name, ds.description()))

        # whether the data were linked
        if linked:
            lines.append('')
            lines.append(_('Datasets were linked to file "%s"') % filename)

        return lines

    def getPrefixSuffix(self, filename):
        """Get prefix and suffix values."""
        f = utils.cleanDatasetName( os.path.basename(filename) )
        prefix = self.prefixcombo.lineEdit().text()
        prefix = prefix.replace('$FILENAME', f)
        suffix = self.suffixcombo.lineEdit().text()
        suffix = suffix.replace('$FILENAME', f)
        return prefix, suffix

    def slotReset(self):
        """Reset input fields."""

        self.filenameedit.setText("")
        self.encodingcombo.setCurrentIndex(
            self.encodingcombo.findText("utf_8"))
        self.linkcheckbox.setChecked(True)
        self.prefixcombo.setEditText("")
        self.suffixcombo.setEditText("")

        importtab = self.methodtab.currentWidget()
        importtab.reset()

    def slotClipButtonClicked(self):
        """Clicked clipboard button."""
        self.filenameedit.setText("{clipboard}")

    def updateClipPreview(self):
        """Clipboard contents changed, so update preview if showing clipboard."""

        filename = self.filenameedit.text()
        if filename == '{clipboard}':
            self.slotUpdatePreview()
