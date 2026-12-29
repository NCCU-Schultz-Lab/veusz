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


"""Lab statistics tools, under Tools -> Lab.

  * Statistics table: writes a table of descriptive statistics (count,
    mean, standard deviation, standard error, median, minimum and
    maximum) for chosen datasets to a text label on the page, and
    optionally to new datasets.

These use numpy only.
"""

import numpy as N

from .. import qtall as qt
from .. import utils
from . import field
from .toolsplugin import (
    ToolsPlugin, ToolsPluginException, toolspluginregistry)
from .labdeps import LAB_MENU

def _(text, disambiguation=None, context='ToolsPlugin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# (key, column heading) for the statistics, in table order
STATCOLUMNS = (
    ('n', 'N'),
    ('mean', 'Mean'),
    ('sd', 'SD'),
    ('sem', 'SEM'),
    ('median', 'Median'),
    ('min', 'Min'),
    ('max', 'Max'),
)

def describeData(data):
    """Return dict of descriptive statistics for the values given.

    Non-finite values are ignored. Keys are n, mean, sd (sample
    standard deviation), sem (standard error of the mean), median,
    min and max. Statistics which cannot be computed are nan.
    """
    data = N.array(data, dtype=N.float64).ravel()
    data = data[N.isfinite(data)]
    n = len(data)
    nan = float('nan')
    out = {
        'n': n, 'mean': nan, 'sd': nan, 'sem': nan,
        'median': nan, 'min': nan, 'max': nan,
    }
    if n > 0:
        out['mean'] = float(N.mean(data))
        out['median'] = float(N.median(data))
        out['min'] = float(data.min())
        out['max'] = float(data.max())
    if n > 1:
        out['sd'] = float(N.std(data, ddof=1))
        out['sem'] = out['sd'] / n**0.5
    return out

def formatStat(key, val, digits):
    """Text for a statistic."""
    if key == 'n':
        return '%d' % val
    if val != val:
        return '-'
    return '%.*g' % (digits, val)

def makeTableLines(names, stats, digits=4):
    """Return lines of a plain text table, with padded columns.

    names: list of dataset names
    stats: list of dicts from describeData
    """
    rows = [['Dataset'] + [head for key, head in STATCOLUMNS]]
    for name, st in zip(names, stats):
        rows.append(
            [name] + [formatStat(key, st[key], digits)
                      for key, head in STATCOLUMNS])

    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    lines = []
    for r in rows:
        cells = [r[0].ljust(widths[0])]
        cells += [c.rjust(w) for c, w in zip(r[1:], widths[1:])]
        lines.append('  '.join(cells))
    return lines

# fixed-width fonts found on most computers, so that a saved document
# keeps its table aligned when opened elsewhere (on Linux, fontconfig
# gives a matching font for Courier New if it is missing)
PORTABLE_FIXED_FONTS = ('Courier New', 'Liberation Mono', 'DejaVu Sans Mono')

def tableFontFamily():
    """Name of a fixed-width font for the statistics table."""
    families = set(qt.QFontDatabase.families())
    for name in PORTABLE_FIXED_FONTS:
        if name in families:
            return name
    return PORTABLE_FIXED_FONTS[0]

class StatsTablePlugin(ToolsPlugin):
    """Write descriptive statistics of datasets to a label."""

    menu = (LAB_MENU, _('Statistics table'),)
    name = 'Lab statistics table'
    description_short = _(
        'Add a table of descriptive statistics for datasets to the page')
    description_full = _(
        'Add a text label to the current page holding a table of '
        'descriptive statistics for the chosen datasets: number of '
        'values (N), mean, sample standard deviation (SD), standard '
        'error of the mean (SEM), median, minimum and maximum. '
        'Values which are not finite are ignored. The table is fixed '
        'text: run the tool again if the data change. '
        'Optionally the statistics are also written to new datasets, '
        'named with the prefix given, to plot or export them.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDatasetMulti('datasets', _('Datasets')),
            field.FieldInt(
                'digits', _('Significant figures'), default=4,
                minval=1, maxval=15),
            field.FieldBool(
                'makelabel', _('Add table to page'), default=True),
            field.FieldBool(
                'makedatasets', _('Write statistics to datasets'),
                default=False),
            field.FieldText(
                'prefix', _('Prefix for new datasets'), default='stats_'),
        ]

    def findPage(self, ifc, path):
        """Return page node holding the widget at path, or the first
        page of the document if a page is not selected."""
        node = ifc.Root.fromPath(path)
        while node.path != '/':
            if node.type == 'widget' and node.widgettype == 'page':
                return node
            node = node.parent
        for child in ifc.Root.children_widgets:
            if child.widgettype == 'page':
                return child
        raise ToolsPluginException(
            _('There is no page to add the table to'))

    def apply(self, ifc, fields):
        """Make the table."""

        names = [n for n in fields['datasets'] if n and n.strip()]
        if not names:
            raise ToolsPluginException(_('Choose at least one dataset'))
        if not fields['makelabel'] and not fields['makedatasets']:
            raise ToolsPluginException(
                _('Nothing to do: choose the page, datasets or both'))

        stats = []
        for name in names:
            try:
                data = ifc.GetData(name)[0]
            except (KeyError, ValueError, TypeError):
                raise ToolsPluginException(
                    _('"%s" is not a numeric dataset') % name)
            if isinstance(data, (list, tuple)) or \
               N.asarray(data).dtype.kind not in 'fiub':
                raise ToolsPluginException(
                    _('"%s" is not a numeric dataset') % name)
            stats.append(describeData(data))

        digits = fields['digits']

        if fields['makedatasets']:
            prefix = fields['prefix'].strip()
            if not prefix:
                raise ToolsPluginException(
                    _('Give a prefix for the new datasets'))
            ifc.SetDataText(prefix+'dataset', names)
            for key, head in STATCOLUMNS:
                ifc.SetData(
                    prefix+key, [float(st[key]) for st in stats])

        if fields['makelabel']:
            page = self.findPage(ifc, fields['currentwidget'])
            lines = makeTableLines(names, stats, digits=digits)
            text = '\\\\'.join(utils.latexEscape(l) for l in lines)
            # first child, so it is drawn on top of the graphs
            label = page.Add('label', autoadd=False, index=0)
            label.label.val = text
            label.Text.font.val = tableFontFamily()
            label.Text.size.val = '8pt'
            label.xPos.val = [0.05]
            label.yPos.val = [0.95]
            label.alignHorz.val = 'left'
            label.alignVert.val = 'top'

toolspluginregistry += [
    StatsTablePlugin,
]
