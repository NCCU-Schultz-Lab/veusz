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

"""JCAMP-DX import (.jdx, .dx, .jcm).

JCAMP-DX is the open text format for IR, Raman, UV-Vis, NMR and mass
spectra. This reader handles:

  * ##XYDATA=(X++(Y..Y)) in plain (AFFN) form and in the compressed
    ASDF forms (PAC, SQZ, DIF and DUP), with the Y check value at the
    start of DIF lines
  * ##XYDATA=(XY..XY), ##XYPOINTS=(XY..XY) and ##PEAK TABLE=(XY..XY)
    or (XYW..XYW)
  * ##NTUPLES with ##PAGE and ##DATA TABLE (NMR real and imaginary
    pages, series of mass spectra)
  * files with several blocks (##BLOCKS=), and link blocks
  * ##XFACTOR, ##YFACTOR, ##FIRSTX, ##LASTX and ##NPOINTS, with NMR
    shifts converted from Hz to ppm with ##.OBSERVE FREQUENCY (option)

The parsing code is plain Python plus numpy and can be tested without
Qt.
"""

import re

import numpy as N

from . import field
from . import labheaders
from .datasetplugin import Dataset1D, DatasetText
from .importplugin import (
    ImportPlugin, ImportPluginException, importpluginregistry)

##############################################################################
# Labelled data records

def normLabel(label):
    """Normalise a label: upper case, no spaces, -, / or _ (as the
    standard says these are ignored when comparing labels)."""
    return re.sub(r'[\s\-/_]', '', label).upper()

def _stripComment(line):
    i = line.find('$$')
    return line if i < 0 else line[:i]

class Block:
    """One ##TITLE= ... ##END= block of a JCAMP-DX file."""

    def __init__(self, title, parent=None):
        self.title = title
        self.parent = parent
        self.ldrs = {}        # normalised label -> value (first one)
        self.records = []     # (normalised label, value) in order
        self.children = []

    def get(self, label, default=None):
        """Value of a label, looking in the parent block too."""
        b = self
        while b is not None:
            if label in b.ldrs:
                return b.ldrs[label]
            b = b.parent
        return default

    def getFloat(self, label, default=None):
        val = self.get(label)
        if val is None:
            return default
        return firstFloat(val, default)

def firstFloat(text, default=None):
    m = _affnre.search(text)
    if m is None:
        return default
    try:
        return float(m.group(0))
    except ValueError:
        return default

def readRecords(text):
    """Split text into a list of (label, normalised label, value).

    Values continue over the lines that follow until the next label.
    Comments ($$ to the end of line) are dropped."""
    out = []
    label = None
    value = []
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith('##'):
            if label is not None:
                out.append((label, normLabel(label), '\n'.join(value)))
            body = stripped[2:]
            if '=' in body:
                label, v = body.split('=', 1)
            else:
                label, v = body, ''
            value = [_stripComment(v).strip()]
        elif label is not None:
            value.append(_stripComment(line).rstrip())
    if label is not None:
        out.append((label, normLabel(label), '\n'.join(value)))
    return out

def readBlocks(text):
    """Read the blocks of a file. Returns a list of all blocks, in
    file order (link blocks included)."""
    blocks = []
    stack = []
    for label, norm, value in readRecords(text):
        if norm == 'TITLE':
            parent = stack[-1] if stack else None
            b = Block(value.strip(), parent=parent)
            if parent is not None:
                parent.children.append(b)
            stack.append(b)
            blocks.append(b)
            continue
        if not stack:
            # data before any title: make an untitled block
            b = Block('')
            stack.append(b)
            blocks.append(b)
        cur = stack[-1]
        if norm == 'END':
            stack.pop()
            continue
        cur.ldrs.setdefault(norm, value)
        cur.records.append((norm, value))
    return blocks

##############################################################################
# Numbers: AFFN and ASDF

_affnre = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')

# characters that only appear in compressed (ASDF) data; E and e are
# left out as they also appear in exponents, and ? as it marks a
# missing value in plain data too
_asdfchars = re.compile(r'[@A-DF-Za-df-z%]')

SQZ = {'@': 0, 'A': 1, 'B': 2, 'C': 3, 'D': 4, 'E': 5, 'F': 6, 'G': 7,
       'H': 8, 'I': 9, 'a': -1, 'b': -2, 'c': -3, 'd': -4, 'e': -5,
       'f': -6, 'g': -7, 'h': -8, 'i': -9}
DIF = {'%': 0, 'J': 1, 'K': 2, 'L': 3, 'M': 4, 'N': 5, 'O': 6, 'P': 7,
       'Q': 8, 'R': 9, 'j': -1, 'k': -2, 'l': -3, 'm': -4, 'n': -5,
       'o': -6, 'p': -7, 'q': -8, 'r': -9}
DUP = {'S': 1, 'T': 2, 'U': 3, 'V': 4, 'W': 5, 'X': 6, 'Y': 7, 'Z': 8,
       's': 9}

def isCompressed(lines):
    """Do any of these data lines use ASDF compression?"""
    return any(_asdfchars.search(l) for l in lines)

def decodeAFFN(line):
    """Numbers of a plain line. ? means a missing value."""
    out = []
    for tok in re.findall(r'\?|' + _affnre.pattern, line):
        out.append(N.nan if tok == '?' else float(tok))
    return out

def decodeASDF(line):
    """Decode a compressed line.

    Returns (values, lastdif): lastdif is True if the line ended with
    a difference (DIF) value, so that the next line starts with a Y
    check value."""
    vals = []
    # tokens: (kind, text) with kind 'abs', 'dif' or 'dup'
    toks = []
    kind = None
    cur = ''

    def push():
        if kind is not None and cur not in ('', '+', '-'):
            toks.append((kind, cur))

    for c in line:
        if c.isdigit() or c == '.':
            if kind is None:
                kind, cur = 'abs', ''
            cur += c
        elif c in SQZ:
            push()
            kind, cur = 'abs', str(SQZ[c]) if SQZ[c] >= 0 else '-%i' % (
                -SQZ[c])
        elif c in DIF:
            push()
            kind, cur = 'dif', str(DIF[c]) if DIF[c] >= 0 else '-%i' % (
                -DIF[c])
        elif c in DUP:
            push()
            kind, cur = 'dup', str(DUP[c])
        elif c in '+-':
            push()
            kind, cur = 'abs', c
        elif c == '?':
            push()
            toks.append(('abs', 'nan'))
            kind, cur = None, ''
        else:
            # separator (space, comma, ...) or anything unknown
            push()
            kind, cur = None, ''
    push()

    lastkind = None
    lastdiff = 0.
    for kind, text in toks:
        if kind == 'abs':
            vals.append(float(text))
            lastkind = 'abs'
        elif kind == 'dif':
            d = float(text)
            prev = vals[-1] if vals else 0.
            vals.append(prev + d)
            lastkind, lastdiff = 'dif', d
        else:
            # repeat the last value (or difference) count-1 more times
            count = int(text)
            for i in range(count-1):
                if lastkind == 'dif':
                    vals.append(vals[-1] + lastdiff)
                elif vals:
                    vals.append(vals[-1])
    return vals, lastkind == 'dif'

def decodeXppYY(text):
    """Decode (X++(Y..Y)) data lines.

    Returns a list of (x, [y, ...]) per line, in file units (before
    factors), with Y check values removed."""
    lines = [l for l in text.splitlines() if l.strip()]
    compressed = isCompressed(lines)
    out = []
    prevdif = False
    for line in lines:
        if compressed:
            vals, lastdif = decodeASDF(line)
        else:
            vals, lastdif = decodeAFFN(line), False
        if not vals:
            continue
        x, ys = vals[0], vals[1:]
        if prevdif and out and ys and out[-1][1]:
            last = out[-1][1][-1]
            if abs(ys[0] - last) <= 1e-6*max(1., abs(last)):
                ys = ys[1:]
        out.append((x, ys))
        prevdif = lastdif
    return out

def decodeGroups(text, n):
    """Decode (XY..XY) style data into n columns (numbers only)."""
    groups = _peakGroups(text)
    if groups and any(len(g) > 1 for g in groups):
        return _groupColumns(groups, n)
    vals = []
    for line in text.splitlines():
        if line.strip():
            vals += decodeAFFN(line)
    m = len(vals) // n
    arr = N.array(vals[:m*n], dtype=float).reshape(m, n)
    return [arr[:, i] for i in range(n)]

def _peakGroups(text):
    """Split (XY..XY) data into groups of fields. Groups are separated
    by semicolons or white space, fields within a group by commas."""
    text = re.sub(r'\s*,\s*', ',', text.replace(';', ' '))
    return [g.split(',') for g in text.split()]

def _groupColumns(groups, n):
    """Columns from groups of fields. The first two fields are numbers;
    a third is a number for widths (XYW) or text (the multiplicity,
    such as S, D, T, Q, for XYM). Groups that do not start with two
    numbers are skipped."""
    cols = [[] for i in range(n)]
    split = []
    for g in groups:
        # several groups joined by commas only
        if len(g) > n:
            split += [g[i:i+n] for i in range(0, len(g), n)]
        else:
            split.append(g)
    for g in split:
        try:
            x, y = float(g[0]), float(g[1])
        except (ValueError, IndexError):
            continue
        cols[0].append(x)
        cols[1].append(y)
        if n > 2:
            third = g[2].strip() if len(g) > 2 else ''
            cols[2].append(third)
    out = [N.array(cols[0], dtype=float), N.array(cols[1], dtype=float)]
    if n > 2:
        try:
            out.append(N.array(
                [float(v) if v else N.nan for v in cols[2]], dtype=float))
        except ValueError:
            # text, such as multiplicities
            out.append(cols[2])
    return out

##############################################################################
# Spectra

class Spectrum:
    """One set of data from a block: x, y and optionally w (peak
    width), with units and a short label."""

    def __init__(self, label, x, y, xunits='', yunits='', w=None,
                 kind='xydata', m=None):
        self.label = label
        self.x = x
        self.y = y
        self.w = w
        self.m = m   # list of peak multiplicities (text), or None
        self.xunits = xunits
        self.yunits = yunits
        self.kind = kind

def _form(value):
    """The variable list of a data record, such as 'X++(Y..Y)' or
    'XY..XY', from its value (first line)."""
    first = value.split('\n', 1)[0]
    m = re.search(r'\(([^)]*\)?[^)]*)\)', first.replace(' ', ''))
    return m.group(1).upper() if m else ''

def _dataLines(value):
    """Data lines of a record (the lines after the form)."""
    parts = value.split('\n', 1)
    return parts[1] if len(parts) > 1 else ''

def _xppyy(text, firstx, lastx, npoints, xfactor, yfactor):
    """X and Y arrays from (X++(Y..Y)) text."""
    lines = decodeXppYY(text)
    ys = [y for x, yy in lines for y in yy]
    ny = len(ys)
    y = N.array(ys, dtype=float) * yfactor
    if ny == 0:
        return N.array([]), y

    if npoints and ny > npoints:
        # some writers end with an extra line holding only a check
        # point; keep the number of points the header gives
        y = y[:npoints]
        lines = _truncateLines(lines, npoints)
        ny = npoints

    if (npoints and ny == npoints and firstx is not None and
            lastx is not None):
        return N.linspace(firstx, lastx, ny), y

    # work out spacing from the X of each line
    if npoints and npoints > 1 and firstx is not None and lastx is not None:
        dx = (lastx - firstx) / (npoints - 1)
    elif len(lines) > 1 and lines[0][1]:
        dx = (lines[1][0] - lines[0][0]) * xfactor / len(lines[0][1])
    else:
        dx = 1.
    xs = []
    for x0, yy in lines:
        xs += [x0*xfactor + i*dx for i in range(len(yy))]
    return N.array(xs, dtype=float), y

def _truncateLines(lines, n):
    """Keep the first n Y values of (x, ys) lines."""
    out = []
    for x, ys in lines:
        if n <= 0:
            break
        out.append((x, ys[:n]))
        n -= len(ys)
    return out

def blockSpectra(block, ppm=True):
    """List the Spectrum objects in a block."""
    out = []
    xfactor = block.getFloat('XFACTOR', 1.) or 1.
    yfactor = block.getFloat('YFACTOR', 1.) or 1.
    firstx = block.getFloat('FIRSTX')
    lastx = block.getFloat('LASTX')
    npoints = block.getFloat('NPOINTS')
    npoints = int(npoints) if npoints else None
    xunits = (block.get('XUNITS') or '').strip()
    yunits = (block.get('YUNITS') or '').strip()

    for norm, value in block.records:
        if norm in ('XYDATA', 'XYPOINTS', 'PEAKTABLE'):
            form = _form(value)
            text = _dataLines(value)
            kind = {'XYDATA': 'xydata', 'XYPOINTS': 'xypoints',
                    'PEAKTABLE': 'peaks'}[norm]
            if '++' in form:
                x, y = _xppyy(text, firstx, lastx, npoints, xfactor, yfactor)
                out.append(Spectrum('', x, y, xunits, yunits, kind=kind))
            else:
                n = 3 if form.startswith('XYW') or form.startswith('XYM') \
                    else 2
                cols = decodeGroups(text, n)
                w = m = None
                if n == 3 and isinstance(cols[2], list):
                    m = cols[2]
                elif n == 3 and form.startswith('XYW'):
                    w = cols[2]
                elif n == 3:
                    m = ['%g' % v for v in cols[2]]
                out.append(Spectrum(
                    '', cols[0]*xfactor, cols[1]*yfactor, xunits, yunits,
                    w=w, kind=kind, m=m))

    if 'NTUPLES' in block.ldrs:
        out += _ntupleSpectra(block)

    if ppm:
        freq = block.getFloat('.OBSERVEFREQUENCY')
        if freq:
            for s in out:
                if s.xunits.strip().upper() == 'HZ':
                    s.x = s.x / freq
                    if s.w is not None:
                        s.w = s.w / freq
                    s.xunits = 'ppm'
    return out

def _split(value):
    return [v.strip() for v in value.split('\n', 1)[0].split(',')]

def _ntupleSpectra(block):
    """Spectra from the pages of an NTUPLES record."""
    recs = block.records
    try:
        start = [r[0] for r in recs].index('NTUPLES')
    except ValueError:
        return []

    vars_ = {}
    for norm, value in recs[start:]:
        if norm in ('VARNAME', 'SYMBOL', 'UNITS', 'FIRST', 'LAST',
                    'VARDIM', 'FACTOR', 'VARFORM'):
            vars_.setdefault(norm, _split(value))
        if norm == 'PAGE':
            break
    symbols = [s.upper() for s in vars_.get('SYMBOL', [])]

    def var(sym, key, default=None, num=False):
        try:
            v = vars_.get(key, [])[symbols.index(sym)]
        except (ValueError, IndexError):
            return default
        if num:
            return firstFloat(v, default) if v else default
        return v or default

    spectra = []
    pages = []
    page = None
    pagerecs = {}
    for norm, value in recs[start+1:]:
        if norm == 'ENDNTUPLES':
            break
        if norm == 'PAGE':
            page = value.strip()
            pagerecs = {}
            continue
        if norm != 'DATATABLE':
            pagerecs[norm] = value
            continue

        form = _form(value)
        text = _dataLines(value)
        syms = re.findall(r'[A-Z]', form.split('..')[0])
        if not syms:
            continue
        xs = syms[0]
        ys = syms[1] if len(syms) > 1 else 'Y'
        xfactor = var(xs, 'FACTOR', 1., num=True) or 1.
        yfactor = var(ys, 'FACTOR', 1., num=True) or 1.
        xunits = var(xs, 'UNITS', '')
        yunits = var(ys, 'UNITS', '')
        if '++' in form:
            npoints = pagerecs.get('NPOINTS')
            npoints = int(firstFloat(npoints)) if npoints else \
                (int(var(xs, 'VARDIM', 0, num=True) or 0) or None)
            firstx = firstFloat(pagerecs['FIRSTX']) if 'FIRSTX' in \
                pagerecs else var(xs, 'FIRST', None, num=True)
            lastx = firstFloat(pagerecs['LASTX']) if 'LASTX' in \
                pagerecs else var(xs, 'LAST', None, num=True)
            x, y = _xppyy(text, firstx, lastx, npoints, xfactor, yfactor)
        else:
            cols = decodeGroups(text, 2)
            x, y = cols[0]*xfactor, cols[1]*yfactor

        yname = var(ys, 'VARNAME', ys)
        pages.append(page or '')
        spectra.append(Spectrum(
            _pageLabel(page, yname), x, y, xunits, yunits,
            kind='peaks' if 'PEAK' in value.split('\n')[0].upper()
            else 'xydata'))

    # if page labels repeat (such as one per retention time with the
    # same variable), use the page value instead
    labels = [s.label for s in spectra]
    if len(set(labels)) < len(labels):
        for i, (s, p) in enumerate(zip(spectra, pages)):
            s.label = re.sub(r'[^\w.]+', '', p) or 'page%i' % (i+1)
    return spectra

def _pageLabel(page, yname):
    """Short label for an NTUPLES page: the dependent variable name,
    such as 'real' from 'SPECTRUM/REAL'."""
    name = (yname or '').split('/')[-1].strip().lower()
    return re.sub(r'\s+', '_', name) or (page or '')

##############################################################################
# Files to datasets

def decodeText(raw):
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('cp1252', errors='replace')

def readSpectra(text, ppm=True):
    """All spectra in a file: list of (block, [Spectrum, ...]) for the
    blocks holding data."""
    out = []
    for b in readBlocks(text):
        specs = blockSpectra(b, ppm=ppm)
        if specs:
            out.append((b, specs))
    return out

def _cleanName(text):
    return re.sub(r'\s+', ' ', text.replace('`', '_')).strip()

def spectraDatasets(found, basename='', unitsinname=True):
    """Make (name, x, y, w, xunits, yunits, kind) records from what
    readSpectra found, with unique names."""
    titles = [_cleanName(b.title) for b, specs in found]
    if basename:
        if len(found) == 1:
            bases = [basename]
        else:
            bases = ['%s_%i' % (basename, i+1) for i in range(len(found))]
    else:
        bases = [t or 'block%i' % (i+1) for i, t in enumerate(titles)]
    bases = labheaders.makeUnique(bases)

    def withunits(name, units):
        if unitsinname and units:
            return '%s (%s)' % (name, units)
        return name

    recs = []
    for base, (b, specs) in zip(bases, found):
        for s in specs:
            stem = base
            if s.kind == 'peaks' and len(specs) > 1:
                stem += '_peaks'
            if s.label and len(specs) > 1:
                stem += '_' + s.label
            recs.append([stem, s])

    stems = labheaders.makeUnique([r[0] for r in recs])
    out = []
    for stem, (old, s) in zip(stems, recs):
        out.append({
            'x': withunits(stem + '_x', s.xunits), 'xdata': s.x,
            'y': withunits(stem + '_y', s.yunits), 'ydata': s.y,
            'w': (withunits(stem + '_w', s.xunits)
                  if s.w is not None else None),
            'wdata': s.w,
            'm': stem + '_m' if s.m is not None else None,
            'mdata': s.m,
            'spectrum': s,
        })
    return out

def readFile(filename, ppm=True):
    with open(filename, 'rb') as f:
        raw = f.read()
    return readSpectra(decodeText(raw), ppm=ppm)

class ImportPluginJCAMP(ImportPlugin):
    """Import JCAMP-DX spectra."""

    name = 'Lab JCAMP-DX'
    author = 'NCCU Schultz Lab'
    description = (
        'JCAMP-DX spectra (IR, Raman, UV-Vis, NMR, MS): plain and '
        'compressed data, peak tables, NTUPLES pages and multi-block '
        'files. Makes an x and a y dataset per spectrum.')

    promote_tab = 'Lab JCAMP-DX'
    file_extensions = {'.jdx', '.dx', '.jcm', '.jcamp'}

    def __init__(self):
        ImportPlugin.__init__(self)
        self.fields = [
            field.FieldText(
                'name', descr='Dataset name (blank: block title)',
                default=''),
            field.FieldBool(
                'units_in_name', descr='Put units in dataset names',
                default=True),
            field.FieldBool(
                'nmr_ppm', descr='NMR shifts in ppm (not Hz)',
                default=True),
            field.FieldBool(
                'peaks', descr='Import peak tables', default=True),
        ]

    def _read(self, params):
        f = params.field_results
        try:
            found = readFile(params.filename, ppm=f.get('nmr_ppm', True))
        except (ValueError, IndexError) as e:
            raise ImportPluginException(
                'Could not read the JCAMP-DX data: %s' % e)
        if not f.get('peaks', True):
            found = [(b, [s for s in specs if s.kind != 'peaks'])
                     for b, specs in found]
            found = [(b, specs) for b, specs in found if specs]
        return spectraDatasets(
            found, basename=_cleanName(f.get('name', '')),
            unitsinname=f.get('units_in_name', True)), found

    def getPreview(self, params):
        recs, found = self._read(params)
        if not recs:
            return 'No spectra found', False
        out = ['%i %s in %i block%s:' % (
            len(recs), 'spectrum' if len(recs) == 1 else 'spectra',
            len(found), '' if len(found) == 1 else 's'), '']
        for r in recs:
            s = r['spectrum']
            x = s.x[N.isfinite(s.x)]
            rng = ('%.6g to %.6g' % (x[0], x[-1])) if len(x) else 'empty'
            out.append('%s, %s: %i points, x %s' % (
                r['x'], r['y'], len(s.y), rng))
            if r['w']:
                out.append('  widths: %s' % r['w'])
            if r['m']:
                out.append('  multiplicities: %s' % r['m'])
        out.append('')
        for b, specs in found:
            dtype = (b.get('DATATYPE') or '').strip()
            out.append('Block %r%s' % (
                b.title, (': ' + dtype) if dtype else ''))
        return '\n'.join(out), True

    def doImport(self, params):
        recs, found = self._read(params)
        if not recs:
            raise ImportPluginException('No spectra found in the file')
        out = []
        for r in recs:
            out.append(Dataset1D(r['x'], data=r['xdata']))
            out.append(Dataset1D(r['y'], data=r['ydata']))
            if r['w'] is not None:
                out.append(Dataset1D(r['w'], data=r['wdata']))
            if r['m'] is not None:
                out.append(DatasetText(r['m'], r['mdata']))
        return out

importpluginregistry.append(ImportPluginJCAMP)
