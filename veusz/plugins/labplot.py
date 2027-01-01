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

"""Lab plotting tools, under Tools -> Lab.

  * Offset curves (waterfall): shift each xy curve in a graph by a
    constant step from the one before, to make a stacked or waterfall
    plot of spectra, and optionally label each curve at its right end.
  * Fill key text from dataset names: give every curve in a graph
    that has no key text the name of the dataset it plots.

These use numpy only.
"""

import fnmatch
import math
import re

import numpy as N

from .. import qtall as qt
from . import field
from .toolsplugin import (
    ToolsPlugin, ToolsPluginException, toolspluginregistry)
from .labdeps import LAB_MENU

def _(text, disambiguation=None, context='ToolsPlugin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# offset datasets are called BASE_offset, BASE_offset2, ...
OFFSET_SUFFIX = '_offset'
_offset_re = re.compile(r'^(.+)' + OFFSET_SUFFIX + r'[0-9]*$')

# expression used when there is no X dataset: points numbered from 1
_index_re = re.compile(r'^arange\(1, [0-9]+\)$')

# labels at the ends of the curves are called this plus the curve name
LABEL_PREFIX = 'offsetlabel_'

# settings which can refer to a dataset
_dataset_settings = (
    'dataset', 'dataset-extended', 'dataset-or-floatlist', 'dataset-or-str')

def _niceStep(val):
    """Round a positive value up to two significant figures."""
    if not N.isfinite(val) or val <= 0:
        return 1.
    mag = 10.**(math.floor(math.log10(val))-1)
    return math.ceil(val/mag - 1e-9)*mag

def _formatNum(val):
    """Text of number for use in an expression."""
    return repr(float(val))

class OffsetCurvesPlugin(ToolsPlugin):
    """Offset xy curves by a constant step to make a waterfall plot."""

    menu = (LAB_MENU, _('Offset curves (waterfall)'),)
    name = 'Lab offset curves'
    description_short = _('Shift each curve in a graph by a constant step '
                          'to stack them (waterfall plot)')
    description_full = _(
        'Offset the xy curves in a graph from each other, for a stacked '
        'or waterfall plot of spectra.\n'
        'The first curve stays where it is, and each later curve is '
        'shifted by a further Y step (and X step). A negative step '
        'stacks the curves downwards. An Auto Y step uses the height of '
        'the tallest curve, so that the curves just clear each other.\n'
        'The shifted curves plot new linked datasets, named after the '
        'original with "_offset" added, so the original data are not '
        'changed and the offsets are kept when the document is saved. '
        'Running the tool again replaces the earlier offsets; steps of '
        'zero put the curves back.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldWidget(
                'widget', descr=_('Graph holding the curves'),
                default=''),
            field.FieldText(
                'names', descr=_('Only curves named (* and ? wildcards)'),
                default='*'),
            field.FieldFloatOrAuto(
                'ystep', descr=_('Y step between curves'),
                default='Auto'),
            field.FieldFloat(
                'xstep', descr=_('X step between curves'),
                default=0.),
            field.FieldBool(
                'labels', descr=_('Label each curve at its right end'),
                default=False),
        ]

    # helpers

    @staticmethod
    def _baseOf(doc, val):
        """Given the value of a dataset setting, return the original
        data it shows: val itself, unless val is an offset dataset made
        earlier by this plugin."""
        from ..datasets import DatasetExpression

        if not isinstance(val, str) or not _offset_re.match(val):
            return val
        ds = doc.data.get(val)
        if not isinstance(ds, DatasetExpression):
            return val

        # expression is BASE + number, see _makeOffset
        base, sep, num = ds.expr['data'].rpartition(' + ')
        if not sep:
            return val
        if base.startswith('`') and base.endswith('`'):
            # a dataset
            return base[1:-1]
        elif _index_re.match(base):
            # points numbered from 1 as there was no dataset
            return ''
        elif base.startswith('array([') and base.endswith('])'):
            # list of values
            try:
                return [float(x) for x in base[7:-2].split(',')]
            except ValueError:
                return val
        elif base.startswith('(') and base.endswith(')'):
            # an expression
            return base[1:-1]
        return val

    @staticmethod
    def _getArray(doc, val):
        """Get numpy array for dataset name, expression or list of
        values in a dataset setting (or None)."""
        if isinstance(val, str):
            if not val.strip():
                return None
            ds = doc.data.get(val)
            if ds is None:
                ds = doc.evaluate.evalDatasetExpression(val)
            if ds is None or ds.dimensions != 1 or ds.datatype != 'numeric':
                return None
            return N.array(ds.data, dtype=N.float64)
        try:
            return N.array(val, dtype=N.float64)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _makeOffset(ifc, base, offset, used, hint, numpts=0):
        """Make a linked dataset which is base plus offset.

        base is a dataset name, an expression, a list of values or
          None to number numpts points from 1
        used is a set of dataset names not to use for the output
        hint is used to name the output if base is not a dataset
        Returns name of new dataset.
        """
        doc = ifc.document
        kw = {}
        if isinstance(base, str) and base in doc.data:
            expr = '`%s`' % base
            stem = base
            # shifted points keep their error bars
            ds = doc.data[base]
            for part, arg in (
                    ('serr', 'symerr'), ('perr', 'poserr'),
                    ('nerr', 'negerr')):
                if getattr(ds, part, None) is not None:
                    kw[arg] = expr
        elif base is None:
            # no dataset: number the points from 1
            expr = 'arange(1, %d)' % (numpts+1)
            stem = hint
        elif isinstance(base, str):
            expr = '(%s)' % base
            stem = hint
        else:
            expr = 'array([%s])' % ', '.join(_formatNum(v) for v in base)
            stem = hint

        num = 1
        while True:
            name = stem + OFFSET_SUFFIX + ('' if num == 1 else str(num))
            if name not in used:
                break
            num += 1
        used.add(name)

        ifc.SetDataExpression(
            name, '%s + %s' % (expr, _formatNum(offset)), linked=True, **kw)
        return name

    def apply(self, ifc, fields):
        """Do the offsetting."""

        from ..document import operations

        doc = ifc.document
        node = ifc.Root.fromPath(fields['widget'])
        if node.widgettype == 'xy':
            # a curve was chosen: work on all the curves beside it
            node = node.parent

        patterns = [
            p.strip() for p in re.split(r'[,;]', fields['names'] or '')
            if p.strip()] or ['*']

        # find the curves to offset, and the original data they show
        curves = []
        for w in node.WalkWidgets(widgettype='xy'):
            if w.parent.widgettype != 'graph' or w.hide.val:
                continue
            if not any(fnmatch.fnmatchcase(w.name, p) for p in patterns):
                continue
            xbase = self._baseOf(doc, w.xData.val)
            ybase = self._baseOf(doc, w.yData.val)
            yarr = self._getArray(doc, ybase)
            if yarr is None or len(yarr) == 0:
                continue
            curves.append((w, xbase, ybase, yarr))

        if not curves:
            raise ToolsPluginException(
                _('No visible xy curves with data found to offset'))

        # work out steps
        xstep = fields['xstep'] or 0.
        ystep = fields['ystep']
        if isinstance(ystep, str):
            # auto: height of tallest curve
            height = 0.
            for w, xbase, ybase, yarr in curves:
                finite = yarr[N.isfinite(yarr)]
                if len(finite) > 0:
                    height = max(height, finite.max()-finite.min())
            ystep = _niceStep(height)

        # offset datasets shown now, which may no longer be needed
        old = set()
        for w, xbase, ybase, yarr in curves:
            for val, base in ((w.xData.val, xbase), (w.yData.val, ybase)):
                if val != base:
                    old.add(val)

        # labels are lifted clear of their curves by a little of the
        # height of the whole stack
        lift = 0.
        if fields['labels']:
            lo, hi = N.inf, -N.inf
            for idx, (w, xbase, ybase, yarr) in enumerate(curves):
                finite = yarr[N.isfinite(yarr)]
                if len(finite) > 0:
                    lo = min(lo, finite.min() + idx*ystep)
                    hi = max(hi, finite.max() + idx*ystep)
            if hi > lo:
                lift = 0.015*(hi-lo)

        # names for new datasets must not clash with other datasets
        used = set(doc.data) - old

        for idx, (w, xbase, ybase, yarr) in enumerate(curves):
            xoff, yoff = idx*xstep, idx*ystep
            hint = w.name

            # y data
            ynew = ybase
            if yoff != 0:
                ynew = self._makeOffset(ifc, ybase, yoff, used, hint + '_y')
            if w.yData.val != ynew:
                w.yData.val = ynew

            # x data: if there is none, points are numbered from 1
            xarr = self._getArray(doc, xbase)
            xnew = xbase
            if xoff != 0:
                xnew = self._makeOffset(
                    ifc, None if xarr is None else xbase, xoff, used,
                    hint + '_x', numpts=len(yarr))
            if w.xData.val != xnew:
                w.xData.val = xnew
            if xarr is None:
                xarr = N.arange(1, len(yarr)+1, dtype=N.float64)

            # label at right end of curve
            parent = w.parent
            labelname = LABEL_PREFIX + w.name
            if labelname in parent.childnames_widgets:
                parent.fromPath(
                    parent.path.rstrip('/') + '/' + labelname).Remove()
            if fields['labels']:
                num = min(len(xarr), len(yarr))
                xplt, yplt = xarr[:num] + xoff, yarr[:num] + yoff
                finite = N.flatnonzero(N.isfinite(xplt) & N.isfinite(yplt))
                if len(finite) == 0:
                    continue
                end = finite[N.argmax(xplt[finite])]
                text = w.key.val or (
                    ybase if isinstance(ybase, str) else w.name)
                label = parent.Add(
                    'label', name=labelname, label=text,
                    positioning='axes',
                    xPos=[float(xplt[end])], yPos=[float(yplt[end]+lift)],
                    xAxis=w.xAxis.val, yAxis=w.yAxis.val,
                    alignHorz='right', alignVert='bottom')
                if w.color.val != 'auto':
                    label.Text.color.val = w.color.val

        # remove earlier offset datasets which nothing uses now
        stale = old - used
        if stale:
            def walkNodes(n):
                if n.type == 'setting':
                    if n.settingtype in _dataset_settings:
                        if isinstance(n.val, str):
                            stale.discard(n.val)
                    elif n.settingtype == 'dataset-multi':
                        stale.difference_update(n.val)
                else:
                    for c in n.children:
                        walkNodes(c)
            walkNodes(ifc.Root)
            for name in sorted(stale):
                if name in doc.data:
                    doc.applyOperation(operations.OperationDatasetDelete(name))

class FillKeyTextPlugin(ToolsPlugin):
    """Set empty key text of plotters to their dataset names."""

    menu = (LAB_MENU, _('Fill key text from dataset names'),)
    name = 'Lab fill key text'
    description_short = _('Give each curve with no key text the name '
                          'of the dataset it plots')
    description_full = _(
        'Set the key text of every curve, fit and bar chart in the '
        'chosen widget (usually a graph) that has no key text to the '
        'name of its Y dataset, so that a key lists them.\n'
        'Units in brackets at the end of a name are kept, and a '
        'trailing error suffix such as "_err" or " sd" is left out. '
        'Key text already typed is not changed.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldWidget(
                'widget', descr=_('Graph (or page) holding the curves'),
                default=''),
        ]

    @staticmethod
    def _dsName(val):
        """A dataset name (or expression) from a dataset setting value,
        or None."""
        if isinstance(val, str) and val.strip():
            return val.strip()
        return None

    @classmethod
    def keyTextFor(klass, widget):
        """Return (setting name, new value) for a plotter with no key
        text, or None if there is nothing to fill."""
        from ..document.labplotdatasets import keyTextFromName

        s = widget.settings
        wtype = widget.typename
        if wtype == 'bar':
            if any(k for k in s.keys):
                return None
            names = [klass._dsName(v) for v in s.lengths]
            if not names or not all(names):
                return None
            return ('keys', tuple(keyTextFromName(n) for n in names))

        if 'key' not in s or s.key:
            return None
        if wtype in ('xy', 'fit') and 'yData' in s:
            name = klass._dsName(s.yData)
            if name is None:
                return None
            text = keyTextFromName(name)
            if wtype == 'fit':
                text = _('%s fit') % text
            return ('key', text)
        return None

    def apply(self, ifc, fields):
        """Fill in the key text."""

        from ..document import operations

        doc = ifc.document
        root = doc.resolveWidgetPath(None, fields['widget'] or '/')

        ops = []
        todo = [root]
        while todo:
            w = todo.pop(0)
            todo += list(w.children)
            if not w.isplotter:
                continue
            res = self.keyTextFor(w)
            if res is not None:
                ops.append(operations.OperationSettingSet(
                    w.settings.get(res[0]), res[1]))

        if not ops:
            raise ToolsPluginException(
                _('No curves without key text were found'))
        doc.applyOperation(operations.OperationMultiple(
            ops, descr=_('fill key text')))

toolspluginregistry += [
    OffsetCurvesPlugin,
    FillKeyTextPlugin,
]
