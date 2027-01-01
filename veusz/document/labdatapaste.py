#    Copyright (C) 2027 NCCU Schultz Lab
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

"""Pasting tables of text into datasets.

PastePlan turns a block of text copied from a spreadsheet (cells
split by tabs, rows by line ends) into one undoable operation that
writes it into dataset columns shown in the data editor, starting at
a cell, lengthening the datasets and, if asked, making new datasets
for columns beyond those shown.

pasteAsNewDatasets reads clipboard text with the lab CSV reader (so
header rows, units, decimal commas, dates and error columns are
understood as in Lab CSV import) and makes new datasets from it.

datasetUses and unusedDatasets say which widgets and datasets use a
dataset, for the Data panel.
"""

import re

import numpy as N

from .. import qtall as qt
from .. import datasets
from . import operations

def _(text, disambiguation=None, context="LabDataPaste"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class PasteError(RuntimeError):
    """A paste that cannot be done, with a message for the user."""

def splitTable(text):
    """Split text into rows of cells: rows on line ends, cells on tabs
    (or, with no tab anywhere, a comma or semicolon if every row has
    the same number of them). Trailing empty rows are dropped."""

    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return []
    if any('\t' in l for l in lines):
        sep = '\t'
    else:
        sep = None
        for cand in (';', ','):
            counts = {l.count(cand) for l in lines if l.strip()}
            if len(counts) == 1 and counts.pop() > 0:
                sep = cand
                break
    if sep is None:
        return [[l] for l in lines]
    return [l.split(sep) for l in lines]

def _blank(ds):
    return '' if ds.datatype == 'text' else N.nan

def convertCell(ds, cell):
    """Convert cell text to a value for dataset ds. Empty cells have no
    value (NaN or empty text). Raises ValueError if not convertible."""

    text = cell.strip()
    if ds.datatype == 'text':
        return cell
    if not text:
        return N.nan
    if ds.displaytype == 'date':
        val = ds.uiConvertToDataItem(text)
        if not N.isfinite(val):
            raise ValueError(text)
        return val
    try:
        return ds.uiConvertToDataItem(text)
    except ValueError:
        # machine-style numbers such as 1e-3 or nan, whatever the locale
        return float(text)

def _isNumber(cell):
    text = cell.strip()
    if not text:
        return True
    try:
        float(text.replace(',', '.'))
        return True
    except ValueError:
        return False

def uniqueName(doc, base, taken=()):
    """A dataset name from base that is not in the document or taken."""
    base = base.strip() or 'pasted'
    name = base
    num = 2
    while name in doc.data or name in taken:
        name = '%s_%i' % (base, num)
        num += 1
    return name

class PastePlan:
    """Plan for pasting text into dataset columns.

    targets: list of (dataset name, column name) shown in the editor,
      in display order, from the column pasted at onwards
    startrow: first row to write
    text: clipboard text
    """

    def __init__(self, doc, targets, startrow, text):
        self.doc = doc
        self.targets = list(targets)
        self.startrow = startrow
        self.rows = splitTable(text)
        self.width = max([len(r) for r in self.rows] + [0])
        self.header = None

        if not self.rows:
            raise PasteError(_('The clipboard holds no text to paste'))

        # a first row of text over numeric columns is a header
        if len(self.rows) > 1 and self._isHeader(self.rows[0]):
            self.header = self.rows[0]
            self.rows = self.rows[1:]

    def _isHeader(self, row):
        """Is the row a header: it does not convert where the rows
        below do?"""
        headerish = False
        for i, cell in enumerate(row):
            if not cell.strip():
                continue
            ds = self._targetDataset(i)
            below = [r[i] for r in self.rows[1:] if i < len(r)]
            if ds is None:
                # a new column: numbers below, text here
                if not _isNumber(cell) and all(_isNumber(c) for c in below):
                    headerish = True
                continue
            if ds.datatype == 'text':
                continue
            try:
                convertCell(ds, cell)
            except ValueError:
                try:
                    for c in below:
                        convertCell(ds, c)
                except ValueError:
                    return False
                headerish = True
        return headerish

    def _targetDataset(self, i):
        if i < len(self.targets):
            return self.doc.data.get(self.targets[i][0])
        return None

    @property
    def extraColumns(self):
        """Number of pasted columns beyond the columns shown."""
        return max(0, self.width - len(self.targets))

    def newNames(self):
        """Names for the datasets made for extra columns."""
        names = []
        for i in range(len(self.targets), self.width):
            base = 'pasted'
            if self.header is not None and i < len(self.header):
                base = self.header[i].strip() or base
            names.append(uniqueName(self.doc, base, names))
        return names

    def operation(self, createnew=True):
        """The operation doing the paste. With createnew, columns beyond
        the shown ones become new datasets; otherwise they are left
        out. Raises PasteError if a cell cannot be converted."""

        ops = []
        nrows = len(self.rows)
        for i, (dsname, colname) in enumerate(
                self.targets[:self.width]):
            ds = self.doc.data[dsname]
            if not ds.editable:
                raise PasteError(
                    _('Dataset "%s" cannot be edited (it is made from '
                      'other data)') % dsname)
            vals = []
            for r, row in enumerate(self.rows):
                cell = row[i] if i < len(row) else ''
                try:
                    vals.append(convertCell(ds, cell))
                except ValueError:
                    raise PasteError(
                        _('"%s" on pasted row %i is not valid for '
                          'dataset "%s"') % (cell.strip(), r+1, dsname))
            if colname != 'data' and ds.datatype == 'text':
                continue
            ops.append(operations.OperationDatasetSetValues(
                dsname, colname, self.startrow, vals))

        if createnew and self.extraColumns:
            for name, i in zip(
                    self.newNames(), range(len(self.targets), self.width)):
                cells = [r[i] if i < len(r) else '' for r in self.rows]
                if all(_isNumber(c) for c in cells):
                    ds = datasets.Dataset(data=[0.])
                    vals = [convertCell(ds, c) for c in cells]
                    data = [N.nan]*self.startrow + vals
                    newds = datasets.Dataset(data=data)
                else:
                    newds = datasets.DatasetText(
                        data=['']*self.startrow + cells)
                ops.append(operations.OperationDatasetSet(name, newds))

        if not ops:
            raise PasteError(_('Nothing to paste'))
        self.nrows = nrows
        return operations.OperationMultiple(ops, descr=_('paste'))

def pasteAsNewDatasets(doc, text):
    """Make an operation creating new datasets from text (read as with
    Lab CSV import). Returns (operation, names). Raises PasteError."""

    from ..plugins import labcsv, labheaders

    if not text or not text.strip():
        raise PasteError(_('The clipboard holds no text to paste'))
    tab = labcsv.readTable(text)
    if not tab.datarows:
        raise PasteError(_('No table of data was found in the clipboard'))
    roles = labheaders.parseRoles('names, units, comments')
    cols = labcsv.buildColumns(tab, roles)
    plugds = labcsv.columnsToDatasets(cols)
    if not plugds:
        raise PasteError(_('No table of data was found in the clipboard'))

    ops = []
    names = []
    for pds in plugds:
        base = pds.name
        if re.match(r'^col[0-9]+$', base) or not base.strip():
            base = 'pasted'
        name = uniqueName(doc, base, names)
        names.append(name)
        ops.append(operations.OperationDatasetSet(
            name, pds._unlinkedVeuszDataset()))
    return operations.OperationMultiple(
        ops, descr=_('paste as new datasets')), names

##############################################################################
# Which widgets and datasets use a dataset

_dsettings = (
    'dataset', 'dataset-extended', 'dataset-or-str', 'dataset-multi')

def _mentions(text, name):
    """Does an expression or dataset setting text use dataset name?"""
    if not isinstance(text, str) or not text:
        return False
    if text == name or ('`%s`' % name) in text:
        return True
    if re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', name):
        return re.search(
            r'(?<![A-Za-z0-9_.])%s(?![A-Za-z0-9_])' % re.escape(name),
            text) is not None
    return False

def _settingUses(setn, name):
    val = setn.val
    if isinstance(val, str):
        return _mentions(val, name)
    if isinstance(val, (list, tuple)):
        return any(isinstance(v, str) and _mentions(v, name) for v in val)
    return False

def datasetUses(doc, name):
    """Return (widgets, datasetnames) using dataset name: widgets with a
    dataset setting or expression naming it, and datasets computed from
    it (expressions, plugin outputs)."""

    widgets = []
    def settingsUse(settings):
        for s in settings.getSettingList():
            if (getattr(s, 'typename', '') in _dsettings and
                    _settingUses(s, name)):
                return True
        # (the style sheet's defaults are not uses)
        return any(settingsUse(ss) for ss in settings.getSettingsList()
                   if ss.name != 'StyleSheet')
    def walk(w):
        if settingsUse(w.settings):
            widgets.append(w)
        for c in w.children:
            walk(c)
    walk(doc.basewidget)

    dsnames = []
    for dsname, ds in doc.data.items():
        if dsname == name:
            continue
        if _datasetDependsOn(doc, ds, name):
            dsnames.append(dsname)
    return widgets, dsnames

def _datasetDependsOn(doc, ds, name):
    """Is dataset ds computed from dataset name?"""
    expr = getattr(ds, 'expr', None)
    if isinstance(expr, dict):
        if any(_mentions(v, name) for v in expr.values()):
            return True
    elif isinstance(expr, str) and _mentions(expr, name):
        return True
    for attr in ('exprx', 'expry', 'exprz', 'namein'):
        if _mentions(getattr(ds, attr, None), name):
            return True
    # filtered datasets and histograms: their shared generator
    gen = getattr(ds, 'generator', None)
    if gen is not None:
        if _mentions(getattr(gen, 'inexpr', None), name):
            return True
        if name in (getattr(gen, 'indatasets', None) or ()):
            return True
    # plugin datasets: the plugin's input fields, except fields naming
    # the plugin's own outputs
    manager = getattr(ds, 'pluginmanager', None)
    if manager is not None:
        other = doc.data.get(name)
        if getattr(other, 'pluginmanager', None) is manager:
            return False
        for v in (getattr(manager, 'fields', {}) or {}).values():
            if isinstance(v, str) and _mentions(v, name):
                return True
            if isinstance(v, (list, tuple)) and any(
                    isinstance(x, str) and _mentions(x, name) for x in v):
                return True
    return False

def unusedDatasets(doc):
    """Names of datasets no widget or other dataset uses."""
    return [
        name for name in sorted(doc.data)
        if datasetUses(doc, name) == ([], [])]

def renameReferenceOps(doc, oldname, newname):
    """Operations pointing widget dataset settings which name dataset
    oldname exactly (or hold it in a list) at newname. Expressions
    using the name are left as they are."""
    ops = []
    def visit(settings):
        for setn in settings.getSettingList():
            if getattr(setn, 'typename', '') not in _dsettings:
                continue
            val = setn.val
            if val == oldname:
                ops.append(operations.OperationSettingSet(setn, newname))
            elif isinstance(val, (list, tuple)) and oldname in val:
                newval = type(val)(newname if v == oldname else v
                                   for v in val)
                ops.append(operations.OperationSettingSet(setn, newval))
        for ss in settings.getSettingsList():
            if ss.name != 'StyleSheet':
                visit(ss)
    def walk(w):
        visit(w.settings)
        for c in w.children:
            walk(c)
    walk(doc.basewidget)
    return ops
