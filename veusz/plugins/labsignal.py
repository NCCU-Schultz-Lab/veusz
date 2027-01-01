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

"""Signal-processing dataset plugins, under Data -> Operations -> Lab.

  * Smooth (Savitzky-Golay): smoothed curve and its smoothed first and
    second derivatives (needs scipy)
  * Derivative: first or second derivative of y against x (uneven x ok)
  * Integral (cumulative): running trapezoid integral of y against x
  * Interpolate: cubic spline, Akima or PCHIP interpolation onto a new
    x grid (needs scipy), or linear interpolation (numpy only)
  * FFT spectrum: one-sided amplitude, power and phase spectra, with a
    choice of window
  * FFT filter: low-pass or high-pass filter with a sharp cutoff
  * Normalize: to the maximum, to unit area, onto 0 to 1, or to the
    value at a chosen x

The numerical work is in plain functions at the top of the module (numpy
arrays in, numpy arrays out), which the plugin classes below wrap. The
functions raise ValueError; the plugins turn that into a
DatasetPluginException, which Veusz shows to the user.

Output datasets are linked to their inputs, so they are recomputed
when the input data change.
"""

import numpy as N

from .. import qtall as qt
from . import field
from .datasetplugin import (
    DatasetPlugin, DatasetPluginException, Dataset1D,
    datasetpluginregistry)
from .labdeps import LAB_MENU, describe, require

def _(text, disambiguation=None, context='DatasetPlugin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# how uneven x can be (as a fraction of the mean step) before the
# tools which need evenly spaced data refuse it
EVEN_TOLERANCE = 0.01

###########################################################################
## Numerical routines

def evenSpacing(x, tolerance=EVEN_TOLERANCE):
    """Return the step of evenly spaced x values.

    Raises ValueError if there are fewer than two values, or the steps
    differ from their mean by more than tolerance times the mean.
    The step is negative if x decreases.
    """
    x = N.asarray(x, dtype=N.float64)
    if len(x) < 2:
        raise ValueError(_('Need at least two x values'))
    if not N.all(N.isfinite(x)):
        raise ValueError(_('x values include non-finite numbers'))
    steps = N.diff(x)
    step = (x[-1] - x[0]) / (len(x) - 1)
    if step == 0 or N.max(N.abs(steps - step)) > tolerance * abs(step):
        raise ValueError(_(
            'x values are not evenly spaced; interpolate onto an even '
            'grid first'))
    return step

def savitzkyGolay(y, window, polyorder, deriv=0, delta=1.):
    """Savitzky-Golay smoothing of evenly spaced y (uses scipy).

    window: number of points in the window (odd)
    polyorder: order of polynomial fitted in each window
    deriv: 0 for the smoothed curve, or 1, 2... for a smoothed derivative
    delta: step in x, used to scale the derivatives
    """
    y = N.asarray(y, dtype=N.float64)
    if window < 1 or window % 2 == 0:
        raise ValueError(_('Window must be an odd number of points'))
    if polyorder >= window:
        raise ValueError(_('Polynomial order must be less than the window'))
    if polyorder < 0:
        raise ValueError(_('Polynomial order cannot be negative'))
    if window > len(y):
        raise ValueError(_(
            'Window (%i points) is longer than the data (%i points)') % (
                window, len(y)))
    if not N.all(N.isfinite(y)):
        raise ValueError(_(
            'Data include non-finite values; remove them before smoothing'))
    from scipy.signal import savgol_filter
    return savgol_filter(
        y, window_length=window, polyorder=polyorder, deriv=deriv,
        delta=delta)

def _onFinite(func, y, x):
    """Apply func(y, x) to the points where y (and x) are finite.
    Other points become nan in the output."""
    y = N.asarray(y, dtype=N.float64)
    ok = N.isfinite(y)
    if x is not None:
        x = N.asarray(x, dtype=N.float64)
        ok &= N.isfinite(x)
    if N.all(ok):
        return func(y, x)
    out = N.full(len(y), N.nan)
    if N.any(ok):
        out[ok] = func(y[ok], None if x is None else x[ok])
    return out

def derivative(y, x=None, order=1):
    """Derivative of y with respect to x (or to the point number).

    Uses second-order central differences (numpy.gradient), which
    allow for uneven steps in x. order is 1 or 2; the second derivative
    is the derivative of the first. Non-finite points are skipped.
    """
    if order not in (1, 2):
        raise ValueError(_('Derivative order must be 1 or 2'))

    def grad(y, x):
        if len(y) < 2:
            raise ValueError(_('Need at least two points for a derivative'))
        if x is not None and N.any(N.diff(x) == 0):
            raise ValueError(_(
                'x has repeated values, so the derivative is undefined'))
        out = y
        for i in range(order):
            out = N.gradient(out) if x is None else N.gradient(out, x)
        return out

    if x is None:
        # use the point number as x, so that a skipped (non-finite)
        # point still counts as a step
        x = N.arange(len(N.asarray(y)), dtype=N.float64)
    return _onFinite(grad, y, x)

def cumulativeIntegral(y, x=None):
    """Running trapezoid integral of y with respect to x (or to the
    point number), starting at zero at the first point.
    Non-finite points are skipped."""

    def cumtrapz(y, x):
        out = N.zeros(len(y))
        if len(y) > 1:
            dx = 1. if x is None else N.diff(x)
            out[1:] = N.cumsum(0.5 * (y[1:] + y[:-1]) * dx)
        return out

    if x is None:
        # use the point number as x, so that a skipped (non-finite)
        # point still counts as a step
        x = N.arange(len(N.asarray(y)), dtype=N.float64)
    return _onFinite(cumtrapz, y, x)

def trapezoidArea(y, x=None):
    """Trapezoid integral of the finite points of y over x."""
    y = N.asarray(y, dtype=N.float64)
    ok = N.isfinite(y)
    if x is not None:
        x = N.asarray(x, dtype=N.float64)
        ok &= N.isfinite(x)
        x = x[ok]
    y = y[ok]
    if len(y) < 2:
        return 0.
    dx = 1. if x is None else N.diff(x)
    return float(N.sum(0.5 * (y[1:] + y[:-1]) * dx))

def sortedUnique(x, y):
    """Return finite x, y points sorted by x, averaging y where x repeats."""
    x = N.asarray(x, dtype=N.float64)
    y = N.asarray(y, dtype=N.float64)
    ok = N.isfinite(x) & N.isfinite(y)
    x, y = x[ok], y[ok]
    ux, inverse = N.unique(x, return_inverse=True)
    if len(ux) == len(x):
        order = N.argsort(x, kind='stable')
        return x[order], y[order]
    sums = N.bincount(inverse, weights=y)
    return ux, sums / N.bincount(inverse)

INTERP_METHODS = ('Cubic spline', 'Akima', 'PCHIP (monotonic)', 'Linear')

def interpolate(x, y, xnew, method='Cubic spline'):
    """Interpolate y(x) at the values xnew.

    method: one of INTERP_METHODS. All but 'Linear' use scipy.
    The x values need not be sorted or evenly spaced; repeated x
    values are averaged. Outside the range of x the result is nan.
    """
    x, y = sortedUnique(x, y)
    xnew = N.asarray(xnew, dtype=N.float64)
    if len(x) < 2:
        raise ValueError(_('Need at least two points to interpolate'))

    key = method.strip().lower()
    if key == 'linear':
        return N.interp(xnew, x, y, left=N.nan, right=N.nan)

    from scipy import interpolate as spi
    try:
        if key == 'cubic spline':
            interp = spi.CubicSpline(x, y, extrapolate=False)
        elif key == 'akima':
            interp = spi.Akima1DInterpolator(x, y)
        elif key.startswith('pchip'):
            interp = spi.PchipInterpolator(x, y, extrapolate=False)
        else:
            raise ValueError(_("Unknown interpolation method '%s'") % method)
        out = N.array(interp(xnew), dtype=N.float64)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(_('Interpolation failed: %s') % e)
    out[(xnew < x[0]) | (xnew > x[-1])] = N.nan
    return out

def interpolationGrid(x, npoints=200, step=0., xmin=None, xmax=None):
    """Make an even grid of new x values over the range of x.

    step: spacing of the grid; if 0, npoints evenly spaced values
    xmin, xmax: ends of the grid (default: the range of x)
    """
    x = N.asarray(x, dtype=N.float64)
    x = x[N.isfinite(x)]
    if len(x) == 0:
        raise ValueError(_('No finite x values'))
    lo = x.min() if xmin is None else xmin
    hi = x.max() if xmax is None else xmax
    if hi < lo:
        lo, hi = hi, lo
    if step:
        step = abs(step)
        num = int(N.floor((hi - lo) / step * (1 + 1e-12) + 1e-9)) + 1
        if num > 10000000:
            raise ValueError(_('Step is too small: too many points'))
        return lo + N.arange(num) * step
    if npoints < 2:
        raise ValueError(_('Need at least two output points'))
    return N.linspace(lo, hi, npoints)

FFT_WINDOWS = ('None', 'Hann', 'Hamming', 'Blackman', 'Bartlett')

def fftWindow(name, n):
    """Return window function name (one of FFT_WINDOWS) with n points.

    These are the periodic forms of the windows, as wanted for
    spectra (the same as scipy.signal.get_window)."""
    key = name.strip().lower()
    funcs = {
        'hann': N.hanning, 'hanning': N.hanning, 'hamming': N.hamming,
        'blackman': N.blackman, 'bartlett': N.bartlett,
    }
    if key in ('none', '', 'rectangular', 'boxcar'):
        return N.ones(n)
    if key not in funcs:
        raise ValueError(_("Unknown window '%s'") % name)
    return funcs[key](n + 1)[:-1]

def fftSpectrum(y, dx=1., window='None', detrend=True):
    """One-sided spectrum of evenly spaced real data.

    dx: step between samples (frequencies are in cycles per unit of x)
    window: one of FFT_WINDOWS
    detrend: subtract the mean before transforming

    Returns (frequency, amplitude, power, phase):
     amplitude: scaled so a sine wave of amplitude A which fits a whole
       number of times in the data gives a peak of height A, with any
       window (the zero-frequency value is the mean)
     power: amplitude squared
     phase: in radians
    """
    y = N.asarray(y, dtype=N.float64)
    n = len(y)
    if n < 2:
        raise ValueError(_('Need at least two points for an FFT'))
    if not N.all(N.isfinite(y)):
        raise ValueError(_(
            'Data include non-finite values; remove them before the FFT'))
    if dx == 0 or not N.isfinite(dx):
        raise ValueError(_('Sample spacing must not be zero'))
    if detrend:
        y = y - y.mean()
    win = fftWindow(window, n)
    spec = N.fft.rfft(y * win)
    freq = N.fft.rfftfreq(n, d=abs(dx))
    amp = N.abs(spec) * (2. / win.sum())
    # zero frequency and (for even n) Nyquist have no mirror image
    amp[0] /= 2.
    if n % 2 == 0:
        amp[-1] /= 2.
    return freq, amp, amp**2, N.angle(spec)

FILTER_KINDS = ('Low-pass', 'High-pass')

def fftFilter(y, dx, cutoff, kind='Low-pass'):
    """Filter evenly spaced real data by zeroing part of its FFT.

    dx: step between samples
    cutoff: cutoff frequency (cycles per unit of x)
    kind: 'Low-pass' keeps frequencies up to and including the cutoff
      (and the mean); 'High-pass' keeps those above it (removing the
      mean).
    """
    y = N.asarray(y, dtype=N.float64)
    n = len(y)
    if n < 2:
        raise ValueError(_('Need at least two points to filter'))
    if not N.all(N.isfinite(y)):
        raise ValueError(_(
            'Data include non-finite values; remove them before filtering'))
    if dx == 0 or not N.isfinite(dx):
        raise ValueError(_('Sample spacing must not be zero'))
    if not cutoff > 0:
        raise ValueError(_('Cutoff frequency must be greater than zero'))
    spec = N.fft.rfft(y)
    freq = N.fft.rfftfreq(n, d=abs(dx))
    key = kind.strip().lower()
    if key.startswith('low'):
        spec[freq > cutoff] = 0.
    elif key.startswith('high'):
        spec[freq <= cutoff] = 0.
    else:
        raise ValueError(_("Unknown filter type '%s'") % kind)
    return N.fft.irfft(spec, n=n)

NORM_METHODS = (
    'Maximum', 'Area', 'Minimum to maximum (0 to 1)', 'Value at x')

def normalization(y, x=None, method='Maximum', xvalue=0.):
    """Work out how to normalize y: returns (offset, factor), where
    the normalized data are (y - offset)*factor.

    method: one of NORM_METHODS
     'Maximum': largest value becomes 1
     'Area': trapezoid area under y against x (or point number) becomes 1
     'Minimum to maximum (0 to 1)': smallest value becomes 0, largest 1
     'Value at x': the value at x=xvalue (linearly interpolated)
        becomes 1
    """
    y = N.asarray(y, dtype=N.float64)
    finite = y[N.isfinite(y)]
    if len(finite) == 0:
        raise ValueError(_('Dataset has no finite values'))

    key = method.strip().lower()
    offset = 0.
    if key == 'maximum':
        div = finite.max()
    elif key == 'area':
        div = trapezoidArea(y, x)
        if x is not None:
            xf = N.asarray(x, dtype=N.float64)
            xf = xf[N.isfinite(xf)]
            if len(xf) > 1 and xf[-1] < xf[0]:
                # x runs backwards: keep the sign the area would
                # have with x increasing
                div = -div
    elif key.startswith('minimum to maximum') or key == 'min-max':
        offset = finite.min()
        div = finite.max() - offset
    elif key == 'value at x':
        if x is None:
            raise ValueError(_(
                'An x dataset is needed to normalize to the value at x'))
        xs, ys = sortedUnique(x, y)
        if len(xs) == 0 or xvalue < xs[0] or xvalue > xs[-1]:
            raise ValueError(_(
                'x = %g is outside the range of the x data') % xvalue)
        div = float(N.interp(xvalue, xs, ys))
    else:
        raise ValueError(_("Unknown normalization '%s'") % method)

    if div == 0 or not N.isfinite(div):
        raise ValueError(_(
            'Cannot normalize: the value to divide by is zero'))
    return float(offset), 1. / float(div)

###########################################################################
## Plugins

def _getXY(fields, helper, needx=False):
    """Get the x and y data arrays named by fields ds_x and ds_y, cut to
    the same length. x is None if ds_x is blank (unless needx)."""
    y = N.array(helper.getDataset(fields['ds_y']).data, dtype=N.float64)
    xname = fields.get('ds_x', '')
    if not xname or not xname.strip():
        if needx:
            raise DatasetPluginException(_('An x dataset is needed'))
        return None, y
    x = N.array(helper.getDataset(xname).data, dtype=N.float64)
    n = min(len(x), len(y))
    return x[:n], y[:n]

def _outputs(fields, names):
    """Make output datasets for the fields in names which are not blank.
    Returns a dict of field name -> Dataset1D (or None)."""
    out = {}
    for n in names:
        val = fields.get(n, '')
        out[n] = Dataset1D(val) if val and val.strip() else None
    if all(d is None for d in out.values()):
        raise DatasetPluginException(
            _('Give a name for at least one output dataset'))
    return out

class _SignalPlugin(DatasetPlugin):
    """Base class: named optional outputs, and ValueError from the
    numerical routines shown to the user."""

    # names of fields giving output datasets
    outputs = ('ds_out',)
    # optional packages always needed
    needs = ()

    # error bars are not carried through these (mostly nonlinear or
    # correlating) operations: say so in the description
    errornote = _('Error bars of the input are not carried to the output.')

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        full = cls.__dict__.get('description_full')
        if full and cls.errornote not in full:
            cls.description_full = full + '\n' + cls.errornote

    def getDatasets(self, fields):
        self.dsout = _outputs(fields, self.outputs)
        return [d for d in self.dsout.values() if d is not None]

    def updateDatasets(self, fields, helper):
        for pkg in self.needs:
            require(pkg, self.menu[-1], DatasetPluginException)
        try:
            results = self.compute(fields, helper)
        except ValueError as e:
            raise DatasetPluginException(str(e))
        for name, ds in self.dsout.items():
            if ds is not None:
                ds.update(data=results[name])

    def compute(self, fields, helper):
        """Return dict of output field name -> data array."""
        raise NotImplementedError

def _spacing(fields, x):
    """Step in x from the x data, or the dx field if there are none."""
    if x is None:
        return fields.get('dx', 1.)
    return evenSpacing(x)

class SavitzkyGolayPlugin(_SignalPlugin):
    """Savitzky-Golay smoothing and smoothed derivatives."""

    menu = (LAB_MENU, _('Smooth (Savitzky-Golay)'),)
    name = 'Lab Savitzky-Golay'
    needs = ('scipy',)
    outputs = ('ds_out', 'ds_d1', 'ds_d2')
    description_short = describe(_(
        'Smooth evenly spaced data, optionally giving the smoothed '
        'first and second derivatives'), 'scipy')
    description_full = describe(_(
        'Savitzky-Golay smoothing: a polynomial is fitted to the points '
        'in a window moved along the data, which smooths noise while '
        'keeping peak heights and widths better than a moving average.\n'
        'The window is an odd number of points, larger than the '
        'polynomial order. A wider window or lower order smooths more.\n'
        'The smoothed first and second derivatives can also be made. '
        'They are with respect to the x dataset if one is given, '
        'otherwise to the point number. The data must be evenly spaced.'),
        'scipy')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset(
                'ds_x', _('Input x dataset (optional, for derivatives)')),
            field.FieldInt(
                'window', _('Window (odd number of points)'),
                default=11, minval=1),
            field.FieldInt(
                'polyorder', _('Polynomial order'), default=3, minval=0,
                maxval=20),
            field.FieldDataset('ds_out', _('Output smoothed dataset')),
            field.FieldDataset(
                'ds_d1', _('Output first derivative (optional)')),
            field.FieldDataset(
                'ds_d2', _('Output second derivative (optional)')),
        ]

    def compute(self, fields, helper):
        x, y = _getXY(fields, helper)
        window, order = fields['window'], fields['polyorder']
        out = {}
        if self.dsout['ds_out'] is not None:
            out['ds_out'] = savitzkyGolay(y, window, order)
        derivs = [(n, d) for n, d in (('ds_d1', 1), ('ds_d2', 2))
                  if self.dsout[n] is not None]
        if derivs:
            delta = 1. if x is None else evenSpacing(x)
            for name, deriv in derivs:
                if order < deriv:
                    raise ValueError(_(
                        'Polynomial order must be at least %i for that '
                        'derivative') % deriv)
                out[name] = savitzkyGolay(
                    y, window, order, deriv=deriv, delta=delta)
        return out

class DerivativePlugin(_SignalPlugin):
    """Numerical derivative."""

    menu = (LAB_MENU, _('Derivative'),)
    name = 'Lab derivative'
    description_short = _(
        'First or second derivative of y with respect to x')
    description_full = _(
        'Compute the derivative dy/dx (or the second derivative) by '
        'central differences. The x values do not need to be evenly '
        'spaced. Without an x dataset the derivative is with respect to '
        'the point number.\n'
        'Differentiating amplifies noise: for noisy data use the '
        'derivative outputs of Smooth (Savitzky-Golay) instead.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset('ds_x', _('Input x dataset (optional)')),
            field.FieldInt(
                'order', _('Derivative order (1 or 2)'), default=1,
                minval=1, maxval=2),
            field.FieldDataset('ds_out', _('Output dataset name')),
        ]

    def compute(self, fields, helper):
        x, y = _getXY(fields, helper)
        return {'ds_out': derivative(y, x, order=fields['order'])}

class IntegralPlugin(_SignalPlugin):
    """Cumulative trapezoid integral."""

    menu = (LAB_MENU, _('Integral (cumulative)'),)
    name = 'Lab integral'
    description_short = _(
        'Running integral of y with respect to x (trapezoid rule)')
    description_full = _(
        'Compute the running integral of y with respect to x by the '
        'trapezoid rule, starting from zero at the first point. The '
        'last value is the total area. The x values do not need to be '
        'evenly spaced. Without an x dataset the integral is with '
        'respect to the point number.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset('ds_x', _('Input x dataset (optional)')),
            field.FieldDataset('ds_out', _('Output dataset name')),
        ]

    def compute(self, fields, helper):
        x, y = _getXY(fields, helper)
        return {'ds_out': cumulativeIntegral(y, x)}

class InterpolatePlugin(_SignalPlugin):
    """Spline, Akima, PCHIP or linear interpolation onto a new grid."""

    menu = (LAB_MENU, _('Interpolate (spline, Akima)'),)
    name = 'Lab interpolate'
    outputs = ('ds_xout', 'ds_yout')
    description_short = describe(_(
        'Interpolate x,y data onto a new, evenly spaced (or given) '
        'set of x values'), 'scipy')
    description_full = describe(_(
        'Interpolate y(x) onto new x values with a cubic spline, an '
        'Akima spline (less overshoot near sharp features), PCHIP '
        '(never overshoots the data) or straight lines.\n'
        'The new x values are either those in a dataset, or an even '
        'grid: give a step, or leave the step as 0 and give the number '
        'of points. The grid covers the range of the x data unless '
        'a minimum or maximum is given. Values outside the range of '
        'the data are nan. The input x values may be uneven and in '
        'any order.\n'
        'Linear interpolation works without scipy.'), 'scipy')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_x', _('Input x dataset')),
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldCombo(
                'method', _('Method'), items=INTERP_METHODS,
                default=INTERP_METHODS[0], editable=False),
            field.FieldDataset(
                'ds_xnew', _('Dataset of new x values (optional)')),
            field.FieldInt(
                'npoints', _('Number of points in new grid'),
                default=200, minval=2, maxval=10000000),
            field.FieldFloat(
                'step', _('Step of new grid (0: use number of points)'),
                default=0., minval=0.),
            field.FieldFloatOrAuto('xmin', _('Minimum x of new grid')),
            field.FieldFloatOrAuto('xmax', _('Maximum x of new grid')),
            field.FieldDataset('ds_xout', _('Output x dataset')),
            field.FieldDataset('ds_yout', _('Output y dataset')),
        ]

    def compute(self, fields, helper):
        method = fields['method'] or INTERP_METHODS[0]
        if method.strip().lower() != 'linear':
            require('scipy', _('%s interpolation') % method,
                    DatasetPluginException)
        x, y = _getXY(fields, helper, needx=True)

        xnewname = fields.get('ds_xnew', '')
        if xnewname and xnewname.strip():
            xnew = N.array(
                helper.getDataset(xnewname).data, dtype=N.float64)
        else:
            def val(name):
                v = fields.get(name, 'Auto')
                return None if isinstance(v, str) else v
            xnew = interpolationGrid(
                x, npoints=fields['npoints'], step=fields['step'],
                xmin=val('xmin'), xmax=val('xmax'))
        return {
            'ds_xout': xnew,
            'ds_yout': interpolate(x, y, xnew, method=method),
        }

_fft_spacing_note = _(
    'The data must be evenly spaced. The spacing is taken from the x '
    'dataset if one is given, otherwise from the sample spacing '
    'entered. Frequencies are in cycles per unit of x (Hz if x is in '
    'seconds).')

class FFTSpectrumPlugin(_SignalPlugin):
    """FFT amplitude, power and phase spectra."""

    menu = (LAB_MENU, _('FFT spectrum'),)
    name = 'Lab FFT spectrum'
    outputs = ('ds_freq', 'ds_amp', 'ds_power', 'ds_phase')
    description_short = _(
        'Amplitude and power spectrum of evenly spaced data')
    description_full = _(
        'Compute the one-sided Fourier spectrum of a curve: frequency, '
        'amplitude (magnitude), power (amplitude squared) and phase '
        '(radians).\n'
        'The amplitude is scaled so that a sine wave of amplitude A '
        'gives a peak of height A. A window (Hann is a good default) '
        'reduces leakage from frequencies which do not fit a whole '
        'number of times in the data, at the cost of wider peaks.\n'
    ) + _fft_spacing_note

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset('ds_x', _('Input x dataset (optional)')),
            field.FieldFloat(
                'dx', _('Sample spacing (if no x dataset)'), default=1.),
            field.FieldCombo(
                'window', _('Window'), items=FFT_WINDOWS,
                default=FFT_WINDOWS[0], editable=False),
            field.FieldBool(
                'detrend', _('Subtract mean first'), default=True),
            field.FieldDataset('ds_freq', _('Output frequency dataset')),
            field.FieldDataset(
                'ds_amp', _('Output amplitude dataset (optional)')),
            field.FieldDataset(
                'ds_power', _('Output power dataset (optional)')),
            field.FieldDataset(
                'ds_phase', _('Output phase dataset (optional)')),
        ]

    def compute(self, fields, helper):
        x, y = _getXY(fields, helper)
        freq, amp, power, phase = fftSpectrum(
            y, dx=_spacing(fields, x),
            window=fields['window'] or FFT_WINDOWS[0],
            detrend=fields['detrend'])
        return {
            'ds_freq': freq, 'ds_amp': amp, 'ds_power': power,
            'ds_phase': phase,
        }

class FFTFilterPlugin(_SignalPlugin):
    """FFT low-pass or high-pass filter."""

    menu = (LAB_MENU, _('FFT filter'),)
    name = 'Lab FFT filter'
    description_short = _(
        'Low-pass or high-pass filter evenly spaced data at a cutoff '
        'frequency')
    description_full = _(
        'Filter a curve by removing part of its Fourier spectrum. '
        'Low-pass keeps frequencies up to the cutoff (removing fast '
        'noise); high-pass keeps those above it (removing slow drift '
        'and the mean).\n'
        'The cutoff is sharp, so a curve with steps or which does not '
        'start and end at similar values can show ripples.\n'
    ) + _fft_spacing_note

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset('ds_x', _('Input x dataset (optional)')),
            field.FieldFloat(
                'dx', _('Sample spacing (if no x dataset)'), default=1.),
            field.FieldCombo(
                'kind', _('Filter'), items=FILTER_KINDS,
                default=FILTER_KINDS[0], editable=False),
            field.FieldFloat(
                'cutoff', _('Cutoff frequency'), default=0.1, minval=0.),
            field.FieldDataset('ds_out', _('Output dataset name')),
        ]

    def compute(self, fields, helper):
        x, y = _getXY(fields, helper)
        return {'ds_out': fftFilter(
            y, _spacing(fields, x), fields['cutoff'],
            kind=fields['kind'] or FILTER_KINDS[0])}

class NormalizePlugin(DatasetPlugin):
    """Normalize to maximum, area, 0-1 range or the value at an x."""

    menu = (LAB_MENU, _('Normalize'),)
    name = 'Lab normalize'
    description_short = _(
        'Normalize a curve to its maximum, its area, the range 0 to 1 '
        'or its value at a chosen x')
    description_full = _(
        'Scale a dataset so that one of these becomes 1:\n'
        ' Maximum: its largest value\n'
        ' Area: the area under the curve (trapezoid rule, against the '
        'x dataset if given, otherwise the point number)\n'
        ' Value at x: its value at the x entered (interpolated between '
        'points; needs the x dataset)\n'
        'or, with Minimum to maximum, so that it runs from 0 to 1.\n'
        'Error bars are scaled to match.')

    def __init__(self):
        """Define fields."""
        self.fields = [
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset(
                'ds_x', _('Input x dataset (for area or value at x)')),
            field.FieldCombo(
                'method', _('Normalize to'), items=NORM_METHODS,
                default=NORM_METHODS[0], editable=False),
            field.FieldFloat(
                'xvalue', _('x (for value at x)'), default=0.),
            field.FieldDataset('ds_out', _('Output dataset name')),
        ]

    def getDatasets(self, fields):
        """Return the output dataset."""
        if not fields['ds_out'] or not fields['ds_out'].strip():
            raise DatasetPluginException(_('Invalid output dataset name'))
        self.dsout = Dataset1D(fields['ds_out'])
        return [self.dsout]

    def updateDatasets(self, fields, helper):
        """Compute the normalized dataset."""
        inds = helper.getDataset(fields['ds_y'])
        y = N.array(inds.data, dtype=N.float64)
        x = None
        xname = fields.get('ds_x', '')
        if xname and xname.strip():
            x = N.array(helper.getDataset(xname).data, dtype=N.float64)
            n = min(len(x), len(y))
            x, yx = x[:n], y[:n]
        else:
            yx = y
        try:
            offset, factor = normalization(
                yx, x, method=fields['method'] or NORM_METHODS[0],
                xvalue=fields['xvalue'])
        except ValueError as e:
            raise DatasetPluginException(str(e))

        serr = None if inds.serr is None else N.abs(inds.serr * factor)
        perr = None if inds.perr is None else inds.perr * factor
        nerr = None if inds.nerr is None else inds.nerr * factor
        # a negative factor flips the data, so the error bars swap sides
        if factor < 0:
            perr, nerr = nerr, perr
        self.dsout.update(
            data=(y - offset) * factor, serr=serr, perr=perr, nerr=nerr)

datasetpluginregistry += [
    SavitzkyGolayPlugin,
    DerivativePlugin,
    IntegralPlugin,
    InterpolatePlugin,
    FFTSpectrumPlugin,
    FFTFilterPlugin,
    NormalizePlugin,
]
