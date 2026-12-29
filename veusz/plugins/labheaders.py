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

"""Shared helpers for tables with several header rows.

Many data files put more than one row above the numbers: a row of
column names, a row of units and a row of comments (for example a
sample label). These helpers turn such header rows into one dataset
name per column. They are pure Python so that any lab importer (CSV,
spreadsheet, ...) can reuse them and they can be tested without Qt.
"""

ROLE_NAMES = 'names'
ROLE_UNITS = 'units'
ROLE_COMMENTS = 'comments'
ROLE_IGNORE = 'ignore'

ROLES = (ROLE_NAMES, ROLE_UNITS, ROLE_COMMENTS, ROLE_IGNORE)

# the usual layout: long name, then units, then comments
DEFAULT_ROLES = (ROLE_NAMES, ROLE_UNITS, ROLE_COMMENTS)

_ROLE_ALIASES = {
    'name': ROLE_NAMES, 'names': ROLE_NAMES, 'longname': ROLE_NAMES,
    'long name': ROLE_NAMES, 'long names': ROLE_NAMES,
    'unit': ROLE_UNITS, 'units': ROLE_UNITS,
    'comment': ROLE_COMMENTS, 'comments': ROLE_COMMENTS,
    'description': ROLE_COMMENTS,
    'ignore': ROLE_IGNORE, 'skip': ROLE_IGNORE, '-': ROLE_IGNORE,
    'none': ROLE_IGNORE,
}

def parseRoles(text):
    """Parse a comma-separated list of header row roles.

    Accepts names, units, comments and ignore (plus a few aliases).
    Raises ValueError for anything else."""
    if isinstance(text, (list, tuple)):
        items = list(text)
    else:
        items = text.split(',')
    roles = []
    for item in items:
        key = item.strip().lower()
        if not key:
            continue
        if key not in _ROLE_ALIASES:
            raise ValueError(
                'Unknown header row role %r (use names, units, comments '
                'or ignore)' % item.strip())
        roles.append(_ROLE_ALIASES[key])
    return roles

def _cell(row, col):
    """Cell text from row, or '' if the row is short or the cell is
    None. Cells may be any value (str, number, datetime): they are
    converted with str()."""
    if col < len(row) and row[col] is not None:
        return str(row[col]).strip()
    return ''

def _joinrow(rows, col):
    """Join cells of several rows with a space, skipping blanks."""
    return ' '.join(t for t in (_cell(r, col) for r in rows) if t)

def makeUnique(names):
    """Make a list of names unique by adding _2, _3, ... to repeats."""
    seen = set(names)
    counts = {}
    out = []
    used = set()
    for name in names:
        if name not in used:
            used.add(name)
            out.append(name)
            continue
        n = counts.get(name, 1)
        while True:
            n += 1
            cand = '%s_%i' % (name, n)
            if cand not in used and cand not in seen:
                break
        counts[name] = n
        used.add(cand)
        out.append(cand)
    return out

def columnLabel(col):
    """Default name of column col (counting from 0): col1, col2, ..."""
    return 'col%i' % (col+1)

def headerColumns(rows, roles, ncols):
    """Split header rows by role.

    rows: list of header rows (each a list of cells; any value, with
      None or whitespace counting as blank)
    roles: role of each row (see parseRoles); rows without a role are
      ignored, and if there are more rows with the names role their
      cells are joined with spaces
    ncols: number of columns

    Returns a list (one per column) of dicts with keys name, units
    and comments (each a possibly empty string).
    """
    byrole = {ROLE_NAMES: [], ROLE_UNITS: [], ROLE_COMMENTS: []}
    for row, role in zip(rows, roles):
        if role in byrole:
            byrole[role].append(row)

    return [
        {
            'name': _joinrow(byrole[ROLE_NAMES], col),
            'units': _joinrow(byrole[ROLE_UNITS], col),
            'comments': _joinrow(byrole[ROLE_COMMENTS], col),
        }
        for col in range(ncols)
    ]

def composeName(name, units='', comments='', col=0,
                unitsinname=True, commentsinname=False, fallback=None):
    """Build a dataset name from the parts of a column header.

    The result looks like 'Absorbance (a.u.)', or with comments
    'Absorbance sample A (a.u.)'. A blank name becomes fallback if
    given, else col1, col2, ... Back ticks (not allowed in dataset
    names) become underscores.
    """
    parts = [name.strip() or fallback or columnLabel(col)]
    if commentsinname and comments.strip():
        parts.append(comments.strip())
    if unitsinname and units.strip():
        parts.append('(%s)' % units.strip())
    return ' '.join(parts).replace('`', '_')

def datasetNames(rows, roles, ncols, unitsinname=True,
                 commentsinname=False, fallback=None):
    """One unique dataset name per column from the header rows.

    fallback: optional function taking the column index (from 0) and
      returning the name to use when a column has no name, such as a
      spreadsheet column letter; the default gives col1, col2, ...

    See headerColumns and composeName for the other arguments."""
    cols = headerColumns(rows, roles, ncols)
    names = [
        composeName(
            c['name'], c['units'], c['comments'], col=i,
            unitsinname=unitsinname, commentsinname=commentsinname,
            fallback=fallback(i) if fallback is not None else None)
        for i, c in enumerate(cols)
    ]
    return makeUnique(names)
