#    Copyright (C) 2026 NCCU Schultz Lab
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

"""Write datasets to data files: CSV, TSV or Excel (.xlsx).

One-dimensional datasets (numeric, date/time and text) are written
side by side as the columns of a single table, with the dataset names
in the first row. Error bars follow their dataset in columns of their
own. Columns are padded with blank cells where lengths differ.

Each two-dimensional dataset is written as a matrix of its own. The
first row holds the x positions of the pixel centres and the first
column the y positions, with the highest y in the top row, so the
table looks like the image. This is the layout read back by the 2D
import with the "gridatedge" option.

A CSV or TSV file holds one table. If more than one table is needed
(2D datasets together with other datasets), the 2D datasets go to
separate files named after the dataset. An .xlsx workbook holds one
sheet per table.

Writing .xlsx files needs the optional openpyxl package.
"""

import csv
import datetime
import math
import os.path
import re

import numpy as N

from .. import qtall as qt
from .. import utils

def _(text, disambiguation=None, context='DataExport'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class DataExportError(RuntimeError):
    """Raised if datasets cannot be exported."""

# format name -> (description, file extension)
formats = {
    'csv': (_('Comma-separated values'), '.csv'),
    'tsv': (_('Tab-separated values'), '.tsv'),
    'xlsx': (_('Excel workbook'), '.xlsx'),
}

# extensions recognised when working out the format from a filename
_ext_format = {
    '.csv': 'csv',
    '.tsv': 'tsv',
    '.tab': 'tsv',
    '.txt': 'tsv',
    '.dat': 'tsv',
    '.xlsx': 'xlsx',
}

# headers of error columns
#  'names': the dataset name followed by a suffix (easy for people
#           and other programs to read)
#  'veusz': the column names used by the standard CSV import, so the
#           error bars are attached to the dataset when read back
errorstyles = {
    'names': {'serr': '%s err', 'perr': '%s +err', 'nerr': '%s -err'},
    'veusz': {'serr': '+-', 'perr': '+', 'nerr': '-'},
}

def haveXLSX():
    """Is the package for writing .xlsx files installed?"""
    try:
        import openpyxl # noqa: F401
    except ImportError:
        return False
    return True

def availableFormats():
    """Return list of format names which can be written."""
    return [f for f in formats if f != 'xlsx' or haveXLSX()]

def formatFromFilename(filename):
    """Work out the format from the filename extension."""
    ext = os.path.splitext(filename)[1].lower()
    try:
        return _ext_format[ext]
    except KeyError:
        raise DataExportError(
            _("Cannot tell the data format from the extension of '%s': "
              "use .csv, .tsv or .xlsx, or give the format") % filename)

def exportableDataset(ds):
    """Can this dataset be written to a data file?"""
    return ds.dimensions in (1, 2)

##############################################################################
# conversion of datasets to tables of cells
#
# a cell is None (blank), a float, a string or a datetime.datetime

def _numericCells(vals):
    return [float(v) for v in N.asarray(vals, dtype=N.float64).ravel()]

def _dateCells(vals):
    out = []
    for v in N.asarray(vals, dtype=N.float64).ravel():
        if N.isfinite(v):
            try:
                out.append(utils.floatToDateTime(float(v)))
                continue
            except (OverflowError, ValueError):
                pass
        out.append(float(v))
    return out

def _columnsFor1D(name, ds, errorstyle):
    """Return list of (header, cells) for a 1D dataset."""

    if ds.datatype == 'text':
        return [(name, [str(v) for v in ds.data])]

    isdate = ds.displaytype == 'date'
    cols = [(name, _dateCells(ds.data) if isdate else _numericCells(ds.data))]
    if not isdate:
        for attr in ('serr', 'perr', 'nerr'):
            vals = getattr(ds, attr, None)
            if vals is not None:
                cols.append((
                    errorstyles[errorstyle][attr].replace('%s', name),
                    _numericCells(vals)))
    return cols

def _tableFor1D(doc, names, errorstyle):
    """Return rows for a table of 1D datasets (header row first)."""
    cols = []
    for name in names:
        cols += _columnsFor1D(name, doc.data[name], errorstyle)
    numrows = max([len(c[1]) for c in cols] + [0])

    rows = [[c[0] for c in cols]]
    for i in range(numrows):
        rows.append([c[1][i] if i < len(c[1]) else None for c in cols])
    return rows

def _tableFor2D(ds):
    """Return rows for a 2D dataset.

    First row is a blank cell then the x centres, following rows are
    a y centre then the row of data, highest y first.
    """
    data = N.asarray(ds.data, dtype=N.float64)
    if data.ndim != 2:
        raise DataExportError(_("Dataset is not two dimensional"))
    xc, yc = ds.getPixelCentres()
    xc = N.broadcast_to(N.asarray(xc, dtype=N.float64), (data.shape[1],))
    yc = N.broadcast_to(N.asarray(yc, dtype=N.float64), (data.shape[0],))

    rows = [[None] + [float(x) for x in xc]]
    for y, row in zip(yc[::-1], data[::-1]):
        rows.append([float(y)] + [float(v) for v in row])
    return rows

##############################################################################
# text output

def _numToText(v):
    """Shortest text which reads back as the same number."""
    if math.isnan(v):
        return 'nan'
    if math.isinf(v):
        return 'inf' if v > 0 else '-inf'
    t = repr(v)
    if t.endswith('.0'):
        t = t[:-2]
    return t

# a text cell starting with one of these is taken as a formula by
# spreadsheet programs
_FORMULA_START = ('=', '+', '-', '@')

def _protectText(c):
    """Stop text being read as a formula by a spreadsheet program, by
    putting an apostrophe in front (labels made only of + and -, such
    as error column names, are left alone)."""
    if c.startswith(_FORMULA_START) and c.strip('+-'):
        return "'" + c
    return c

def _cellToText(c, protect=False):
    if c is None:
        return ''
    if isinstance(c, float):
        return _numToText(c)
    if isinstance(c, datetime.datetime):
        return c.isoformat()
    return _protectText(c) if protect else c

def _writeText(filename, rows, delimiter, encoding, protect=False):
    """Write rows of cells to a delimited text file."""
    with open(filename, 'w', newline='', encoding=encoding) as f:
        writer = csv.writer(f, delimiter=delimiter, lineterminator='\n')
        for row in rows:
            writer.writerow([_cellToText(c, protect) for c in row])

def _fileSafe(name):
    """Make a dataset name safe to use as part of a filename."""
    name = re.sub(r'[^\w.+-]+', '_', name).strip('_.')
    return name or 'dataset'

##############################################################################
# xlsx output

def _sheetTitle(name, used):
    """Make a valid and unique worksheet title from a dataset name."""
    title = re.sub(r'[\[\]:*?/\\]', '_', name).strip("' ")[:31] or 'Sheet'
    base = title
    idx = 2
    while title.lower() in used:
        tail = ' (%i)' % idx
        title = base[:31-len(tail)] + tail
        idx += 1
    used.add(title.lower())
    return title

# characters which cannot be stored in an xlsx file
_xlsx_illegal_re = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')

def _xlsxCell(c):
    if isinstance(c, float) and not math.isfinite(c):
        # no way to store these as numbers: leave nan blank
        return None if math.isnan(c) else _numToText(c)
    if isinstance(c, str):
        c = _xlsx_illegal_re.sub('', c)
    return c

def _writeXLSX(filename, tables):
    """Write (title, rows) tables to sheets of a workbook.

    Text is always written as text, never as a formula, even if it
    starts with "=".
    """
    import openpyxl
    from openpyxl.cell import WriteOnlyCell

    wb = openpyxl.Workbook(write_only=True)
    used = set()
    for title, rows in tables:
        ws = wb.create_sheet(_sheetTitle(title, used))
        for row in rows:
            out = []
            for c in row:
                c = _xlsxCell(c)
                if isinstance(c, str):
                    cell = WriteOnlyCell(ws, value=c)
                    cell.data_type = 's'
                    c = cell
                out.append(c)
            ws.append(out)
    wb.save(filename)

def outputFilenames(doc, filename, datasetnames, format):
    """Names of the files exportDatasets writes for these datasets.

    For csv and tsv, 2D datasets exported together with other datasets
    each go to an extra file named after the dataset.
    """
    if format == 'xlsx':
        return [filename]
    names1d = [n for n in datasetnames if doc.data[n].dimensions == 1]
    names2d = [n for n in datasetnames if doc.data[n].dimensions == 2]
    if len(names2d) + (1 if names1d else 0) <= 1:
        return [filename]
    root, ext = os.path.splitext(filename)
    outfiles = []
    if names1d:
        outfiles.append(filename)
    for name in names2d:
        out = '%s_%s%s' % (root, _fileSafe(name), ext)
        idx = 2
        while out in outfiles:
            out = '%s_%s_%i%s' % (root, _fileSafe(name), idx, ext)
            idx += 1
        outfiles.append(out)
    return outfiles

##############################################################################

def exportDatasets(doc, filename, datasetnames=None, format=None,
                   errorstyle='names', encoding='utf-8',
                   protectformulas=False, overwrite=True):
    """Write datasets from the document to a data file.

    doc: document
    filename: output filename
    datasetnames: list of names of the datasets to write, in column
      order (or a single name). All 1D and 2D datasets are written if
      None, in the order they were added to the document.
    format: 'csv', 'tsv' or 'xlsx' (taken from the filename extension
      if None)
    errorstyle: how to label error bar columns: 'names' for
      "name err", "name +err" and "name -err", or 'veusz' for "+-", "+"
      and "-" as read by the standard CSV import
    encoding: text encoding of CSV and TSV files
    protectformulas: in CSV and TSV files, put an apostrophe before
      text starting with =, +, - or @, so spreadsheet programs do not
      run it as a formula (text in xlsx files is always stored as
      text)
    overwrite: if False, raise DataExportError rather than replace
      any file which exists already

    Returns the list of filenames written.
    """

    if datasetnames is None:
        # in the order the datasets were made
        datasetnames = [
            n for n, ds in doc.data.items() if exportableDataset(ds)]
    elif isinstance(datasetnames, str):
        datasetnames = [datasetnames]
    datasetnames = list(dict.fromkeys(datasetnames))

    if not datasetnames:
        raise DataExportError(_("No datasets to export"))
    for name in datasetnames:
        if name not in doc.data:
            raise DataExportError(_("Dataset '%s' does not exist") % name)
        if not exportableDataset(doc.data[name]):
            raise DataExportError(
                _("Dataset '%s' cannot be exported: only one and two "
                  "dimensional datasets are supported") % name)

    if format is None:
        format = formatFromFilename(filename)
    if format not in formats:
        raise DataExportError(_("Unknown data format '%s'") % format)
    if errorstyle not in errorstyles:
        raise DataExportError(
            _("Unknown error column style '%s'") % errorstyle)
    if format == 'xlsx' and not haveXLSX():
        raise DataExportError(
            _("Writing .xlsx files needs the openpyxl package: "
              "pip install openpyxl"))

    names1d = [n for n in datasetnames if doc.data[n].dimensions == 1]
    names2d = [n for n in datasetnames if doc.data[n].dimensions == 2]

    # (title, rows) for each table
    tables = []
    try:
        if names1d:
            tables.append((
                _('Datasets'), _tableFor1D(doc, names1d, errorstyle)))
        for name in names2d:
            tables.append((name, _tableFor2D(doc.data[name])))
    except DataExportError:
        raise
    except Exception as e:
        raise DataExportError(
            _("Could not read data to export: %s") % e)

    outfiles = outputFilenames(doc, filename, datasetnames, format)
    existing = [f for f in outfiles if os.path.exists(f)]
    if existing and not overwrite:
        raise DataExportError(
            _("Not overwriting existing files: %s") % ', '.join(existing))
    # the extra files for 2D datasets are not named by the caller, so
    # say when they replace files
    extra = [f for f in existing if f != filename]
    if extra:
        doc.log(_("Data export replaced existing files: %s") %
                ', '.join(extra))

    try:
        if format == 'xlsx':
            _writeXLSX(filename, tables)
            return [filename]

        delimiter = ',' if format == 'csv' else '\t'
        for out, (title, rows) in zip(outfiles, tables):
            _writeText(out, rows, delimiter, encoding,
                       protect=protectformulas)
        return outfiles
    except (EnvironmentError, UnicodeError, LookupError) as e:
        raise DataExportError(
            _("Could not write '%s': %s") % (filename, e))
    except Exception as e:
        # errors from the xlsx library, for example
        raise DataExportError(
            _("Could not write '%s': %s") % (filename, e))
