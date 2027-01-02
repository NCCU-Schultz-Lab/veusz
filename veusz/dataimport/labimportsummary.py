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

"""Lab addition: a short summary of what an import read.

It says how many rows each dataset has, how many of its cells were
empty and how many could not be read (and were set to NaN), and
repeats the importer's warnings, so that a problem in the file is
seen at once instead of later on the plot.
"""

import numpy as N

from .. import qtall as qt

def _(text, disambiguation=None, context="ImportDialog"):
    return qt.QCoreApplication.translate(context, text, disambiguation)

def datasetCounts(ds):
    """Return (rows, missing) for a dataset, or None if it is not a
    one-dimensional dataset. missing counts NaN values, or empty
    strings in a text dataset."""
    if ds is None or getattr(ds, 'dimensions', 1) != 1:
        return None
    if ds.datatype == 'text':
        data = list(ds.data)
        return len(data), sum(1 for v in data if v == '')
    try:
        data = N.asarray(ds.data, dtype=float)
    except (TypeError, ValueError):
        return None
    return len(data), int(N.count_nonzero(N.isnan(data)))

def _nameCounts(counts):
    """Format {name: count} as 'a (2), b (1)'."""
    return ', '.join(
        '%s (%i)' % (n, c) for n, c in sorted(counts.items()) if c)

def summaryLines(doc, names, invalids=None, warnings=()):
    """Return lines summarising the import of datasets names.

    invalids is {dataset name: number of unreadable cells}, which are
    included in the NaN counts of the dataset, and warnings a list of
    messages from the importer.
    """
    invalids = dict(invalids or {})
    rows = []
    empty = {}
    bad = {}
    for name in names:
        counts = datasetCounts(doc.data.get(name))
        if counts is None:
            continue
        nrows, missing = counts
        rows.append(nrows)
        nbad = min(invalids.get(name, 0), missing)
        if nbad:
            bad[name] = nbad
        if missing - nbad:
            empty[name] = missing - nbad

    lines = []
    if rows:
        lo, hi = min(rows), max(rows)
        rowtext = (_('%i rows') % hi if lo == hi else
                   _('%i to %i rows') % (lo, hi))
        lines.append(_('Summary: %i datasets, %s') % (len(rows), rowtext))
        if empty:
            lines.append(_('Empty cells: %i, in %s') % (
                sum(empty.values()), _nameCounts(empty)))
        else:
            lines.append(_('Empty cells: none'))
        if bad:
            lines.append(
                _('Unreadable cells (not numbers, imported as NaN): '
                  '%i, in %s') % (sum(bad.values()), _nameCounts(bad)))
        else:
            lines.append(_('Unreadable cells: none'))
    warnings = list(warnings)
    if warnings:
        lines.append(_('Warnings:'))
        lines += ['  ' + w for w in warnings]
    return lines

def operationSummaryLines(doc, op):
    """Summary lines for an import operation which has been applied."""
    return summaryLines(
        doc, getattr(op, 'outnames', []),
        invalids=getattr(op, 'outinvalids', None),
        warnings=getattr(op, 'outwarnings', ()))
