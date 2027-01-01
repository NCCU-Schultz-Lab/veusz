# fitting plotter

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

import re
import sys
import json
import hashlib

import numpy as N

from .. import document
from .. import datasets
from .. import setting
from .. import utils
from .. import qtall as qt

from ..utils import fitbounds, fitpresets
from .function import FunctionPlotter
from . import fitcontrols
from . import widget
# voigt_profile() is available in every expression of the document
from ..document.evaluate import voigtProfile  # noqa: F401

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

def minuitFit(evalfunc, params, names, values, xvals, yvals, yserr,
              limits=None, fixed=()):
    """Do fitting with minuit (if installed).

    limits: optional dict of name -> (min, max), None meaning no limit
    fixed: names of parameters to hold at their starting values
    """
    limits = limits or {}
    # print each step and Minuit's own summary only if asked to; the
    # fit widget prints a report of every fit anyway
    verbose = utils.fitlm.printSteps

    def chi2(params):
        """generate a lambda function to impedance-match between PyMinuit's
        use of multiple parameters versus our use of a single numpy vector."""
        c = ((evalfunc(params, xvals) - yvals)**2 / yserr**2).sum()
        if chi2.runningFit and verbose:
            chi2.iters += 1
            p = [chi2.iters, c] + params.tolist()
            str = ("%5i " + "%8g " * (len(params)+1)) % tuple(p)
            print(str)

        return c

    namestr = ', '.join(names)
    fnstr = 'lambda %s: chi2(N.array([%s]))' % (namestr, namestr)

    # this is safe because the only user-controlled variable is len(names)
    fn = eval(fnstr, {'chi2' : chi2, 'N' : N})

    if verbose:
        print(_('Fitting via Minuit:'))
    if isiminuit1:
        kwargs = dict(values)
        for n, lim in limits.items():
            kwargs['limit_'+n] = lim
        for n in fixed:
            kwargs['fix_'+n] = True
        m = minuit.Minuit(fn, **kwargs)
    else:
        m = minuit.Minuit(fn, **values)
        for n, lim in limits.items():
            m.limits[n] = lim
        for n in fixed:
            m.fixed[n] = True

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
        if verbose:
            print(e)
        if str(e).startswith('Discovered a new minimum'):
            # the initial fit really failed
            raise

    # print the results
    retchi2 = m.fval
    # fixed parameters do not count against the degrees of freedom
    free = [n for n in names if n not in fixed]
    fixedres = ["    %s = %g (fixed)" % (n, m.values[n])
                for n in names if n in fixed]
    dof = len(yvals) - len(free)
    redchi2 = retchi2 / dof if dof > 0 else float('nan')

    if verbose:
        if have_err:
            if isiminuit1:
                results = ["    %s = %g \u00b1 %g (+%g / %g)" % (
                    n, m.values[n], m.errors[n], m.merrors[(n, 1.0)],
                    m.merrors[(n, -1.0)]) for n in free]
            else:
                results = ["    %s = %g \u00b1 %g (+%g / %g)" % (
                    n, m.values[n], m.errors[n], m.merrors[n].upper,
                    m.merrors[n].lower) for n in free]
            print(_('Fit results:\n') + "\n".join(results + fixedres))
        elif have_symerr:
            print(_('Fit results:\n') + "\n".join([
                "    %s = %g \u00b1 %g" % (n, m.values[n], m.errors[n])
                for n in free] + fixedres))
            print(_('MINOS error estimate not available.'))
        else:
            print(_('Fit results:\n') + "\n".join([
                '    %s = %g' % (n, m.values[n]) for n in names]))
            print(_('No error analysis available: fit quality uncertain'))

        print("chi^2 = %g, dof = %i, reduced-chi^2 = %g" % (retchi2, dof, redchi2))

    vals = {name:m.values[name] for name in names}
    return vals, retchi2, dof

class _UnsavedStr(setting.Str):
    """A string setting which is never written to a saved document."""

    def saveText(self, saveall, rootname=''):
        return ''

def _decodeStats(ds):
    """Return the fit statistics in a text dataset ds, or None."""
    if not isinstance(ds, datasets.DatasetText):
        return None
    vals = ds.data
    if len(vals) != 1:
        return None
    try:
        result = json.loads(vals[0])
    except (ValueError, TypeError):
        return None
    if not isinstance(result, dict) or 'names' not in result:
        return None
    return result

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
        self.addAction( widget.Action(
            'applyPreset', self.actionApplyPreset,
            descr=_(
                'Fill in the function, parameters and bounds from the '
                'chosen preset, with starting values estimated from the '
                'data'),
            usertext=_('Apply preset')) )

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
        # Documents saved by earlier versions of this build stored the
        # statistics of the last fit here. It is still read, but never
        # written: fit statistics now go in a text dataset, which any
        # copy of Veusz can load.
        s.add( _UnsavedStr(
            'fitResult', '',
            descr=_('Statistics of the last fit (old documents only)'),
            usertext=_('Fit result'),
            hidden=True) )

        f = s.get('function')
        f.newDefault('a + b*x')
        f.descr = _('Function to fit')

        # preset menu just above the function, bounds below the parameters
        s.add( fitcontrols.FitBounds(
            'bounds', {},
            descr=_(
                'Limits on the parameters: a minimum and/or maximum for '
                'each, or hold it fixed at its current value'),
            usertext=_('Bounds')),
            s.setnames.index('values')+1 )
        s.add( fitcontrols.FitPreset(
            'preset', '',
            descr=_(
                'Preset model function. Choosing one fills in the '
                'function, parameters and bounds, with starting values '
                'estimated from the data'),
            usertext=_('Preset')),
            s.setnames.index('function') )
        s.add( setting.Int(
            'presetPeaks', 2,
            minval=1, maxval=fitpresets.MAX_PEAKS,
            descr=_('Number of peaks for the sum-of-peaks presets'),
            usertext=_('Preset peaks')),
            s.setnames.index('function') )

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

    def getPresetData(self):
        """Get the data the fit would use, to estimate starting values.

        Returns (xvals, yvals) for the fit variable and the fitted
        quantity, or (None, None) if there are no data.
        """
        s = self.settings
        d = self.document
        try:
            xdata = s.get('xData').getData(d)
            ydata = s.get('yData').getData(d)
            if xdata is None or ydata is None:
                return None, None
            if s.variable == 'x':
                xvals, yvals = xdata.data, ydata.data
            else:
                xvals, yvals = ydata.data, xdata.data
            n = min(len(xvals), len(yvals))
            xvals = N.array(xvals[:n], dtype=N.float64)
            yvals = N.array(yvals[:n], dtype=N.float64)
        except Exception:
            return None, None

        mask = N.isfinite(xvals) & N.isfinite(yvals)
        if s.fitMin != 'Auto':
            mask &= xvals >= s.fitMin
        if s.fitMax != 'Auto':
            mask &= xvals <= s.fitMax
        if s.fitRange:
            try:
                axname = s.xAxis if s.variable == 'x' else s.yAxis
                drange = self.parent.getAxes((axname,))[0].getPlottedRange()
                mask &= (xvals >= min(drange)) & (xvals <= max(drange))
            except Exception:
                pass
        if mask.sum() < 2:
            return None, None
        return xvals[mask], yvals[mask]

    def presetOperations(self, name):
        """Operations to set this fit up from the named preset.

        Returns None if there is no such preset.
        """
        s = self.settings
        preset = fitpresets.getPreset(name)
        if preset is None:
            return None

        if preset.needs == 'scipy':
            try:
                import scipy.special
            except ImportError:
                self.document.log(_(
                    'The "%s" preset needs the scipy package, which is '
                    'not installed. Install it with: pip install scipy'
                ) % name)

        xvals, yvals = self.getPresetData()
        function, values, bounds = preset.build(
            x=xvals, y=yvals, variable=s.variable, npeaks=s.presetPeaks)

        return [
            document.OperationSettingSet(s.get('preset'), name),
            document.OperationSettingSet(s.get('function'), function),
            document.OperationSettingSet(s.get('values'), values),
            document.OperationSettingSet(s.get('bounds'), bounds),
        ]

    def applyPreset(self, name):
        """Set function, parameters and bounds from the named preset."""
        ops = self.presetOperations(name)
        if ops is None:
            self.document.log(_('No fit preset called "%s"') % name)
            return False
        self.document.applyOperation(
            document.OperationMultiple(ops, descr=_('apply fit preset')))
        return True

    def actionApplyPreset(self):
        """Apply the preset named in the preset setting."""
        name = self.settings.preset
        if not name:
            self.document.log(_('Choose a preset first'))
            return
        self.applyPreset(name)

    def statsDatasetName(self):
        """Name of the text dataset holding the statistics of the last
        fit of this widget, or None if there isn't one."""
        prefix = self.outputPrefix()
        data = self.document.data
        base = prefix + '_fitstats'
        names = [base] + sorted(
            n for n in data if n.startswith(base + '_'))
        for name in names:
            result = _decodeStats(data.get(name))
            if result is None:
                continue
            # the plain name belongs to this widget even if the widget
            # was moved; numbered names must name this widget
            if name == base or result.get('widget') == self.path:
                return name
        return None

    def getFitResult(self):
        """Return dict of the statistics from the last fit, or None.

        See utils.fitstats.fitStatistics for the contents.
        """
        name = self.statsDatasetName()
        if name is not None:
            return _decodeStats(self.document.data[name])

        # documents from earlier versions kept them in a setting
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
            report = utils.fitstats.formatReport(result)
        except (KeyError, ValueError, TypeError, IndexError):
            return ''
        if self.isFitStale(result):
            report = (
                _('Settings or data have changed since this fit. '
                  'Fit again to update this report.') + '\n\n' + report)
        return report

    def fitStateKey(self, values=None):
        """A short text which changes when anything the fit depends on
        changes: the function, the fit variable and its limits, the
        parameter values and the data."""
        s = self.settings
        if values is None:
            values = s.values
        h = hashlib.sha1()
        h.update(repr((
            s.function, s.variable, s.fitMin, s.fitMax, s.fitRange,
            s.xData, s.yData,
            sorted((k, float(v)) for k, v in values.items()),
        )).encode('utf-8'))
        for name in ('xData', 'yData'):
            ds = s.get(name).getData(self.document)
            if ds is None:
                h.update(b'none')
                continue
            for part in ('data', 'serr', 'perr', 'nerr'):
                v = getattr(ds, part, None)
                h.update(part.encode('ascii'))
                if v is not None:
                    h.update(N.ascontiguousarray(v, dtype=N.float64).tobytes())
        return h.hexdigest()[:16]

    def isFitStale(self, result=None):
        """Whether the stored fit no longer matches the widget."""
        if result is None:
            result = self.getFitResult()
        if not result or 'state' not in result:
            # no record (fits from earlier versions)
            return False
        try:
            return result['state'] != self.fitStateKey()
        except Exception:
            return False

    def _fitMessage(self, msg, error=False):
        """Show a message about the fit in the console window (and on
        the terminal: standard error for errors)."""
        if error:
            sys.stderr.write(msg + '\n')
        else:
            print(msg)
        self.document.log(msg)

    def outputPrefix(self):
        """Start of the names of datasets written by fitting."""
        return self.settings.outPrefix.strip() or self.name

    def outputDatasetNames(self):
        """Names of the datasets written by fitting (before any are
        renamed to avoid overwriting other datasets)."""
        prefix = self.outputPrefix()
        return {
            'resid': prefix + '_resid',
            'bandx': prefix + '_bandx',
            'band': prefix + '_band',
            'lo': prefix + '_lo',
            'hi': prefix + '_hi',
        }

    def ownedDatasetNames(self):
        """Names of the datasets this widget wrote at its last fit,
        which it may overwrite at the next one."""
        owned = set()
        name = self.statsDatasetName()
        if name is not None:
            owned.add(name)
            result = _decodeStats(self.document.data[name])
            owned.update((result.get('datasets') or {}).values())
        return owned

    def freeDatasetName(self, name, owned, taken):
        """Return name, or name with a number added, so that an
        existing dataset not written by this widget is not
        overwritten."""
        data = self.document.data
        cand = name
        i = 2
        while cand in taken or (cand in data and cand not in owned):
            cand = '%s_%i' % (name, i)
            i += 1
        if cand != name:
            self.document.log(
                _('Fit: dataset "%s" already exists and was not made by '
                  'this fit, so the output is called "%s"') % (name, cand))
        taken.add(cand)
        return cand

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
        utils.fitlm.printSteps = bool(setting.settingdb['fit_verbose'])

        # check and get compiled for of function
        compiled = self.document.evaluate.compileCheckedExpression(s.function)
        if compiled is None:
            return

        # populate the input parameters
        paramnames = sorted(s.values)
        params = N.array( [s.values[p] for p in paramnames] )

        # FIXME: loads of error handling!!
        d = self.document

        # choose dataset depending on fit variable: xvals always holds
        # the fit variable, and yvals the values being fitted
        if s.variable == 'x':
            xdata = s.get('xData').getData(d)
            ydata = s.get('yData').getData(d)
        else:
            xdata = s.get('yData').getData(d)
            ydata = s.get('xData').getData(d)
        if xdata is None or ydata is None:
            self._fitMessage(_('Fit data are missing. Not fitting.'), error=True)
            return
        xvals = xdata.data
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
                self._fitMessage(
                    _("Warning: Symmetrising positive and negative errors"))
                yserr = N.sqrt( 0.5*(ydata.perr**2 + ydata.nerr**2) )
            elif ydata.perr is not None or ydata.nerr is not None:
                # only one side given: use it for both
                self._fitMessage(
                    _("Warning: Using one-sided errors as symmetric errors"))
                yserr = N.abs(
                    ydata.perr if ydata.perr is not None else ydata.nerr)
            else:
                realerrors = False
                err = s.defErr
                if s.defErrType == 'absolute':
                    self._fitMessage(_(
                        "Warning: No errors on values. Assuming absolute "
                        "%g errors.") % err)
                    yserr = err + yvals*0
                    weighting = 'equal'
                else: # relative
                    self._fitMessage(_(
                        "Warning: No errors on values. Assuming fractional "
                        "%g errors.") % err)
                    yserr = N.abs(yvals*err)
                    yserr[yserr < 1e-8] = 1e-8
                    weighting = 'relative'

        # if the fitRange parameter is on, we chop out data outside the
        # range of the axis
        if s.fitRange:
            # get range of the axis of the fit variable (a reversed
            # axis gives its range high to low)
            axname = s.xAxis if s.variable == 'x' else s.yAxis
            drange = self.parent.getAxes((axname,))[0].getPlottedRange()
            lo, hi = min(drange), max(drange)
            mask = N.logical_and(xvals >= lo, xvals <= hi)
            xvals, yvals, yserr = xvals[mask], yvals[mask], yserr[mask]
            self._fitMessage(
                _("Fitting %s from %g to %g") % (s.variable, lo, hi))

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

        # equal lengths are needed for the masks below
        if len(xvals) != len(yvals) or len(xvals) != len(yserr):
            self._fitMessage(_('Fit data not equal in length. Not fitting.'), error=True)
            return

        # minimum and maximum of the fit variable (xvals holds it,
        # whichever variable is chosen)
        if s.fitMin != 'Auto':
            mask = xvals >= s.fitMin
            xvals, yvals, yserr = xvals[mask], yvals[mask], yserr[mask]
        if s.fitMax != 'Auto':
            mask = xvals <= s.fitMax
            xvals, yvals, yserr = xvals[mask], yvals[mask], yserr[mask]

        if s.fitMin != 'Auto' or s.fitMax != 'Auto':
            self._fitMessage(
                _("Fitting %s between %s and %s")
                % (s.variable, s.fitMin, s.fitMax))

        # various error checks
        if len(params) > len(xvals):
            self._fitMessage(
                _('No degrees of freedom for fit. Not fitting.'), error=True)
            return

        # limits on parameters and parameters held fixed
        try:
            lower, upper, fixed = fitbounds.cleanConstraints(
                paramnames, s.values, s.bounds)
        except ValueError as e:
            self._fitMessage(_('%s. Not fitting.') % e, error=True)
            return
        constrained = bool(
            fixed.any() or N.isfinite(lower).any() or N.isfinite(upper).any())

        # actually do the fit, either via Minuit or our own LM fitter
        chi2 = 1
        dof = 1

        # only consider finite values
        finite = N.isfinite(xvals) & N.isfinite(yvals) & N.isfinite(yserr)
        xvals = xvals[finite]
        yvals = yvals[finite]
        yserr = yserr[finite]

        # a zero error would give a point infinite weight
        positive = yserr > 0
        if not N.all(positive):
            self._fitMessage(_(
                'Warning: %i points with a zero error bar were left out '
                'of the fit') % N.count_nonzero(~positive))
            xvals = xvals[positive]
            yvals = yvals[positive]
            yserr = yserr[positive]

        # check length after excluding non-finite values
        if len(xvals) == 0:
            self._fitMessage(_('No data values. Not fitting.'), error=True)
            return
        if len(params) > len(xvals):
            self._fitMessage(
                _('No degrees of freedom for fit. Not fitting.'), error=True)
            return

        if minuit is not None and not fixed.all():
            fitter = 'Minuit'
            startvals = s.values
            limits = {}
            fixednames = []
            if constrained:
                # starting values have to lie inside the limits
                free = ~fixed
                params[free] = fitbounds.moveInside(
                    params[free], lower[free], upper[free])
                startvals = dict(zip(paramnames, params.tolist()))
                for i, name in enumerate(paramnames):
                    if fixed[i]:
                        fixednames.append(name)
                    elif N.isfinite(lower[i]) or N.isfinite(upper[i]):
                        limits[name] = (
                            lower[i] if N.isfinite(lower[i]) else None,
                            upper[i] if N.isfinite(upper[i]) else None)
            vals, chi2, dof = minuitFit(
                evalfunc, params, paramnames, startvals,
                xvals, yvals, yserr, limits=limits, fixed=fixednames)

            if not realerrors and dof > 0 and chi2 > 0:
                # The size of the assumed errors is arbitrary, which
                # makes Minuit stop too early or too late. Fit again
                # using errors scaled to the scatter about the fit.
                scale = N.sqrt(chi2/dof)
                vals, chi2, dof = minuitFit(
                    evalfunc, N.array([vals[p] for p in paramnames]),
                    paramnames, vals, xvals, yvals, yserr*scale,
                    limits=limits, fixed=fixednames)
                # chi2 for the errors we assumed
                chi2 *= scale**2

            # fixed parameters keep exactly the value they were given
            for name in fixednames:
                vals[name] = s.values[name]
        else:
            fitter = 'Levenberg-Marquardt'
            if minuit is None:
                print(_('Minuit not available, falling back to simple L-M fitting:'))
            if constrained:
                retn, chi2, dof = fitbounds.fitConstrained(
                    evalfunc, params, lower, upper, fixed,
                    xvals, yvals, yserr)
            else:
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
                    scaled=not realerrors, conflevel=s.confLevel,
                    fixed=[n for n, f in zip(paramnames, fixed) if f])
        except Exception as e:
            self._fitMessage(
                _('Could not calculate fit statistics: %s') % e, error=True)
        if result is None:
            self._fitMessage("chi^2 = %g, dof = %i" % (chi2, dof))

        # list of operations do we can undo the changes
        operations = []

        # populate the return parameters
        operations.append( document.OperationSettingSet(s.get('values'), vals) )

        # populate the read-only fit quality params
        operations.append( document.OperationSettingSet(s.get('chi2'), float(chi2)) )
        operations.append( document.OperationSettingSet(s.get('dof'), int(dof)) )
        if dof <= 0:
            self._fitMessage(_('No degrees of freedom in fit.'))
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
            # what the fit was made from, to tell later whether the
            # report still matches the widget and its data
            result['state'] = self.fitStateKey(values=vals)

            # parameters which ended on a limit: their errors mean little
            atbound = []
            for i, name in enumerate(paramnames):
                if fixed[i]:
                    continue
                v = vals[name]
                for lim in (lower[i], upper[i]):
                    if N.isfinite(lim) and abs(v-lim) <= 1e-6*max(
                            abs(lim), abs(v), 1e-12):
                        atbound.append(name)
                        break
            if atbound:
                result['atbound'] = atbound

            owned = self.ownedDatasetNames()
            taken = set()
            if s.outDatasets:
                result['datasets'] = self.makeOutputDatasets(
                    operations, evalfunc, result, xall, yall, xvals,
                    owned, taken)

            # print in the console, as for the Minuit results
            print(utils.fitstats.formatReport(result))

            # keep the statistics in a text dataset, which is saved in
            # the document and loads in any copy of Veusz
            statsname = self.freeDatasetName(
                self.outputPrefix() + '_fitstats', owned, taken)
            operations.append( document.OperationDatasetSet(
                statsname, datasets.DatasetText(data=[json.dumps(result)])) )
        else:
            # remove statistics of an earlier fit, which no longer apply
            name = self.statsDatasetName()
            if name is not None:
                operations.append(document.OperationDatasetDelete(name))

        if s.fitResult:
            operations.append(
                document.OperationSettingSet(s.get('fitResult'), ''))

        self.updateOutputLabel(operations, vals, chi2, dof, result=result)

        # actually change all the settings
        d.applyOperation(
            document.OperationMultiple(operations, descr=_('fit')) )

        fitnotifier.sigFitted.emit(self)

    def makeOutputDatasets(self, ops, evalfunc, result, xall, yall, xfit,
                           owned=(), taken=None):
        """Add operations to make the residuals and confidence band
        datasets. Returns dict of names of datasets made.

        Existing datasets are only overwritten if they are in owned
        (written by the last fit of this widget); otherwise a free
        name is used. Names used are added to taken."""

        taken = set() if taken is None else taken
        names = {
            key: self.freeDatasetName(name, owned, taken)
            for key, name in self.outputDatasetNames().items()
        }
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

        s = self.settings
        paramvals = {}
        for name, val in vals.items():
            text = repr(float(val))
            if text.startswith('-') or text in ('inf', 'nan'):
                text = '(%s)' % text
            paramvals[name] = text

        # also substitute in data name for variable
        dataname = s.xData if s.variable == 'x' else s.yData
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', dataname.strip()):
            dataname = '(%s)' % dataname
        paramvals[s.variable] = dataname

        # replace whole identifiers (not attributes such as the "sin"
        # in "N.sin", and not parts of numbers such as "1e5")
        def repl(m):
            return paramvals.get(m.group(0), m.group(0))
        return re.sub(
            r'(?<![\w.])[A-Za-z_][A-Za-z0-9_]*', repl, s.function)

# allow the factory to instantiate an x,y plotter
document.thefactory.register(Fit)
