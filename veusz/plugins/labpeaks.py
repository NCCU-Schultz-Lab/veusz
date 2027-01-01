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

"""Baseline and peak plugins: from a raw spectrum to a peak table.

Dataset plugins, under Data -> Operations -> Lab (their outputs update
when the source data change):

  * Baseline: polynomial through anchor regions, asymmetric least
    squares (needs scipy) or rubber band. Gives the baseline and the
    corrected curve.
  * Find peaks: peak positions and heights as datasets to plot as
    markers (needs scipy).
  * Peak table: position, height, FWHM and area of each peak, as
    numeric datasets and as a text table.

Tools plugins, under Tools -> Lab:

  * Show peaks on graph: markers, position labels and the table.
  * Fit found peaks: add a fit of a sum of Gaussians or Lorentzians
    starting from the peak table.

The numerical routines at the top of the file take and return numpy
arrays and do not depend on the rest of Veusz. They expect x to be
sorted in increasing order and all values to be finite; the plugins
take care of that with sortedFinite().
"""

import re

import numpy as N

from .. import qtall as qt
from . import field
from .datasetplugin import (
    DatasetPlugin, DatasetPluginException, Dataset1D, DatasetText,
    datasetpluginregistry)
from .toolsplugin import (
    ToolsPlugin, ToolsPluginException, toolspluginregistry)
from .labdeps import LAB_MENU, describe, require

def _(text, disambiguation=None, context='LabPeaks'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

##############################################################################
# numerical routines

# FWHM of a Gaussian in units of its standard deviation
GAUSS_FWHM = 2.*N.sqrt(2.*N.log(2.))

_number = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'
_region_re = re.compile(
    r'\s*(%s)\s*(?::|\.\.|\bto\b)\s*(%s)\s*' % (_number, _number))

def parseRegions(text):
    """Convert text like '400:650, 1800:2000' to a list of (lo, hi).

    Ranges are low:high (or 'low to high', or low..high), separated by
    commas, semicolons or spaces. Raises ValueError for anything else.
    """
    regions = []
    for part in re.split(r'[,;]', text):
        pos = 0
        while part[pos:].strip():
            m = _region_re.match(part, pos)
            if not m:
                raise ValueError(
                    _("Cannot read range '%s': write ranges as "
                      "low:high, separated by commas") % part.strip())
            a, b = float(m.group(1)), float(m.group(2))
            regions.append((min(a, b), max(a, b)))
            pos = m.end()
    return regions

def sortedFinite(x, y):
    """Get the finite points of x, y sorted by x.

    Returns (xs, ys, index), where index gives the positions of the
    points returned in the original arrays.
    """
    x = N.asarray(x, dtype=N.float64)
    y = N.asarray(y, dtype=N.float64)
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    idx = N.nonzero(N.isfinite(x) & N.isfinite(y))[0]
    idx = idx[N.argsort(x[idx], kind='stable')]
    return x[idx], y[idx], idx

def baselinePolynomial(x, y, order=1, regions=()):
    """Polynomial baseline fitted to the points inside regions.

    regions: list of (lo, hi) ranges of x holding only baseline. With
    no regions, every point is used.
    """
    order = int(order)
    if order < 0:
        raise ValueError(_('Polynomial order cannot be negative'))
    if regions:
        sel = N.zeros(len(x), dtype=bool)
        for lo, hi in regions:
            sel |= (x >= lo) & (x <= hi)
    else:
        sel = N.ones(len(x), dtype=bool)
    if len(N.unique(x[sel])) < order+1:
        raise ValueError(
            _('Need at least %d points in the anchor regions for a '
              'polynomial of order %d (found %d)') % (
                  order+1, order, sel.sum()))
    # fit in a scaled window of x to keep high orders well behaved
    poly = N.polynomial.Polynomial.fit(
        x[sel], y[sel], order, domain=[x[0], x[-1]])
    return poly(x)

def baselineALS(y, smooth=1e5, asym=0.01, maxiter=20, scipy=None):
    """Asymmetric least squares baseline (Eilers and Boelens, 2005).

    smooth: stiffness of the baseline (lambda); larger is stiffer
    asym: weight for points above the baseline (p), 0 to 1
    scipy: the scipy module (imported if not given)

    Points are taken as evenly spaced.
    """
    if scipy is None:
        import scipy
    import scipy.sparse
    import scipy.sparse.linalg

    n = len(y)
    if n < 3:
        raise ValueError(_('Need at least 3 points'))
    if smooth <= 0:
        raise ValueError(_('Smoothness must be above zero'))
    if not 0 < asym < 1:
        raise ValueError(_('Asymmetry must be between 0 and 1'))

    # second differences penalty
    D = scipy.sparse.diags(
        [1., -2., 1.], [0, 1, 2], shape=(n-2, n), format='csc')
    penalty = smooth * (D.T @ D)
    w = N.ones(n)
    z = y
    for i in range(int(maxiter)):
        W = scipy.sparse.diags(w, 0, format='csc')
        z = scipy.sparse.linalg.spsolve((W+penalty).tocsc(), w*y)
        wnew = N.where(y > z, asym, 1.-asym)
        if N.array_equal(wnew, w):
            break
        w = wnew
    return z

def baselineRubberBand(x, y):
    """Rubber-band baseline: the lower convex hull of the curve, as if
    a band were stretched under it between its two ends."""
    n = len(x)
    if n < 2:
        raise ValueError(_('Need at least 2 points'))
    hull = []
    for i in range(n):
        # drop earlier points lying on or above the line to this point
        while len(hull) >= 2:
            a, b = hull[-2], hull[-1]
            cross = (x[b]-x[a])*(y[i]-y[a]) - (y[b]-y[a])*(x[i]-x[a])
            if cross <= 0:
                hull.pop()
            else:
                break
        if hull and x[hull[-1]] == x[i]:
            # repeated x: keep the lower point
            if y[i] < y[hull[-1]]:
                hull[-1] = i
            continue
        hull.append(i)
    return N.interp(x, x[hull], y[hull])

def _refinePeak(x, y, i, drop=0.):
    """Position and height of the peak whose highest point is index i.

    These come from a parabola fitted to the top of the peak: the run
    of points around i within drop of y[i], which averages over noise,
    or just the point and its two neighbours if that run is short.
    """
    n = len(x)
    if i <= 0 or i >= n-1:
        return x[i], y[i]

    lo = hi = i
    if drop > 0:
        level = y[i] - drop
        while lo > 0 and y[lo-1] >= level:
            lo -= 1
        while hi < n-1 and y[hi+1] >= level:
            hi += 1
    if hi-lo+1 < 5:
        lo, hi = i-1, i+1

    dx = x[lo:hi+1] - x[i]
    if N.any(N.diff(dx) <= 0):
        return x[i], y[i]
    # scale to keep the fit well conditioned
    scale = max(-dx[0], dx[-1])
    c2, c1, c0 = N.polyfit(dx/scale, y[lo:hi+1], 2)
    if not c2 < 0:
        return x[i], y[i]
    top = -c1 / (2*c2)
    # the top lies inside the points used for a real maximum
    if not (dx[0] <= top*scale <= dx[-1]):
        return x[i], y[i]
    return x[i] + top*scale, c0 - c1*c1/(4*c2)

def findPeaks(x, y, height=None, prominence=None, distance=None,
              width=None, refine=True, scipy=None):
    """Find peaks (local maxima) in y.

    height: smallest peak height (in units of y)
    prominence: smallest prominence, how far a peak stands above the
       higher of the valleys either side (in units of y)
    distance: smallest separation of neighbouring peaks (in units of x)
    width: smallest width at half prominence (in units of x)
    refine: if set, take position and height from a parabola fitted
       to the top of the peak instead of the highest point

    Returns (peak x, peak y, indices of the highest points).
    """
    if scipy is None:
        import scipy
    import scipy.signal

    if len(x) < 3:
        return N.array([]), N.array([]), N.array([], dtype=int)

    # scipy works in samples
    step = N.median(N.diff(x))
    kw = {}
    if height is not None:
        kw['height'] = height
    if prominence is not None:
        kw['prominence'] = prominence
    if distance is not None and step > 0:
        kw['distance'] = max(1, int(round(distance/step)))
    if width is not None and step > 0:
        kw['width'] = width/step
    idxs, props = scipy.signal.find_peaks(y, **kw)

    if refine:
        # fit the top tenth of each peak
        proms = scipy.signal.peak_prominences(y, idxs)[0]
        pts = [_refinePeak(x, y, i, 0.1*p) for i, p in zip(idxs, proms)]
        px = N.array([p[0] for p in pts], dtype=N.float64)
        py = N.array([p[1] for p in pts], dtype=N.float64)
    else:
        px, py = x[idxs].copy(), y[idxs].copy()
    return px, py, idxs

def _climb(y, i):
    """Walk uphill from index i to the nearest local maximum."""
    n = len(y)
    while True:
        if i+1 < n and y[i+1] > y[i]:
            i += 1
        elif i > 0 and y[i-1] > y[i]:
            i -= 1
        else:
            return i

def _crossing(x, y, i, j, level):
    """x where the line from point i to point j crosses level."""
    if y[i] == y[j]:
        return x[j]
    return x[i] + (level-y[i]) * (x[j]-x[i]) / (y[j]-y[i])

def integrate(x, y, lo, hi):
    """Trapezoid integral of y(x) between lo and hi, interpolating y
    at the two limits."""
    lo, hi = max(lo, x[0]), min(hi, x[-1])
    if not hi > lo:
        return 0.
    inside = (x > lo) & (x < hi)
    xs = N.concatenate(([lo], x[inside], [hi]))
    ys = N.concatenate(
        ([N.interp(lo, x, y)], y[inside], [N.interp(hi, x, y)]))
    return float(N.sum(0.5*(ys[1:]+ys[:-1])*N.diff(xs)))

# how to choose the integration limits of each peak
AREA_WIDTH = 'width'      # centre +- a number of FWHMs
AREA_HALFMAX = 'halfmax'  # between the half-maximum points
AREA_LIMITS = 'limits'    # ranges given by the user

def measurePeaks(x, y, peakx, areamode=AREA_WIDTH, nfwhm=1.5,
                 limits=()):
    """Measure the peaks of a baseline-corrected curve near peakx.

    For each peak this gives its position and height (from a parabola
    fitted to the top tenth of the peak), the full width at half maximum
    (the half-height points are interpolated between samples, with
    height measured from zero) and the area.

    areamode: where the area is integrated:
       AREA_WIDTH: within nfwhm FWHMs either side of the centre
       AREA_HALFMAX: between the half-maximum points
       AREA_LIMITS: over the range in limits holding the peak
    In the first two cases the limits stop at the lowest point of the
    valley shared with a neighbouring peak, so that overlapping peaks
    do not count the same area twice.

    Returns a dict of arrays, one item per peak, in order of position:
    position, height, fwhm, area, left, right (the integration
    limits), halfleft and halfright (the half-maximum points), and
    widthcut: 1 where the curve does not fall to half height before
    the valley shared with a neighbour (or the end of the data) on
    at least one side, so the FWHM is too small, otherwise 0.
    """
    keys = ('position', 'height', 'fwhm', 'area', 'left', 'right',
            'halfleft', 'halfright', 'widthcut')
    n = len(x)
    peakx = N.asarray(peakx, dtype=N.float64)
    peakx = peakx[N.isfinite(peakx)]
    if n < 3 or len(peakx) == 0:
        return {k: N.array([], dtype=N.float64) for k in keys}

    # highest sample of each peak, without repeats
    tops = []
    for px in N.sort(peakx):
        i = int(N.clip(N.searchsorted(x, px), 0, n-1))
        if i > 0 and abs(x[i-1]-px) < abs(x[i]-px):
            i -= 1
        i = _climb(y, i)
        if i not in tops:
            tops.append(i)
    tops.sort()

    # lowest points between neighbouring peaks, and the curve ends
    bounds = [0]
    for a, b in zip(tops[:-1], tops[1:]):
        bounds.append(a + int(N.argmin(y[a:b+1])))
    bounds.append(n-1)

    out = {k: [] for k in keys}
    for num, top in enumerate(tops):
        lb, rb = bounds[num], bounds[num+1]
        pos, height = _refinePeak(x, y, top, 0.1*y[top])
        half = 0.5*height

        # walk down each side to the half-height point
        cut = False
        j = top
        while j > lb and y[j] > half:
            j -= 1
        if y[j] <= half:
            hleft = _crossing(x, y, j, j+1, half)
        else:
            hleft, cut = x[lb], True
        j = top
        while j < rb and y[j] > half:
            j += 1
        if y[j] <= half:
            hright = _crossing(x, y, j-1, j, half)
        else:
            hright, cut = x[rb], True
        fwhm = hright - hleft

        if areamode == AREA_HALFMAX:
            left, right = hleft, hright
        elif areamode == AREA_LIMITS:
            left = right = N.nan
            for lo, hi in limits:
                if lo <= pos <= hi:
                    left, right = max(lo, x[0]), min(hi, x[-1])
                    break
        else:
            left = max(pos - nfwhm*fwhm, x[lb])
            right = min(pos + nfwhm*fwhm, x[rb])

        if N.isfinite(left) and N.isfinite(right):
            area = integrate(x, y, left, right)
        else:
            area = N.nan

        for k, v in zip(keys, (
                pos, height, fwhm, area, left, right, hleft, hright,
                float(cut))):
            out[k].append(v)

    return {k: N.array(v, dtype=N.float64) for k, v in out.items()}

def formatTable(peaks, fmt='%.5g'):
    """Rows of text for the peak table: a heading, then a row for each
    peak."""
    rows = ['%s  %s  %s  %s  %s' % (
        _('Peak'), _('Position'), _('Height'), _('FWHM'), _('Area'))]
    cuts = peaks.get('widthcut')
    anycut = False
    for i in range(len(peaks['position'])):
        cells = [fmt % peaks[k][i]
                 for k in ('position', 'height', 'fwhm', 'area')]
        if cuts is not None and cuts[i]:
            # width stopped at a neighbouring peak or the data end
            cells[2] += '*'
            anycut = True
        rows.append('  '.join([str(i+1)] + cells))
    if anycut:
        rows.append(_(
            '* The curve does not fall to half height before the next '
            'peak or the end of the data, so this width is too small.'))
    return rows

##############################################################################
# dataset plugins

def _outName(fields, name, optional=False):
    """Get an output dataset name from fields."""
    val = (fields.get(name) or '').strip()
    if not val and not optional:
        raise DatasetPluginException(_('Invalid output dataset name'))
    return val

def _getXY(fields, helper):
    """Return x and y data of the input curve, sorted (see
    sortedFinite), and the length of the input."""
    dsy = helper.getDataset(fields['ds_y'])
    y = N.asarray(dsy.data, dtype=N.float64)
    if fields.get('ds_x'):
        x = N.asarray(helper.getDataset(fields['ds_x']).data,
                      dtype=N.float64)
    else:
        # no X given: count the points
        x = N.arange(len(y), dtype=N.float64)
    n = min(len(x), len(y))
    xs, ys, idx = sortedFinite(x, y)
    if len(xs) < 3:
        raise DatasetPluginException(
            _('Need at least 3 points with finite X and Y'))
    return xs, ys, idx, n

def _sign(fields):
    """-1 if the peaks point downwards, else 1."""
    return -1. if fields.get('dips') else 1.

def _regions(text):
    try:
        return parseRegions(text or '')
    except ValueError as e:
        raise DatasetPluginException(str(e))

_field_dips = lambda: field.FieldBool(
    'dips', _('Peaks point downwards (dips, as in transmittance)'),
    default=False)

class BaselinePlugin(DatasetPlugin):
    """Estimate the baseline of a curve and subtract it."""

    menu = (LAB_MENU, _('Baseline'),)
    name = 'Lab baseline'
    description_short = describe(_(
        'Estimate the baseline under a spectrum and subtract it'))
    description_full = _(
        'Estimate the baseline under a curve and subtract it, giving '
        'the baseline and the corrected curve as datasets.\n'
        'Polynomial: fitted to the points inside the anchor regions, '
        'ranges of X holding no peaks, written like '
        '400:650, 1800:2000 (all points if left empty).\n'
        'Asymmetric least squares: a smooth curve hugging the bottom '
        'of the data; raise the smoothness for a stiffer baseline '
        '(typically 100 to 1e9) and lower the asymmetry to follow '
        'the bottom more closely (typically 0.001 to 0.1). '
        'Needs the scipy package.\n'
        'Rubber band: a band stretched under the curve from end to '
        'end. No settings; suits baselines that curve upwards.')

    methods = (
        _('Polynomial'), _('Asymmetric least squares'), _('Rubber band'))

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_x', _('X dataset')),
            field.FieldDataset('ds_y', _('Y dataset')),
            field.FieldCombo(
                'method', _('Method'), items=self.methods,
                default=self.methods[0], editable=False),
            field.FieldInt(
                'order', _('Polynomial: order'), default=1,
                minval=0, maxval=12),
            field.FieldText(
                'regions', _('Polynomial: anchor regions (low:high, ...)'),
                default=''),
            field.FieldFloat(
                'smooth', _('Least squares: smoothness'), default=1e5),
            field.FieldFloat(
                'asym', _('Least squares: asymmetry'), default=0.01),
            _field_dips(),
            field.FieldDataset(
                'ds_baseline', _('Output baseline dataset name')),
            field.FieldDataset(
                'ds_corrected', _('Output corrected dataset name')),
        ]

    def getDatasets(self, fields):
        """Return the output datasets: either may be left out."""
        self.dsbase = self.dscorr = None
        out = []
        name = _outName(fields, 'ds_baseline', optional=True)
        if name:
            self.dsbase = Dataset1D(name)
            out.append(self.dsbase)
        name = _outName(fields, 'ds_corrected', optional=True)
        if name:
            self.dscorr = Dataset1D(name)
            out.append(self.dscorr)
        if not out:
            raise DatasetPluginException(
                _('Give a name for the baseline or the corrected dataset'))
        if len(out) == 2 and out[0].name == out[1].name:
            raise DatasetPluginException(
                _('The two output datasets need different names'))
        return out

    def updateDatasets(self, fields, helper):
        """Compute baseline."""
        x, y, idx, n = _getXY(fields, helper)
        sign = _sign(fields)
        method = fields['method']
        try:
            mnum = self.methods.index(method)
        except ValueError:
            # also allow short names in scripts
            short = {'polynomial': 0, 'als': 1, 'rubberband': 2}
            if method.strip().lower() not in short:
                raise DatasetPluginException(
                    _("Unknown baseline method '%s'") % method)
            mnum = short[method.strip().lower()]

        try:
            if mnum == 0:
                base = baselinePolynomial(
                    x, y, fields['order'], _regions(fields['regions']))
            elif mnum == 1:
                scipy = require('scipy', self.name, DatasetPluginException)
                base = sign*baselineALS(
                    sign*y, fields['smooth'], fields['asym'], scipy=scipy)
            else:
                base = sign*baselineRubberBand(x, sign*y)
        except ValueError as e:
            raise DatasetPluginException(str(e))

        # back to the order and length of the input
        fullbase = N.full(n, N.nan)
        fullbase[idx] = base
        fullcorr = N.full(n, N.nan)
        fullcorr[idx] = y - base

        if self.dsbase is not None:
            self.dsbase.update(data=fullbase)
        if self.dscorr is not None:
            # error bars are unchanged by subtracting a baseline
            dsy = helper.getDataset(fields['ds_y'])
            def cut(err):
                return None if err is None else N.array(err[:n])
            self.dscorr.update(
                data=fullcorr, serr=cut(dsy.serr), perr=cut(dsy.perr),
                nerr=cut(dsy.nerr))

def _auto(val):
    """Convert a float-or-Auto field to a float or None."""
    if isinstance(val, str):
        return None
    return float(val)

class FindPeaksPlugin(DatasetPlugin):
    """Find the peaks of a curve."""

    menu = (LAB_MENU, _('Find peaks'),)
    name = 'Lab find peaks'
    description_short = describe(_(
        'Find the peaks in a spectrum, to plot as markers'), 'scipy')
    description_full = describe(_(
        'Find the peaks (local maxima) of a curve. The outputs are the '
        'X and Y of each peak: plot them as points without a line to '
        'mark the peaks.\n'
        'Prominence is how far a peak stands above the higher of the '
        'valleys either side, the best single setting for skipping '
        'noise; Auto means 5% of the range of Y. Minimum height is in '
        'units of Y, measured from zero. Minimum distance and width '
        '(at half prominence) are in units of X. Auto means no limit '
        'for these three.\n'
        'Subtract a baseline first (Lab, Baseline) if the curve sits '
        'on a sloping background.'), 'scipy')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_x', _('X dataset')),
            field.FieldDataset('ds_y', _('Y dataset')),
            field.FieldFloatOrAuto(
                'prominence', _('Minimum prominence')),
            field.FieldFloatOrAuto('height', _('Minimum height')),
            field.FieldFloatOrAuto(
                'distance', _('Minimum distance between peaks')),
            field.FieldFloatOrAuto('width', _('Minimum width')),
            _field_dips(),
            field.FieldBool(
                'refine', _('Refine positions between data points'),
                default=True),
            field.FieldDataset(
                'ds_peakx', _('Output peak X dataset name')),
            field.FieldDataset(
                'ds_peaky', _('Output peak Y dataset name')),
        ]

    def getDatasets(self, fields):
        self.dspx = Dataset1D(_outName(fields, 'ds_peakx'))
        out = [self.dspx]
        self.dspy = None
        name = _outName(fields, 'ds_peaky', optional=True)
        if name:
            if name == self.dspx.name:
                raise DatasetPluginException(
                    _('The two output datasets need different names'))
            self.dspy = Dataset1D(name)
            out.append(self.dspy)
        return out

    def updateDatasets(self, fields, helper):
        scipy = require('scipy', self.name, DatasetPluginException)
        x, y, idx, n = _getXY(fields, helper)
        sign = _sign(fields)
        y = sign*y

        prom = _auto(fields['prominence'])
        if prom is None:
            prom = 0.05*(y.max()-y.min())
        height = _auto(fields['height'])
        if height is not None and sign < 0:
            # a dip to at most this value
            height = -height
        for name in 'prominence', 'distance', 'width':
            val = _auto(fields[name])
            if val is not None and val < 0:
                raise DatasetPluginException(
                    _('Minimum %s cannot be negative') % name)

        px, py, pidx = findPeaks(
            x, y, height=height, prominence=prom,
            distance=_auto(fields['distance']),
            width=_auto(fields['width']),
            refine=fields['refine'], scipy=scipy)

        self.dspx.update(data=px)
        if self.dspy is not None:
            self.dspy.update(data=sign*py)

# suffixes of the datasets made by the peak table
TABLE_NUMERIC = ('position', 'height', 'fwhm', 'area', 'left', 'right')
TABLE_TEXT = ('table', 'label')

class PeakTablePlugin(DatasetPlugin):
    """Measure position, height, FWHM and area of peaks."""

    menu = (LAB_MENU, _('Peak table'),)
    name = 'Lab peak table'
    description_short = _(
        'Measure position, height, FWHM and area of each peak')
    description_full = _(
        'Measure the peaks of a baseline-corrected curve. Give the '
        'approximate peak positions as a dataset, normally the peak X '
        'output of Lab, Find peaks.\n'
        'For each peak this gives the position and height (refined '
        'between data points), the full width at half maximum, with '
        'height measured from zero, and the area. The area is '
        'integrated either within a number of FWHMs either side of the '
        'centre (1.5 holds over 99.9% of a Gaussian peak), between '
        'the half-maximum points (76% of a Gaussian peak), or over '
        'ranges of X you give, like 900:1100, 1400:1500 (one holding '
        'each peak). The first two stop at the valley shared with a '
        'neighbouring peak.\n'
        'The results are numeric datasets named with the prefix given '
        '(prefix_position, _height, _fwhm, _area, and the integration '
        'limits _left and _right) and two text datasets: prefix_table '
        'with a row per peak, and prefix_label with each position, '
        'for labelling peak markers.')

    areamodes = (
        (AREA_WIDTH, _('Within N x FWHM of the centre')),
        (AREA_HALFMAX, _('Between half-maximum points')),
        (AREA_LIMITS, _('Within the ranges given')),
    )

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_x', _('X dataset')),
            field.FieldDataset('ds_y', _('Y dataset (baseline corrected)')),
            field.FieldDataset('ds_peaks', _('Peak positions dataset')),
            _field_dips(),
            field.FieldCombo(
                'areamode', _('Integrate area'),
                items=[m[1] for m in self.areamodes],
                default=self.areamodes[0][1], editable=False),
            field.FieldFloat(
                'nfwhm', _('N (FWHMs either side)'), default=1.5),
            field.FieldText(
                'limits', _('Ranges to integrate (low:high, ...)'),
                default=''),
            field.FieldText(
                'prefix', _('Prefix for output dataset names'),
                default='peak'),
        ]

    def getDatasets(self, fields):
        prefix = (fields.get('prefix') or '').strip()
        if not prefix:
            raise DatasetPluginException(
                _('Give a prefix for the output dataset names'))
        self.dsnum = {
            k: Dataset1D('%s_%s' % (prefix, k)) for k in TABLE_NUMERIC}
        self.dstext = {
            k: DatasetText('%s_%s' % (prefix, k)) for k in TABLE_TEXT}
        return list(self.dsnum.values()) + list(self.dstext.values())

    def updateDatasets(self, fields, helper):
        x, y, idx, n = _getXY(fields, helper)
        sign = _sign(fields)
        peakx = helper.getDataset(fields['ds_peaks']).data

        mode = fields['areamode']
        for key, text in self.areamodes:
            if mode in (key, text):
                mode = key
                break
        else:
            raise DatasetPluginException(
                _("Unknown way to integrate '%s'") % mode)
        limits = ()
        if mode == AREA_LIMITS:
            limits = _regions(fields['limits'])
            if not limits:
                raise DatasetPluginException(
                    _('Give the ranges to integrate, like '
                      '900:1100, 1400:1500'))
        if mode == AREA_WIDTH and not fields['nfwhm'] > 0:
            raise DatasetPluginException(_('N must be above zero'))

        peaks = measurePeaks(
            x, sign*y, peakx, areamode=mode, nfwhm=fields['nfwhm'],
            limits=limits)
        # heights and areas keep the sign of the data
        peaks['height'] = sign*peaks['height']
        peaks['area'] = sign*peaks['area']

        for k in TABLE_NUMERIC:
            self.dsnum[k].update(data=peaks[k])
        self.dstext['table'].update(data=formatTable(peaks))
        self.dstext['label'].update(
            data=['%.5g' % v for v in peaks['position']])

datasetpluginregistry += [
    BaselinePlugin,
    FindPeaksPlugin,
    PeakTablePlugin,
]

##############################################################################
# tools plugins

def _checkTable(ifc, prefix, needed):
    """Check the peak table datasets with this prefix exist."""
    have = set(ifc.GetDatasets())
    missing = ['%s_%s' % (prefix, k) for k in needed
               if '%s_%s' % (prefix, k) not in have]
    if missing:
        raise ToolsPluginException(
            _("No dataset '%s': make a peak table first (Data, "
              "Operations, Lab, Peak table) and give its prefix "
              "here") % missing[0])

def _graph(ifc, path):
    """Get the graph node at path."""
    try:
        node = ifc.Root.fromPath(path)
    except Exception:
        node = None
    if node is None or getattr(node, 'widgettype', None) != 'graph':
        raise ToolsPluginException(_('Choose a graph to add to'))
    return node

def _freeName(node, base):
    """A name for a new child widget of node starting with base."""
    names = set(node.childnames)
    if base not in names:
        return base
    i = 2
    while '%s%d' % (base, i) in names:
        i += 1
    return '%s%d' % (base, i)

class ShowPeaksPlugin(ToolsPlugin):
    """Add peak markers and the peak table to a graph."""

    menu = (LAB_MENU, _('Show peaks on graph'),)
    name = 'Lab show peaks'
    description_short = _(
        'Mark the peaks of a peak table on a graph and show the table')
    description_full = _(
        'Add to a graph the peaks from a peak table (Data, Operations, '
        'Lab, Peak table): a marker on each peak, optionally labelled '
        'with its position, and a text label holding the table. All '
        'follow the peak table if the data change.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldWidget(
                'graph', descr=_('Graph'), default='',
                widgettypes=('graph',)),
            field.FieldText(
                'prefix', descr=_('Prefix of the peak table datasets'),
                default='peak'),
            field.FieldBool(
                'markers', descr=_('Mark each peak'), default=True),
            field.FieldBool(
                'labels', descr=_('Label markers with positions'),
                default=True),
            field.FieldBool(
                'table', descr=_('Add the table as a text label'),
                default=True),
        ]

    def apply(self, ifc, fields):
        prefix = fields['prefix'].strip()
        graph = _graph(ifc, fields['graph'])
        _checkTable(ifc, prefix, ('position', 'height', 'table', 'label'))

        if fields['markers']:
            dips = False
            heights = ifc.GetData('%s_height' % prefix)[0]
            if len(heights) and N.nanmax(heights) < 0:
                dips = True
            xy = graph.Add(
                'xy', name=_freeName(graph, 'peaks'), autoadd=False)
            xy.xData.val = '%s_position' % prefix
            xy.yData.val = '%s_height' % prefix
            xy.PlotLine.hide.val = True
            xy.marker.val = 'arrowup' if dips else 'arrowdown'
            xy.markerSize.val = '4pt'
            if fields['labels']:
                xy.labels.val = '%s_label' % prefix
                xy.Label.posnVert.val = 'bottom' if dips else 'top'
                xy.Label.posnHorz.val = 'centre'
                xy.Label.size.val = '8pt'

        if fields['table']:
            label = graph.Add(
                'label', name=_freeName(graph, 'peaktable'), autoadd=False)
            # the label re-reads the table whenever it is drawn
            label.label.val = "%%{{ JOIN(DATA('%s_table')) }}%%" % prefix
            label.xPos.val = [0.97]
            label.yPos.val = [0.97]
            label.alignHorz.val = 'right'
            label.alignVert.val = 'top'
            label.Text.size.val = '8pt'

class FitPeaksPlugin(ToolsPlugin):
    """Add a multi-peak fit starting from the peak table."""

    menu = (LAB_MENU, _('Fit found peaks'),)
    name = 'Lab fit peaks'
    description_short = _(
        'Fit a sum of peak shapes, starting from a peak table')
    description_full = _(
        'Add a fit to a graph with one Gaussian or Lorentzian for each '
        'peak in a peak table (Data, Operations, Lab, Peak table), '
        'using the measured heights, positions and widths as starting '
        'values. The parameters are the height A, centre c and full '
        'width at half maximum w of each peak (A1, c1, w1, A2 ...), '
        'plus an optional background (b0, b1).\n'
        'Fit the data the table was measured on, or the raw data with '
        'a background added.')

    shapes = (_('Gaussian'), _('Lorentzian'))
    backgrounds = (_('None'), _('Constant'), _('Linear'))

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldWidget(
                'graph', descr=_('Graph'), default='',
                widgettypes=('graph',)),
            field.FieldDataset('ds_x', _('X dataset to fit')),
            field.FieldDataset('ds_y', _('Y dataset to fit')),
            field.FieldText(
                'prefix', descr=_('Prefix of the peak table datasets'),
                default='peak'),
            field.FieldCombo(
                'shape', _('Peak shape'), items=self.shapes,
                default=self.shapes[0], editable=False),
            field.FieldCombo(
                'background', _('Background'), items=self.backgrounds,
                default=self.backgrounds[0], editable=False),
            field.FieldBool(
                'dofit', descr=_('Run the fit now'), default=True),
        ]

    @staticmethod
    def buildFunction(shape, npeaks, background=0, var='x'):
        """Make the fit expression for npeaks peaks.

        shape: 0 for Gaussian, 1 for Lorentzian
        background: 0 for none, 1 for constant, 2 for linear
        """
        terms = []
        for i in range(1, npeaks+1):
            if shape == 0:
                # 4 ln 2 = 2.772588722239781
                terms.append(
                    'A%d*exp(-2.772588722239781*((%s-c%d)/w%d)**2)' % (
                        i, var, i, i))
            else:
                terms.append(
                    'A%d/(1+4*((%s-c%d)/w%d)**2)' % (i, var, i, i))
        if background >= 1:
            terms.append('b0')
        if background >= 2:
            terms.append('b1*%s' % var)
        return ' + '.join(terms)

    @staticmethod
    def startValues(position, height, fwhm, background=0):
        """Starting values of the parameters, as a dict."""
        vals = {}
        for i, (c, a, w) in enumerate(zip(position, height, fwhm)):
            vals['A%d' % (i+1)] = float(a)
            vals['c%d' % (i+1)] = float(c)
            vals['w%d' % (i+1)] = float(w)
        if background >= 1:
            vals['b0'] = 0.
        if background >= 2:
            vals['b1'] = 0.
        return vals

    def apply(self, ifc, fields):
        prefix = fields['prefix'].strip()
        graph = _graph(ifc, fields['graph'])
        _checkTable(ifc, prefix, ('position', 'height', 'fwhm'))
        have = set(ifc.GetDatasets())
        for name in 'ds_x', 'ds_y':
            if fields[name] not in have:
                raise ToolsPluginException(
                    _('Choose the X and Y datasets to fit'))

        def index(items, val, what):
            if val in items:
                return items.index(val)
            low = [i.lower() for i in items]
            if val.strip().lower() in low:
                return low.index(val.strip().lower())
            raise ToolsPluginException(
                _("Unknown %s '%s'") % (what, val))
        shape = index(self.shapes, fields['shape'], _('peak shape'))
        bkg = index(
            self.backgrounds, fields['background'], _('background'))

        pos = ifc.GetData('%s_position' % prefix)[0]
        height = ifc.GetData('%s_height' % prefix)[0]
        fwhm = ifc.GetData('%s_fwhm' % prefix)[0]
        ok = N.isfinite(pos) & N.isfinite(height) & N.isfinite(fwhm) & (
            fwhm > 0)
        pos, height, fwhm = pos[ok], height[ok], fwhm[ok]
        if len(pos) == 0:
            raise ToolsPluginException(_('The peak table has no peaks'))

        fit = graph.Add('fit', name=_freeName(graph, 'peakfit'),
                        autoadd=False)
        fit.function.val = self.buildFunction(shape, len(pos), bkg)
        fit.values.val = self.startValues(pos, height, fwhm, bkg)
        fit.xData.val = fields['ds_x']
        fit.yData.val = fields['ds_y']
        # enough steps to draw narrow peaks smoothly
        fit.steps.val = 1000
        if fields['dofit']:
            fit.Action('fit')

toolspluginregistry += [
    ShowPeaksPlugin,
    FitPeaksPlugin,
]
