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

"""General lab dataset plugins, under Data -> Operations -> Lab.

  * Scale to range: min-max scaling of a dataset onto a new range,
    by default 0 to 1 (handy for comparing spectra of different
    intensities).

These use numpy only.
"""

import numpy as N

from .. import qtall as qt
from . import field
from .datasetplugin import (
    DatasetPlugin, DatasetPluginException, Dataset1D,
    datasetpluginregistry)
from .labdeps import LAB_MENU

def _(text, disambiguation=None, context='DatasetPlugin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class ScaleToRangePlugin(DatasetPlugin):
    """Scale a dataset linearly so its minimum and maximum hit a range."""

    menu = (LAB_MENU, _('Scale to range'),)
    name = 'Lab scale to range'
    description_short = _('Scale a dataset so it runs from one value '
                          'to another (default 0 to 1)')
    description_full = _(
        'Scale a dataset linearly so that its smallest finite value '
        'becomes the new minimum and its largest becomes the new maximum '
        '(by default 0 and 1). Error bars are scaled by the same factor. '
        'Non-finite values are left as they are.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_in', _('Input dataset')),
            field.FieldFloat('newmin', _('New minimum'), default=0.),
            field.FieldFloat('newmax', _('New maximum'), default=1.),
            field.FieldDataset('ds_out', _('Output dataset name')),
        ]

    def getDatasets(self, fields):
        """Return the output dataset."""
        if not fields['ds_out'] or not fields['ds_out'].strip():
            raise DatasetPluginException(_('Invalid output dataset name'))
        self.dsout = Dataset1D(fields['ds_out'])
        return [self.dsout]

    def updateDatasets(self, fields, helper):
        """Compute the scaled dataset."""
        inds = helper.getDataset(fields['ds_in'])
        data = N.array(inds.data, dtype=N.float64)

        finite = data[N.isfinite(data)]
        if len(finite) == 0:
            raise DatasetPluginException(
                _('Input dataset has no finite values'))
        lo, hi = finite.min(), finite.max()
        if hi == lo:
            raise DatasetPluginException(
                _('Input dataset is constant, so it cannot be scaled'))

        factor = (fields['newmax'] - fields['newmin']) / (hi - lo)
        out = (data - lo) * factor + fields['newmin']

        def scaleerr(err):
            return None if err is None else err * factor
        serr = None if inds.serr is None else N.abs(inds.serr * factor)
        perr, nerr = scaleerr(inds.perr), scaleerr(inds.nerr)
        # a negative factor flips the data, so the positive and
        # negative error bars swap sides (keeping their signs right)
        if factor < 0:
            perr, nerr = nerr, perr

        self.dsout.update(data=out, serr=serr, perr=perr, nerr=nerr)

datasetpluginregistry += [
    ScaleToRangePlugin,
]
