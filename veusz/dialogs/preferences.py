#    Copyright (C) 2006 Jeremy S. Sanders
#    Email: Jeremy Sanders <jeremy@jeremysanders.net>
#    Changed by the NCCU Schultz Lab in 2026 (see the git history for details).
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

from .. import qtall as qt
from .. import setting
from .. import utils
from .. import document
from .veuszdialog import VeuszDialog

def _(text, disambiguation=None, context="PrefsDialog"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# names for display of colors and a longer description
color_names = {
    'page': (
        _('Page'), _('Page background color')),
    'error': (
        _('Error'), _('Color for errors')),
    'command': (
        _('Console command'), _('Commands in the console window color')),
    'cntrlline': (
        _('Control line'), _('Color of lines controlling widgets')),
    'cntrlcorner': (
        _('Control corner'), _('Color of corners controlling widgets')),
}

# list of color schemes and system names
color_schemes = [
    ('default', _('System default')),
    ('system-light', _('System light mode')),
    ('system-dark', _('System dark mode')),
    ('breeze-light', _('Breeze light')),
    ('breeze-dark', _('Breeze dark')),
]

class FigureExportTab(qt.QWidget):
    """Preferences for copying pages as pictures and for the list of
    export presets."""

    columns = ('name', 'width', 'height', 'format', 'dpi')

    def __init__(self, parent=None):
        qt.QWidget.__init__(self, parent)
        setdb = setting.settingdb
        layout = qt.QVBoxLayout(self)

        # copying a page as a picture
        copygrp = qt.QGroupBox(_('Copy page as picture'))
        form = qt.QFormLayout(copygrp)
        self.copyModeCombo = qt.QComboBox()
        for val, text in document.pageclipboard.copy_modes:
            self.copyModeCombo.addItem(text, val)
        idx = self.copyModeCombo.findData(
            setdb.get('copy_picture_formats', 'both'))
        self.copyModeCombo.setCurrentIndex(max(idx, 0))
        self.copyModeCombo.setToolTip(_(
            'What to put on the clipboard. If a program pastes the '
            'bitmap when a vector picture is wanted, choose vector only.'))
        form.addRow(_('Put on clipboard'), self.copyModeCombo)
        self.copyDPISpin = qt.QSpinBox()
        self.copyDPISpin.setRange(50, 2400)
        self.copyDPISpin.setSingleStep(50)
        self.copyDPISpin.setSuffix(_(' dpi'))
        self.copyDPISpin.setValue(int(setdb.get('copy_picture_DPI', 300)))
        form.addRow(_('Bitmap resolution'), self.copyDPISpin)
        layout.addWidget(copygrp)

        # export presets
        presetgrp = qt.QGroupBox(_('Export presets'))
        vlayout = qt.QVBoxLayout(presetgrp)
        label = qt.QLabel(_(
            'A preset sets the page size, file format and resolution '
            'together from the export dialog. Leave the height empty to '
            'keep the shape of the page. Sizes are given as 8.25cm, '
            '3.25in, 83mm or 240pt.'))
        label.setWordWrap(True)
        vlayout.addWidget(label)
        self.presetTable = qt.QTableWidget(0, len(self.columns))
        self.presetTable.setHorizontalHeaderLabels([
            _('Name'), _('Width'), _('Height'), _('Format'),
            _('Resolution (dpi)')])
        self.presetTable.horizontalHeader().setSectionResizeMode(
            0, qt.QHeaderView.ResizeMode.Stretch)
        self.presetTable.verticalHeader().hide()
        self.presetTable.setSelectionBehavior(
            qt.QAbstractItemView.SelectionBehavior.SelectRows)
        vlayout.addWidget(self.presetTable)
        hlayout = qt.QHBoxLayout()
        for text, slot in (
                (_('Add'), self.addClicked),
                (_('Remove'), self.removeClicked),
                (_('Restore defaults'), self.defaultsClicked)):
            button = qt.QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            hlayout.addWidget(button)
        hlayout.addStretch(1)
        vlayout.addLayout(hlayout)
        layout.addWidget(presetgrp)

        self.setPresets(document.exportpresets.getPresets())

    def setPresets(self, presets):
        """Show the presets in the table."""
        self.presetTable.setRowCount(0)
        for preset in presets:
            self.addRow(preset)

    def addRow(self, preset):
        """Add a preset to the end of the table."""
        row = self.presetTable.rowCount()
        self.presetTable.insertRow(row)
        for col, key in enumerate(self.columns):
            val = preset.get(key, '')
            if key == 'dpi':
                val = str(val) if val else ''
            self.presetTable.setItem(row, col, qt.QTableWidgetItem(val))
        return row

    def addClicked(self):
        row = self.addRow({
            'name': _('New preset'), 'width': '8cm', 'height': '',
            'format': 'png', 'dpi': 300})
        self.presetTable.setCurrentCell(row, 0)
        self.presetTable.editItem(self.presetTable.item(row, 0))

    def removeClicked(self):
        rows = sorted(
            {idx.row() for idx in self.presetTable.selectedIndexes()},
            reverse=True)
        for row in rows:
            self.presetTable.removeRow(row)

    def defaultsClicked(self):
        self.setPresets(document.exportpresets.default_presets)

    def getPresets(self):
        """Return the list of presets in the table (not validated)."""
        out = []
        for row in range(self.presetTable.rowCount()):
            raw = {}
            for col, key in enumerate(self.columns):
                item = self.presetTable.item(row, col)
                raw[key] = item.text() if item is not None else ''
            if not any(v.strip() for v in raw.values()):
                # ignore blank rows
                continue
            if raw['dpi'].strip() == '':
                raw['dpi'] = 0
            out.append(document.exportpresets.cleanPreset(raw))
        return out

    def validate(self):
        """Return text of an error in the presets, or None."""
        names = set()
        for preset in self.getPresets():
            err = document.exportpresets.validatePreset(preset)
            if err:
                return err
            if preset['name'] in names:
                return _('Two presets are called %s') % preset['name']
            names.add(preset['name'])
        return None

    def save(self):
        """Write the settings."""
        setdb = setting.settingdb
        setdb['copy_picture_formats'] = self.copyModeCombo.currentData()
        setdb['copy_picture_DPI'] = self.copyDPISpin.value()
        presets = self.getPresets()
        defaults = [
            document.exportpresets.cleanPreset(p)
            for p in document.exportpresets.default_presets]
        if presets == defaults:
            # follow the shipped list while it is not edited
            if document.exportpresets.SETTING_KEY in setdb:
                del setdb[document.exportpresets.SETTING_KEY]
        else:
            document.exportpresets.setPresets(presets)

class PreferencesDialog(VeuszDialog):
    """Preferences dialog."""

    def __init__(self, mainwindow):
        """Setup dialog."""
        VeuszDialog.__init__(self, mainwindow, 'preferences.ui', modal=True)

        self.plotwindow = mainwindow.plot

        # for ease of use
        setdb = setting.settingdb

        # copying pages as pictures and export presets
        self.figureExportTab = FigureExportTab()
        self.tabWidget.addTab(self.figureExportTab, _('Figure export'))

        # view settings
        self.antialiasCheck.setChecked( setdb['plot_antialias'] )
        self.englishCheck.setChecked( setdb['ui_english'] )
        for intv in self.plotwindow.updateintervals:
            self.intervalCombo.addItem(intv[1])
        index = [i[0] for i in self.plotwindow.updateintervals].index(
            setdb['plot_updatepolicy'])
        self.intervalCombo.setCurrentIndex(index)
        self.threadSpinBox.setValue( setdb['plot_numthreads'] )
        self.undoDepthSpinBox.setValue( setdb['undo_depth'] )
        self.fitReportShowCheck.setChecked( setdb['fit_report_autoshow'] )
        self.fitVerboseCheck.setChecked( setdb['fit_verbose'] )
        self.translationEdit.setText( setdb['translation_file'] )
        self.translationBrowseButton.clicked.connect(
            self.translationBrowseClicked)

        # use cwd for file dialogs
        (
            self.dirDocCWDRadio if setdb['dirname_usecwd']
            else self.dirDocPrevRadio
        ).click()

        # add import paths
        self.docFileAddImportPaths.setChecked( setdb['docfile_addimportpaths'] )

        # exporting documents
        {
            'doc': self.dirExportDocRadio,
            'cwd': self.dirExportCWDRadio,
            'prev': self.dirExportPrevRadio,
        }[setdb.get('dirname_export_location')].click()

        # templates when exporting
        self.exportTemplSingleEdit.setText(setdb['export_template_single'])
        self.exportTemplMultiEdit.setText(setdb['export_template_multi'])

        # set icon size
        self.iconSizeCombo.setCurrentIndex(
            self.iconSizeCombo.findText(
                str(setdb['toolbar_size'])))

        # default stylesheet
        self.styleLineEdit.setText(setdb['stylesheet_default'])
        self.styleBrowseButton.clicked.connect(self.styleBrowseClicked)

        # default custom settings
        self.customLineEdit.setText(setdb['custom_default'])
        self.customBrowseButton.clicked.connect(self.customBrowseClicked)

        # for plugins
        plugins = list( setdb.get('plugins', []) )
        self.pluginmodel = qt.QStringListModel(plugins)
        self.pluginList.setModel(self.pluginmodel)
        self.pluginAddButton.clicked.connect(self.pluginAddClicked)
        self.pluginRemoveButton.clicked.connect(self.pluginRemoveClicked)

        # specifics for color tab
        self.setupColorTab()

        # for point picker
        self.pickerToConsoleCheck.setChecked( setdb['picker_to_console'] )
        self.pickerToClipboardCheck.setChecked( setdb['picker_to_clipboard'] )
        self.pickerSigFigs.setValue( setdb['picker_sig_figs'] )

        # python path
        self.externalPythonPath.setText(setdb['external_pythonpath'])
        self.externalGhostscript.setText(setdb['external_ghostscript'])
        self.externalGhostscriptBrowse.clicked.connect(
            self.externalGhostscriptBrowseClicked)
        self.externalNewVerCheck.setChecked(setdb['vercheck_disabled'])
        if utils.disableVersionChecks:
            self.externalNewVerCheck.setEnabled(False)
        self.externalFeedbackCheck.setChecked(setdb['feedback_disabled'])
        if utils.disableFeedback:
            self.externalFeedbackCheck.setEnabled(False)

        # security
        self.securityDirList.addItems(setdb['secure_dirs'])
        self.securityDirList.itemSelectionChanged.connect(
            self.securityDirListSelection)
        self.securityDirAdd.clicked.connect(self.securityDirAddClicked)
        self.securityDirRemove.clicked.connect(self.securityDirRemoveClicked)

    def setupColorTab(self):
        """Initialise color tab
        this makes a grid of controls for each color
        consisting of label, isdefault check and change color button."""

        setdb = setting.settingdb

        # dark mode
        scheme = setdb['color_scheme']
        idx = 0
        for i, (name, usertext) in enumerate(color_schemes):
            self.colorSchemeCombo.addItem(usertext)
            if name == scheme:
                idx = i
        self.colorSchemeCombo.setCurrentIndex(idx)

        # theme
        themes = sorted(list(document.colors.colorthemes))
        self.colorThemeDefCombo.addItems(themes)
        self.colorThemeDefCombo.setCurrentIndex(
            themes.index(setdb['colortheme_default']))

        # UI colors
        self.chosencolors = {}
        self.colorbutton = {}
        self.colordefaultcheck = {}
        layout = qt.QGridLayout()
        for row, colname in enumerate(setdb.colors):
            isdefault, colval = setting.settingdb['color_%s' % colname]
            self.chosencolors[colname] = qt.QColor(colval)

            # label
            name, tooltip = color_names[colname]
            label = qt.QLabel(name)
            label.setToolTip(tooltip)
            layout.addWidget(label, row, 0)

            # is default check
            defcheck = qt.QCheckBox(_("Default"))
            defcheck.setToolTip(
                _("Use the default color instead of the one chosen here"))
            layout.addWidget(defcheck, row, 1)
            self.colordefaultcheck[colname] = defcheck
            defcheck.setChecked(isdefault)

            # connect button to method to change color
            button = self.colorbutton[colname] = qt.QPushButton()
            def getcolclick(cname):
                # double function to get around colname changing
                return lambda: self.colorButtonClicked(cname)
            button.clicked.connect(getcolclick(colname))
            layout.addWidget(button, row, 2)

        self.colorUIWidget.setLayout(layout)

        self.updateButtonColors()

    def colorButtonClicked(self, cname):
        """Open color dialog if color button clicked."""
        retcolor = qt.QColorDialog.getColor( self.chosencolors[cname], self )
        if retcolor.isValid():
            self.chosencolors[cname] = retcolor
            self.updateButtonColors()

    def updateButtonColors(self):
        """Update color icons on color buttons."""
        for name, val in self.chosencolors.items():
            pixmap = qt.QPixmap(16, 16)
            pixmap.fill(val)
            self.colorbutton[name].setIcon( qt.QIcon(pixmap) )

    def showFigureExportTab(self):
        """Bring the figure export tab to the front."""
        self.tabWidget.setCurrentWidget(self.figureExportTab)

    def accept(self):
        """Keep settings if okay pressed."""

        err = self.figureExportTab.validate()
        if err:
            self.showFigureExportTab()
            qt.QMessageBox.warning(self, _("Error - Veusz"), err)
            return

        qt.QDialog.accept(self)
        self.figureExportTab.save()

        # view settings
        setdb = setting.settingdb
        setdb['plot_updatepolicy'] = (
            self.plotwindow.updateintervals[self.intervalCombo.currentIndex()][0] )
        setdb['plot_antialias'] = self.antialiasCheck.isChecked()
        setdb['ui_english'] = self.englishCheck.isChecked()
        setdb['plot_numthreads'] = self.threadSpinBox.value()
        setdb['undo_depth'] = self.undoDepthSpinBox.value()
        setdb['fit_report_autoshow'] = self.fitReportShowCheck.isChecked()
        setdb['fit_verbose'] = self.fitVerboseCheck.isChecked()
        setdb['translation_file'] = self.translationEdit.text()

        # use cwd
        setdb['dirname_usecwd'] = self.dirDocCWDRadio.isChecked()
        setdb['docfile_addimportpaths'] = self.docFileAddImportPaths.isChecked()

        # add import paths
        setdb['docfile_addimportpaths'] = self.docFileAddImportPaths.isChecked()

        for radio, val in (
                (self.dirExportDocRadio, 'doc'),
                (self.dirExportCWDRadio, 'cwd'),
                (self.dirExportPrevRadio, 'prev'),
        ):
            if radio.isChecked():
                setdb['dirname_export_location'] = val

        # templates for exporting
        setdb['export_template_single'] = self.exportTemplSingleEdit.text().strip()
        setdb['export_template_multi'] = self.exportTemplMultiEdit.text().strip()

        # update icon size if necessary
        iconsize = int( self.iconSizeCombo.currentText() )
        if iconsize != setdb['toolbar_size']:
            setdb['toolbar_size'] = iconsize
            for widget in self.parent().children(): # find toolbars
                if isinstance(widget, qt.QToolBar):
                    widget.setIconSize( qt.QSize(iconsize, iconsize) )

        # new document settings
        setdb['stylesheet_default'] = self.styleLineEdit.text()
        setdb['custom_default'] = self.customLineEdit.text()

        # color theme
        setdb['colortheme_default'] = self.colorThemeDefCombo.currentText()

        # UI colors
        idx = self.colorSchemeCombo.currentIndex()
        setdb['color_scheme'] = color_schemes[idx][0]

        for name, color in self.chosencolors.items():
            isdefault = self.colordefaultcheck[name].isChecked()
            colorname = color.name()
            setdb['color_' + name] = (isdefault, colorname)

        # plugins
        plugins = self.pluginmodel.stringList()
        setdb['plugins'] = plugins

        # picker
        setdb['picker_to_clipboard'] = self.pickerToClipboardCheck.isChecked()
        setdb['picker_to_console'] = self.pickerToConsoleCheck.isChecked()
        setdb['picker_sig_figs'] = self.pickerSigFigs.value()

        # python path
        setdb['external_pythonpath'] = self.externalPythonPath.text()
        # where to find ghostscript
        setdb['external_ghostscript'] = self.externalGhostscript.text()
        # version updates and feedback (not written when the feature is
        # switched off in this build, so the user's own choice is kept)
        if self.externalNewVerCheck.isEnabled():
            setdb['vercheck_disabled'] = self.externalNewVerCheck.isChecked()
        if self.externalFeedbackCheck.isEnabled():
            setdb['feedback_disabled'] = self.externalFeedbackCheck.isChecked()

        # security
        setdb['secure_dirs'] = [
            self.securityDirList.item(i).text()
            for i in range(self.securityDirList.count())
        ]

        self.plotwindow.updatePlotSettings()

        # write settings out now, rather than wait until the end
        setdb.writeSettings()

    def translationBrowseClicked(self):
        """Browse for a translation."""
        filename = self.parent().fileOpenDialog(
            [_('Translation file (*.qm)')], _('Choose translation file'))
        if filename:
            self.translationEdit.setText(filename)

    def styleBrowseClicked(self):
        """Browse for a stylesheet."""
        filename = self.parent().fileOpenDialog(
            [_('Veusz stylesheet (*.vst)')], _('Choose stylesheet'))
        if filename:
            self.styleLineEdit.setText(filename)

    def customBrowseClicked(self):
        """Browse for a custom definitons."""
        filename = self.parent().fileOpenDialog(
            [_('Veusz document (*.vsz)')], _('Choose custom definitons'))
        if filename:
            self.customLineEdit.setText(filename)

    def pluginAddClicked(self):
        """Add a new plugin."""
        filename = self.parent().fileOpenDialog(
            [_('Python scripts (*.py)')], _('Choose plugin'))
        if filename:
            self.pluginmodel.insertRows(0, 1)
            self.pluginmodel.setData(
                self.pluginmodel.index(0), filename)

    def pluginRemoveClicked(self):
        """Remove selected plugin."""
        sel = self.pluginList.selectionModel().currentIndex()
        if sel.isValid():
            self.pluginmodel.removeRow( sel.row() )

    def externalGhostscriptBrowseClicked(self):
        """Choose a ghostscript executable."""

        filename = self.parent().fileOpenDialog(
            [_('All files (*)')], _('Choose ghostscript executable'))
        if filename:
            self.externalGhostscript.setText(filename)

    def securityDirListSelection(self):
        """Hide or show remove button."""
        self.securityDirRemove.setEnabled(
            len(self.securityDirList.selectedItems())>0)

    def securityDirAddClicked(self):
        """Add a secure directory."""

        dirname = qt.QFileDialog.getExistingDirectory(
            self, _('Choose secure directory to add'))
        if dirname:
            self.securityDirList.addItem(dirname)

    def securityDirRemoveClicked(self):
        """Remove a secure directory."""

        for item in self.securityDirList.selectedItems():
            self.securityDirList.takeItem(self.securityDirList.row(item))
