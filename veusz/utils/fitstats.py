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

"""
Statistics of a least-squares fit: parameter standard errors,
covariance, goodness of fit, confidence band and a text report.

Only numpy and the standard library are needed.
"""

import math
import statistics

import numpy as N

# relative step used for numerical derivatives (central differences)
DERIV_STEP = 1e-6

def jacobian(func, params, xvals, step=DERIV_STEP):
    """Derivatives of func(params, xvals) with respect to each parameter.

    Returns an array with shape (len(params), len(xvals)), computed
    by central differences.
    """

    params = N.array(params, dtype='float64')
    xvals = N.asarray(xvals, dtype='float64')
    out = N.zeros((len(params), len(xvals)), dtype='float64')
    for i in range(len(params)):
        orig = params[i]
        h = step*abs(orig) if orig != 0 else step
        params[i] = orig + h
        fplus = func(params, xvals)
        params[i] = orig - h
        fminus = func(params, xvals)
        params[i] = orig
        out[i] = (fplus - fminus) / (2*h)
    return out

def covarianceFromJacobian(jac, errors):
    """Covariance matrix of the parameters, (J^T W J)^-1, where the
    weights W are 1/errors**2. Not scaled by reduced chi-squared."""

    wjac = jac / errors
    alpha = N.dot(wjac, wjac.T)
    try:
        return N.linalg.inv(alpha)
    except N.linalg.LinAlgError:
        # parameters which cannot be separated by the data
        return N.linalg.pinv(alpha)

def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function."""
    tiny = 1e-300
    qab, qap, qam = a+b, a+1., a-1.
    c = 1.
    d = 1. - qab*x/qap
    if abs(d) < tiny:
        d = tiny
    d = 1./d
    h = d
    for m in range(1, 500):
        m2 = 2*m
        aa = m*(b-m)*x / ((qam+m2)*(a+m2))
        d = 1. + aa*d
        if abs(d) < tiny:
            d = tiny
        c = 1. + aa/c
        if abs(c) < tiny:
            c = tiny
        d = 1./d
        h *= d*c
        aa = -(a+m)*(qab+m)*x / ((a+m2)*(qap+m2))
        d = 1. + aa*d
        if abs(d) < tiny:
            d = tiny
        c = 1. + aa/c
        if abs(c) < tiny:
            c = tiny
        d = 1./d
        delta = d*c
        h *= delta
        if abs(delta-1.) < 1e-15:
            break
    return h

def _betainc(a, b, x):
    """Regularized incomplete beta function I_x(a, b)."""
    if x <= 0.:
        return 0.
    if x >= 1.:
        return 1.
    lnfront = (
        math.lgamma(a+b) - math.lgamma(a) - math.lgamma(b) +
        a*math.log(x) + b*math.log1p(-x) )
    front = math.exp(lnfront)
    if x < (a+1.)/(a+b+2.):
        return front*_betacf(a, b, x)/a
    else:
        return 1. - front*_betacf(b, a, 1.-x)/b

def studentTCDF(t, dof):
    """Cumulative distribution of Student's t with dof degrees of freedom."""
    tail = 0.5*_betainc(0.5*dof, 0.5, dof/(dof+t*t))
    return 1.-tail if t > 0 else tail

def studentTQuantile(p, dof):
    """Value of t below which a fraction p of Student's t distribution
    lies (0.5 <= p < 1)."""

    if not (0.5 <= p < 1) or dof <= 0:
        return math.nan
    if p == 0.5:
        return 0.

    # bracket then bisect
    lo, hi = 0., 1.
    while studentTCDF(hi, dof) < p:
        hi *= 2.
        if hi > 1e300:
            return math.inf
    for i in range(200):
        mid = 0.5*(lo+hi)
        if studentTCDF(mid, dof) < p:
            lo = mid
        else:
            hi = mid
        if hi-lo <= 1e-14*hi:
            break
    return 0.5*(lo+hi)

def normalQuantile(p):
    """Value below which a fraction p of the normal distribution lies."""
    return statistics.NormalDist().inv_cdf(p)

def criticalValue(conflevel, dof, scaled):
    """Multiplier of a standard error which gives a two-sided
    confidence interval at conflevel percent.

    Student's t is used if the errors were scaled using the scatter
    of the data (scaled=True), otherwise the normal distribution.

    Returns (value, name of distribution).
    """

    frac = min(max(conflevel/100., 0.), 0.999999999)
    p = 0.5 + 0.5*frac
    if scaled:
        return studentTQuantile(p, dof), 't'
    else:
        return normalQuantile(p) if frac > 0 else 0., 'normal'

def fitStatistics(func, names, params, xvals, yvals, errors,
                  scaled=True, conflevel=95., fixed=()):
    """Compute the statistics of a completed fit.

    func(params, xvals): model function
    names: names of the parameters
    params: best fitting parameters (same order as names)
    xvals, yvals, errors: the data which were fitted
    scaled: if True, the errors only give the relative weights of
      the points (e.g. data without error bars), so the covariance
      matrix is scaled by reduced chi-squared. If False, the errors
      are taken as the true standard deviations of the points.
    conflevel: confidence level in percent for intervals
    fixed: names of parameters which were held fixed in the fit.
      These get no error and do not count as fitted parameters.

    Returns a dict containing only plain Python types, suitable
    for storing as JSON.
    """

    params = N.array(params, dtype='float64')
    npts = len(xvals)
    nparam = len(params)
    fixed = [n for n in names if n in fixed]
    free = [i for i, n in enumerate(names) if n not in fixed]
    dof = npts - len(free)

    model = func(params, xvals) + N.zeros(npts)
    resid = yvals - model
    weights = 1./errors**2
    chi2 = float((resid**2 * weights).sum())
    redchi2 = chi2/dof if dof > 0 else math.nan

    # sums of squares: weighted if the data have real errors
    if scaled and N.allclose(errors, errors[0]):
        sw = N.ones(npts)
    else:
        sw = weights
    wssres = float((sw*resid**2).sum())
    ymean = (sw*yvals).sum() / sw.sum()
    sstot = float((sw*(yvals-ymean)**2).sum())
    if sstot > 0:
        rsquared = 1. - wssres/sstot
        if dof > 0 and npts > 1:
            adjrsquared = 1. - (1.-rsquared)*(npts-1)/dof
        else:
            adjrsquared = math.nan
    else:
        rsquared = adjrsquared = math.nan

    # plain (unweighted) sum of squared residuals
    ssres = float((resid**2).sum())

    # covariance of the free parameters (zero for fixed parameters)
    jac = jacobian(func, params, xvals)
    cov = N.zeros((nparam, nparam), dtype='float64')
    if free:
        freecov = covarianceFromJacobian(jac[free], errors)
        if scaled:
            freecov = freecov*redchi2
        cov[N.ix_(free, free)] = freecov
    with N.errstate(invalid='ignore'):
        stderrs = N.sqrt(N.diag(cov))

    crit, critdist = criticalValue(conflevel, dof, scaled)

    return {
        'names': list(names),
        'fixed': fixed,
        'values': [float(v) for v in params],
        'errors': [float(v) for v in stderrs],
        'covariance': [[float(v) for v in row] for row in cov],
        'npoints': int(npts),
        'dof': int(dof),
        'chi2': chi2,
        'redchi2': float(redchi2),
        'ssres': ssres,
        'residsd': math.sqrt(ssres/dof) if dof > 0 else math.nan,
        'rsquared': float(rsquared),
        'adjrsquared': float(adjrsquared),
        'scaled': bool(scaled),
        'conflevel': float(conflevel),
        'critvalue': float(crit),
        'critdist': critdist,
    }

def correlationMatrix(result):
    """Get correlation matrix (numpy array) from statistics dict."""
    cov = N.array(result['covariance'], dtype='float64')
    with N.errstate(invalid='ignore', divide='ignore'):
        sd = N.sqrt(N.diag(cov))
        return cov / N.outer(sd, sd)

def freeCorrelation(result):
    """Names and correlation matrix of the parameters which were
    not held fixed."""
    fixed = result.get('fixed', ())
    idx = [i for i, n in enumerate(result['names']) if n not in fixed]
    corr = correlationMatrix(result)
    return [result['names'][i] for i in idx], corr[N.ix_(idx, idx)]

def confidenceBand(func, result, xvals):
    """Confidence band of the fitted curve by the delta method.

    Returns (model, halfwidth) evaluated at xvals. The band is
    model-halfwidth to model+halfwidth, at the confidence level
    which was used to compute the statistics.
    """

    params = N.array(result['values'], dtype='float64')
    cov = N.array(result['covariance'], dtype='float64')
    xvals = N.asarray(xvals, dtype='float64')
    model = func(params, xvals) + N.zeros(len(xvals))
    jac = jacobian(func, params, xvals)
    with N.errstate(invalid='ignore'):
        var = N.einsum('ix,ij,jx->x', jac, cov, jac)
        halfwidth = result['critvalue'] * N.sqrt(var)
    return model, halfwidth

###########################################################################
# text and table reports

def _fmt(v, digits=7):
    """Format a number for the report."""
    if v is None:
        return ''
    if isinstance(v, int):
        return '%i' % v
    if not math.isfinite(v):
        return 'n/a'
    return '%.*g' % (digits, v)

def confidenceIntervals(result):
    """Return list of (low, high) intervals for the parameters."""
    crit = result['critvalue']
    return [
        (v - crit*e, v + crit*e)
        for v, e in zip(result['values'], result['errors'])
    ]

def _levelText(result):
    return '%g%%' % result['conflevel']

def weightsText(result):
    """Describe how the points were weighted and the errors computed."""
    if result['scaled']:
        if result.get('weighting') == 'relative':
            w = 'Weights: relative (1/y^2); the data have no error bars.'
        else:
            w = 'Weights: equal; the data have no error bars.'
        return [
            w,
            'Parameter errors are scaled by the square root of reduced '
            'chi-squared.',
        ]
    else:
        return [
            'Weights: 1/error^2, from the error bars of the data.',
            'Parameter errors are not scaled by reduced chi-squared.',
        ]

def statisticsRows(result):
    """List of (label, value text) for the goodness of fit numbers."""
    rows = [
        ('Number of points', _fmt(result['npoints'])),
        ('Degrees of freedom', _fmt(result['dof'])),
    ]
    if result['scaled']:
        rows += [
            ('Residual sum of squares', _fmt(result['ssres'])),
            ('Residual standard deviation', _fmt(result['residsd'])),
        ]
    else:
        rows += [
            ('Chi-squared', _fmt(result['chi2'])),
            ('Reduced chi-squared', _fmt(result['redchi2'])),
        ]
    rows += [
        ('R-squared', _fmt(result['rsquared'])),
        ('Adjusted R-squared', _fmt(result['adjrsquared'])),
    ]
    return rows

def _table(rows, leftcols=1):
    """Format a list of rows of text as aligned columns."""
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    out = []
    for r in rows:
        cells = []
        for i, (c, w) in enumerate(zip(r, widths)):
            cells.append(c.ljust(w) if i < leftcols else c.rjust(w))
        out.append('  '.join(cells).rstrip())
    return out

def headerRows(result):
    """List of (label, text) describing what was fitted."""
    rows = []
    if result.get('widget'):
        rows.append(('Fit', result['widget']))
    if result.get('function'):
        rows.append(('Function', '%s = %s' % (
            result.get('depvar', 'y'), result['function'])))
    if result.get('data'):
        rows.append(('Data', result['data']))
    if result.get('range'):
        rows.append(('Range', result['range']))
    if result.get('fitter'):
        rows.append(('Method', result['fitter']))
    return rows

def formatReport(result):
    """Make a plain text report from the statistics dict."""

    lines = ['%s: %s' % r for r in headerRows(result)]
    lines += weightsText(result)
    lines.append('')

    level = _levelText(result)
    rows = [('Parameter', 'Value', 'Std. error',
             '%s CI low' % level, '%s CI high' % level)]
    fixed = result.get('fixed', ())
    atbound = result.get('atbound', ())
    for n, v, e, (lo, hi) in zip(
            result['names'], result['values'], result['errors'],
            confidenceIntervals(result)):
        if n in fixed:
            rows.append((n, _fmt(v, 8), '(fixed)', '', ''))
        elif n in atbound:
            rows.append((n + ' *', _fmt(v, 8), _fmt(e, 5), '', ''))
        else:
            rows.append((n, _fmt(v, 8), _fmt(e, 5), _fmt(lo, 8), _fmt(hi, 8)))
    lines += _table(rows)
    if any(n in atbound for n in result['names']):
        lines.append(
            '* At one of its bounds: the standard error and interval '
            'are not meaningful.')
    lines.append('')

    lines += _table([(l+':', v) for l, v in statisticsRows(result)])
    lines.append('')

    names, corr = freeCorrelation(result)
    if len(names) > 1:
        lines.append('Correlation matrix:')
        rows = [[''] + names]
        for n, crow in zip(names, corr):
            rows.append([n] + [
                '%.4f' % c if math.isfinite(c) else 'n/a' for c in crow])
        lines += _table(rows)
        lines.append('')

    if result.get('datasets'):
        ds = result['datasets']
        if ds.get('resid'):
            lines.append('Residuals dataset: %s' % ds['resid'])
        if ds.get('lo'):
            lines.append(
                '%s confidence band (%s = %s): %s and %s, or %s with '
                'error bars, against %s' % (
                    level, result['critdist'], _fmt(result['critvalue'], 4),
                    ds['lo'], ds['hi'], ds['band'], ds['bandx']))

    while lines and lines[-1] == '':
        lines.pop()
    return '\n'.join(lines) + '\n'

def reportTable(result):
    """Return the report as a list of rows (lists), for writing as CSV."""

    rows = [list(r) for r in headerRows(result)]
    rows += [[t] for t in weightsText(result)]
    rows.append([])

    level = _levelText(result)
    rows.append([
        'Parameter', 'Value', 'Std. error',
        '%s CI low' % level, '%s CI high' % level])
    for n, v, e, (lo, hi) in zip(
            result['names'], result['values'], result['errors'],
            confidenceIntervals(result)):
        if n in result.get('fixed', ()):
            rows.append([n, repr(v), 'fixed', '', ''])
        elif n in result.get('atbound', ()):
            rows.append([n, repr(v), repr(e), 'at bound', 'at bound'])
        else:
            rows.append([n, repr(v), repr(e), repr(lo), repr(hi)])
    rows.append([])

    rows.append(['Statistic', 'Value'])
    for key, label in (
            ('npoints', 'Number of points'),
            ('dof', 'Degrees of freedom'),
            ('chi2', 'Chi-squared'),
            ('redchi2', 'Reduced chi-squared'),
            ('ssres', 'Residual sum of squares'),
            ('residsd', 'Residual standard deviation'),
            ('rsquared', 'R-squared'),
            ('adjrsquared', 'Adjusted R-squared'),
            ('conflevel', 'Confidence level (%)'),
    ):
        if result['scaled'] and key in ('chi2', 'redchi2'):
            # arbitrary numbers if the data have no error bars
            continue
        rows.append([label, repr(result[key])])
    rows.append([])

    names, corr = freeCorrelation(result)
    rows.append(['Correlation matrix'] + names)
    for n, crow in zip(names, corr):
        rows.append([n] + [repr(float(c)) for c in crow])
    return rows
