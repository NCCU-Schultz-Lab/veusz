# fitting plotter

#    Copyright (C) 2005 Jeremy S. Sanders
#    Email: Jeremy Sanders <jeremy@jeremysanders.net>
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

import re
import sys
import json

import numpy as N

from .. import document
from .. import datasets
from .. import setting
from .. import utils
from .. import qtall as qt

from .function import FunctionPlotter
from . import widget

# try importing iminuit first, then minuit, then None
try:
    import iminuit as minuit
except ImportError:
    try:
        import minuit
    except ImportError:
        minuit = None

# Check whether iminuit version is old (1.x)
if minuit is not None:
    if minuit.__version__[0:1] == '1':
        isiminuit1 = True
    else:
        isiminuit1 = False

def _(text, disambiguation=None, context='Fit'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class _FitNotifier(qt.QObject):
    """Tells interested parts of the program that a fit was done."""

    # emitted with the fit widget after its fit action has run
    sigFitted = qt.pyqtSignal(object)

fitnotifier = _FitNotifier()

def minuitFit(evalfunc, params, names, values, xvals, yvals, yserr):
    """Do fitting with minuit (if installed)."""

    def chi2(params):
        """generate a lambda function to impedance-match between PyMinuit's
        use of multiple parameters versus our use of a single numpy vector."""
        c = ((evalfunc(params, xvals) - yvals)**2 / yserr**2).sum()
        if chi2.runningFit:
            chi2.iters += 1
            p = [chi2.iters, c] + params.tolist()
            str = ("%5i " + "%8g " * (len(params)+1)) % tuple(p)
            print(str)

        return c

    namestr = ', '.join(names)
    fnstr = 'lambda %s: chi2(N.array([%s]))' % (namestr, namestr)

    # this is safe because the only user-controlled variable is len(names)
    fn = eval(fnstr, {'chi2' : chi2, 'N' : N})

    print(_('Fitting via Minuit:'))
    m = minuit.Minuit(fn, **values)

    # set errordef explicitly (least-squares: 1.0 or log-likelihood: 0.5)
    m.errordef = 1.0

    # ask for a more precise minimum than the default (0.1), so that
    # the parameters are good to many more digits than their errors
    m.tol = 1e-5

    # run the fit
    chi2.runningFit = True
    chi2.iters = 0
    m.migrad()

    # do some error analysis
    have_symerr, have_err = False, False
    try:
        chi2.runningFit = False
        m.hesse()
        have_symerr = True
        m.minos()
        have_err = True
    except Exception as e:
        print(e)
        if str(e).startswith('Discovered a new minimum'):
            # the initial fit really failed
            raise

    # print the results
    retchi2 = m.fval
    dof = len(yvals) - len(params)
    redchi2 = retchi2 / dof

    if have_err:
        if isiminuit1:
            results = ["    %s = %g \u00b1 %g (+%g / %g)" % (
                n, m.values[n], m.errors[n], m.merrors[(n, 1.0)],
                m.merrors[(n, -1.0)]) for n in names]
        else:
            results = ["    %s = %g \u00b1 %g (+%g / %g)" % (
                n, m.values[n], m.errors[n], m.merrors[n].upper,
                m.merrors[n].lower) for n in names]
        print(_('Fit results:\n') + "\n".join(results))
    elif have_symerr:
        print(_('Fit results:\n') + "\n".join([
            "    %s = %g \u00b1 %g" % (n, m.values[n], m.errors[n])
            for n in names]))
        print(_('MINOS error estimate not available.'))
    else:
        print(_('Fit results:\n') + "\n".join([
            '    %s = %g' % (n, m.values[n]) for n in names]))
        print(_('No error analysis available: fit quality uncertain'))

    print("chi^2 = %g, dof = %i, reduced-chi^2 = %g" % (retchi2, dof, redchi2))

    vals = {name:m.values[name] for name in names}
    return vals, retchi2, dof

class Fit(FunctionPlotter):
    """A plotter to fit a function to data."""

    typename='fit'
    allowusercreation=True
    description=_('Fit a function to data')

    def __init__(self, parent, name=None):
        FunctionPlotter.__init__(self, parent, name=name)

        self.addAction( widget.Action(
            'fit', self.actionFit,
            descr=_('Fit function'),
            usertext=_('Fit function')) )

    @classmethod
    def addSettings(klass, s):
        """Construct list of settings."""
        FunctionPlotter.addSettings(s)

        s.add( setting.DatasetExtended(
            'xData', 'x',
            descr=_('X data to fit (dataset name, list of values or expression)'),
            usertext=_('X data')), 0 )
        s.add( setting.DatasetExtended(
            'yData', 'y',
            descr=_('Y data to fit (dataset name, list of values or expression)'),
            usertext=_('Y data')), 1 )
        s.add( setting.FloatDict(
            'values',
            {'a': 0.0, 'b': 1.0},
            descr=_('Variables and fit values'),
            usertext=_('Parameters')), 3 )
        s.add( setting.Choice(
            'defErrType', ['absolute', 'relative'], 'absolute',
            descr=_('Default error type'),
            usertext=_('Def. error type')) )
        s.add( setting.Float(
            'defErr', 0.05,
            descr = 'Default absolute/relative error value for data',
            usertext=_('Default error')))
        s.add(setting.FloatOrAuto(
            'fitMin', 'Auto',
            descr=_('Minimum value at which to fit function'),
            usertext=_('Min. fit range')))
        s.add(setting.FloatOrAuto(
            'fitMax', 'Auto',
            descr=_('Maximum value at which to fit function'),
            usertext=_('Max. fit range')))

        s.add( setting.Bool(
            'fitRange', False,
            descr=_(
                'Fit only the data between the minimum and maximum '
                'of the axis for the function variable'),
            usertext=_('Fit only range')), 4 )
        s.add( setting.WidgetChoice(
            'outLabel', '',
            descr=_('Write best fit parameters to this text label after fitting'),
            widgettypes=('label',),
            usertext=_('Output label')), 5 )
        s.add( setting.Choice(
            'outLabelFormat',
            ['values', 'values-errors', 'report'], 'values',
            descr=_('What to write to the output label after fitting'),
            descriptions=[
                _('Parameter values and reduced chi-squared'),
                _('Parameter values with standard errors, and R-squared'),
                _('Values with standard errors, R-squared, adjusted '
                  'R-squared and number of points'),
            ],
            usertext=_('Label format')), 6 )
        s.add( setting.Bool(
            'outDatasets', True,
            descr=_(
                'Make datasets of the residuals and confidence band '
                'when fitting'),
            usertext=_('Output datasets')), 7 )
        s.add( setting.Str(
            'outPrefix', '',
            descr=_(
                'Start of the names of the output datasets '
                '(the name of this widget if empty)'),
            usertext=_('Dataset prefix')), 8 )
        s.add( setting.Float(
            'confLevel', 95.,
            minval=0., maxval=99.9999,
            descr=_(
                'Confidence level in percent for the confidence band '
                'and parameter intervals'),
            usertext=_('Confidence level')), 9 )
        s.add( setting.Str(
            'outExpr', '',
            descr=_('Output best fitting expression'),
            usertext=_('Output expression')),
            10, readonly=True )
        s.add( setting.Float(
            'chi2', -1,
            descr='Output chi^2 from fitting',
            usertext=_('Fit &chi;<sup>2</sup>')),
            11, readonly=True )
        s.add( setting.Int(
            'dof', -1,
            descr=_('Output degrees of freedom from fitting'),
            usertext=_('Fit d.o.f.')),
            12, readonly=True )
        s.add( setting.Float(
            'redchi2', -1,
            descr=_('Output reduced-chi-squared from fitting'),
            usertext=_('Fit reduced &chi;<sup>2</sup>')),
            13, readonly=True )
        # the statistics of the last fit as JSON text. This is a
        # hidden setting (not a read-only one) so that it is saved
        # in the document.
        s.add( setting.Str(
            'fitResult', '',
            descr=_('Statistics of the last fit'),
            usertext=_('Fit result'),
            hidden=True) )

        f = s.get('function')
        f.newDefault('a + b*x')
        f.descr = _('Function to fit')

    def affectsAxisRange(self):
        """This widget provides range information about these axes."""
        s = self.settings
        return ( (s.xAxis, 'sx'), (s.yAxis, 'sy') )

    def getRange(self, axis, depname, axrange):
        """Update range with range of data."""
        dataname = {'sx': 'xData', 'sy': 'yData'}[depname]
        data = self.settings.get(dataname).getData(self.document)
        if data:
            drange = data.getRange()
            if drange:
                axrange[0] = min(axrange[0], drange[0])
                axrange[1] = max(axrange[1], drange[1])

    def initEnviron(self):
        """Copy data into environment."""
        env = self.document.evaluate.context.copy()
        env.update( self.settings.values )
        return env

    def getFitResult(self):
        """Return dict of the statistics from the last fit, or None.

        See utils.fitstats.fitStatistics for the contents.
        """
        text = self.settings.fitResult
        if not text:
            return None
        try:
            result = json.loads(text)
        except ValueError:
            return None
        if not isinstance(result, dict) or 'names' not in result:
            return None
        return result

    def getFitReport(self):
        """Return text report on the last fit (or empty string)."""
        result = self.getFitResult()
        if result is None:
            return ''
        try:
            return utils.fitstats.formatReport(result)
        except (KeyError, ValueError, TypeError, IndexError):
            return ''

    def outputDatasetNames(self):
        """Names of the datasets written by fitting."""
        prefix = self.settings.outPrefix.strip() or self.name
        return {
            'resid': prefix + '_resid',
            'bandx': prefix + '_bandx',
            'band': prefix + '_band',
            'lo': prefix + '_lo',
            'hi': prefix + '_hi',
        }

    def updateOutputLabel(self, ops, vals, chi2, dof, result=None):
        """Use best fit parameters to update text label."""
        s = self.settings
        labelwidget = s.get('outLabel').findWidget()

        if labelwidget is not None:
            loc = self.document.locale
            def fmt(v):
                return utils.formatNumber(v, '%.4Vg', locale=loc)

            fmttype = s.outLabelFormat
            if result is None:
                fmttype = 'values'

            # build up a set of X=Y values
            txt = []
            if fmttype == 'values':
                for l, v in sorted(vals.items()):
                    txt.append( '%s = %s' % (l, fmt(v)) )
            else:
                for l, v, e in zip(
                        result['names'], result['values'], result['errors']):
                    txt.append( r'%s = %s \pm %s' % (l, fmt(v), fmt(e)) )

            # add chi2 output
            if fmttype == 'values' or not result['scaled']:
                if dof > 0:
                    txt.append( r'\chi^{2}_{\nu} = %s/%i = %s' % (
                        fmt(chi2), dof, fmt(chi2/dof) ))
                else:
                    txt.append( r'\chi^{2} = %s' % fmt(chi2) )

            if fmttype != 'values':
                txt.append( 'R^{2} = %s' % utils.formatNumber(
                    result['rsquared'], '%.5Vg', locale=loc) )
            if fmttype == 'report':
                txt.append( r'Adjusted R^{2} = %s' % utils.formatNumber(
                    result['adjrsquared'], '%.5Vg', locale=loc) )
                txt.append( 'N = %i' % result['npoints'] )

            # update label with text
            text = r'\\'.join(txt)
            ops.append( document.OperationSettingSet(
                labelwidget.settings.get('label') , text ) )

    def actionFit(self):
        """Fit the data."""

        s = self.settings

        # check and get compiled for of function
        compiled = self.document.evaluate.compileCheckedExpression(s.function)
        if compiled is None:
            return

        # populate the input parameters
        paramnames = sorted(s.values)
        params = N.array( [s.values[p] for p in paramnames] )

        # FIXME: loads of error handling!!
        d = self.document

        # choose dataset depending on fit variable
        if s.variable == 'x':
            xvals = s.get('xData').getData(d).data
            ydata = s.get('yData').getData(d)
        else:
            xvals = s.get('yData').getData(d).data
            ydata = s.get('xData').getData(d)
        yvals = ydata.data
        yserr = ydata.serr

        # keep the complete data to calculate the residuals later
        xall, yall = xvals, yvals

        # do the data have their own errors, and how are they weighted?
        realerrors = True
        weighting = 'errors'

        # if there are no errors on data
        if yserr is None:
            if ydata.perr is not None and ydata.nerr is not None:
                print("Warning: Symmeterising positive and negative errors")
                yserr = N.sqrt( 0.5*(ydata.perr**2 + ydata.nerr**2) )
            else:
                realerrors = False
                err = s.defErr
                if s.defErrType == 'absolute':
                    print(f"Warning: No errors on values. Assuming absolute {err} errors.")
                    yserr = err + yvals*0
                    weighting = 'equal'
                else: # relative
                    print(f"Warning: No errors on values. Assuming fractional {err} errors.")
                    yserr = N.abs(yvals*err)
                    yserr[yserr < 1e-8] = 1e-8
                    weighting = 'relative'

        # if the fitRange parameter is on, we chop out data outside the
        # range of the axis
        if s.fitRange:
            # get ranges for axes
            if s.variable == 'x':
                drange = self.parent.getAxes((s.xAxis,))[0].getPlottedRange()
                mask = N.logical_and(xvals >= drange[0], xvals <= drange[1])
            else:
                drange = self.parent.getAxes((s.yAxis,))[0].getPlottedRange()
                mask = N.logical_and(yvals >= drange[0], yvals <= drange[1])
            xvals, yvals, yserr = xvals[mask], yvals[mask], yserr[mask]
            print("Fitting %s from %g to %g" % (
                s.variable, drange[0], drange[1]))

        evalenv = self.initEnviron()
        def evalfunc(params, xvals):
            # update environment with variable and parameters
            evalenv[self.settings.variable] = xvals
            evalenv.update( zip(paramnames, params) )

            try:
                return eval(compiled, evalenv) + xvals*0.
            except Exception as e:
                self.document.log(str(e))
                return N.nan

        # minimum set for fitting
        if s.fitMin != 'Auto':
            if s.variable == 'x':
                mask = xvals >= s.fitMin
            else:
                mask = yvals >= s.fitMin
            xvals, yvals, yserr = xvals[mask], yvals[mask], yserr[mask]

        # maximum set for fitting
        if s.fitMax != 'Auto':
            if s.variable == 'x':
                mask = xvals <= s.fitMax
            else:
                mask = yvals <= s.fitMax
            xvals, yvals, yserr = xvals[mask], yvals[mask], yserr[mask]

        if s.fitMin != 'Auto' or s.fitMax != 'Auto':
            print(
                "Fitting %s between %s and %s"
                % (s.variable, s.fitMin, s.fitMax))

        # various error checks
        if len(xvals) != len(yvals) or len(xvals) != len(yserr):
            sys.stderr.write(_('Fit data not equal in length. Not fitting.\n'))
            return
        if len(params) > len(xvals):
            sys.stderr.write(_('No degrees of freedom for fit. Not fitting\n'))
            return

        # actually do the fit, either via Minuit or our own LM fitter
        chi2 = 1
        dof = 1

        # only consider finite values
        finite = N.isfinite(xvals) & N.isfinite(yvals) & N.isfinite(yserr)
        xvals = xvals[finite]
        yvals = yvals[finite]
        yserr = yserr[finite]

        # check length after excluding non-finite values
        if len(xvals) == 0:
            sys.stderr.write(_('No data values. Not fitting.\n'))
            return

        if minuit is not None:
            fitter = 'Minuit'
            vals, chi2, dof = minuitFit(
                evalfunc, params, paramnames, s.values,
                xvals, yvals, yserr)

            if not realerrors and dof > 0 and chi2 > 0:
                # The size of the assumed errors is arbitrary, which
                # makes Minuit stop too early or too late. Fit again
                # using errors scaled to the scatter about the fit.
                scale = N.sqrt(chi2/dof)
                vals, chi2, dof = minuitFit(
                    evalfunc, N.array([vals[p] for p in paramnames]),
                    paramnames, vals, xvals, yvals, yserr*scale)
                # chi2 for the errors we assumed
                chi2 *= scale**2
        else:
            fitter = 'Levenberg-Marquardt'
            print(_('Minuit not available, falling back to simple L-M fitting:'))
            retn, chi2, dof = utils.fitLM(
                evalfunc, params, xvals, yvals, yserr)
            vals = {}
            for i, v in zip(paramnames, retn):
                vals[i] = float(v)

        # standard errors, goodness of fit and so on
        result = None
        try:
            with N.errstate(all='ignore'):
                result = utils.fitstats.fitStatistics(
                    evalfunc, paramnames, [vals[p] for p in paramnames],
                    xvals, yvals, yserr,
                    scaled=not realerrors, conflevel=s.confLevel)
        except Exception as e:
            sys.stderr.write(
                _('Could not calculate fit statistics: %s\n') % e)

        # list of operations do we can undo the changes
        operations = []

        # populate the return parameters
        operations.append( document.OperationSettingSet(s.get('values'), vals) )

        # populate the read-only fit quality params
        operations.append( document.OperationSettingSet(s.get('chi2'), float(chi2)) )
        operations.append( document.OperationSettingSet(s.get('dof'), int(dof)) )
        if dof <= 0:
            print(_('No degrees of freedom in fit.\n'))
            redchi2 = -1.
        else:
            redchi2 = float(chi2/dof)
        operations.append( document.OperationSettingSet(s.get('redchi2'), redchi2) )

        # expression for fit
        expr = self.generateOutputExpr(vals)
        operations.append( document.OperationSettingSet(s.get('outExpr'), expr) )

        if result is not None:
            # describe the fit for the report
            depvar, indepvar = ('y', 'x') if s.variable == 'x' else ('x', 'y')
            result['widget'] = self.path
            result['function'] = s.function
            result['depvar'] = depvar
            result['data'] = '%s against %s' % (
                s.get('%sData' % depvar).val, s.get('%sData' % indepvar).val)
            result['range'] = '%s from %.6g to %.6g' % (
                indepvar, xvals.min(), xvals.max())
            result['fitter'] = fitter
            result['weighting'] = weighting

            if s.outDatasets:
                result['datasets'] = self.makeOutputDatasets(
                    operations, evalfunc, result, xall, yall, xvals)

            # print in the console, as for the Minuit results
            print(utils.fitstats.formatReport(result))

        operations.append( document.OperationSettingSet(
            s.get('fitResult'),
            '' if result is None else json.dumps(result)) )

        self.updateOutputLabel(operations, vals, chi2, dof, result=result)

        # actually change all the settings
        d.applyOperation(
            document.OperationMultiple(operations, descr=_('fit')) )

        fitnotifier.sigFitted.emit(self)

    def makeOutputDatasets(self, ops, evalfunc, result, xall, yall, xfit):
        """Add operations to make the residuals and confidence band
        datasets. Returns dict of names of datasets made."""

        names = self.outputDatasetNames()
        params = N.array(result['values'])

        with N.errstate(all='ignore'):
            # residuals for every point of the data, so they can be
            # plotted against the original dataset
            npts = min(len(xall), len(yall))
            resid = yall[:npts] - (evalfunc(params, xall[:npts]) + N.zeros(npts))
            ops.append( document.OperationDatasetSet(
                names['resid'], datasets.Dataset(data=resid)) )

            # confidence band on a grid over the range fitted
            steps = max(int(self.settings.steps), 2)
            xgrid = N.linspace(xfit.min(), xfit.max(), steps)
            model, halfwidth = utils.fitstats.confidenceBand(
                evalfunc, result, xgrid)

        for key, ds in (
                ('bandx', datasets.Dataset(data=xgrid)),
                ('band', datasets.Dataset(data=model, serr=halfwidth)),
                ('lo', datasets.Dataset(data=model-halfwidth)),
                ('hi', datasets.Dataset(data=model+halfwidth)),
        ):
            ops.append( document.OperationDatasetSet(names[key], ds) )

        return names

    def generateOutputExpr(self, vals):
        """Try to generate text form of output expression.

        vals is a dict of variable: value pairs
        returns the expression
        """

        paramvals = dict(vals)
        s = self.settings

        # also substitute in data name for variable
        if s.variable == 'x':
            paramvals['x'] = s.xData
        else:
            paramvals['y'] = s.yData

        # split expression up into parts of text and nums, separated
        # by non-text/nums
        parts = re.split('([^A-Za-z0-9.])', s.function)

        # replace part by things in paramvals, if they exist
        for i, p in enumerate(parts):
            if p in paramvals:
                parts[i] = str(paramvals[p])

        return ''.join(parts)

# allow the factory to instantiate an x,y plotter
document.thefactory.register(Fit)
