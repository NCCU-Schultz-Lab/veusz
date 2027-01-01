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

"""Lab CSV import: a forgiving reader for delimited text tables.

It aims to open the CSV and text files that software and instruments
write without the user setting anything:

  * encoding: UTF-8 (with or without a byte order mark), UTF-16 and
    UTF-32 with a byte order mark, else Windows-1252
  * delimiter: tab, semicolon, comma, pipe or runs of spaces
  * decimal comma (1,5;2,5) as well as decimal point
  * preamble lines above the table (instrument settings and so on)
  * up to three header rows above the data, by default read as
    long name, units and comments; units go into the dataset name,
    such as 'Absorbance (a.u.)'
  * numeric, date and text columns; missing values (blank, NaN, NA,
    #N/A, --, ...) become NaN
  * error columns: a column headed +-, + or - (as in the standard
    CSV import), or a column named like another plus a suffix such
    as ' SD' or '_err'
  * blank and footer lines after the data

Every guess can be overridden in the import dialog. The parsing code
below is plain Python plus numpy, so it can be tested without Qt.
"""

import codecs
import csv
import math
import os
import re
from collections import Counter

import numpy as N

from .. import utils
from . import field
from . import labheaders
from .datasetplugin import Dataset1D, DatasetText, DatasetDateTime
from .importplugin import (
    ImportPlugin, ImportPluginException, importpluginregistry)

def _(text, disambiguation=None, context='LabCSV'):
    from .. import qtall as qt
    return qt.QCoreApplication.translate(context, text, disambiguation)

##############################################################################
# Decoding

def decodeBytes(raw, encoding='auto'):
    """Decode raw file contents.

    encoding: a Python codec name, or 'auto' to guess.
    Returns (text, name of encoding used)."""

    if encoding and encoding.lower() != 'auto':
        enc = encoding
        if enc.lower().replace('-', '_') in ('utf_8', 'utf8'):
            enc = 'utf-8-sig'
        return raw.decode(enc, errors='replace'), encoding

    # byte order marks (utf-32 first, as its LE mark starts like utf-16's)
    for bom, enc in (
            (codecs.BOM_UTF32_LE, 'utf-32'), (codecs.BOM_UTF32_BE, 'utf-32'),
            (codecs.BOM_UTF8, 'utf-8-sig'),
            (codecs.BOM_UTF16_LE, 'utf-16'), (codecs.BOM_UTF16_BE, 'utf-16')):
        if raw.startswith(bom):
            return raw.decode(enc, errors='replace'), enc

    # utf-16 without a byte order mark: every other byte is zero
    sample = raw[:4096]
    if len(sample) >= 4:
        evenzeros = sample[0::2].count(0)
        oddzeros = sample[1::2].count(0)
        half = len(sample) // 2
        if oddzeros > 0.4*half and evenzeros < 0.1*half:
            return raw.decode('utf-16-le', errors='replace'), 'utf-16-le'
        if evenzeros > 0.4*half and oddzeros < 0.1*half:
            return raw.decode('utf-16-be', errors='replace'), 'utf-16-be'

    try:
        return raw.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        return raw.decode('cp1252', errors='replace'), 'cp1252'

##############################################################################
# Splitting lines into cells

# names shown to the user and the delimiter they stand for
DELIMITERS = {
    'comma': ',',
    'tab': '\t',
    'semicolon': ';',
    'space': ' ',
    'pipe': '|',
}
_DELIMNAMES = {v: k for k, v in DELIMITERS.items()}

# order in which delimiters are tried when guessing
_SNIFFORDER = ('\t', ';', ',', '|', ' ')

_wsre = re.compile(r'"[^"]*"|\S+')

def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in '"\'':
        s = s[1:-1].strip()
    return s

def splitLine(line, delim):
    """Split a line into stripped cells.

    delim ' ' means runs of whitespace. Double quotes protect
    delimiters inside cells."""
    if not line.strip():
        return []
    # a line written as a comment, such as '# time, signal'
    if line.lstrip().startswith('#'):
        line = line.lstrip().lstrip('#')
        if not line.strip():
            return []
    if delim == ' ':
        return [_unquote(c) for c in _wsre.findall(line)]
    try:
        cells = next(csv.reader(
            [line], delimiter=delim, quotechar='"', skipinitialspace=True))
    except (csv.Error, StopIteration):
        cells = line.split(delim)
    return [_unquote(c) for c in cells]

def strippedWidth(cells):
    """Number of cells, ignoring empty cells at the end."""
    n = len(cells)
    while n > 0 and not cells[n-1]:
        n -= 1
    return n

def _bottomLines(lines, maxlines=300):
    """Non-blank lines from the bottom part of the file, where the
    data usually are (not the preamble or header)."""
    nonblank = [l for l in lines if l.strip()]
    if len(nonblank) > 4:
        nonblank = nonblank[len(nonblank)//2:]
    return nonblank[-maxlines:]

def sniffDelimiter(lines):
    """Guess the delimiter of a table from its lines.

    Tries tab, semicolon, comma, pipe and whitespace in turn and takes
    the first that splits most of the data lines into the same number
    (two or more) of cells. Tab and semicolon come before comma so
    that files with a decimal comma work."""
    sample = _bottomLines(lines)
    if not sample:
        return ','

    best, bestscore = None, 0.
    for delim in _SNIFFORDER:
        widths = [strippedWidth(splitLine(l, delim)) for l in sample]
        width, count = Counter(widths).most_common(1)[0]
        frac = count / len(widths)
        if width >= 2 and frac >= 0.75:
            return delim
        score = frac * width if width >= 2 else 0.
        if score > bestscore:
            best, bestscore = delim, score
    return best if best is not None else ','

##############################################################################
# Numbers

# cells meaning "no value", compared in lower case
MISSING = frozenset((
    '', 'nan', '-nan', '+nan', 'na', 'n/a', '#n/a', 'n.a.', 'null',
    'none', '--', '-', '?', '#value!', '#div/0!', '#num!', '#ref!',
    '#name?', '#null!',
))

_commadecre = re.compile(r'^[-+]?\d*,\d+(?:[eE][-+]?\d+)?$')
_dotdecre = re.compile(r'^[-+]?\d*\.\d+(?:[eE][-+]?\d+)?$')

# grouped thousands: 1.234.567,8 (decimal comma) or 1,234,567.8
_thousandsdotre = re.compile(r'^[-+]?\d{1,3}(?:\.\d{3})+(?:,\d*)?$')
_thousandscommare = re.compile(r'^[-+]?\d{1,3}(?:,\d{3})+(?:\.\d*)?$')

def sniffDecimal(lines, delim):
    """Guess the decimal separator ('.' or ',') of a table."""
    if delim == ',':
        return '.'
    ncomma = ndot = 0
    for line in _bottomLines(lines):
        for c in splitLine(line, delim):
            if _commadecre.match(c):
                ncomma += 1
            elif _dotdecre.match(c):
                ndot += 1
    return ',' if ncomma > ndot else '.'

def isMissing(cell):
    return cell.strip().lower() in MISSING

def parseNumber(cell, decimal='.'):
    """Convert a cell to a float.

    Returns NaN for a missing value and None if the cell is not a
    number."""
    s = cell.strip()
    if s.lower() in MISSING:
        return N.nan
    # unicode minus sign
    s = s.replace('\u2212', '-')
    if '_' in s:
        # Python's float() accepts 1_000, which no data file means
        return None
    if decimal == ',':
        if _thousandsdotre.match(s):
            s = s.replace('.', '')
        elif '.' in s:
            return None
        s = s.replace(',', '.')
    elif _thousandscommare.match(s):
        s = s.replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None

def _isNumber(cell, decimal):
    """Is the cell a real number (not text, not a missing value)?"""
    if isMissing(cell):
        return False
    return parseNumber(cell, decimal) is not None

##############################################################################
# Finding the table

class Table:
    """Result of reading a delimited text file."""

    def __init__(self):
        self.encoding = None
        self.delimiter = None
        self.decimal = None
        self.preamble = []      # lines above the header rows
        self.headerrows = []    # list of list of cells
        self.headerstart = 0    # line number of first header row
        self.datastart = 0      # line number of first data row
        self.datarows = []      # list of list of cells
        self.ncols = 0

def _isKeyValue(cells, width):
    """Does a row look like a 'Setting: value' preamble line?"""
    sw = strippedWidth(cells)
    if width < 3 or not 1 <= sw <= 2:
        return False
    return cells[0].endswith(':') or (sw == 1 and ':' in cells[0])

def _longestRun(flags):
    """Start and end (exclusive) of the longest run of True in flags."""
    best = (0, 0)
    start = None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best

def findTable(rows, decimal, nroles=3):
    """Find the header rows and the data in a list of split rows.

    Returns (headerstart, datastart, dataend, width): the header rows
    are rows[headerstart:datastart] and the data rows[datastart:dataend].
    """
    nrows = len(rows)
    widths = [strippedWidth(r) for r in rows]
    isnum = [[_isNumber(c, decimal) for c in r] for r in rows]
    numcount = [sum(n) for n in isnum]

    # table width: most common width of rows containing numbers
    numwidths = [w for w, n in zip(widths, numcount) if n > 0]
    if not numwidths:
        # no numbers at all: first non-blank row is the header
        nonblank = [i for i in range(nrows) if widths[i] > 0]
        if not nonblank:
            return 0, 0, 0, 0
        first = nonblank[0]
        width = max(widths)
        return first, min(first+1, nrows), nrows, width

    width = Counter(numwidths).most_common(1)[0][0]
    minwidth = max(1, math.ceil(width/2))

    def loose(i):
        return numcount[i] > 0 and minwidth <= widths[i] <= width

    # first pass: longest run of rows with numbers, to find the
    # columns that are numeric in the body of the table
    s, e = _longestRun(loose(i) for i in range(nrows))
    # leave out the first row of the run, which may be a header row
    # of numbers (such as temperatures)
    if e - s >= 3:
        s += 1
    numcols = []
    for c in range(width):
        cells = [rows[i][c] for i in range(s, e)
                 if c < len(rows[i]) and not isMissing(rows[i][c])]
        if cells:
            nnum = sum(_isNumber(x, decimal) for x in cells)
            if nnum >= 0.8*len(cells):
                numcols.append(c)

    def strict(i):
        # numeric columns hold numbers or missing values; a row whose
        # numbers are all missing still counts if it has other cells
        if not minwidth <= widths[i] <= width:
            return False
        r = rows[i]
        for c in numcols:
            if c < len(r) and not isMissing(r[c]) and not isnum[i][c]:
                return False
        return numcount[i] > 0 or bool(numcols)

    # second pass: rows whose numeric columns all hold numbers; this
    # keeps out a header row of numbers such as temperatures
    s, e = _longestRun(strict(i) for i in range(nrows))

    # extend the data downwards over odd cells and blank lines, but
    # stop at footer text
    i = e
    while i < nrows:
        if widths[i] == 0:
            i += 1
            continue
        if loose(i) or strict(i):
            i += 1
            e = i
        else:
            break

    # extend the data upwards over a row with an odd cell (such as a
    # stray word among the numbers) when data rows lie directly above
    # it; otherwise the rows above it would be taken as header rows
    while s >= 2 and loose(s-1) and strict(s-2):
        s -= 1
        while s > 0 and strict(s-1):
            s -= 1

    # header rows: directly above the data, no blank line between,
    # not wider than the table, at most one per role
    h = s
    while h > 0 and s - h < nroles:
        r = h - 1
        if widths[r] == 0 or widths[r] > width or _isKeyValue(rows[r], width):
            break
        h = r
    # sparse rows on top are preamble, not column names
    while h < s and widths[h] < minwidth:
        h += 1

    return h, s, e, width

def readTable(text, delimiter='auto', decimal='auto', skiplines=0,
              headerrows='auto', nroles=3):
    """Split text into preamble, header rows and data rows.

    delimiter: 'auto', a name from DELIMITERS or a delimiter character
    decimal: 'auto', '.' or ','
    skiplines: lines to ignore at the top before anything else
    headerrows: 'auto' or the number of header rows (after skiplines);
      with a number, the data are every non-blank line after them
    nroles: most header rows to look for when guessing

    Returns a Table."""

    tab = Table()
    lines = text.splitlines()
    skiplines = max(0, int(skiplines))
    body = lines[skiplines:]

    delim = DELIMITERS.get(delimiter, delimiter)
    if not delim or delim == 'auto':
        delim = sniffDelimiter(body)
    tab.delimiter = delim

    if decimal not in ('.', ','):
        decimal = sniffDecimal(body, delim)
    tab.decimal = decimal

    rows = [splitLine(l, delim) for l in body]

    if headerrows == 'auto':
        h, s, e, width = findTable(rows, decimal, nroles=nroles)
        tab.preamble = lines[:skiplines+h]
        tab.headerrows = rows[h:s]
        tab.datarows = [r for r in rows[s:e] if strippedWidth(r) > 0]
        tab.headerstart = skiplines + h
        tab.datastart = skiplines + s
    else:
        nhead = max(0, int(headerrows))
        nonblank = [i for i, r in enumerate(rows) if strippedWidth(r) > 0]
        head = nonblank[:nhead]
        datai = nonblank[nhead:]
        tab.preamble = lines[:skiplines]
        tab.headerrows = [rows[i] for i in head]
        tab.datarows = [rows[i] for i in datai]
        tab.headerstart = skiplines + (head[0] if head else (
            datai[0] if datai else 0))
        tab.datastart = skiplines + (datai[0] if datai else len(rows))

    tab.ncols = max(
        [strippedWidth(r) for r in tab.datarows + tab.headerrows] + [0])
    return tab

##############################################################################
# Columns to datasets

ERROR_SYMMETRIC = ('+-', '\u00b1', '+/-')
ERROR_PLUS = ('+',)
ERROR_MINUS = ('-',)

class Column:
    """A column of the table with its type and values."""

    def __init__(self, index, name, rawname):
        self.index = index
        self.name = name          # dataset name
        self.rawname = rawname    # name row text only
        self.kind = None          # 'numeric', 'date', 'text' or 'empty'
        self.data = None
        self.serr = self.perr = self.nerr = None
        self.nbad = 0             # non-numeric cells read as NaN
        self.errorfor = None      # Column whose error this column is
        self.errkind = None       # 'serr', 'perr' or 'nerr'

def columnValues(rows, col):
    return [r[col] if col < len(r) else '' for r in rows]

def dateParser(dateformat=''):
    """Return a function converting a cell to a Veusz date value (NaN
    if it is not a date). dateformat is empty for ISO dates, or a
    Veusz date format such as DD/MM/YYYY|hh:mm:ss (see the CSV
    import tab)."""
    dateformat = (dateformat or '').strip()
    if not dateformat:
        return utils.dateStringToDate
    import re
    try:
        rexp = re.compile(utils.dateStrToRegularExpression(dateformat))
    except re.error:
        raise ValueError('Invalid date format "%s"' % dateformat)

    def parse(cell):
        try:
            return utils.dateREMatchToDate(rexp.match(cell))
        except ValueError:
            return N.nan
    return parse

def typeColumn(cells, decimal, dates=True, text=True):
    """Work out the type of a column and convert its cells.

    Returns (kind, values): kind is 'numeric' (numpy array), 'date'
    (numpy array of Veusz date values), 'text' (list of str) or
    'empty'."""
    kind, vals, nbad = typeColumnCount(
        cells, decimal, dates=dates, text=text)
    return kind, vals

def typeColumnCount(cells, decimal, dates=True, text=True, dateformat=''):
    """As typeColumn, but returns (kind, values, nbad), where nbad is
    the number of cells of a numeric column which are not numbers or
    missing values (and so are read as NaN). With a dateformat (see
    dateParser), columns whose cells all match it are dates."""
    present = [c for c in cells if not isMissing(c)]
    if not present:
        return 'empty', N.full(len(cells), N.nan), 0

    if dates and dateformat:
        parse = dateParser(dateformat)
        vals = [N.nan if isMissing(c) else parse(c) for c in cells]
        if all(math.isfinite(v) for c, v in zip(cells, vals)
               if not isMissing(c)):
            return 'date', N.array(vals, dtype=float), 0

    nums = [parseNumber(c, decimal) for c in cells]
    nnum = sum(1 for c, v in zip(cells, nums)
               if v is not None and not isMissing(c))
    if nnum >= 0.8*len(present) or not (dates or text):
        return 'numeric', N.array(
            [N.nan if v is None else v for v in nums], dtype=float), \
            len(present) - nnum

    if dates:
        vals = [N.nan if isMissing(c) else utils.dateStringToDate(c)
                for c in cells]
        if all(math.isfinite(v) for c, v in zip(cells, vals)
               if not isMissing(c)):
            return 'date', N.array(vals, dtype=float), 0

    if text:
        return 'text', list(cells), 0

    return 'numeric', N.array(
        [N.nan if v is None else v for v in nums], dtype=float), \
        len(present) - nnum

def parseSuffixes(text):
    """Split a comma-separated list of error column suffixes."""
    return [x.strip() for x in text.split(',') if x.strip()]

def buildColumns(tab, roles, unitsinname=True, commentsinname=False,
                 dates=True, text=True, errorsuffixes=(), dateformat=''):
    """Turn the table into a list of Column objects (errors attached)."""

    roles = list(roles)
    nh = len(tab.headerrows)
    # header rows beyond the roles given are ignored
    rowroles = (roles + [labheaders.ROLE_IGNORE]*nh)[:nh]

    parts = labheaders.headerColumns(tab.headerrows, rowroles, tab.ncols)
    names = labheaders.makeUnique([
        labheaders.composeName(
            p['name'], p['units'], p['comments'], col=i,
            unitsinname=unitsinname, commentsinname=commentsinname)
        for i, p in enumerate(parts)])

    cols = []
    for i in range(tab.ncols):
        col = Column(i, names[i], parts[i]['name'])
        cells = columnValues(tab.datarows, i)
        col.kind, col.data, col.nbad = typeColumnCount(
            cells, tab.decimal, dates=dates, text=text,
            dateformat=dateformat)
        if col.kind == 'empty' and not parts[i]['name']:
            # trailing delimiter or a blank spacer column
            continue
        if col.kind == 'empty':
            col.kind = 'numeric'
        cols.append(col)

    # error columns headed +-, + or -: belong to the column before
    last = None
    for col in cols:
        rn = col.rawname.strip()
        kind = None
        if rn in ERROR_SYMMETRIC:
            kind = 'serr'
        elif rn in ERROR_PLUS:
            kind = 'perr'
        elif rn in ERROR_MINUS:
            kind = 'nerr'
        if kind and last is not None and col.kind == 'numeric':
            col.errorfor, col.errkind = last, kind
        elif col.kind == 'numeric':
            last = col
        else:
            last = None

    # error columns named like another column plus a suffix
    bynames = {}
    for col in cols:
        if col.errorfor is None and col.rawname:
            bynames.setdefault(col.rawname.strip(), col)
    for col in cols:
        if col.errorfor is not None or col.kind != 'numeric':
            continue
        for suffix in errorsuffixes:
            rn = col.rawname.strip()
            if rn.endswith(suffix) and len(rn) > len(suffix):
                base = rn[:-len(suffix)].strip()
                target = bynames.get(base)
                if (target is not None and target is not col and
                        target.kind == 'numeric' and
                        target.errorfor is None):
                    col.errorfor, col.errkind = target, 'serr'
                    break

    for col in cols:
        if col.errorfor is not None:
            vals = col.data
            if col.errkind == 'nerr':
                vals = -N.abs(vals)
            elif col.errkind in ('serr', 'perr'):
                vals = N.abs(vals)
            setattr(col.errorfor, col.errkind, vals)

    return cols

def columnsToDatasets(cols):
    """Make plugin datasets from columns (error columns are merged)."""
    out = []
    for col in cols:
        if col.errorfor is not None:
            continue
        if col.kind == 'numeric':
            out.append(Dataset1D(
                col.name, data=col.data, serr=col.serr,
                perr=col.perr, nerr=col.nerr))
        elif col.kind == 'date':
            out.append(DatasetDateTime(col.name, data=col.data))
        else:
            out.append(DatasetText(col.name, data=col.data))
    return out

##############################################################################
# The import plugin

# the last file read, so that refreshing the preview with the same
# settings does not read and parse the whole file again
_lastread = [None, None]

def readFile(filename, encoding='auto', **args):
    """Read a file into a Table. Extra arguments go to readTable.

    The last table read is reused if the file and the arguments have
    not changed."""
    try:
        st = os.stat(filename)
        key = (os.path.abspath(filename), st.st_mtime_ns, st.st_size,
               encoding, tuple(sorted(args.items())))
    except OSError:
        key = None
    if key is not None and _lastread[0] == key:
        return _lastread[1]
    with open(filename, 'rb') as f:
        raw = f.read()
    text, enc = decodeBytes(raw, encoding)
    tab = readTable(text, **args)
    tab.encoding = enc
    _lastread[:] = [key, tab]
    return tab

def _fmtvals(col, n=4):
    if col.kind == 'numeric':
        vals = ['%.6g' % v for v in col.data[:n]]
    elif col.kind == 'date':
        vals = [utils.dateFloatToString(v) for v in col.data[:n]]
    else:
        vals = [repr(v) for v in col.data[:n]]
    if len(col.data) > n:
        vals.append('...')
    return ', '.join(vals)

def _encodingSetting(encoding):
    """Encoding to read with, from the dialog's character encoding.

    The dialog's default (UTF-8) means guess: the guess reads UTF-8
    first anyway, and also handles byte order marks, UTF-16 and
    Windows-1252 files. Any other choice is used as given."""
    if not encoding:
        return 'auto'
    key = encoding.lower().replace('-', '_')
    if key in ('utf_8', 'utf8', 'auto'):
        return 'auto'
    return encoding

def _delimiterSetting(text):
    """Delimiter from the dialog: a name, 'auto' or a character."""
    key = (text or '').strip().lower()
    if not key or key == 'auto':
        return 'auto'
    if key in DELIMITERS:
        return key
    if key in ('\\t', 'tabs'):
        return 'tab'
    return text.strip()[0]

class ImportPluginLabCSV(ImportPlugin):
    """Forgiving import of CSV and other delimited text tables, with
    optional name, units and comment header rows."""

    name = 'Lab CSV'
    author = 'NCCU Schultz Lab'
    description = _(
        'CSV and other text tables. Guesses the delimiter, decimal comma, '
        'encoding, preamble lines and header rows (names, units, comments).')

    promote_tab = 'Lab CSV'
    file_extensions = {'.csv', '.tsv'}

    def __init__(self):
        ImportPlugin.__init__(self)
        self.fields = [
            field.FieldCombo(
                'delimiter', descr=_('Delimiter'), default='auto',
                items=('auto', 'comma', 'tab', 'semicolon', 'space', 'pipe'),
                editable=True),
            field.FieldCombo(
                'decimal', descr=_('Decimal separator'), default='auto',
                items=('auto', '.', ','), editable=False),
            field.FieldInt(
                'skip_lines', descr=_('Skip lines at top'), default=0,
                minval=0),
            field.FieldCombo(
                'header_rows', descr=_('Header rows'), default='auto',
                items=('auto', '0', '1', '2', '3', '4', '5'),
                editable=False),
            field.FieldText(
                'header_roles', descr=_('Header row roles'),
                default='names, units, comments'),
            field.FieldBool(
                'units_in_name', descr=_('Put units in dataset names'),
                default=True),
            field.FieldBool(
                'comments_in_name', descr=_('Put comments in dataset names'),
                default=False),
            field.FieldText(
                'error_suffixes', descr=_('Error column suffixes'),
                default=''),
            field.FieldBool(
                'detect_dates', descr=_('Read date columns as dates'),
                default=True),
            field.FieldText(
                'date_format',
                descr=_('Date format (blank for ISO, e.g. DD/MM/YYYY|hh:mm)'),
                default=''),
            field.FieldBool(
                'import_text', descr=_('Import text columns'),
                default=True),
        ]

    def _read(self, params):
        f = params.field_results
        try:
            roles = labheaders.parseRoles(
                f.get('header_roles', 'names, units, comments'))
        except ValueError as e:
            raise ImportPluginException(str(e))
        header = str(f.get('header_rows', 'auto')).strip().lower()
        if header != 'auto':
            try:
                header = int(header)
            except ValueError:
                raise ImportPluginException(
                    _('Header rows must be auto or a number'))
        try:
            tab = readFile(
                params.filename,
                encoding=_encodingSetting(params.encoding),
                delimiter=_delimiterSetting(f.get('delimiter', 'auto')),
                decimal=f.get('decimal', 'auto'),
                skiplines=f.get('skip_lines', 0),
                headerrows=header,
                nroles=max(1, len(roles)))
        except (LookupError, UnicodeError) as e:
            raise ImportPluginException(
                _('Could not read the file with this encoding: %s') % e)
        try:
            cols = buildColumns(
                tab, roles,
                unitsinname=f.get('units_in_name', True),
                commentsinname=f.get('comments_in_name', False),
                dates=f.get('detect_dates', True),
                text=f.get('import_text', True),
                errorsuffixes=parseSuffixes(f.get('error_suffixes', '')),
                dateformat=f.get('date_format', ''))
        except ValueError as e:
            raise ImportPluginException(str(e))
        return tab, roles, cols

    def getPreview(self, params):
        tab, roles, cols = self._read(params)
        if not cols:
            return _('No columns found'), False

        out = [_('Datasets:')]
        for col in cols:
            if col.errorfor is not None:
                continue
            errcols = [c.name for c in cols if c.errorfor is col]
            errtxt = (_(' with errors from %s') % ', '.join(errcols)
                      if errcols else '')
            out.append('  %s [%s%s]: %s' % (
                col.name, col.kind, errtxt, _fmtvals(col)))
            for c in [col] + [c for c in cols if c.errorfor is col]:
                if c.nbad:
                    out.append(
                        _('    warning: %i cell(s) of %s are not numbers '
                          'and will be blank (NaN)') % (c.nbad, c.name))

        delimname = _DELIMNAMES.get(tab.delimiter, repr(tab.delimiter))
        out += [
            '',
            _('Read as: %s, %s delimited, decimal %s') % (
                tab.encoding, delimname,
                _('comma') if tab.decimal == ',' else _('point')),
            _('Preamble: %i line(s) skipped') % len(tab.preamble),
        ]
        nh = len(tab.headerrows)
        rowroles = (roles + [labheaders.ROLE_IGNORE]*nh)[:nh]
        if nh:
            out.append(_('Header rows (from line %i):') % (tab.headerstart+1))
            for role, row in zip(rowroles, tab.headerrows):
                out.append('  %-9s %s' % (
                    role + ':', ' | '.join(row[:8]) +
                    (' | ...' if len(row) > 8 else '')))
        else:
            out.append(_('Header rows: none'))
        out.append(_('Data: %i row(s) from line %i') % (
            len(tab.datarows), tab.datastart+1))
        return '\n'.join(out), True

    def doImport(self, params):
        tab, roles, cols = self._read(params)
        if not cols:
            raise ImportPluginException(_('No columns found in the file'))
        # cells which were not numbers, counted against the dataset
        # they end up in (an error column counts for its data column)
        self.importinvalids = {}
        for c in cols:
            if c.nbad:
                name = c.name if c.errorfor is None else c.errorfor.name
                self.importinvalids[name] = (
                    self.importinvalids.get(name, 0) + c.nbad)
        return columnsToDatasets(cols)

importpluginregistry.append(ImportPluginLabCSV)
