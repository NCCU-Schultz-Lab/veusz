#    Copyright (C) 2026 Veusz contributors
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

"""Save a copy of a document that opens in standard Veusz.

Standard Veusz stops loading a document at the first widget type,
setting or plugin it does not know. This build adds some of each, so
a document that uses them opens only here. saveStandardCopy writes a
copy without them:

 - widgets of types standard Veusz does not have are left out, with
   everything inside them;
 - settings standard Veusz does not have, and choices it does not
   offer, are left out (the setting then takes its default there);
 - datasets made by this build's dataset or import plugins are saved
   as plain data, so plots made from them still show the same values.

It returns a list of what was left out, for showing to the user.

The lists below were made by comparing the settings of every widget
type with those of standard Veusz 4.2.1. tests/test_portable.py
checks that every entry still names a real setting or choice, and
that no new setting or widget type has been added without being
listed here.
"""

import codecs
import os

from .. import datasets
from .. import utils

def _(text, disambiguation=None, context='PortableSave'):
    """Translate text."""
    from .. import qtall as qt
    return qt.QCoreApplication.translate(context, text, disambiguation)

# widget types which standard Veusz does not have
FORK_WIDGETS = {'violin', 'pie'}

# settings which standard Veusz does not have, by widget type
FORK_SETTINGS = {
    'colorbar': {'extendArrows'},
    'contour': {
        'Fills/colorInvert', 'Fills/colorMap', 'Fills/extend',
        'Fills/transparency', 'Fills/useColorMap',
        'Lines/colorInvert', 'Lines/colorMap', 'Lines/negativeDifferent',
        'Lines/negativeStyle', 'Lines/useColorMap', 'levelStep',
    },
    'document': {'pageBackground'},
    'fit': {
        'bounds', 'confLevel', 'fitResult', 'outDatasets',
        'outLabelFormat', 'outPrefix', 'preset', 'presetPeaks',
    },
    'image': {
        'CellLabels/autoContrast', 'CellLabels/bold', 'CellLabels/color',
        'CellLabels/font', 'CellLabels/format', 'CellLabels/hide',
        'CellLabels/italic', 'CellLabels/scale', 'CellLabels/size',
        'CellLabels/style', 'CellLabels/underline', 'nanColor',
        'overColor', 'scaleCentre', 'scaleLinWidth', 'underColor',
        'xLabels', 'yLabels',
    },
    'xy': {'FillAbove/fillData', 'FillBelow/fillData'},
}

# values of choice settings which standard Veusz does not offer
FORK_CHOICES = {
    ('contour', 'scaling'): {'nice', 'step'},
    ('image', 'colorScaling'): {'diverging', 'symlog', 'asinh'},
    ('xy', 'FillAbove/fillto'): {'dataset'},
    ('xy', 'FillBelow/fillto'): {'dataset'},
}

# dataset plugins which standard Veusz does not have
FORK_DATASET_PLUGINS = {
    'Contour scattered xyz', 'Crop 2D', 'Grid scattered xyz',
    'KDE density 2D', 'Lab FFT filter', 'Lab FFT spectrum',
    'Lab Savitzky-Golay', 'Lab baseline', 'Lab derivative',
    'Lab find peaks', 'Lab integral', 'Lab interpolate', 'Lab normalize',
    'Lab peak table', 'Lab scale to range', 'Line profile 2D',
    'Resample 2D', 'Smooth 2D', 'Transpose 2D',
}

# import plugins which standard Veusz does not have
FORK_IMPORT_PLUGINS = {
    'Lab CSV', 'Lab Excel workbook (.xlsx)', 'Lab JCAMP-DX',
    'Lab Prism pzfx',
}

def isForkSetting(wtype, path):
    """Is the setting path (relative to a widget of type wtype) one
    standard Veusz does not have?"""
    if wtype == 'document' and path.startswith('StyleSheet/'):
        parts = path.split('/', 2)
        if len(parts) == 3:
            stype, rest = parts[1], parts[2]
            return stype in FORK_WIDGETS or isForkSetting(stype, rest)
    return path in FORK_SETTINGS.get(wtype, ())

def isForkChoice(wtype, path, value):
    """Is value of the setting one that standard Veusz does not offer?"""
    if wtype == 'document' and path.startswith('StyleSheet/'):
        parts = path.split('/', 2)
        if len(parts) == 3:
            return isForkChoice(parts[1], parts[2], value)
    return value in FORK_CHOICES.get((wtype, path), ())

def _isForkDataset(ds):
    """Is the dataset made by a plugin standard Veusz does not have?"""
    manager = getattr(ds, 'pluginmanager', None)
    if manager is not None:
        return manager.plugin.name in FORK_DATASET_PLUGINS
    linked = getattr(ds, 'linked', None)
    if linked is not None:
        plugin = getattr(linked.params, 'plugin', None)
        return plugin in FORK_IMPORT_PLUGINS
    return False

def _walkSettings(settings, prefix=''):
    """Yield (path, setting) of every setting below settings."""
    from .. import setting
    for name in settings.setnames:
        item = settings.setdict[name]
        if isinstance(item, setting.Settings):
            for v in _walkSettings(item, prefix + name + '/'):
                yield v
        else:
            yield prefix + name, item

def _settingsText(widget, removed):
    """Save text of the settings of widget, leaving out those standard
    Veusz cannot load."""
    out = []
    wtype = widget.typename
    for path, sett in _walkSettings(widget.settings):
        text = sett.saveText(False, path[:-len(sett.name)])
        if not text:
            continue
        if isForkSetting(wtype, path):
            removed.append(_('%s: setting %s') % (widget.path, path))
            continue
        if not sett._ref and isForkChoice(wtype, path, sett.val):
            removed.append(
                _('%s: %s = %s (standard Veusz uses its default)') % (
                    widget.path, path, sett.val))
            continue
        out.append(text)
    return ''.join(out)

def _widgetText(widget, removed):
    """Save text of widget and its children, as Widget.getSaveText,
    leaving out what standard Veusz cannot load."""
    text = _settingsText(widget, removed)
    for c in widget.children:
        if c.typename in FORK_WIDGETS:
            removed.append(_('%s: %s widget') % (c.path, c.typename))
            continue
        text += "Add('%s', name=%s, autoadd=False)\n" % (
            c.typename, repr(c.name))
        ctext = _widgetText(c, removed)
        if ctext:
            text += "To(%s)\n%sTo('..')\n" % (repr(c.name), ctext)
    return text

def standardCopyText(doc, fileobj):
    """Write the document to fileobj in a form standard Veusz can load.

    Returns list of descriptions of what was left out or changed.
    """

    removed = []
    doc._writeFileHeader(fileobj, 'saved document')
    fileobj.write('SetCompatLevel(%s)\n' % doc.compatlevel)

    reldirname = None
    if getattr(fileobj, 'name', False):
        reldirname = os.path.dirname(os.path.abspath(fileobj.name))
        fileobj.write('AddImportPath(%s)\n' % utils.rrepr(reldirname))

    # datasets from this build's plugins are written as plain data
    toSave = {}
    for name, ds in sorted(doc.data.items()):
        if _isForkDataset(ds):
            copy = ds.returnCopy()
            if copy is None:
                removed.append(_('dataset %s') % name)
                continue
            copy.document = doc
            copy.tags = set(ds.tags)
            toSave[name] = copy
            removed.append(
                _('dataset %s: saved as plain data (made by %s)') % (
                    name, ds.pluginmanager.plugin.name
                    if getattr(ds, 'pluginmanager', None) is not None
                    else ds.linked.params.plugin))
        else:
            toSave[name] = ds

    savedlinks = {}
    for name, ds in sorted(toSave.items()):
        ds.saveLinksToSavedDoc(fileobj, savedlinks, relpath=reldirname)
    for name, ds in sorted(toSave.items()):
        if ds is not doc.data.get(name):
            # plain copies are written directly, as they are not in
            # the document (plugin datasets check the document)
            ds.saveDataDumpToText(fileobj, name)
        else:
            ds.saveToFile(fileobj, name)

    # tags
    bytag = {}
    for name, ds in sorted(toSave.items()):
        for t in ds.tags:
            bytag.setdefault(t, []).append(name)
    for tag, val in sorted(bytag.items()):
        fileobj.write(
            'TagDatasets(%s, %s)\n' % (utils.rrepr(tag), utils.rrepr(val)))

    doc.evaluate.saveCustomDefinitions(fileobj)
    fileobj.write(_widgetText(doc.basewidget, removed))
    return removed

def saveStandardCopy(doc, filename):
    """Save a copy of doc to filename which standard Veusz can load.

    The document itself is not changed (and keeps its own filename
    and modified state). Returns list of what was left out.
    """
    tempfname = filename + '.tmp'
    try:
        with codecs.open(tempfname, 'w', 'utf-8') as f:
            removed = standardCopyText(doc, f)
    except Exception:
        try:
            os.remove(tempfname)
        except OSError:
            pass
        raise
    os.replace(tempfname, filename)
    return removed
