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

"""Copy the formatting of a widget and paste it onto other widgets.

This is like "Copy Format" / "Paste Format" in other plotting
programs. Only formatting settings are copied: the settings shown on
the formatting tabs of the editor (the Line, Fill, Font... groups and
main settings marked as formatting). Settings shown on the properties
tab, such as dataset names, expressions, axis ranges and positions,
are left alone.

The formatting of child widgets (for example the axes and plotters
inside a graph) is copied too. When pasting, children are matched by
type and name first, then by type in order.
"""

import ast
import json

from .. import qtall as qt
from .. import setting

from . import operations

def _(text, disambiguation=None, context="FormatCopy"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# mime type of formatting on the clipboard
formatmime = 'text/x-vnd.veusz-format-1'

# top-level widget settings which are never copied, even if marked as
# formatting, as they control whether the widget is shown at all
_excludemain = frozenset(('hide',))

def _iterFormatSettings(settings, prefix='', inmain=True):
    """Yield (relpath, setting) for formatting settings in settings.

    relpath is the path relative to the widget, e.g. 'PlotLine/color'.
    """
    for item in settings.getList():
        if item.issettings:
            # only the groups shown as formatting tabs are format
            if item.setnsmode == 'formatting':
                yield from _iterFormatSettings(
                    item, prefix + item.name + '/', inmain=False)
        elif item.readonly or item.hidden:
            continue
        elif inmain:
            if item.formatting and item.name not in _excludemain:
                yield prefix + item.name, item
        else:
            yield prefix + item.name, item

def _encodeValue(setn):
    """Encode setting value as a JSON-safe object."""
    if setn.isReference():
        ref = setn.getReference()
        return {'ref': type(ref).__name__, 'value': ref.value}
    return {'val': repr(setn.get())}

def _decodeValue(enc):
    """Convert encoded value back into a value or new reference."""
    if 'ref' in enc:
        if enc['ref'] == 'ReferenceMultiple':
            return setting.ReferenceMultiple(list(enc['value']))
        return setting.Reference(enc['value'])
    return ast.literal_eval(enc['val'])

def _lookupSetting(settings, relpath):
    """Find setting in settings from a relative path, or None."""
    item = settings
    for part in relpath.split('/'):
        if not item.issettings or not item.isSetting(part):
            return None
        item = item.get(part)
    return item

def _settingType(setn):
    return type(setn).__name__

def collectFormat(widget):
    """Return a dict describing the formatting of widget and children."""
    sets = {}
    for relpath, setn in _iterFormatSettings(widget.settings):
        try:
            enc = _encodeValue(setn)
            # check the value can be read back
            _decodeValue(enc)
        except (ValueError, SyntaxError):
            continue
        enc['type'] = _settingType(setn)
        sets[relpath] = enc

    return {
        'widgettype': widget.typename,
        'name': widget.name,
        'settings': sets,
        'children': [collectFormat(c) for c in widget.children],
    }

def formatToMime(fmt):
    """Make QMimeData holding the format."""
    mimedata = qt.QMimeData()
    mimedata.setData(formatmime, qt.QByteArray(
        json.dumps(fmt).encode('utf-8')))
    return mimedata

def formatFromMime(mimedata):
    """Get format dict from QMimeData, or None if not present."""
    if mimedata is None or not mimedata.hasFormat(formatmime):
        return None
    try:
        fmt = json.loads(bytes(mimedata.data(formatmime)).decode('utf-8'))
    except ValueError:
        return None
    if not _validFormat(fmt):
        return None
    return fmt

def _validFormat(fmt):
    """Does fmt (from the clipboard, so from anywhere) have the shape
    collectFormat gives, so pasting it cannot fail part way?"""
    if not isinstance(fmt, dict):
        return False
    if not isinstance(fmt.get('widgettype'), str):
        return False
    if not isinstance(fmt.get('name', ''), str):
        return False
    settings = fmt.get('settings')
    if not isinstance(settings, dict):
        return False
    for relpath, enc in settings.items():
        if not isinstance(relpath, str) or not isinstance(enc, dict):
            return False
        if 'ref' in enc:
            if 'value' not in enc:
                return False
        elif not isinstance(enc.get('val'), str):
            return False
    children = fmt.get('children')
    if not isinstance(children, list):
        return False
    return all(_validFormat(c) for c in children)

def getClipboardFormat():
    """Return format dict on the clipboard, or None."""
    return formatFromMime(qt.QApplication.clipboard().mimeData())

def copyFormatToClipboard(widget):
    """Put formatting of widget onto the clipboard."""
    qt.QApplication.clipboard().setMimeData(
        formatToMime(collectFormat(widget)))

def canPasteFormat(fmt, widget):
    """Can the format be pasted onto the widget?"""
    return fmt is not None and fmt.get('widgettype') == widget.typename

def matchChildren(fmtchildren, widgetchildren):
    """Pair up format children with widget children.

    Children are paired by type and name first, then the remaining
    ones by type in order. Returns list of (fmtchild, widget).
    """
    pairs = []
    unused = list(widgetchildren)

    remaining = []
    for fc in fmtchildren:
        for w in unused:
            if w.typename == fc['widgettype'] and w.name == fc['name']:
                pairs.append((fc, w))
                unused.remove(w)
                break
        else:
            remaining.append(fc)

    for fc in remaining:
        for w in unused:
            if w.typename == fc['widgettype']:
                pairs.append((fc, w))
                unused.remove(w)
                break

    return pairs

class OperationFormatPaste(operations.Operation):
    """Paste copied formatting onto widgets (undoable)."""

    descr = _('paste format')

    def __init__(self, fmt, widgets, children=True):
        """fmt is from collectFormat. widgets is a list of widgets.

        If children is True, formatting of matching child widgets is
        also pasted.
        """
        self.fmt = fmt
        self.widgetpaths = [w.path for w in widgets]
        self.children = children

    def _apply(self, fmt, widget):
        """Apply format to widget, recording old values."""
        if fmt['widgettype'] != widget.typename:
            return

        for relpath, enc in fmt['settings'].items():
            setn = _lookupSetting(widget.settings, relpath)
            if (setn is None or setn.issettings or setn.readonly or
                    _settingType(setn) != enc.get('type')):
                continue

            # skip if unchanged
            if setn.isReference():
                if ('ref' in enc and
                        setn.getReference().value == enc['value']):
                    continue
                oldval = setn.getReference()
            else:
                if 'val' in enc and repr(setn.get()) == enc['val']:
                    continue
                oldval = setn.get()

            try:
                setn.set(_decodeValue(enc))
            except Exception:
                continue
            self.restore.append((setn.path, oldval))

        if self.children:
            for fc, wc in matchChildren(fmt['children'], widget.children):
                self._apply(fc, wc)

    def do(self, document):
        self.restore = []
        for path in self.widgetpaths:
            widget = document.resolveWidgetPath(None, path)
            self._apply(self.fmt, widget)

    def undo(self, document):
        for path, val in reversed(self.restore):
            document.resolveSettingPath(None, path).set(val)
