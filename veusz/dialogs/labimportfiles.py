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

"""Lab addition: importing many files at once, and dropped files.

The import dialog gets a list of files under the file name box. The
preview follows the file highlighted in the list, and Import reads
every file in the list with the options of the current tab, as one
undo step, then reports on each file.
"""

import os.path
import sys

from .. import qtall as qt
from .. import document
from ..dataimport import labimportsummary

def _(text, disambiguation=None, context="ImportDialog"):
    return qt.QCoreApplication.translate(context, text, disambiguation)

# extensions of Veusz documents (opened, not imported, when dropped)
DOCUMENT_EXTENSIONS = ('.vsz', '.vszh5')

def droppedFiles(mime):
    """Local files in drag-and-drop mime data, split into
    (documents, datafiles)."""
    if mime is None or not mime.hasUrls():
        return [], []
    files = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
    files = [f for f in files if f and os.path.isfile(f)]
    docs = [f for f in files
            if os.path.splitext(f)[1].lower() in DOCUMENT_EXTENSIONS]
    data = [f for f in files if f not in docs]
    return docs, data

class OperationImportFiles(document.OperationMultiple):
    """Several imports (and the plots made from them) as one step.

    func(doc) does the imports with doc.applyOperation; the operations
    it applies are collected here, so that one Undo removes them all.
    Redo applies the collected operations again.
    """

    descr = _('import files')

    def __init__(self, func):
        document.OperationMultiple.__init__(self, [], descr=None)
        self.func = func
        self.done = False
        self.result = None

    def do(self, doc):
        if self.done:
            for op in self.operations:
                op.do(doc)
            return self.result
        doc.batchHistory(self)
        try:
            self.result = self.func(doc)
        finally:
            doc.batchHistory(None)
        self.done = True
        return self.result

    @property
    def outdatasets(self):
        """Datasets made by the imports, in the order they were made."""
        out = {}
        for op in self.operations:
            out.update(getattr(op, 'outdatasets', None) or {})
        return out

class FileListPanel(qt.QWidget):
    """A list of files to import, shown under the file name box when
    more than one file is chosen, with the result of the last import
    of the list."""

    def __init__(self, dialog):
        qt.QWidget.__init__(self, dialog)
        self.dialog = dialog
        self.setObjectName('filelistpanel')

        lay = qt.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        top = qt.QHBoxLayout()
        self.label = qt.QLabel()
        top.addWidget(self.label, 1)
        self.clearbutton = qt.QPushButton(_('Single file'))
        self.clearbutton.setToolTip(_(
            'Forget the list and import only the file in the box above'))
        self.clearbutton.clicked.connect(self.clear)
        top.addWidget(self.clearbutton)
        lay.addLayout(top)

        self.listwidget = qt.QListWidget()
        self.listwidget.setObjectName('importfilelist')
        self.listwidget.setMaximumHeight(110)
        self.listwidget.setToolTip(_(
            'Highlight a file to see its preview. Import reads every '
            'file in the list with the options of the current tab.'))
        self.listwidget.currentRowChanged.connect(self.slotRowChanged)
        lay.addWidget(self.listwidget)

        self.resultedit = qt.QPlainTextEdit()
        self.resultedit.setObjectName('importfileresults')
        self.resultedit.setReadOnly(True)
        self.resultedit.setMaximumHeight(110)
        self.resultedit.hide()
        lay.addWidget(self.resultedit)

        self.files = []
        self.hide()

    def setFiles(self, files):
        """Show the list of files (hidden with fewer than two)."""
        self.files = list(files)
        self.listwidget.blockSignals(True)
        self.listwidget.clear()
        for f in self.files:
            item = qt.QListWidgetItem(os.path.basename(f))
            item.setToolTip(f)
            self.listwidget.addItem(item)
        self.listwidget.blockSignals(False)
        self.resultedit.clear()
        self.resultedit.hide()
        self.label.setText(
            _('%i files: Import reads them all with the options of '
              'this tab, as one undo step') % len(self.files))
        self.setVisible(len(self.files) > 1)
        if self.files:
            self.listwidget.setCurrentRow(0)

    def clear(self):
        """Go back to importing a single file."""
        self.setFiles([])

    def isActive(self):
        """Whether Import should read the whole list."""
        return len(self.files) > 1

    def slotRowChanged(self, row):
        """Preview the highlighted file."""
        if 0 <= row < len(self.files):
            self.dialog.filenameedit.setEditText(self.files[row])

    def showResults(self, results):
        """Show the per-file results: a list of (filename, ok, lines)."""
        text = []
        for i, (fname, ok, lines) in enumerate(results):
            item = self.listwidget.item(i)
            if item is not None:
                mark = '\u2713' if ok else '\u2717'
                item.setText('%s %s' % (mark, os.path.basename(fname)))
            text.append('%s %s' % (
                os.path.basename(fname), _('(imported)') if ok
                else _('(FAILED)')))
            text += ['  ' + l for l in lines]
        self.resultedit.setPlainText('\n'.join(text))
        self.resultedit.show()

def importFiles(dialog, importtab, files, linked, encoding, tags,
                plot=False, widget=None):
    """Import each of files with importtab's current options.

    Returns (operation, results) where results is a list of
    (filename, ok, lines) and operation is the single undo step (None
    if nothing was imported)."""

    doc = dialog.document
    results = []

    def run(doc):
        made = []
        for fname in files:
            fname = os.path.abspath(fname)
            prefix, suffix = dialog.getPrefixSuffix(fname)
            before = len(batch.operations)
            try:
                importtab.doImport(
                    doc, fname, linked, encoding, prefix, suffix, tags)
            except IOError as e:
                results.append((fname, False, [
                    _('Could not read file: %s') % (e.strerror or str(e))]))
                continue
            except Exception as e:
                results.append((fname, False, [
                    '%s: %s' % (type(e).__name__, e)]))
                continue
            newops = batch.operations[before:]
            names = []
            lines = []
            for op in newops:
                names += list(getattr(op, 'outdatasets', None) or [])
                lines += labimportsummary.operationSummaryLines(doc, op)
            if not newops:
                results.append((fname, False, [
                    _('Nothing was imported (see the preview for why)')]))
                continue
            lines.append(_('Datasets: %s') % (', '.join(names) or _('none')))
            results.append((fname, True, lines))
            made.append(names)

        if plot:
            return plotFiles(doc, made, widget)
        return None

    batch = OperationImportFiles(run)
    doc.applyOperation(batch)
    if not batch.operations:
        # nothing to undo: leave no empty step in the history
        if doc.historyundo and doc.historyundo[-1] is batch:
            doc.historyundo.pop()
        return None, results
    return batch, results

def plotFiles(doc, namelists, widget):
    """Plot the datasets of each file (first column X, others Y) in
    one graph: the graph holding widget if it has no plotters, else a
    graph on a new page."""
    from ..document import labplotdatasets
    graph = None
    for names in namelists:
        if graph is None:
            graph = labplotdatasets.plotAfterImport(doc, names, widget)
            continue
        names = [n for n in names if labplotdatasets.isPlottable(doc, n)]
        if names:
            doc.applyOperation(labplotdatasets.OperationPlotDatasets(
                names, 'graph', widget=graph))
    return graph
