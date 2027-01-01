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

"""A dock window showing a report on the fits in the document."""

import csv

from .. import qtall as qt
from .. import setting
from .. import utils
from ..widgets.fit import Fit, fitnotifier

def _(text, disambiguation=None, context="FitReportWindow"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class FitReportDock(qt.QDockWidget):
    """Read-only report on a fit widget: parameters with standard
    errors, goodness of fit and the correlation matrix.

    It is updated whenever a fit is run or the document changes.
    """

    def __init__(self, thedocument, mainwin, *args):
        qt.QDockWidget.__init__(self, *args)
        self.setWindowTitle(_("Fit report - Veusz"))
        self.setObjectName("veuszfitreportwindow")

        self.document = thedocument
        self.mainwin = mainwin

        # path of the fit widget shown
        self.path = None
        # what the shown report was made from, to skip rebuilding it
        # when an unrelated part of the document changes
        self._lastkey = None

        w = qt.QWidget(self)
        layout = qt.QVBoxLayout(w)
        layout.setContentsMargins(2, 2, 2, 2)

        # choose between the fits in the document
        self.fitcombo = qt.QComboBox(w)
        self.fitcombo.setToolTip(_('Fit to show the report for'))
        self.fitcombo.activated.connect(self.slotComboActivated)
        layout.addWidget(self.fitcombo)

        self.text = qt.QPlainTextEdit(w)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(qt.QPlainTextEdit.LineWrapMode.NoWrap)
        font = qt.QFontDatabase.systemFont(
            qt.QFontDatabase.SystemFont.FixedFont)
        self.text.setFont(font)
        layout.addWidget(self.text)

        buttons = qt.QHBoxLayout()
        self.copybutton = qt.QPushButton(_('Copy'), w)
        self.copybutton.setToolTip(_('Copy the report to the clipboard as text'))
        self.copybutton.clicked.connect(self.slotCopy)
        buttons.addWidget(self.copybutton)
        self.savebutton = qt.QPushButton(_('Save as CSV...'), w)
        self.savebutton.setToolTip(
            _('Save the report as a CSV file to open in a spreadsheet'))
        self.savebutton.clicked.connect(self.slotSave)
        buttons.addWidget(self.savebutton)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.setWidget(w)

        thedocument.signalModified.connect(self.slotDocModified)
        thedocument.sigWiped.connect(self.slotDocModified)
        fitnotifier.sigFitted.connect(self.slotFitted)

        self.updateReport()

    def fitWidgets(self):
        """Return list of the fit widgets in the document."""
        out = []
        def walk(widget):
            if isinstance(widget, Fit):
                out.append(widget)
            for child in widget.children:
                walk(child)
        walk(self.document.basewidget)
        return out

    def currentWidget(self):
        """Fit widget currently shown, or None."""
        for w in self.fitWidgets():
            if w.path == self.path:
                return w
        return None

    def reportText(self):
        """Text of the report shown."""
        return self.text.toPlainText()

    def _reportKey(self, fits):
        """Something that changes whenever the report would."""
        key = [self.path]
        for w in fits:
            name = w.statsDatasetName()
            key.append((
                w.path, id(self.document.data.get(name)) if name else None,
                w.settings.fitResult, w.isFitStale()))
        return tuple(key)

    def updateReport(self):
        """Update the list of fits and the text."""

        fits = self.fitWidgets()
        key = self._reportKey(fits)
        if key == self._lastkey:
            return
        paths = [w.path for w in fits]

        if self.path not in paths:
            # prefer a fit which has results
            self.path = None
            for w in fits:
                if w.getFitResult() is not None:
                    self.path = w.path
                    break
            else:
                if paths:
                    self.path = paths[0]

        if paths != [
                self.fitcombo.itemText(i)
                for i in range(self.fitcombo.count())]:
            self.fitcombo.clear()
            self.fitcombo.addItems(paths)
        if self.path is not None:
            self.fitcombo.setCurrentIndex(paths.index(self.path))
        self.fitcombo.setEnabled(len(paths) > 0)

        widget = self.currentWidget()
        report = ''
        if widget is None:
            text = _(
                'There are no fits in this document.\n\n'
                'Add a fit widget to a graph, then choose "Fit function" '
                'to see the fitted parameters and their errors here.')
        else:
            report = widget.getFitReport()
            text = report
            if not report:
                text = _(
                    'No fit has been done for %s yet.\n\n'
                    'Select it and choose "Fit function" to see the '
                    'fitted parameters and their errors here.') % self.path

        if text != self.text.toPlainText():
            self.text.setPlainText(text)
        self.copybutton.setEnabled(bool(report))
        self.savebutton.setEnabled(bool(report))
        self._lastkey = self._reportKey(fits)

    def showWidget(self, widget):
        """Show the report for the fit widget given."""
        self.path = widget.path
        self._lastkey = None
        self.updateReport()

    def slotDocModified(self, *args):
        """Document changed."""
        if self.isVisible():
            self.updateReport()

    def showEvent(self, event):
        """Catch up with changes made while hidden."""
        qt.QDockWidget.showEvent(self, event)
        self.updateReport()

    def slotComboActivated(self, index):
        """User chooses a different fit."""
        self.path = self.fitcombo.itemText(index)
        self._lastkey = None
        self.updateReport()

    def slotFitted(self, widget):
        """A fit was run: show its report."""
        if widget.document is not self.document:
            return
        self.showWidget(widget)
        if not setting.settingdb['fit_report_autoshow']:
            return
        if self.isHidden() and self.mainwin is not None:
            self.show()
        self.raise_()

    def selectedWidgets(self, widgets, *args):
        """Follow the selection in the editing window."""
        for w in widgets:
            if isinstance(w, Fit):
                self.showWidget(w)
                break

    def slotCopy(self):
        """Copy report to the clipboard."""
        qt.QApplication.clipboard().setText(self.reportText())

    def saveCSV(self, filename):
        """Write the report shown as a CSV file."""
        widget = self.currentWidget()
        result = None if widget is None else widget.getFitResult()
        if result is None:
            return False
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows(utils.fitstats.reportTable(result))
        return True

    def slotSave(self):
        """Ask for a filename and save the report as CSV."""
        if self.currentWidget() is None:
            return
        filename, _filt = qt.QFileDialog.getSaveFileName(
            self, _('Save fit report - Veusz'), 'fit-report.csv',
            _('CSV files (*.csv)'))
        if not filename:
            return
        try:
            self.saveCSV(filename)
        except EnvironmentError as e:
            qt.QMessageBox.critical(
                self, _('Error - Veusz'),
                _('Could not save the report:\n%s') % e)
