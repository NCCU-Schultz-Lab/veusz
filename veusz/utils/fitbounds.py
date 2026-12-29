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

"""Least-squares fitting with bounded and fixed parameters.

fitConstrained has the same job as fitLM, but each parameter can be
given a lower and/or upper limit, or be held at its starting value.

Fixed parameters are simply left out of the problem. Limits are handled
by scipy.optimize.least_squares if scipy is installed. Without scipy,
the limited parameters are mapped onto unlimited internal ones (the
transformation used by MINUIT) and the ordinary fitLM fitter is run on
those.
"""

import sys

import numpy as N

from . import fitlm
from .fitlm import fitLM

def cleanConstraints(names, values, bounds):
    """Turn the fit widget's bounds setting into arrays.

    names: list of parameter names
    values: dict of name -> starting value
    bounds: dict of name -> {'min': m, 'max': m, 'fixed': bool}

    Returns (lower, upper, fixed): float arrays using -inf/+inf for no
    limit, and a bool array. Entries for unknown names are ignored.
    Raises ValueError if a minimum is not below its maximum.
    """
    lower = N.full(len(names), -N.inf)
    upper = N.full(len(names), N.inf)
    fixed = N.zeros(len(names), dtype=bool)
    for i, name in enumerate(names):
        b = bounds.get(name)
        if not b:
            continue
        if b.get('fixed'):
            fixed[i] = True
        if b.get('min') is not None:
            lower[i] = b['min']
        if b.get('max') is not None:
            upper[i] = b['max']
        if not fixed[i] and not lower[i] < upper[i]:
            raise ValueError(
                'Minimum of %s (%g) is not below its maximum (%g)' % (
                    name, lower[i], upper[i]))
    return lower, upper, fixed

def moveInside(params, lower, upper):
    """Return a copy of params moved inside the limits.

    A starting value on or outside a limit is moved just inside it, as
    the fitters cannot start from the edge of the allowed range.
    """
    out = N.array(params, dtype=N.float64)
    for i in range(len(out)):
        lo, hi = lower[i], upper[i]
        if N.isfinite(lo) and N.isfinite(hi):
            margin = 1e-3*(hi-lo)
        else:
            margin = 1e-3*max(1., abs(out[i]))
        if out[i] <= lo:
            out[i] = lo + margin
        if out[i] >= hi:
            out[i] = hi - margin
    return out

def _toInternal(p, lo, hi):
    """Map a limited parameter value to its unlimited internal value."""
    if N.isfinite(lo) and N.isfinite(hi):
        return N.arcsin(N.clip(2.*(p-lo)/(hi-lo) - 1., -1., 1.))
    elif N.isfinite(lo):
        return N.sqrt(max((p-lo+1.)**2 - 1., 0.))
    elif N.isfinite(hi):
        return N.sqrt(max((hi-p+1.)**2 - 1., 0.))
    return p

def _toExternal(u, lo, hi):
    """Inverse of _toInternal."""
    if N.isfinite(lo) and N.isfinite(hi):
        return lo + 0.5*(hi-lo)*(N.sin(u)+1.)
    elif N.isfinite(lo):
        return lo - 1. + N.sqrt(u*u + 1.)
    elif N.isfinite(hi):
        return hi + 1. - N.sqrt(u*u + 1.)
    return u

def fitConstrained(func, params, lower, upper, fixed,
                   xvals, yvals, errors, usescipy=True):
    """Fit func to the data, keeping parameters within limits.

    func, params, xvals, yvals, errors: as for fitLM
    lower, upper: arrays of limits (-inf and +inf for none)
    fixed: bool array, True for parameters to hold at their value
    usescipy: use scipy for the limits if it is installed

    Returns (params, chi2, dof). Fixed parameters do not count against
    the degrees of freedom.
    """
    params = N.array(params, dtype=N.float64)
    lower = N.asarray(lower, dtype=N.float64)
    upper = N.asarray(upper, dtype=N.float64)
    fixed = N.asarray(fixed, dtype=bool)
    free = N.nonzero(~fixed)[0]
    inve2 = 1./errors**2

    def chi2of(p):
        return float(((func(p, xvals) - yvals)**2 * inve2).sum())

    dof = len(yvals) - len(free)

    if len(free) == 0:
        chi2 = chi2of(params)
        print("All parameters are fixed: nothing to fit")
        print("chi^2 = %g, dof = %i" % (chi2, dof))
        return params, chi2, dof

    limited = N.isfinite(lower[free]) | N.isfinite(upper[free])
    params[free] = moveInside(params[free], lower[free], upper[free])

    def full(pfree):
        """Complete parameter array from the free values."""
        p = params.copy()
        p[free] = pfree
        return p

    if not limited.any():
        # only fixed parameters: the standard fitter on the remainder
        pfree, chi2, dof = fitLM(
            lambda pfree, x: func(full(pfree), x),
            params[free].copy(), xvals, yvals, errors)
        return full(pfree), chi2, dof

    least_squares = None
    if usescipy:
        try:
            from scipy.optimize import least_squares
        except ImportError:
            pass

    if least_squares is not None:
        def resid(pfree):
            r = (func(full(pfree), xvals) - yvals) / errors
            # the solver cannot take non-finite residuals
            return N.where(N.isfinite(r), r, 1e150)

        res = least_squares(
            resid, params[free], bounds=(lower[free], upper[free]),
            method='trf', x_scale='jac')
        if not res.success:
            sys.stderr.write("Warning: fit did not converge: %s\n" % res.message)
        out = full(res.x)
    else:
        lo, hi = lower[free], upper[free]

        def external(u):
            return N.array([
                _toExternal(u[i], lo[i], hi[i]) for i in range(len(u))])

        u0 = N.array([
            _toInternal(params[free][i], lo[i], hi[i])
            for i in range(len(free))])
        u, chi2, dof = fitLM(
            lambda u, x: func(full(external(u)), x),
            u0, xvals, yvals, errors)
        out = full(external(u))

    # guard against rounding taking a value over its limit
    out[free] = N.clip(out[free], lower[free], upper[free])
    chi2 = chi2of(out)
    if fitlm.printSteps:
        print("chi^2 = %g, dof = %i, reduced-chi^2 = %g" % (
            chi2, dof, chi2/dof if dof > 0 else N.nan))
    return out, chi2, dof
