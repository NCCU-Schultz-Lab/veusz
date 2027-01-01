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

"""Plot datasets in one step, and key text made from dataset names.

OperationPlotDatasets makes one xy curve for each dataset chosen in
the Data panel, in an existing graph, a new graph or on a new page,
with the key text of each curve set to its dataset name, as one undo
step. keyTextFromName turns a dataset name into key text; the
"Fill key text from dataset names" tool (plugins/labplot.py) uses it
too.

The widgets made are ordinary xy, graph, page and key widgets, so a
document made this way opens in standard Veusz.
"""

import re

from .. import qtall as qt
from . import operations
from . import widgetfactory

def _(text, disambiguation=None, context="LabPlotDatasets"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# a trailing error suffix on a dataset name, such as "A_err" or
# "B sd"; a separator is needed so that names like "Absd" are kept
_errsuffix_re = re.compile(
    r'(?:[ _.\-](?:err|errs|error|errors|stderr|sd|std|sem|se|unc|'
    r'uncertainty)|\s*\+-|\s*\u00b1)$',
    re.IGNORECASE)

# units in brackets at the end of a name, such as "Abs (a.u.)"
_units_re = re.compile(r'^(.*?)(\s*(?:\([^()]*\)|\[[^\[\]]*\]))$')

# characters with a meaning in Veusz text, which are shown as
# themselves when escaped with a backslash
_escaped_chars = '_^{}[]'

def escapeText(text):
    """Escape text so that Veusz's text renderer shows it as typed
    (an underscore would otherwise start a subscript)."""
    out = []
    for c in text:
        if c == '\\':
            out.append('\\backslash{}')
        elif c in _escaped_chars:
            out.append('\\' + c)
        else:
            out.append(c)
    return ''.join(out)

def keyTextFromName(name):
    """Key text for a dataset name: the name without a trailing error
    suffix (units in brackets are kept), escaped for the text
    renderer."""

    text = name.strip()
    stem, units = text, ''
    m = _units_re.match(text)
    if m and m.group(1).strip():
        stem, units = m.group(1), m.group(2)

    stripped = _errsuffix_re.sub('', stem).rstrip(' _.-')
    if stripped:
        stem = stripped
    return escapeText(stem + units)

def isPlottable(doc, name):
    """Can the dataset with name be plotted as x or y of a curve?"""
    ds = doc.data.get(name)
    return (
        ds is not None and ds.dimensions == 1 and
        ds.datatype == 'numeric')

def findGraph(widget):
    """The graph holding widget (or widget if it is a graph), or None.
    Only ordinary 2D graphs count."""
    while widget is not None:
        if widget.typename == 'graph':
            return widget
        widget = widget.parent
    return None

def findPage(widget):
    """The page holding widget, or None."""
    while widget is not None:
        if widget.typename == 'page':
            return widget
        widget = widget.parent
    return None

def _uiDefaults(widgettype):
    """Settings given to widgets made in the user interface, as
    keyword arguments for OperationWidgetAdd."""
    klass = widgetfactory.thefactory.regwidgets.get(widgettype)
    if klass is None:
        return {}
    return {
        k.replace('/', '__'): v
        for k, v in klass.newWidgetDefaults().items()}

def _existingX(doc, graph):
    """The dataset used as X by the curves already in graph, if they
    all agree on one, else ''."""
    xs = set()
    for c in graph.children:
        if c.typename == 'xy':
            val = c.settings.xData
            if isinstance(val, str) and val in doc.data:
                xs.add(val)
    if len(xs) == 1:
        return xs.pop()
    return ''

class OperationPlotDatasets(operations.Operation):
    """Plot datasets as xy curves in one step.

    With two or more datasets the first is X and each of the others is
    the Y of one curve. With one dataset it is plotted against the X
    the graph's curves already use, or against row number.
    """

    descr = _('plot datasets')

    def __init__(self, dsnames, mode, widget=None):
        """Plot datasets with names dsnames.

        mode is one of
         'graph': in the graph holding widget
         'newgraph': in a new graph on the page holding widget
           (a new page if there is none)
         'newpage': in a new graph on a new page
        widget is the widget selected in the user interface (or None).
        """
        self.dsnames = list(dsnames)
        self.mode = mode
        self.widgetpath = widget.path if widget is not None else None
        self.ops = []

        # set by do
        self.graphpath = None
        self.curvepaths = []
        self.skipped = []

    def _run(self, document, op):
        """Do a sub-operation and keep it for undoing."""
        retn = op.do(document)
        self.ops.append(op)
        return retn

    def _addWidget(self, document, parent, wtype, **settings):
        """Add a widget of type with UI defaults and settings."""
        vals = _uiDefaults(wtype)
        vals.update(settings)
        return self._run(
            document,
            operations.OperationWidgetAdd(parent, wtype, **vals))

    def do(self, document):
        """Make the curves. Returns the graph."""

        self.ops = []
        self.curvepaths = []

        names = [n for n in self.dsnames if isPlottable(document, n)]
        self.skipped = [n for n in self.dsnames if n not in names]
        if not names:
            raise RuntimeError(
                _('No one-dimensional numeric datasets to plot'))

        widget = None
        if self.widgetpath is not None:
            try:
                widget = document.resolveWidgetPath(None, self.widgetpath)
            except ValueError:
                widget = None

        # find or make the graph
        graph = None
        if self.mode == 'graph':
            graph = findGraph(widget)
            if graph is None:
                raise RuntimeError(_('No graph is selected to plot in'))
        elif self.mode == 'newgraph':
            page = findPage(widget)
            if page is None:
                page = self._addWidget(document, document.basewidget, 'page')
            # a grid in the way on the page takes the graph
            parent = page
            if widget is not None and findPage(widget) is page:
                w = widget
                while w is not page and w.typename != 'grid':
                    w = w.parent
                parent = w
            graph = self._addWidget(document, parent, 'graph')
        elif self.mode == 'newpage':
            page = self._addWidget(document, document.basewidget, 'page')
            graph = self._addWidget(document, page, 'graph')
        else:
            raise ValueError('Unknown mode %s' % self.mode)

        # which datasets are x and y
        if len(names) >= 2:
            xname, ynames = names[0], names[1:]
        else:
            xname, ynames = _existingX(document, graph), names

        for yname in ynames:
            curve = self._addWidget(
                document, graph, 'xy',
                xData=xname, yData=yname, key=keyTextFromName(yname))
            self.curvepaths.append(curve.path)

        # a key, if the graph has none and has more than one curve
        plotters = [
            c for c in graph.children if c.isplotter and 'key' in c.settings]
        haskey = any(c.typename == 'key' for c in graph.children)
        if not haskey and len(plotters) > 1:
            self._addWidget(document, graph, 'key')

        self.graphpath = graph.path
        return graph

    def undo(self, document):
        """Remove what was made."""
        for op in self.ops[::-1]:
            op.undo(document)
        self.ops = []

def plotAfterImport(doc, dsnames, widget):
    """Plot datasets just imported (the import dialog's "Import and
    plot"): in the graph holding widget if it has no plotters yet,
    otherwise on a new page. Returns the graph, or None if nothing
    could be plotted."""

    names = [n for n in dsnames if isPlottable(doc, n)]
    if not names:
        return None
    graph = findGraph(widget)
    if graph is not None and not any(c.isplotter for c in graph.children):
        mode = 'graph'
    else:
        mode = 'newpage'
    return doc.applyOperation(
        OperationPlotDatasets(names, mode, widget=widget))
