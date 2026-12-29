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

"""Import of data tables from GraphPad Prism XML files (.pzfx).

.pzfx is Prism's open XML file format. This reader uses only the
standard library: no extra package is needed.

Each data table gives datasets:
  * X column (XY tables), and row titles as a text dataset
  * each Y column, with its replicates combined into a mean with SD or
    SEM error bars, or imported one dataset per replicate (option)
  * Y columns entered as mean and SD, SEM, %CV, +/- errors or upper and
    lower limits become a mean with the matching error bars
  * column tables (one-way data) keep every value of each column

Excluded values (shown in blue italics in Prism) become NaN, unless the
option to keep them is chosen.
"""

import xml.etree.ElementTree as ET

import numpy as N

from . import field
from . import labheaders
from .datasetplugin import Dataset1D, DatasetText
from .importplugin import (
    ImportPlugin, ImportPluginException, importpluginregistry)

def _tag(el):
    """Tag name without the XML namespace."""
    return el.tag.rsplit('}', 1)[-1]

def _children(el, name):
    return [c for c in el if _tag(c) == name]

def _child(el, name):
    for c in el:
        if _tag(c) == name:
            return c
    return None

def _text(el):
    """All text inside an element (Prism can wrap text in formatting
    tags), stripped."""
    if el is None:
        return ''
    return ''.join(el.itertext()).strip()

##############################################################################
# Reading the XML

class Column:
    """A Prism column: title and subcolumns of cell values."""

    def __init__(self, kind, title, subcols):
        self.kind = kind          # XColumn, YColumn, RowTitlesColumn, ...
        self.title = title
        self.subcols = subcols    # list of list of (text, excluded)

class Table:
    """A Prism data table."""

    def __init__(self, title, tabletype, xformat, yformat, replicates):
        self.title = title
        self.tabletype = tabletype
        self.xformat = xformat
        self.yformat = yformat
        self.replicates = replicates
        self.xcol = None
        self.rowtitles = None
        self.ycols = []

    def nrows(self):
        n = 0
        cols = self.ycols + [c for c in (self.xcol, self.rowtitles) if c]
        for c in cols:
            for sc in c.subcols:
                n = max(n, len(sc))
        return n

def _readColumn(el):
    subcols = []
    for sc in _children(el, 'Subcolumn'):
        cells = []
        for d in _children(sc, 'd'):
            excluded = d.get('Excluded', '').strip() in ('1', 'true', 'True')
            cells.append((_text(d), excluded))
        subcols.append(cells)
    return Column(_tag(el), _text(_child(el, 'Title')), subcols)

def readTables(source):
    """Read the data tables of a .pzfx file (a filename or file
    object). Returns a list of Table objects."""
    if hasattr(source, 'read'):
        raw = source.read()
    else:
        with open(source, 'rb') as f:
            raw = f.read()
    if isinstance(raw, str):
        raw = raw.encode('utf-8')
    # .pzfx files have no document type declaration; refusing one stops
    # entity definitions which expand to huge amounts of text
    if b'<!DOCTYPE' in raw[:4096].upper() or b'<!ENTITY' in raw.upper():
        raise ImportPluginException(
            'Not a readable .pzfx file: it declares a document type or '
            'entities, which Prism files never do')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise ImportPluginException('Not a readable .pzfx file: %s' % e)

    tables = []
    for el in root.iter():
        if _tag(el) not in ('Table', 'HugeTable'):
            continue
        try:
            reps = int(el.get('Replicates', '1'))
        except ValueError:
            reps = 1
        tab = Table(
            _text(_child(el, 'Title')) or el.get('ID', ''),
            el.get('TableType', ''), el.get('XFormat', ''),
            el.get('YFormat', ''), reps)
        for c in el:
            t = _tag(c)
            if t in ('XColumn', 'XAdvancedColumn'):
                if tab.xcol is None or t == 'XColumn':
                    tab.xcol = _readColumn(c)
            elif t == 'RowTitlesColumn':
                tab.rowtitles = _readColumn(c)
            elif t == 'YColumn':
                tab.ycols.append(_readColumn(c))
        tables.append(tab)
    return tables

##############################################################################
# Values

def parseValue(text, excluded, keepexcluded=False):
    """Number from a cell; NaN for blank, text or excluded values."""
    s = text.strip()
    if s.endswith('*'):
        # excluded value in the 'asterisk after number' format
        s = s[:-1].strip()
        excluded = True
    if excluded and not keepexcluded:
        return N.nan
    if not s:
        return N.nan
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(',', '.'))
        except ValueError:
            return N.nan

def subcolArray(cells, nrows, keepexcluded=False):
    vals = [parseValue(t, e, keepexcluded) for t, e in cells]
    vals += [N.nan]*(nrows - len(vals))
    return N.array(vals, dtype=float)

def _mean(arr):
    """Row means ignoring NaN, NaN where a row has no values."""
    with N.errstate(invalid='ignore'):
        n = N.sum(N.isfinite(arr), axis=0)
        s = N.nansum(arr, axis=0)
        return N.where(n > 0, s/N.maximum(n, 1), N.nan), n

def _sd(arr, mean, n):
    with N.errstate(invalid='ignore'):
        dev = N.where(N.isfinite(arr), arr - mean, 0.)
        ss = N.sum(dev**2, axis=0)
        return N.where(n > 1, N.sqrt(ss/N.maximum(n-1, 1)), N.nan)

##############################################################################
# Tables to datasets

REPLICATE_MODES = ('mean and SD', 'mean and SEM', 'each replicate')

class Out:
    """A dataset to make: name, kind and values."""

    def __init__(self, name, kind, data, serr=None, perr=None, nerr=None):
        self.name = name
        self.kind = kind      # 'numeric' or 'text'
        self.data = data
        self.serr = serr
        self.perr = perr
        self.nerr = nerr

def _isText(cells):
    """Is a column mostly text (not numbers)?"""
    vals = [t for t, e in cells if t.strip()]
    if not vals:
        return False
    nnum = 0
    for v in vals:
        try:
            float(v.rstrip('*'))
            nnum += 1
        except ValueError:
            pass
    return nnum < 0.5*len(vals)

def _ycolumn(col, yformat, nrows, mode, keepexcluded):
    """Datasets (list of Out) for one Y column."""
    name = col.title
    subs = [subcolArray(sc, nrows, keepexcluded) for sc in col.subcols]
    if not subs:
        return []
    fmt = (yformat or 'replicates').lower()

    if fmt in ('replicates', ''):
        if len(subs) == 1:
            return [Out(name, 'numeric', subs[0])]
        if mode == 'each replicate':
            return [Out('%s_%i' % (name, i+1), 'numeric', s)
                    for i, s in enumerate(subs)]
        arr = N.vstack(subs)
        mean, n = _mean(arr)
        sd = _sd(arr, mean, n)
        if mode == 'mean and SEM':
            with N.errstate(invalid='ignore'):
                err = sd / N.sqrt(N.maximum(n, 1))
        else:
            err = sd
        return [Out(name, 'numeric', mean, serr=err)]

    mean = subs[0]
    second = subs[1] if len(subs) > 1 else N.full(nrows, N.nan)
    third = subs[2] if len(subs) > 2 else N.full(nrows, N.nan)

    if fmt in ('sd', 'sdn', 'se', 'sen', 'sem', 'semn'):
        return [Out(name, 'numeric', mean, serr=N.abs(second))]
    if fmt in ('cv', 'cvn'):
        return [Out(name, 'numeric', mean,
                    serr=N.abs(mean*second/100.))]
    if fmt == 'low-high':
        # mean, plus error, minus error
        return [Out(name, 'numeric', mean, perr=N.abs(second),
                    nerr=-N.abs(third))]
    if fmt == 'upper-lower-limits':
        return [Out(name, 'numeric', mean, perr=second-mean,
                    nerr=third-mean)]

    # unknown format: keep each subcolumn
    if len(subs) == 1:
        return [Out(name, 'numeric', subs[0])]
    return [Out('%s_%i' % (name, i+1), 'numeric', s)
            for i, s in enumerate(subs)]

def tableDatasets(tab, mode='mean and SD', keepexcluded=False):
    """List of Out for a table (names without a table prefix)."""
    nrows = tab.nrows()
    out = []

    if tab.rowtitles is not None and tab.rowtitles.subcols:
        cells = tab.rowtitles.subcols[0]
        vals = [t for t, e in cells] + ['']*(nrows - len(cells))
        if any(v for v in vals):
            out.append(Out(tab.rowtitles.title or 'Row titles', 'text', vals))

    if tab.xcol is not None and tab.xcol.subcols:
        cells = tab.xcol.subcols[0]
        xname = tab.xcol.title or 'X'
        if _isText(cells):
            vals = [t for t, e in cells] + ['']*(nrows - len(cells))
            out.append(Out(xname, 'text', vals))
        else:
            x = subcolArray(cells, nrows, keepexcluded=True)
            xerr = None
            if len(tab.xcol.subcols) > 1:
                xerr = N.abs(subcolArray(
                    tab.xcol.subcols[1], nrows, keepexcluded=True))
            out.append(Out(xname, 'numeric', x, serr=xerr))

    for i, col in enumerate(tab.ycols):
        if not col.title:
            col.title = labheaders.columnLabel(i)
        if tab.tabletype.lower() == 'oneway':
            # column data: every value is a point; keep them all
            if len(col.subcols) == 1:
                out.append(Out(col.title, 'numeric', subcolArray(
                    col.subcols[0], nrows, keepexcluded)))
            else:
                out += [Out('%s_%i' % (col.title, j+1), 'numeric',
                            subcolArray(sc, nrows, keepexcluded))
                        for j, sc in enumerate(col.subcols)]
            continue
        out += _ycolumn(col, tab.yformat, nrows, mode, keepexcluded)

    return out

def fileDatasets(tables, mode='mean and SD', keepexcluded=False,
                 which=''):
    """List of Out for the chosen tables, with unique names. Tables
    are prefixed 'Table title/' when more than one is imported."""
    if which.strip():
        tables = [t for t in tables if t.title == which.strip()]
    tables = [t for t in tables if t.ycols or t.xcol]
    titles = labheaders.makeUnique(
        [t.title or 'Table%i' % (i+1) for i, t in enumerate(tables)])
    out = []
    for title, tab in zip(titles, tables):
        outs = tableDatasets(tab, mode=mode, keepexcluded=keepexcluded)
        prefix = (title.replace('`', '_') + '/') if len(tables) > 1 else ''
        for o in outs:
            o.name = prefix + o.name.replace('`', '_')
        out += outs
    names = labheaders.makeUnique([o.name for o in out])
    for o, n in zip(out, names):
        o.name = n
    return out

##############################################################################
# The import plugin

class ImportPluginPrism(ImportPlugin):
    """Import data tables from Prism .pzfx files."""

    name = 'Lab Prism pzfx'
    author = 'NCCU Schultz Lab'
    description = (
        'Data tables from GraphPad Prism XML files (.pzfx): X, row '
        'titles, and Y columns with replicates or entered error values '
        'as error bars.')

    promote_tab = 'Lab Prism'
    file_extensions = {'.pzfx'}

    def __init__(self):
        ImportPlugin.__init__(self)
        self.fields = [
            field.FieldText(
                'table', descr='Table title (blank: all tables)',
                default=''),
            field.FieldCombo(
                'replicates', descr='Replicates', default='mean and SD',
                items=REPLICATE_MODES, editable=False),
            field.FieldBool(
                'keep_excluded', descr='Keep excluded values',
                default=False),
        ]

    def _read(self, params):
        f = params.field_results
        tables = readTables(params.filename)
        mode = f.get('replicates', 'mean and SD')
        if mode not in REPLICATE_MODES:
            raise ImportPluginException(
                'Replicates must be one of: %s' % ', '.join(REPLICATE_MODES))
        outs = fileDatasets(
            tables, mode=mode, keepexcluded=f.get('keep_excluded', False),
            which=f.get('table', ''))
        return tables, outs

    def getPreview(self, params):
        tables, outs = self._read(params)
        lines = ['Tables in file:']
        for t in tables:
            lines.append('  %s (%s, %s%s)' % (
                t.title, t.tabletype or 'table',
                t.yformat or 'values',
                (', %i replicates' % t.replicates)
                if t.replicates > 1 else ''))
        lines.append('')
        if not outs:
            lines.append('No datasets to import')
            return '\n'.join(lines), False
        lines.append('Datasets:')
        for o in outs:
            errs = []
            if o.serr is not None:
                errs.append('symmetric errors')
            if o.perr is not None:
                errs.append('+/- errors')
            if o.kind == 'text':
                vals = ', '.join(repr(v) for v in o.data[:4])
            else:
                vals = ', '.join('%.6g' % v for v in o.data[:4])
            if len(o.data) > 4:
                vals += ', ...'
            lines.append('  %s [%s%s]: %s' % (
                o.name, o.kind,
                (' with ' + ' and '.join(errs)) if errs else '', vals))
        return '\n'.join(lines), True

    def doImport(self, params):
        tables, outs = self._read(params)
        if not outs:
            raise ImportPluginException('No data tables found in the file')
        ds = []
        for o in outs:
            if o.kind == 'text':
                ds.append(DatasetText(o.name, data=o.data))
            else:
                ds.append(Dataset1D(
                    o.name, data=o.data, serr=o.serr, perr=o.perr,
                    nerr=o.nerr))
        return ds

importpluginregistry.append(ImportPluginPrism)
