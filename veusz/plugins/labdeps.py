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

"""Shared helpers for the lab plugins.

Lab plugins live in their own modules (``labtools.py`` now, and later
``labimport.py``, ``labsignal.py`` ...) and go under a "Lab" submenu so
they are easy to tell apart from the built-in operations.

Optional packages
-----------------

Some lab plugins need packages that Veusz itself does not depend on,
such as openpyxl or scipy. Veusz must start without them, so a plugin
module must never import one at module level. Instead:

* call :func:`require` inside the plugin's ``apply``, ``updateDatasets``,
  ``doImport`` or ``getPreview``. It returns the module, or raises the
  plugin's own exception type with a message saying which package is
  missing and how to install it;

* wrap the plugin's description in :func:`describe`, so the menu tooltip
  and the plugin dialog say "needs package X" up front when X is missing.

Example::

    class MyPlugin(DatasetPlugin):
        menu = (LAB_MENU, 'Do something')
        description_short = describe('Do something useful', 'scipy')

        def updateDatasets(self, fields, helper):
            scipy = require('scipy', 'Do something', DatasetPluginException)
            ...
"""

import importlib

from .. import qtall as qt

def _(text, disambiguation=None, context='LabPlugins'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# name of the submenu holding the lab dataset and tools plugins
LAB_MENU = _('Lab')

# optional packages the lab plugins know about:
#   import name -> (pip package name, what it is used for)
KNOWN_PACKAGES = {
    'openpyxl': ('openpyxl', 'Excel .xlsx files'),
    'scipy': ('scipy', 'fitting, filters and signal processing'),
    'pzfx': ('pzfx', 'Prism .pzfx files'),
}

# cache of import attempts: name -> module or None
_cache = {}

def pipName(name):
    """Name of the package to give to pip for module name."""
    return KNOWN_PACKAGES.get(name, (name,))[0]

def optional(name):
    """Import and return the module name, or None if it is not installed.

    The result is cached, so this is cheap to call often.
    """
    if name not in _cache:
        try:
            _cache[name] = importlib.import_module(name)
        except ImportError:
            _cache[name] = None
    return _cache[name]

def available(*names):
    """Are all of the modules given installed?"""
    return all(optional(n) is not None for n in names)

def missing(*names):
    """List of the modules given that are not installed."""
    return [n for n in names if optional(n) is None]

def missingMessage(name, what=None):
    """Message telling the user to install a missing package."""
    pip = pipName(name)
    if what:
        return _("%s needs package %s: pip install %s") % (what, name, pip)
    return _("Needs package %s: pip install %s") % (name, pip)

def require(name, what=None, exception=ImportError):
    """Import and return module name.

    If it is missing, raise exception (normally the plugin's own
    exception class, so Veusz shows the message in a dialog box)
    with a message naming the package and how to install it.
    """
    mod = optional(name)
    if mod is None:
        raise exception(
            missingMessage(name, what) + ' ' + _("(then restart Veusz)"))
    return mod

def describe(text, *names):
    """Return a plugin description, noting any missing packages.

    Evaluated when the plugin module is imported, which is fine as
    the user needs to restart Veusz after installing a package anyway.
    """
    miss = missing(*names)
    if not miss:
        return text
    return '%s (%s)' % (
        text, '; '.join(missingMessage(n) for n in miss))

def resetCache():
    """Forget earlier import attempts (used by the tests)."""
    _cache.clear()
