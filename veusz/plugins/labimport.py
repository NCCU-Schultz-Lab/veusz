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

"""Lab import plugins.

Excel workbook (.xlsx) import:
  * one sheet or every sheet, optionally limited to a cell range
  * a row of names, plus optional rows of units and comments
  * numeric, text and date columns
  * blank cells become NaN, or the whole row is skipped

The table logic (columnsFromRows) works on plain lists of rows, so
other table importers can reuse it.

Needs the optional package openpyxl (see labdeps.py). Veusz starts
without it; the importer then says what to install.
"""

import datetime
import math
import os

import numpy as N

from .. import qtall as qt
from .. import utils
from . import field
from . import datasetplugin
from . import labheaders
from .labdeps import describe, require
from .importplugin import (
    ImportPlugin, ImportPluginException, importpluginregistry)

def _(text, disambiguation=None, context='LabImportPlugin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

########################################################################
# Table logic, independent of the file format

# cell values Excel writes for formula errors: treated as blank
EXCEL_ERRORS = frozenset((
    '#NULL!', '#DIV/0!', '#VALUE!', '#REF!', '#NAME?', '#NUM!', '#N/A',
    '#GETTING_DATA', '#SPILL!', '#CALC!', '#FIELD!', '#BLOCKED!',
    '#CONNECT!', '#BUSY!', '#UNKNOWN!',
))

BLANKS_NAN = 'NaN'
BLANKS_SKIP = 'Skip row'
COMMENTS_DROP = 'Drop'
COMMENTS_NAME = 'Add to name'

def isBlank(val):
    """Is a cell value blank (empty, whitespace or a formula error)?"""
    if val is None:
        return True
    if isinstance(val, str):
        s = val.strip()
        return s == '' or s in EXCEL_ERRORS
    if isinstance(val, float):
        return math.isnan(val)
    return False

def _cellText(val):
    """Cell value as stripped text for names, units and comments."""
    if isBlank(val):
        return ''
    if isinstance(val, float) and math.isfinite(val) and val == int(val):
        # 2.0 -> '2', as a spreadsheet shows it
        return str(int(val))
    return str(val).strip()

def _toNumber(val):
    """Convert a cell to a float, or return None if not numeric."""
    if isinstance(val, bool):
        return float(val)
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, datetime.timedelta):
        return val.total_seconds()
    if isinstance(val, datetime.time):
        return (val.hour*3600 + val.minute*60 + val.second +
                val.microsecond*1e-6)
    if isinstance(val, str):
        s = val.strip()
        # Python reads 1_000 as a number; a spreadsheet does not
        if '_' in s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None

def _toDate(val):
    """Convert a cell to a Veusz date value, or return None."""
    if isinstance(val, datetime.datetime):
        if val.tzinfo is not None:
            val = val.replace(tzinfo=None)
        return utils.datetimeToFloat(val)
    if isinstance(val, datetime.date):
        return utils.datetimeToFloat(
            datetime.datetime(val.year, val.month, val.day))
    return None

def columnKind(values):
    """Work out the type of a column from its non-blank values.

    Returns 'numeric', 'date' or 'text'. An empty column is numeric.
    """
    vals = [v for v in values if not isBlank(v)]
    if all(isinstance(v, (datetime.date, datetime.datetime)) for v in vals):
        return 'date' if vals else 'numeric'
    if all(_toNumber(v) is not None for v in vals):
        return 'numeric'
    return 'text'

def columnLetter(idx):
    """Spreadsheet letter for a 1-based column index (1 -> A, 27 -> AA)."""
    out = ''
    while idx > 0:
        idx, rem = divmod(idx-1, 26)
        out = chr(ord('A')+rem) + out
    return out

class Column:
    """A column read from a table."""
    def __init__(self, name, kind, values):
        self.name = name
        self.kind = kind      # 'numeric', 'date' or 'text'
        self.values = values  # list (float for numeric/date, str for text)

    def dataset(self, prefix=''):
        """Return the import plugin dataset for this column."""
        name = prefix + self.name
        if self.kind == 'numeric':
            return datasetplugin.Dataset1D(name, N.array(self.values))
        elif self.kind == 'date':
            return datasetplugin.DatasetDateTime(name, N.array(self.values))
        else:
            return datasetplugin.DatasetText(name, self.values)

def columnsFromRows(rows, namerow=1, unitsrow=0, commentrow=0,
                    blanks=BLANKS_NAN, comments=COMMENTS_DROP,
                    firstcol=1):
    """Turn a table (a list of rows of cell values) into columns.

    rows: list of sequences of cell values (None or '' for blank)
    namerow, unitsrow, commentrow: 1-based row numbers within rows
      holding names, units and comments (0 for none). Data starts on
      the row after the last of these.
    blanks: BLANKS_NAN to keep blank cells as NaN (or '' in text),
      BLANKS_SKIP to drop each row with a blank cell in any column
      that still has data at that row
    comments: COMMENTS_DROP or COMMENTS_NAME
    firstcol: 1-based spreadsheet index of the first column, used to
      name columns without a name by their letter

    Returns a list of Column. Columns with no data are left out, and
    trailing blank cells of each column are trimmed.
    """

    ncols = max((len(r) for r in rows), default=0)
    rows = [tuple(r) + (None,)*(ncols-len(r)) for r in rows]

    datastart = max(namerow, unitsrow, commentrow, 0)
    data = rows[datastart:]

    # per column: cells and the index after its last non-blank cell
    cols = []
    for c in range(ncols):
        cells = [r[c] for r in data]
        end = len(cells)
        while end > 0 and isBlank(cells[end-1]):
            end -= 1
        cols.append((c, cells, end))
    cols = [c for c in cols if c[2] > 0]

    if blanks == BLANKS_SKIP:
        keep = []
        for i in range(len(data)):
            if not any(i < end and isBlank(cells[i])
                       for c, cells, end in cols):
                keep.append(i)
    else:
        keep = None

    # names from the header rows, for the columns with data
    hrows, roles = [], []
    for num, role in ((namerow, labheaders.ROLE_NAMES),
                      (unitsrow, labheaders.ROLE_UNITS),
                      (commentrow, labheaders.ROLE_COMMENTS)):
        if 0 < num <= len(rows):
            hrows.append([_cellText(rows[num-1][c]) for c, _c, _e in cols])
            roles.append(role)
    names = labheaders.datasetNames(
        hrows, roles, len(cols),
        commentsinname=(comments == COMMENTS_NAME),
        fallback=lambda i: columnLetter(firstcol+cols[i][0]))

    out = []
    for (c, cells, end), name in zip(cols, names):
        if keep is None:
            cells = cells[:end]
        else:
            cells = [cells[i] for i in keep if i < end]
        kind = columnKind(cells)
        if kind == 'numeric':
            vals = [N.nan if isBlank(v) else _toNumber(v) for v in cells]
        elif kind == 'date':
            vals = [N.nan if isBlank(v) else _toDate(v) for v in cells]
        else:
            vals = [_cellText(v) for v in cells]

        out.append(Column(name, kind, vals))
    return out

########################################################################
# Excel workbooks

FIRST_SHEET = 'First sheet'
ALL_SHEETS = 'All sheets'

class _FieldSheet(field.FieldCombo):
    """Sheet picker whose list is filled from the workbook on preview."""

    def __init__(self, name, descr=None, default=FIRST_SHEET):
        field.FieldCombo.__init__(
            self, name, descr=descr, default=default,
            items=(FIRST_SHEET, ALL_SHEETS), editable=True)
        self.combos = []

    def makeControl(self, doc, currentwidget):
        l, c = field.FieldCombo.makeControl(self, doc, currentwidget)
        self.combos.append(c)
        return l, c

    def setSheets(self, sheets):
        """Update the list of sheets shown, keeping the current text."""
        items = [FIRST_SHEET, ALL_SHEETS] + list(sheets)
        alive = []
        for c in self.combos:
            try:
                current = [c.itemText(i) for i in range(c.count())]
            except RuntimeError:
                # control has been deleted
                continue
            alive.append(c)
            if current == items:
                continue
            text = c.currentText()
            c.blockSignals(True)
            c.clear()
            c.addItems(items)
            c.setEditText(text)
            c.blockSignals(False)
        self.combos = alive

def parseRange(text):
    """Parse a cell range such as 'A3:F200', 'B:D' or '5:100'.

    Returns (mincol, minrow, maxcol, maxrow), with None for open ends,
    or None if text is blank.
    """
    text = text.strip().replace('$', '').upper()
    if not text:
        return None
    require('openpyxl', ImportPluginExcel.name, ImportPluginException)
    from openpyxl.utils.cell import range_boundaries
    try:
        return range_boundaries(text)
    except (ValueError, TypeError):
        raise ImportPluginException(
            _('Cell range "%s" not understood: use a range such as '
              'A3:F200, B:D or 5:100') % text)

def _openWorkbook(filename):
    """Open a workbook read-only, giving cell values not formulas."""
    openpyxl = require(
        'openpyxl', ImportPluginExcel.name, ImportPluginException)
    try:
        return openpyxl.load_workbook(
            filename, read_only=True, data_only=True)
    except IOError:
        raise
    except Exception as e:
        raise ImportPluginException(
            _('Could not read Excel workbook: %s') % str(e))

def readSheetRows(ws, rng=None, maxrows=None):
    """Read the rows of a worksheet as tuples of values.

    rng: (mincol, minrow, maxcol, maxrow) from parseRange, or None
    maxrows: stop after this many rows (for previews)

    Returns (rows, firstcol).
    """
    mincol, minrow, maxcol, maxrow = rng or (None, None, None, None)
    # read-only sheets trust the size the writing program stored, which
    # is sometimes wrong; forget it and read the cells that are there
    if hasattr(ws, 'reset_dimensions'):
        ws.reset_dimensions()
    rows = []
    for row in ws.iter_rows(
            min_row=minrow or 1, max_row=maxrow,
            min_col=mincol or 1, max_col=maxcol,
            values_only=True):
        rows.append(row)
        if maxrows is not None and len(rows) >= maxrows:
            break
    # drop wholly blank rows at the end
    while rows and all(isBlank(v) for v in rows[-1]):
        rows.pop()
    return rows, mincol or 1

def countUncachedFormulas(filename, sheets, rng=None, maxrows=5000):
    """Count formula cells with no saved result in the sheets.

    A workbook written by a program other than a spreadsheet often
    has formulas but no saved results; those cells are read as blank.
    Only the first maxrows rows are looked at."""
    openpyxl = require(
        'openpyxl', ImportPluginExcel.name, ImportPluginException)
    try:
        wbf = openpyxl.load_workbook(filename, read_only=True)
        wbv = openpyxl.load_workbook(
            filename, read_only=True, data_only=True)
    except Exception:
        return 0
    count = 0
    try:
        for sheet in sheets:
            frows, fc = readSheetRows(wbf[sheet], rng, maxrows=maxrows)
            vrows, vc = readSheetRows(wbv[sheet], rng, maxrows=maxrows)
            for i, frow in enumerate(frows):
                vrow = vrows[i] if i < len(vrows) else ()
                for j, f in enumerate(frow):
                    if (isinstance(f, str) and f.startswith('=') and
                            (j >= len(vrow) or vrow[j] is None)):
                        count += 1
    finally:
        wbf.close()
        wbv.close()
    return count

def sheetPrefix(sheet):
    """Prefix for names of datasets from a sheet, when importing
    several. A backtick would stop expressions using the dataset."""
    return sheet.replace('`', '_') + '/'

# rows read from the sheets of the last workbook previewed, so that
# refreshing the preview does not read whole sheets again
_rowcache = {}

def _cachedSheetRows(filename, wb, sheet, rng):
    try:
        st = os.stat(filename)
        key = (os.path.abspath(filename), st.st_mtime_ns, st.st_size,
               sheet, rng)
    except OSError:
        return readSheetRows(wb[sheet], rng)
    if key not in _rowcache:
        # keep only the latest file's sheets
        for k in list(_rowcache):
            if k[:3] != key[:3]:
                del _rowcache[k]
        _rowcache[key] = readSheetRows(wb[sheet], rng)
    return _rowcache[key]

def _chosenSheets(wb, sheet):
    """Names of the sheets to import."""
    names = wb.sheetnames
    sheet = sheet.strip()
    if not names:
        raise ImportPluginException(_('The workbook has no sheets'))
    if sheet in ('', FIRST_SHEET):
        return names[:1]
    if sheet == ALL_SHEETS:
        return names
    if sheet in names:
        return [sheet]
    raise ImportPluginException(
        _('No sheet called "%s". Sheets: %s') % (sheet, ', '.join(names)))

class ImportPluginExcel(ImportPlugin):
    """Import columns from an Excel workbook."""

    name = 'Lab Excel workbook (.xlsx)'
    author = 'NCCU Schultz Lab'
    description = describe(
        _('Reads columns of numbers, text and dates from an Excel '
          '.xlsx workbook.'), 'openpyxl')
    file_extensions = set(['.xlsx', '.xlsm'])
    promote_tab = 'Excel'

    def __init__(self):
        ImportPlugin.__init__(self)
        self.sheetfield = _FieldSheet('sheet', descr=_('Sheet'))
        self.fields = [
            self.sheetfield,
            field.FieldText(
                'range', descr=_('Cell range (optional, e.g. A3:F200)'),
                default=''),
            field.FieldInt(
                'namerow', descr=_('Row with names (0 for none)'),
                default=1, minval=0),
            field.FieldInt(
                'unitsrow', descr=_('Row with units (0 for none)'),
                default=0, minval=0),
            field.FieldInt(
                'commentrow', descr=_('Row with comments (0 for none)'),
                default=0, minval=0),
            field.FieldCombo(
                'comments', descr=_('Comments'),
                items=(COMMENTS_DROP, COMMENTS_NAME),
                default=COMMENTS_DROP, editable=False),
            field.FieldCombo(
                'blanks', descr=_('Blank cells'),
                items=(BLANKS_NAN, BLANKS_SKIP),
                default=BLANKS_NAN, editable=False),
        ]

    def _columns(self, wb, fields, sheets, filename=None):
        """Yield (sheetname, rows, columns) for each chosen sheet.
        If filename is given, rows read before are reused."""
        rng = parseRange(fields.get('range', ''))
        for sheet in sheets:
            if filename is not None:
                rows, firstcol = _cachedSheetRows(filename, wb, sheet, rng)
            else:
                rows, firstcol = readSheetRows(wb[sheet], rng)
            cols = columnsFromRows(
                rows,
                namerow=fields.get('namerow', 1),
                unitsrow=fields.get('unitsrow', 0),
                commentrow=fields.get('commentrow', 0),
                blanks=fields.get('blanks', BLANKS_NAN),
                comments=fields.get('comments', COMMENTS_DROP),
                firstcol=firstcol)
            yield sheet, rows, cols

    def getPreview(self, params):
        """Show the sheets, the first rows and the datasets to be made."""
        wb = _openWorkbook(params.filename)
        try:
            self.sheetfield.setSheets(wb.sheetnames)
            fields = params.field_results
            sheets = _chosenSheets(wb, fields.get('sheet', FIRST_SHEET))
            allsheets = len(sheets) > 1

            lines = [_('Sheets: %s') % ', '.join(wb.sheetnames), '']
            nformula = countUncachedFormulas(
                params.filename, sheets, parseRange(fields.get('range', '')))
            if nformula:
                lines += [_(
                    'Warning: %i formula cell(s) have no saved result and '
                    'will be blank. Open the workbook in a spreadsheet '
                    'program and save it, then import again.') % nformula,
                    '']
            for sheet, rows, cols in self._columns(
                    wb, fields, sheets, filename=params.filename):
                lines.append(_('Sheet "%s", first rows:') % sheet)
                for row in rows[:12]:
                    lines.append('\t'.join(
                        '' if v is None else str(v) for v in row))
                if len(rows) > 12:
                    lines.append('...')
                lines.append('')
                lines.append(_('Datasets:'))
                prefix = sheetPrefix(sheet) if allsheets else ''
                for col in cols:
                    lines.append('  %s%s: %s, %i values' % (
                        prefix, col.name, col.kind, len(col.values)))
                if not cols:
                    lines.append(_('  (none)'))
                lines.append('')
            return '\n'.join(lines), True
        finally:
            wb.close()

    def doImport(self, params):
        """Import the chosen sheets."""
        wb = _openWorkbook(params.filename)
        try:
            fields = params.field_results
            sheets = _chosenSheets(wb, fields.get('sheet', FIRST_SHEET))
            allsheets = len(sheets) > 1
            out = []
            for sheet, rows, cols in self._columns(wb, fields, sheets):
                prefix = sheetPrefix(sheet) if allsheets else ''
                out += [col.dataset(prefix) for col in cols]
            if not out:
                raise ImportPluginException(_('No data found to import'))
            return out
        finally:
            wb.close()

importpluginregistry.append(ImportPluginExcel)
