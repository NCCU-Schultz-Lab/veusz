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

"""Library of preset model functions for the fit widget.

Each preset is a row in a small table: a name, an expression written in
terms of x, the parameters with fall-back starting values, default
bounds for parameters which only make sense in a range (a width is
positive, a mixing fraction lies between 0 and 1) and a function which
estimates starting values from the data to be fitted.

The peak models share one convention so that their parameters can be
compared: A is the peak height above the offset y0, xc the centre and w
the full width at half maximum (FWHM). The Voigt profile is the
exception, as it has no closed-form height: there A is the peak area and
sigma and gamma are the Gaussian and Lorentzian widths taken by
scipy.special.voigt_profile.

Only numpy is needed here. Everything works on plain arrays so the
module can be tested, or used from a script, without a document.
"""

import re
import warnings

import numpy as N

# gas constant used by the Arrhenius preset, J / (mol K)
GAS_CONSTANT = 8.314462618

# most peaks allowed in a sum-of-peaks preset
MAX_PEAKS = 12

# key for user presets in the preferences database
USER_PRESETS_KEY = 'fit_user_presets'

###########################################################################
# helpers for the starting value estimates

def _clean(x, y):
    """Return finite x, y pairs as float arrays sorted by x."""
    x = N.asarray(x, dtype=N.float64).ravel()
    y = N.asarray(y, dtype=N.float64).ravel()
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    ok = N.isfinite(x) & N.isfinite(y)
    x, y = x[ok], y[ok]
    order = N.argsort(x, kind='stable')
    return x[order], y[order]

def _smooth(y):
    """Light moving average used to find peaks in noisy data."""
    n = len(y)
    if n < 15:
        return y
    width = 5 if n < 200 else 2*(n//100)+1
    width = min(width, 21)
    half = width//2
    padded = N.concatenate((N.repeat(y[0], half), y, N.repeat(y[-1], half)))
    return N.convolve(padded, N.ones(width)/width, mode='valid')

def _edgeLevel(y):
    """Baseline estimate: median of the points at both ends."""
    n = len(y)
    k = max(1, n//10)
    return float(N.median(N.concatenate((y[:k], y[-k:]))))

def _span(x):
    """Range of x, never zero."""
    s = float(x[-1]-x[0]) if len(x) else 0.
    return s if s > 0 else 1.

def _halfWidth(x, d, idx, lo=0, hi=None):
    """Full width at half height of the peak at index idx.

    d is the (smoothed) data less the baseline; it is searched for the
    half-height crossings between indices lo and hi.
    """
    if hi is None:
        hi = len(x)-1
    half = 0.5*d[idx]
    sign = 1. if half >= 0 else -1.

    def crossing(step, stop):
        i = idx
        while i != stop and sign*d[i+step] > sign*half:
            i += step
        if i == stop:
            return None
        # linear interpolation between i and i+step
        d0, d1 = d[i], d[i+step]
        frac = 0.5 if d1 == d0 else (half-d0)/(d1-d0)
        return x[i] + frac*(x[i+step]-x[i])

    left = crossing(-1, lo)
    right = crossing(1, hi)
    if left is not None and right is not None:
        w = right-left
    elif left is not None:
        w = 2*(x[idx]-left)
    elif right is not None:
        w = 2*(right-x[idx])
    else:
        w = 0.
    if not w > 0:
        w = _span(x)/10.
    return float(w)

def _onePeak(x, y):
    """Estimate offset, height, centre and FWHM of the main peak.

    The peak may point up or down.
    """
    y0 = _edgeLevel(y)
    ys = _smooth(y)-y0
    imax, imin = int(N.argmax(ys)), int(N.argmin(ys))
    idx = imax if abs(ys[imax]) >= abs(ys[imin]) else imin
    height = float(y[idx]-y0)
    if height == 0.:
        height = float(ys[idx]) or 1.
    return y0, height, float(x[idx]), _halfWidth(x, ys, idx)

def _findPeaks(x, y, npeaks):
    """Find up to npeaks peaks in the data, strongest first.

    Returns the offset and a list of (height, centre, fwhm), sorted by
    centre. If fewer peaks are found the remainder are spread over the x
    range with a small height, so that the fit has something to move.
    """
    y0 = _edgeLevel(y)
    ys = _smooth(y)-y0
    # look for dips instead if the largest excursion is downwards
    sign = 1. if abs(ys.max()) >= abs(ys.min()) else -1.
    d = sign*ys
    n = len(d)

    # local maxima, with plateaux counted once
    cands = []
    i = 1
    while i < n-1:
        if d[i] > d[i-1]:
            j = i
            while j < n-1 and d[j+1] == d[i]:
                j += 1
            if j < n-1 and d[j+1] < d[i]:
                cands.append((i+j)//2)
            i = j+1
        else:
            i += 1
    if n and not cands:
        cands = [int(N.argmax(d))]

    # prominence: height above the higher of the two lowest points
    # reached before meeting a higher peak on each side
    def prominence(idx):
        left = idx
        lmin = d[idx]
        while left > 0 and d[left-1] <= d[idx]:
            left -= 1
            lmin = min(lmin, d[left])
        right = idx
        rmin = d[idx]
        while right < n-1 and d[right+1] <= d[idx]:
            right += 1
            rmin = min(rmin, d[right])
        return d[idx]-max(lmin, rmin)

    ranked = sorted(cands, key=prominence, reverse=True)[:npeaks]
    ranked.sort()

    peaks = []
    for k, idx in enumerate(ranked):
        # limit the width search to the valley on each side
        lo = 0 if k == 0 else int(
            ranked[k-1] + N.argmin(d[ranked[k-1]:idx+1]))
        hi = n-1 if k == len(ranked)-1 else int(
            idx + N.argmin(d[idx:ranked[k+1]+1]))
        w = _halfWidth(x, ys, idx, lo=lo, hi=hi)
        height = float(y[idx]-y0) or float(ys[idx]) or 1.
        peaks.append((height, float(x[idx]), w))

    # make up any peaks which were not found
    missing = npeaks-len(peaks)
    if missing > 0:
        scale = max((abs(p[0]) for p in peaks), default=1.)
        width = N.mean([p[2] for p in peaks]) if peaks else _span(x)/10.
        for k in range(missing):
            xc = x[0] + _span(x)*(k+1.)/(missing+1.)
            peaks.append((sign*0.1*scale, float(xc), float(width)))
        peaks.sort(key=lambda p: p[1])

    return y0, peaks

def _expFit(x, y):
    """Estimate c, B, k in y = c + B*exp(-k*x).

    This uses the integral method: the running integral S of y obeys
    y - y[0] = -k*S + k*c*(x - x[0]), a straight-line problem for k and
    c which needs no starting values. Returns None if that fails.
    """
    if len(x) < 4:
        return None
    S = N.concatenate(([0.], N.cumsum(0.5*(y[1:]+y[:-1])*N.diff(x))))
    dx = x-x[0]
    M = N.column_stack((S, dx))
    try:
        coef = N.linalg.lstsq(M, y-y[0], rcond=None)[0]
    except N.linalg.LinAlgError:
        return None
    k = -coef[0]
    if not N.isfinite(k) or k == 0.:
        return None
    # with k known, c and B follow from a linear fit
    with N.errstate(over='ignore', invalid='ignore'):
        e = N.exp(-k*x)
    if not N.all(N.isfinite(e)):
        return None
    M = N.column_stack((N.ones_like(x), e))
    c, B = N.linalg.lstsq(M, y, rcond=None)[0]
    if not (N.isfinite(c) and N.isfinite(B)):
        return None
    return float(c), float(B), float(k)

def _linearFit(u, v):
    """Straight-line fit v = p + q*u through finite points; (p, q) or None."""
    ok = N.isfinite(u) & N.isfinite(v)
    if ok.sum() < 2 or N.ptp(u[ok]) == 0:
        return None
    q, p = N.polyfit(u[ok], v[ok], 1)
    return float(p), float(q)

def _crossing(x, y, level):
    """First x at which y crosses level (interpolated), or None."""
    d = y-level
    idx = N.nonzero(d[:-1]*d[1:] <= 0)[0]
    if len(idx) == 0:
        return None
    i = int(idx[0])
    if d[i+1] == d[i]:
        return float(x[i])
    return float(x[i] - d[i]*(x[i+1]-x[i])/(d[i+1]-d[i]))

###########################################################################
# starting value estimates, one per kind of model
# each takes cleaned x, y arrays and returns a dict of values

def _guessPoly(order):
    def guess(x, y):
        if len(x) <= order:
            return {}
        # centre and scale x for a stable solution, then expand back
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            coefs = N.polynomial.Polynomial.fit(x, y, order).convert().coef
        coefs = list(coefs) + [0.]*(order+1-len(coefs))
        if order == 1:
            return {'a': float(coefs[0]), 'b': float(coefs[1])}
        return {'c%i' % i: float(c) for i, c in enumerate(coefs)}
    return guess

def _guessPeak(x, y):
    y0, A, xc, w = _onePeak(x, y)
    return {'y0': y0, 'A': A, 'xc': xc, 'w': w}

def _guessPseudoVoigt(x, y):
    vals = _guessPeak(x, y)
    vals['eta'] = 0.5
    return vals

def _guessVoigt(x, y):
    y0, height, xc, w = _onePeak(x, y)
    # split the width evenly between the two components: the FWHM of
    # a Voigt profile is roughly 0.535*fL + sqrt(0.217*fL^2 + fG^2)
    fpart = w/1.64
    sigma = fpart/2.3548
    gamma = fpart/2.
    try:
        from scipy.special import voigt_profile
        peak = float(voigt_profile(0., sigma, gamma))
    except ImportError:
        peak = 1./(1.3*w)
    return {'y0': y0, 'A': height/peak, 'xc': xc,
            'sigma': sigma, 'gamma': gamma}

def _guessMultiPeak(npeaks):
    def guess(x, y):
        y0, peaks = _findPeaks(x, y, npeaks)
        vals = {'y0': y0}
        for i, (A, xc, w) in enumerate(peaks):
            vals['A%i' % (i+1)] = A
            vals['xc%i' % (i+1)] = xc
            vals['w%i' % (i+1)] = w
        return vals
    return guess

def _guessExpDecay(x, y):
    res = _expFit(x, y)
    if res is None or res[2] <= 0:
        # fall back to the end points
        y0 = float(N.mean(y[-max(1, len(y)//10):]))
        return {'y0': y0, 'A': float(y[0]-y0), 'tau': _span(x)/3.}
    c, B, k = res
    return {'y0': c, 'A': B, 'tau': 1./k}

def _guessDoubleExp(x, y):
    single = _guessExpDecay(x, y)
    tau = single['tau']
    tau1, tau2 = tau/3., tau*3.
    # amplitudes and offset by a linear fit with the time constants held
    with N.errstate(over='ignore', invalid='ignore'):
        M = N.column_stack((N.ones_like(x), N.exp(-x/tau1), N.exp(-x/tau2)))
    vals = {'y0': single['y0'], 'A1': 0.5*single['A'],
            'A2': 0.5*single['A'], 'tau1': tau1, 'tau2': tau2}
    if N.all(N.isfinite(M)) and len(x) >= 3:
        y0, A1, A2 = N.linalg.lstsq(M, y, rcond=None)[0]
        # keep the linear solution only if it is a sensible pair of
        # decays in the same direction
        if N.all(N.isfinite((y0, A1, A2))) and A1*A2 > 0:
            vals.update(y0=float(y0), A1=float(A1), A2=float(A2))
    return vals

def _guessExpRise(x, y):
    res = _expFit(x, y)
    if res is None or res[2] <= 0:
        y0 = float(y[0])
        top = float(N.mean(y[-max(1, len(y)//10):]))
        return {'y0': y0, 'A': top-y0, 'tau': _span(x)/3.}
    c, B, k = res
    # y = c + B*exp(-k*x) = (c+B) + (-B)*(1 - exp(-k*x))
    return {'y0': c+B, 'A': -B, 'tau': 1./k}

def _guessBoltzmann(x, y):
    k = max(1, len(y)//10)
    A1 = float(N.mean(y[:k]))
    A2 = float(N.mean(y[-k:]))
    ys = _smooth(y)
    x0 = _crossing(x, ys, 0.5*(A1+A2))
    if x0 is None:
        x0 = float(0.5*(x[0]+x[-1]))
    # the 25% and 75% points are 2*ln(3)*dx apart
    xa = _crossing(x, ys, A1+0.25*(A2-A1))
    xb = _crossing(x, ys, A1+0.75*(A2-A1))
    dx = 0.
    if xa is not None and xb is not None:
        dx = abs(xb-xa)/(2*N.log(3.))
    if not dx > 0:
        dx = _span(x)/10.
    return {'A1': A1, 'A2': A2, 'x0': x0, 'dx': float(dx)}

def _guessHill(x, y):
    Vmax = 1.05*float(N.max(y)) or 1.
    vals = {'Vmax': Vmax, 'K': float(N.median(x)) or 1., 'n': 1.}
    # Hill plot: log(y/(Vmax-y)) = n*log(x) - n*log(K)
    ok = (x > 0) & (y > 0.05*Vmax) & (y < 0.95*Vmax)
    if ok.sum() >= 2:
        res = _linearFit(N.log(x[ok]), N.log(y[ok]/(Vmax-y[ok])))
        if res is not None and res[1] > 0:
            p, q = res
            vals['n'] = min(q, 10.)
            vals['K'] = float(N.exp(-p/q))
    else:
        xh = _crossing(x, y, 0.5*Vmax)
        if xh is not None and xh > 0:
            vals['K'] = xh
    return vals

def _guessPowerLaw(x, y):
    ok = (x > 0) & (y > 0)
    if ok.sum() >= 2:
        res = _linearFit(N.log(x[ok]), N.log(y[ok]))
        if res is not None:
            return {'A': float(N.exp(res[0])), 'b': res[1]}
    return {'A': 1., 'b': 1.}

def _guessArrhenius(x, y):
    ok = (x > 0) & (y > 0)
    if ok.sum() >= 2:
        res = _linearFit(1./x[ok], N.log(y[ok]))
        if res is not None:
            return {'lnA': res[0], 'Ea': -res[1]*GAS_CONSTANT}
    return {'lnA': 0., 'Ea': 50000.}

def _guessMichaelisMenten(x, y):
    # Hanes-Woolf plot: x/y = Km/Vmax + x/Vmax
    ok = (x > 0) & (y > 0)
    if ok.sum() >= 2:
        res = _linearFit(x[ok], x[ok]/y[ok])
        if res is not None and res[1] > 0 and res[0] > 0:
            Vmax = 1./res[1]
            return {'Vmax': Vmax, 'Km': res[0]*Vmax}
    Vmax = float(N.max(y)) or 1.
    xh = _crossing(x, y, 0.5*Vmax)
    return {'Vmax': Vmax, 'Km': xh if xh else float(N.median(x)) or 1.}

###########################################################################
# the table of presets

class Preset:
    """A model function for the fit widget.

    name: unique name, shown in the menu
    function: expression in terms of x
    values: dict of parameter -> fall-back starting value
    bounds: dict of parameter -> {'min': m, 'max': m} default limits
    guess: function(x, y) -> dict of starting values, or None
    descr: one line saying what the parameters mean
    multipeak: template preset for a sum of peaks, expanded by build()
    user: saved by the user, rather than built in
    """

    def __init__(self, name, function, values, bounds=None, guess=None,
                 descr='', needs=None, multipeak=None, user=False):
        self.name = name
        self.function = function
        self.values = dict(values)
        self.bounds = {k: dict(v) for k, v in (bounds or {}).items()}
        self.guess = guess
        self.descr = descr
        self.needs = needs
        self.multipeak = multipeak
        self.user = user

    def build(self, x=None, y=None, variable='x', npeaks=2):
        """Make the settings for a fit with this preset.

        x, y: data to estimate starting values from (optional)
        variable: 'x' or 'y', the variable the fit widget uses
        npeaks: number of peaks, for the sum-of-peaks presets

        Returns (function, values, bounds).
        """
        if self.multipeak is not None:
            return _buildMultiPeak(self, x, y, variable, npeaks)

        values = dict(self.values)
        if self.guess is not None and x is not None and y is not None:
            cx, cy = _clean(x, y)
            if len(cx) >= 2:
                try:
                    est = self.guess(cx, cy)
                except (ValueError, ArithmeticError, N.linalg.LinAlgError):
                    est = {}
                for k, v in est.items():
                    if k in values and N.isfinite(v):
                        values[k] = float(v)
        bounds = {k: dict(v) for k, v in self.bounds.items()}
        _moveInside(values, bounds)
        return _swapVariable(self.function, variable), values, bounds

def _swapVariable(function, variable):
    """Presets are written in x: rewrite for a fit as a function of y."""
    if variable == 'x':
        return function
    return re.sub(r'\bx\b', variable, function)

def _moveInside(values, bounds):
    """Starting values have to lie within the default bounds."""
    for name, b in bounds.items():
        if name not in values:
            continue
        v = values[name]
        lo, hi = b.get('min'), b.get('max')
        if lo is not None and hi is not None:
            if not lo <= v <= hi:
                values[name] = 0.5*(lo+hi)
        elif lo is not None and v <= lo:
            values[name] = lo + (abs(v-lo) or 1.)
        elif hi is not None and v >= hi:
            values[name] = hi - (abs(v-hi) or 1.)

_GAUSS = 'exp(-4*log(2)*((x-%(xc)s)/%(w)s)**2)'
_LORENTZ = '1/(1 + 4*((x-%(xc)s)/%(w)s)**2)'

def _buildMultiPeak(preset, x, y, variable, npeaks):
    """Write out a sum of npeaks peaks plus an offset."""
    npeaks = max(1, min(int(npeaks), MAX_PEAKS))
    shape = preset.multipeak
    terms = ['y0']
    values = {'y0': 0.}
    bounds = {}
    for i in range(1, npeaks+1):
        names = {'xc': 'xc%i' % i, 'w': 'w%i' % i}
        terms.append('A%i*%s' % (i, shape % names))
        values['A%i' % i] = 1.
        values['xc%i' % i] = float(i)
        values['w%i' % i] = 1.
        bounds['w%i' % i] = {'min': 0.}
    if x is not None and y is not None:
        cx, cy = _clean(x, y)
        if len(cx) >= 3:
            values.update(_guessMultiPeak(npeaks)(cx, cy))
    _moveInside(values, bounds)
    return _swapVariable(' + '.join(terms), variable), values, bounds

def _polyPreset(order):
    names = ['c%i' % i for i in range(order+1)]
    terms = ['c0', 'c1*x'] + ['c%i*x**%i' % (i, i) for i in range(2, order+1)]
    return Preset(
        'Polynomial (order %i)' % order,
        ' + '.join(terms),
        {n: 0. for n in names},
        guess=_guessPoly(order),
        descr='Polynomial with coefficients c0 to c%i' % order)

_PEAKDESCR = ('y0: offset, A: height, xc: centre, '
              'w: full width at half maximum')

BUILTIN = [
    Preset(
        'Linear', 'a + b*x', {'a': 0., 'b': 1.},
        guess=_guessPoly(1),
        descr='Straight line. a: intercept, b: slope'),
    _polyPreset(2), _polyPreset(3), _polyPreset(4), _polyPreset(5),
    Preset(
        'Gaussian', 'y0 + A*' + _GAUSS % {'xc': 'xc', 'w': 'w'},
        {'y0': 0., 'A': 1., 'xc': 0., 'w': 1.},
        bounds={'w': {'min': 0.}},
        guess=_guessPeak,
        descr='Gaussian peak. ' + _PEAKDESCR),
    Preset(
        'Lorentzian', 'y0 + A*' + _LORENTZ % {'xc': 'xc', 'w': 'w'},
        {'y0': 0., 'A': 1., 'xc': 0., 'w': 1.},
        bounds={'w': {'min': 0.}},
        guess=_guessPeak,
        descr='Lorentzian peak. ' + _PEAKDESCR),
    Preset(
        'Pseudo-Voigt',
        'y0 + A*(eta*%s + (1-eta)*%s)' % (
            _LORENTZ % {'xc': 'xc', 'w': 'w'},
            _GAUSS % {'xc': 'xc', 'w': 'w'}),
        {'y0': 0., 'A': 1., 'xc': 0., 'w': 1., 'eta': 0.5},
        bounds={'w': {'min': 0.}, 'eta': {'min': 0., 'max': 1.}},
        guess=_guessPseudoVoigt,
        descr='Mix of a Lorentzian and a Gaussian of the same width. '
        + _PEAKDESCR + ', eta: Lorentzian fraction (0 to 1)'),
    Preset(
        'Voigt', 'y0 + A*voigt_profile(x-xc, sigma, gamma)',
        {'y0': 0., 'A': 1., 'xc': 0., 'sigma': 1., 'gamma': 1.},
        bounds={'sigma': {'min': 0.}, 'gamma': {'min': 0.}},
        guess=_guessVoigt,
        needs='scipy',
        descr='Voigt profile. y0: offset, A: area, xc: centre, '
        'sigma: Gaussian standard deviation, '
        'gamma: Lorentzian half width at half maximum'),
    Preset(
        'Sum of Gaussians', '', {},
        multipeak=_GAUSS,
        descr='Several Gaussian peaks on one offset (set the number of '
        'peaks first). y0: offset; A1, xc1, w1...: height, centre and '
        'full width at half maximum of each peak'),
    Preset(
        'Sum of Lorentzians', '', {},
        multipeak=_LORENTZ,
        descr='Several Lorentzian peaks on one offset (set the number '
        'of peaks first). y0: offset; A1, xc1, w1...: height, centre '
        'and full width at half maximum of each peak'),
    Preset(
        'Exponential decay', 'y0 + A*exp(-x/tau)',
        {'y0': 0., 'A': 1., 'tau': 1.},
        bounds={'tau': {'min': 0.}},
        guess=_guessExpDecay,
        descr='y0: value at long x, A: amplitude, tau: decay constant'),
    Preset(
        'Double exponential decay',
        'y0 + A1*exp(-x/tau1) + A2*exp(-x/tau2)',
        {'y0': 0., 'A1': 1., 'tau1': 1., 'A2': 1., 'tau2': 10.},
        bounds={'tau1': {'min': 0.}, 'tau2': {'min': 0.}},
        guess=_guessDoubleExp,
        descr='y0: value at long x; A1, tau1 and A2, tau2: amplitude '
        'and decay constant of each component'),
    Preset(
        'Exponential rise to maximum', 'y0 + A*(1 - exp(-x/tau))',
        {'y0': 0., 'A': 1., 'tau': 1.},
        bounds={'tau': {'min': 0.}},
        guess=_guessExpRise,
        descr='y0: value at x=0, A: total rise, tau: time constant'),
    Preset(
        'Boltzmann sigmoid', 'A2 + (A1-A2)/(1 + exp((x-x0)/dx))',
        {'A1': 0., 'A2': 1., 'x0': 0., 'dx': 1.},
        guess=_guessBoltzmann,
        descr='A1: value at low x, A2: value at high x, x0: midpoint, '
        'dx: width of the step'),
    Preset(
        'Hill', 'Vmax*x**n/(K**n + x**n)',
        {'Vmax': 1., 'K': 1., 'n': 1.},
        bounds={'K': {'min': 0.}, 'n': {'min': 0.}},
        guess=_guessHill,
        descr='Vmax: plateau, K: x at half of the plateau, '
        'n: Hill coefficient'),
    Preset(
        'Michaelis-Menten', 'Vmax*x/(Km + x)',
        {'Vmax': 1., 'Km': 1.},
        guess=_guessMichaelisMenten,
        descr='Vmax: maximum rate, Km: x at half of the maximum rate'),
    Preset(
        'Power law', 'A*x**b', {'A': 1., 'b': 1.},
        guess=_guessPowerLaw,
        descr='A: value at x=1, b: exponent'),
    Preset(
        'Arrhenius', 'exp(lnA - Ea/(%s*x))' % GAS_CONSTANT,
        {'lnA': 0., 'Ea': 50000.},
        guess=_guessArrhenius,
        descr='Rate constant against temperature x in kelvin. lnA: '
        'natural log of the pre-exponential factor, Ea: activation '
        'energy in J/mol'),
]

_BYNAME = {p.name: p for p in BUILTIN}

def builtinNames():
    """Names of the built-in presets, in menu order."""
    return [p.name for p in BUILTIN]

###########################################################################
# presets saved by the user, kept in the preferences

def _settingdb():
    from ..setting import settingdb
    return settingdb

def _validUser(entry):
    """Check an entry read back from the preferences."""
    return (
        isinstance(entry, dict) and
        isinstance(entry.get('function'), str) and
        isinstance(entry.get('values'), dict) and
        isinstance(entry.get('bounds', {}), dict))

def userPresets():
    """Return dict of name -> Preset for the presets saved by the user."""
    stored = _settingdb().get(USER_PRESETS_KEY, {})
    out = {}
    if isinstance(stored, dict):
        for name, entry in stored.items():
            if isinstance(name, str) and _validUser(entry):
                try:
                    values = {
                        str(k): float(v)
                        for k, v in entry['values'].items()}
                except (TypeError, ValueError):
                    continue
                out[name] = Preset(
                    name, entry['function'], values,
                    bounds=entry.get('bounds', {}),
                    descr='Saved preset', user=True)
    return out

def userNames():
    """Sorted names of the presets saved by the user."""
    return sorted(userPresets())

def saveUserPreset(name, function, values, bounds=None):
    """Save a fit function under a name, for use in any document.

    Built-in names cannot be replaced.
    """
    name = name.strip()
    if not name:
        raise ValueError('The preset needs a name')
    if name in _BYNAME:
        raise ValueError('"%s" is the name of a built-in preset' % name)
    db = _settingdb()
    stored = db.get(USER_PRESETS_KEY, {})
    stored = dict(stored) if isinstance(stored, dict) else {}
    stored[name] = {
        'function': str(function),
        'values': {str(k): float(v) for k, v in values.items()},
        'bounds': {
            str(k): dict(v) for k, v in (bounds or {}).items()
            if k in values},
    }
    db[USER_PRESETS_KEY] = stored

def removeUserPreset(name):
    """Delete a preset saved by the user. Returns whether it existed."""
    db = _settingdb()
    stored = db.get(USER_PRESETS_KEY, {})
    if not isinstance(stored, dict) or name not in stored:
        return False
    stored = dict(stored)
    del stored[name]
    db[USER_PRESETS_KEY] = stored
    return True

def getPreset(name):
    """Look up a preset by name: built in first, then the user's.

    Returns None if there is no such preset.
    """
    if name in _BYNAME:
        return _BYNAME[name]
    return userPresets().get(name)
