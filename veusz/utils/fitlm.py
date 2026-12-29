#    Copyright (C) 2005 Jeremy S. Sanders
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

"""
Numerical fitting of functions to data.
"""

import sys

import numpy as N
try:
    import numpy.linalg as NLA
except:
    import scipy.linalg as NLA

# print the parameters at every improving step (set by the fit widget
# from the preferences)
printSteps = False

def fitLM(func, params, xvals, yvals, errors,
          stopdeltalambda = 1e-13,
          deltaderiv = 1e-6, maxiters = 200, Lambda = 1e-4):

    """
    Use Marquardt method as described in Bevington & Robinson to fit data

    func is a python function to evaluate. It takes two parameters, the
    parameters to fit as a numpy, and the values of x to evaluate the
    function at

    params is a numpy of parameters to fit for. These are passed to
    the function.

    xvals are x data points (numpy), yvals are the y data points (numarray)
    errors are a numpy of errors on the y data points.
    Set all to 1 if not important.

    stopdeltalambda: stop when chi2 improves by less than this fraction
    deltaderiv: fractional change to make in parameters to calculate
     derivative (absolute change if the parameter is zero)
    maxiters: maximum number of better fitting solutions before stopping
    Lambda: starting lambda value (as described in Bevington)

    Returns (params, chi2, dof)
    """

    params = N.array(params, dtype='float64')
    nparams = len(params)

    # optimisation to avoid computing this all the time
    inve2 = 1. / errors**2

    # work out fit using current parameters
    oldfunc = func(params, xvals)
    chi2 = ( (oldfunc - yvals)**2 * inve2 ).sum()

    # initialise temporary space
    derivs = N.zeros( (nparams, len(xvals)), dtype='float64' )

    done = False
    iters = 0
    while iters < maxiters and not done:
        # calculate the derivative of the function at each of the
        # points wrt the parameters, using central differences
        for i in range(nparams):
            orig = params[i]
            delta = deltaderiv*abs(orig) if orig != 0 else deltaderiv
            params[i] = orig + delta
            funcplus = func(params, xvals)
            params[i] = orig - delta
            funcminus = func(params, xvals)
            params[i] = orig
            derivs[i] = (funcplus - funcminus) * (0.5/delta)

        # beta is -0.5 * dchi2 / dparam
        beta = N.dot(derivs, (yvals - oldfunc) * inve2)

        # alpha is the curvature matrix
        alpha = N.dot(derivs * inve2, derivs.T)

        # try increasing lambda until we get a better fit
        better = False
        while not better:
            # twiddle alpha using lambda
            thisalpha = alpha * (
                1. + N.identity(nparams, dtype='float64')*Lambda)

            # now work out deltas on parameters to get better fit
            try:
                deltas = NLA.solve(thisalpha, beta)
            except NLA.LinAlgError:
                deltas = N.dot(NLA.pinv(thisalpha), beta)

            # new solution
            new_params = params+deltas
            new_func = func(new_params, xvals)
            new_chi2 = ( (new_func - yvals)**2 * inve2 ).sum()

            if N.isnan(new_chi2) or new_chi2 > chi2:
                # if solution is worse, increase lambda
                Lambda *= 10.
                if Lambda > 1e20:
                    # cannot improve the solution any more
                    break
            else:
                better = True

        if not better:
            if N.isnan(new_chi2):
                sys.stderr.write('Chi2 is NaN. Aborting fit.\n')
            done = True
            break

        # better fit, so we accept this solution

        # stop if the change is small
        done = chi2 - new_chi2 <= stopdeltalambda*chi2

        chi2 = new_chi2
        params = new_params
        oldfunc = new_func
        Lambda = max(Lambda*0.1, 1e-12)

        # format new parameters
        iters += 1
        if printSteps:
            p = [iters, chi2] + params.tolist()
            print(("%5i " + "%8g " * (nparams+1)) % tuple(p))

    if not done:
        sys.stderr.write("Warning: maximum number of iterations reached\n")

    # print out fit statistics at end
    dof = len(yvals) - nparams
    redchi2 = chi2 / dof if dof > 0 else N.nan
    if printSteps:
        print("chi^2 = %g, dof = %i, reduced-chi^2 = %g" % (
            chi2, dof, redchi2))

    return (params, chi2, dof)
