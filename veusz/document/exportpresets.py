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

"""Export presets: a page size and export options under one name.

A preset holds what a journal or a slide asks of a figure: how wide the
page is (and optionally how high), which file format to write and at
which resolution. Applying one sets the page size of the document and
the export options together.

Presets are kept in the user's settings as a list of dicts with the keys
``name``, ``width``, ``height``, ``format`` and ``dpi``:

* ``width`` and ``height`` are physical distances such as ``8.25cm`` or
  ``3.25in``. An empty width leaves the page size alone. An empty height
  keeps the aspect ratio of the page.
* ``format`` is a file extension (``tiff``, ``png``, ``pdf`` ...), or
  empty to leave the format alone.
* ``dpi`` is the bitmap resolution, or 0 to leave it alone.
"""

import re

from .. import qtall as qt
from .. import setting
from . import operations

def _(text, disambiguation=None, context='ExportPresets'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# key of the list of presets in the settings database
SETTING_KEY = 'export_presets'

# formats a preset may name
preset_formats = (
    'pdf', 'svg', 'emf', 'eps', 'ps',
    'png', 'tiff', 'jpg', 'bmp', 'webp', 'xpm')

# Presets shipped with this build. Widths are the column widths the
# publishers give in their author guidelines; check the guidelines of
# the journal before submitting, as they change.
#  ACS: single column 3.25 in (8.25 cm), double column 7 in (17.78 cm)
#  RSC: single column 8.3 cm, double column 17.1 cm, 600 dpi, TIFF
#  Slide: a whole 16:9 slide (13.333 x 7.5 in)
default_presets = (
    {'name': 'ACS single column', 'width': '8.25cm', 'height': '',
     'format': 'tiff', 'dpi': 600},
    {'name': 'ACS double column', 'width': '17.78cm', 'height': '',
     'format': 'tiff', 'dpi': 600},
    {'name': 'RSC single column', 'width': '8.3cm', 'height': '',
     'format': 'tiff', 'dpi': 600},
    {'name': 'RSC double column', 'width': '17.1cm', 'height': '',
     'format': 'tiff', 'dpi': 600},
    {'name': 'Slide 16:9', 'width': '33.867cm', 'height': '19.05cm',
     'format': 'png', 'dpi': 300},
)

# a physical distance: number then unit
_physre = re.compile(
    r'^\s*(\.?[0-9]+|[0-9]+\.[0-9]*)\s*(cm|mm|pt|inch|in|")\s*$')

# points in each unit
_unit_pts = {
    'cm': 720/25.4, 'mm': 72/25.4, 'pt': 1.,
    'in': 72., 'inch': 72., '"': 72.,
}

def parseDistance(text):
    """Split a physical distance into (value, unit), or return None."""
    m = _physre.match(text)
    if m is None:
        return None
    return float(m.group(1)), m.group(2)

def distanceToPoints(text):
    """Convert a physical distance to points."""
    val, unit = parseDistance(text)
    return val * _unit_pts[unit]

def _formatDistance(val, unit):
    """Text for a distance, dropping trailing zeros."""
    return ('%.3f' % val).rstrip('0').rstrip('.') + unit

def cleanPreset(preset):
    """Return a copy of preset with every key present and tidied."""
    try:
        dpi = int(preset.get('dpi') or 0)
    except (TypeError, ValueError):
        dpi = -1
    return {
        'name': str(preset.get('name', '')).strip(),
        'width': str(preset.get('width', '')).strip(),
        'height': str(preset.get('height', '')).strip(),
        'format': str(preset.get('format', '')).strip().lower().lstrip('.'),
        'dpi': dpi,
    }

def validatePreset(preset):
    """Check a (cleaned) preset. Returns an error message, or None if ok."""
    if not preset['name']:
        return _('A preset needs a name')
    for key, label in (('width', _('width')), ('height', _('height'))):
        text = preset[key]
        if text:
            dist = parseDistance(text)
            if dist is None or dist[0] <= 0:
                return _(
                    "%s: the %s '%s' is not a size such as 8.25cm, "
                    "3.25in, 83mm or 240pt") % (preset['name'], label, text)
    if preset['height'] and not preset['width']:
        return _('%s: a height needs a width too') % preset['name']
    if preset['format'] and preset['format'] not in preset_formats:
        return _("%s: unknown format '%s' (use one of %s)") % (
            preset['name'], preset['format'], ', '.join(preset_formats))
    if preset['dpi'] != 0 and not (10 <= preset['dpi'] <= 10000):
        return _(
            '%s: the resolution must be between 10 and 10000 dpi, '
            'or empty') % preset['name']
    return None

def getPresets():
    """Return the list of presets from the settings (or the defaults).

    Entries which are not valid are left out."""
    stored = setting.settingdb.get(SETTING_KEY)
    if not isinstance(stored, (list, tuple)):
        stored = default_presets
    out = []
    for item in stored:
        if not isinstance(item, dict):
            continue
        preset = cleanPreset(item)
        if validatePreset(preset) is None:
            out.append(preset)
    return out

def setPresets(presets):
    """Store a list of presets in the settings."""
    setting.settingdb[SETTING_KEY] = [cleanPreset(p) for p in presets]

def findPreset(name):
    """Return the preset with the name given, or None."""
    for preset in getPresets():
        if preset['name'] == name:
            return preset
    return None

def describePreset(preset):
    """One line of text saying what the preset sets."""
    parts = []
    if preset['width']:
        if preset['height']:
            parts.append(_('page %s x %s') % (
                preset['width'], preset['height']))
        else:
            parts.append(_('page %s wide') % preset['width'])
    if preset['format']:
        parts.append(preset['format'].upper())
    if preset['dpi']:
        parts.append(_('%i dpi') % preset['dpi'])
    return ', '.join(parts)

def _widgetSize(doc, widget):
    """Size of a page, or of the document for the root widget, in
    points, using the public size functions of the document."""
    root = doc.basewidget
    if widget is not root:
        for num, page in enumerate(root.children):
            if page is widget:
                return doc.pageSize(
                    num, dpi=(72, 72), scaling=1., integer=False)
    return doc.docSize(dpi=(72, 72), scaling=1., integer=False)

def presetPageSize(doc, preset, widget):
    """Work out the page size the preset gives to a page or root widget.

    Returns (width, height) as distance texts, or None if the preset
    does not set a page size."""

    width = preset['width']
    if not width:
        return None
    height = preset['height']
    if not height:
        # keep the aspect ratio of the page as it is now
        w, h = _widgetSize(doc, widget)
        val, unit = parseDistance(width)
        if w > 0 and h > 0:
            height = _formatDistance(val*h/w, unit)
        else:
            height = width
    return width, height

def pageSizeOperation(doc, preset, pagenumbers=None):
    """Make an operation setting the page size of the document to that
    of the preset.

    The size is set on the document (which pages follow by default), and
    also on those pages in pagenumbers (default all) which have a size
    of their own.

    Returns None if the preset does not set a page size."""

    root = doc.basewidget
    if not preset['width']:
        return None
    if pagenumbers is None:
        pagenumbers = range(len(root.children))

    # the document takes its aspect ratio from the first page asked for
    pages = [root.getPage(n) for n in pagenumbers]
    pages = [p for p in pages if p is not None]
    reference = root
    for page in pages:
        reference = page
        break

    ops = []
    def addOps(widget, size):
        for name, val in zip(('width', 'height'), size):
            setn = widget.settings.get(name)
            if setn.get() != val or widget is not root:
                ops.append(operations.OperationSettingSet(setn, val))

    addOps(root, presetPageSize(doc, preset, reference))
    for page in pages:
        s = page.settings
        if not (s.get('width').isDefault() and s.get('height').isDefault()):
            addOps(page, presetPageSize(doc, preset, page))

    return operations.OperationMultiple(
        ops, descr=_('apply export preset'))
