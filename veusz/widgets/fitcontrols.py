#    Copyright (C) 2026 Schultz Lab, NCCU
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

"""Settings and their controls used only by the fit widget:

FitBounds: limits and fixed flags for the fit parameters, edited in a
 small table with one row per parameter.

FitPreset: name of a preset model function, chosen from a menu which
 also saves and removes the user's own presets.
"""

import math

from .. import qtall as qt
from .. import setting
from .. import utils
from ..setting.controls import styleClear, styleError
from ..setting.settingdb import ui_floattostring, ui_stringtofloat
from ..utils import fitpresets

def _(text, disambiguation=None, context='Fit'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class FitBounds(setting.Setting):
    """Limits on fit parameters.

    The value is a dict of parameter name -> dict with any of the
    keys 'min' (float), 'max' (float) and 'fixed' (True), for example
      {'w': {'min': 0.0}, 'eta': {'min': 0.0, 'max': 1.0},
       'y0': {'fixed': True}}
    Parameters without limits are left out.
    """

    typename = 'fit-bounds'

    def normalize(self, val):
        if type(val) != dict:
            raise utils.InvalidType

        out = {}
        for name, bound in val.items():
            if not isinstance(name, str) or type(bound) != dict:
                raise utils.InvalidType
            if set(bound) - {'min', 'max', 'fixed'}:
                raise utils.InvalidType
            new = {}
            for key in ('min', 'max'):
                v = bound.get(key)
                if v is None:
                    continue
                if type(v) not in (float, int) or not math.isfinite(v):
                    raise utils.InvalidType
                new[key] = float(v)
            if bound.get('fixed'):
                new['fixed'] = True
            if new:
                out[name] = new
        return out

    def toUIText(self):
        lines = []
        for name in sorted(self.val):
            bound = self.val[name]
            parts = [
                '%s=%s' % (key, ui_floattostring(bound[key]))
                for key in ('min', 'max') if key in bound]
            if bound.get('fixed'):
                parts.append('fixed')
            lines.append('%s: %s' % (name, ' '.join(parts)))
        return '\n'.join(lines)

    def fromUIText(self, text):
        """Convert from lines like "a: min=0 max=1 fixed"."""
        out = {}
        for line in text.split('\n'):
            line = line.strip()
            if not line:
                continue
            name, sep, rest = line.partition(':')
            if not sep or not name.strip():
                raise utils.InvalidType
            bound = {}
            for part in rest.replace(',', ' ').split():
                if part == 'fixed':
                    bound['fixed'] = True
                    continue
                key, sep, num = part.partition('=')
                if key not in ('min', 'max') or not sep:
                    raise utils.InvalidType
                try:
                    bound[key] = ui_stringtofloat(num)
                except ValueError:
                    raise utils.InvalidType
            out[name.strip()] = bound
        return self.normalize(out)

    def makeControl(self, *args):
        return FitBoundsControl(self, *args)

class FitPreset(setting.Str):
    """Name of a preset function for the fit widget."""

    typename = 'fit-preset'

    def makeControl(self, *args):
        return FitPresetControl(self, *args)

class FitBoundsControl(qt.QTableWidget):
    """Table of minimum, maximum and fixed for each fit parameter."""

    sigSettingChanged = qt.pyqtSignal(qt.QObject, object, object)

    COL_MIN, COL_MAX, COL_FIXED = 0, 1, 2

    def __init__(self, setn, parent):
        qt.QTableWidget.__init__(self, 0, 3, parent)
        self.setting = setn
        self._updating = False

        self.setHorizontalHeaderLabels([_('Min'), _('Max'), _('Fixed')])
        hdr = self.horizontalHeader()
        hdr.setSectionResizeMode(
            self.COL_MIN, qt.QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(
            self.COL_MAX, qt.QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(
            self.COL_FIXED, qt.QHeaderView.ResizeMode.ResizeToContents)
        self.verticalHeader().setDefaultSectionSize(
            self.fontMetrics().height() + 8)
        self.setSelectionMode(
            qt.QAbstractItemView.SelectionMode.NoSelection)
        self.setVerticalScrollBarPolicy(
            qt.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(
            qt.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setToolTip(_(
            'Leave Min or Max empty for no limit. Tick Fixed to hold a '
            'parameter at its current value during the fit.'))

        # rows follow the parameters setting next to this one
        self.valuessetting = None
        try:
            self.valuessetting = setn.parent.get('values')
        except (AttributeError, KeyError):
            pass

        self.setting.setOnModified(self.onModified)
        if self.valuessetting is not None:
            self.valuessetting.setOnModified(self.onModified)

        self.fillTable()
        self.itemChanged.connect(self.slotItemChanged)

    def paramNames(self):
        """Names to show: the fit parameters if known."""
        if self.valuessetting is not None:
            try:
                return sorted(self.valuessetting.val)
            except Exception:
                pass
        return sorted(self.setting.val)

    def fillTable(self):
        """Rebuild the rows from the settings."""
        self._updating = True
        try:
            names = self.paramNames()
            bounds = self.setting.val
            self.setRowCount(len(names))
            self.setVerticalHeaderLabels(names)
            editable = not self.setting.readonly
            for row, name in enumerate(names):
                bound = bounds.get(name, {})
                for col, key in ((self.COL_MIN, 'min'), (self.COL_MAX, 'max')):
                    text = ''
                    if key in bound:
                        text = ui_floattostring(bound[key])
                    item = qt.QTableWidgetItem(text)
                    if not editable:
                        item.setFlags(
                            item.flags() & ~qt.Qt.ItemFlag.ItemIsEditable)
                    self.setItem(row, col, item)
                item = qt.QTableWidgetItem()
                flags = qt.Qt.ItemFlag.ItemIsEnabled
                if editable:
                    flags |= qt.Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(flags)
                item.setCheckState(
                    qt.Qt.CheckState.Checked if bound.get('fixed')
                    else qt.Qt.CheckState.Unchecked)
                self.setItem(row, self.COL_FIXED, item)
        finally:
            self._updating = False
        styleClear(self)
        self.updateHeight()

    def updateHeight(self):
        """Make the table just tall enough for its rows."""
        height = self.horizontalHeader().sizeHint().height()
        height += 2*self.frameWidth()
        for row in range(self.rowCount()):
            height += self.rowHeight(row)
        self.setFixedHeight(height)

    def tableValue(self):
        """Read the table. Raises utils.InvalidType on bad numbers."""
        out = {}
        for row in range(self.rowCount()):
            name = self.verticalHeaderItem(row).text()
            bound = {}
            for col, key in ((self.COL_MIN, 'min'), (self.COL_MAX, 'max')):
                text = self.item(row, col).text().strip()
                if text:
                    try:
                        bound[key] = ui_stringtofloat(text)
                    except ValueError:
                        raise utils.InvalidType
            fixed = self.item(row, self.COL_FIXED).checkState()
            if fixed == qt.Qt.CheckState.Checked:
                bound['fixed'] = True
            if ( 'min' in bound and 'max' in bound and
                 not bound['min'] < bound['max'] ):
                raise utils.InvalidType
            if bound:
                out[name] = bound
        return self.setting.normalize(out)

    def slotItemChanged(self, item):
        """A cell was edited or a box ticked."""
        if self._updating:
            return
        try:
            val = self.tableValue()
        except utils.InvalidType:
            styleError(self)
            return
        styleClear(self)
        if val != self.setting.val:
            self.sigSettingChanged.emit(self, self.setting, val)

    @qt.pyqtSlot()
    def onModified(self):
        """Called when the bounds or the parameters change."""
        self.fillTable()

class FitPresetControl(qt.QComboBox):
    """Menu of preset fit functions.

    Choosing a preset fills in the function, parameters and bounds of
    the fit widget in one undoable step. The entries at the bottom
    save the current function as a named preset or remove one.
    """

    sigSettingChanged = qt.pyqtSignal(qt.QObject, object, object)

    # item data marking the entries which are not presets
    SAVE, REMOVE, NONE = '\0save', '\0remove', ''

    def __init__(self, setn, parent):
        qt.QComboBox.__init__(self, parent)
        self.setting = setn
        self.setSizeAdjustPolicy(
            qt.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMaxVisibleItems(30)

        self.fillItems()
        self.setting.setOnModified(self.onModified)
        if setn.readonly:
            self.setEnabled(False)
        self.activated.connect(self.slotActivated)

    def fillItems(self):
        """List the built-in presets, the user's presets and commands."""
        self.blockSignals(True)
        self.clear()
        self.addItem(_('Custom function'), self.NONE)

        def addPreset(preset):
            self.addItem(preset.name, preset.name)
            tip = preset.descr
            if preset.function:
                tip = '%s\n%s' % (preset.function, tip)
            self.setItemData(
                self.count()-1, tip, qt.Qt.ItemDataRole.ToolTipRole)

        self.insertSeparator(self.count())
        for preset in fitpresets.BUILTIN:
            addPreset(preset)

        user = fitpresets.userPresets()
        if user:
            self.insertSeparator(self.count())
            for name in sorted(user):
                addPreset(user[name])

        self.insertSeparator(self.count())
        self.addItem(_('Save current function as preset...'), self.SAVE)
        if user:
            self.addItem(_('Remove a saved preset...'), self.REMOVE)

        self.showCurrent()
        self.blockSignals(False)

    def showCurrent(self):
        """Show the value of the setting."""
        idx = self.findData(self.setting.val)
        if idx < 0:
            # a preset saved on another computer
            idx = self.findData(self.NONE)
        self.setCurrentIndex(idx)

    def fitWidget(self):
        """The fit widget this setting belongs to, if any."""
        try:
            w = self.setting.getWidget()
        except AttributeError:
            return None
        return w if hasattr(w, 'applyPreset') else None

    def slotActivated(self, index):
        """An entry was chosen."""
        data = self.itemData(index)
        if data == self.SAVE:
            self.savePreset()
        elif data == self.REMOVE:
            self.removePreset()
        elif data == self.NONE:
            if self.setting.val != '':
                self.sigSettingChanged.emit(self, self.setting, '')
        else:
            widget = self.fitWidget()
            if widget is None:
                self.sigSettingChanged.emit(self, self.setting, data)
            else:
                widget.applyPreset(data)
        self.showCurrent()

    def savePreset(self):
        """Ask for a name and save the current function under it."""
        widget = self.fitWidget()
        if widget is None:
            return
        s = widget.settings
        name, ok = qt.QInputDialog.getText(
            self, _('Save preset'),
            _('Name for the preset (it is kept for all documents):'))
        name = name.strip()
        if not ok or not name:
            return
        if name in fitpresets.userPresets():
            res = qt.QMessageBox.question(
                self, _('Save preset'),
                _('Replace the saved preset "%s"?') % name)
            if res != qt.QMessageBox.StandardButton.Yes:
                return
        try:
            fitpresets.saveUserPreset(name, s.function, s.values, s.bounds)
        except ValueError as e:
            qt.QMessageBox.warning(self, _('Save preset'), str(e))
            return
        self.fillItems()
        self.sigSettingChanged.emit(self, self.setting, name)

    def removePreset(self):
        """Ask which saved preset to remove."""
        names = fitpresets.userNames()
        if not names:
            return
        name, ok = qt.QInputDialog.getItem(
            self, _('Remove preset'), _('Saved preset to remove:'),
            names, 0, False)
        if not ok or not name:
            return
        fitpresets.removeUserPreset(name)
        self.fillItems()
        if self.setting.val == name:
            self.sigSettingChanged.emit(self, self.setting, '')

    @qt.pyqtSlot()
    def onModified(self):
        """Called when the setting is changed elsewhere."""
        self.showCurrent()
