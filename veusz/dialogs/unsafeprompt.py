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

"""Ask whether to run potentially unsafe code from a style sheet or
custom definitions file, and load such files with that question."""

import os.path

from .. import qtall as qt
from .. import document

def _(text, disambiguation=None, context="UnsafePrompt"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

def askUnsafeFile(parent, filename):
    """Ask the user whether to run potentially unsafe code in the file.
    Returns True if they agree."""
    with_cursor = qt.QApplication.overrideCursor() is not None
    if with_cursor:
        qt.QApplication.setOverrideCursor(qt.Qt.CursorShape.ArrowCursor)
    try:
        answer = qt.QMessageBox.warning(
            parent,
            _("Potentially unsafe code - Veusz"),
            _("<p><b>The file '%s' contains potentially unsafe code</b></p>"
              "<p>Directory: '%s'</p>"
              "<p>This file could damage your computer or data "
              "as it can contain arbitrary code. Only allow it if the "
              "file was made by you or a trusted source.</p>") % (
                  os.path.basename(filename),
                  os.path.dirname(os.path.abspath(filename))),
            qt.QMessageBox.StandardButton.Yes |
            qt.QMessageBox.StandardButton.No,
            qt.QMessageBox.StandardButton.No)
    finally:
        if with_cursor:
            qt.QApplication.restoreOverrideCursor()
    return answer == qt.QMessageBox.StandardButton.Yes

def loadFileChecked(parent, doc, filename, custom=False):
    """Load a style sheet (or custom definitions, if custom is True)
    into doc, asking before running potentially unsafe code.

    Raises EnvironmentError if the file cannot be read, or
    RuntimeError (document.LoadError) if it cannot be run.
    """
    opclass = (
        document.OperationLoadCustom if custom
        else document.OperationLoadStyleSheet)
    doc.applyOperation(opclass(
        filename, callbackunsafe=lambda: askUnsafeFile(parent, filename)))
