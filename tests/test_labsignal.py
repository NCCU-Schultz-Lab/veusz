#!/usr/bin/env python3
"""Tests for the lab signal-processing dataset plugins
(veusz/plugins/labsignal.py): Savitzky-Golay smoothing, derivative,
integral, interpolation, FFT spectrum and filter, and normalization.

Each tool is checked against the scipy reference routine on an invented
signal, the outputs are checked to follow changes in the input data, and
the tools are checked to say so when scipy is missing (the numpy-only
ones must still work).

Run with:
  cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labsignal.py
"""

import io
import sys
import unittest

import numpy as N

import veusz.qtall as qt
from veusz import document
from veusz import plugins
from veusz.plugins import labdeps, labsignal
import veusz.widgets  # noqa: F401 (registers widget types)
import veusz.dataimport  # noqa: F401 (registers import commands)

app = qt.QApplication.instance() or qt.QApplication(sys.argv)

HAVE_SCIPY = labdeps.available('scipy')
needscipy = unittest.skipUnless(HAVE_SCIPY, 'needs scipy')

close = N.testing.assert_allclose

class BlockModules:
    """Context manager making imports of the given modules fail."""

    def __init__(self, *names):
        self.names = names

    def __enter__(self):
        self.saved = {
            n: m for n, m in sys.modules.items()
            if any(n == b or n.startswith(b + '.') for b in self.names)}
        for n in self.saved:
            del sys.modules[n]
        for n in self.names:
            # None in sys.modules makes "import n" raise ImportError
            sys.modules[n] = None
        labdeps.resetCache()
        return self

    def __exit__(self, *args):
        for n in self.names:
            del sys.modules[n]
        sys.modules.update(self.saved)
        labdeps.resetCache()

def signal(n=201, seed=1):
    """Invented noisy signal: two sines on a slope. Returns t, y."""
    rng = N.random.RandomState(seed)
    t = N.linspace(0., 4., n)
    y = (N.sin(2*N.pi*1.5*t) + 0.4*N.sin(2*N.pi*6.*t) + 0.3*t
         + 0.05*rng.standard_normal(n))
    return t, y

def unevenX(n=60, seed=2):
    """Invented, unevenly spaced, increasing x values."""
    rng = N.random.RandomState(seed)
    return N.cumsum(0.05 + 0.2*rng.random_sample(n))

class PluginCase(unittest.TestCase):
    """Base class giving a document and command interface."""

    def setUp(self):
        self.doc = document.Document()
        self.ci = document.CommandInterface(self.doc)
        self.log = io.StringIO()
        self.doc.log = lambda text: self.log.write(text + '\n')

    def data(self, name):
        return N.array(self.doc.data[name].data)

    def run_(self, name, **fields):
        self.ci.DatasetPlugin(name, fields)
        # outputs are computed when first read, which is when any
        # problem is logged
        for ds in list(self.doc.data.values()):
            ds.data

class RegistryTest(unittest.TestCase):
    """The plugins register under the Lab menu."""

    NAMES = [
        'Lab Savitzky-Golay', 'Lab derivative', 'Lab integral',
        'Lab interpolate', 'Lab FFT spectrum', 'Lab FFT filter',
        'Lab normalize']

    def testRegistered(self):
        byname = {p.name: p for p in plugins.datasetpluginregistry}
        for name in self.NAMES:
            self.assertIn(name, byname)
            self.assertEqual(byname[name].menu[0], labdeps.LAB_MENU)
            # fields can be made
            self.assertTrue(byname[name]().fields)
        # names and menu entries are unique
        allnames = [p.name for p in plugins.datasetpluginregistry]
        self.assertEqual(len(allnames), len(set(allnames)))
        menus = [p.menu for p in plugins.datasetpluginregistry]
        self.assertEqual(len(menus), len(set(menus)))

class SavitzkyGolayTest(PluginCase):

    @needscipy
    def testMatchesScipy(self):
        from scipy.signal import savgol_filter
        t, y = signal()
        self.ci.SetData('t', t)
        self.ci.SetData('y', y)
        self.run_('Lab Savitzky-Golay', ds_y='y', ds_x='t', window=15,
                  polyorder=3, ds_out='ys', ds_d1='d1', ds_d2='d2')
        dt = t[1] - t[0]
        close(self.data('ys'), savgol_filter(y, 15, 3))
        close(self.data('d1'), savgol_filter(y, 15, 3, deriv=1, delta=dt))
        close(self.data('d2'), savgol_filter(y, 15, 3, deriv=2, delta=dt))

    @needscipy
    def testSmoothsAndKeepsPolynomial(self):
        # a cubic is reproduced exactly, with its derivatives
        x = N.linspace(-1, 2, 41)
        y = 2*x**3 - x**2 + 0.5*x + 3
        self.ci.SetData('x', x)
        self.ci.SetData('y', y)
        self.run_('Lab Savitzky-Golay', ds_y='y', ds_x='x', window=9,
                  polyorder=3, ds_out='ys', ds_d1='d1', ds_d2='d2')
        close(self.data('ys'), y, atol=1e-9)
        close(self.data('d1'), 6*x**2 - 2*x + 0.5, atol=1e-8)
        close(self.data('d2'), 12*x - 2, atol=1e-6)

    @needscipy
    def testNoXUsesPointNumber(self):
        from scipy.signal import savgol_filter
        t, y = signal()
        self.ci.SetData('y', y)
        self.run_('Lab Savitzky-Golay', ds_y='y', window=7, polyorder=2,
                  ds_out='', ds_d1='d1')
        close(self.data('d1'), savgol_filter(y, 7, 2, deriv=1))
        self.assertNotIn('ys', self.doc.data)

    @needscipy
    def testBadSettings(self):
        t, y = signal(n=21)
        self.ci.SetData('y', y)
        self.ci.SetData('xu', unevenX(21))
        for fields, text in (
                (dict(window=10, polyorder=3, ds_out='o'), 'odd'),
                (dict(window=5, polyorder=5, ds_out='o'), 'less than'),
                (dict(window=31, polyorder=3, ds_out='o'), 'longer'),
                (dict(window=5, polyorder=3, ds_x='xu', ds_out='o',
                      ds_d1='d'), 'evenly spaced'),
                (dict(window=5, polyorder=1, ds_d2='d'), 'at least 2'),
        ):
            self.log.seek(0)
            self.log.truncate()
            self.run_('Lab Savitzky-Golay', ds_y='y', **fields)
            self.assertIn(text, self.log.getvalue())
            for name in ('o', 'd'):
                if name in self.doc.data:
                    self.assertEqual(len(self.data(name)), 0)

    def testNeedsOutput(self):
        self.ci.SetData('y', [1., 2., 3.])
        with self.assertRaises(plugins.DatasetPluginException):
            self.run_('Lab Savitzky-Golay', ds_y='y', ds_out='')

class DerivativeIntegralTest(PluginCase):

    def setUp(self):
        PluginCase.setUp(self)
        self.x = unevenX()
        self.y = N.sin(self.x) + 0.1*self.x**2
        self.ci.SetData('x', self.x)
        self.ci.SetData('y', self.y)

    def testDerivativeUneven(self):
        self.run_('Lab derivative', ds_y='y', ds_x='x', ds_out='d1')
        self.run_('Lab derivative', ds_y='y', ds_x='x', order=2,
                  ds_out='d2')
        g = N.gradient(self.y, self.x)
        close(self.data('d1'), g)
        close(self.data('d2'), N.gradient(g, self.x))
        # and near the analytic answer away from the ends
        close(self.data('d1')[2:-2],
              (N.cos(self.x) + 0.2*self.x)[2:-2], atol=0.02)

    @needscipy
    def testDerivativeMatchesSpline(self):
        # scipy reference: derivative of a cubic spline through
        # finely sampled points
        from scipy.interpolate import CubicSpline
        x = N.linspace(0, 6, 601)
        y = N.sin(x)*N.exp(-x/4)
        self.ci.SetData('xf', x)
        self.ci.SetData('yf', y)
        self.run_('Lab derivative', ds_y='yf', ds_x='xf', ds_out='df')
        close(self.data('df')[1:-1], CubicSpline(x, y)(x, 1)[1:-1],
              atol=1e-4)

    def testDerivativeNoX(self):
        self.run_('Lab derivative', ds_y='y', ds_out='d')
        close(self.data('d'), N.gradient(self.y))

    def testDerivativeSkipsNan(self):
        y = self.y.copy()
        y[10] = N.nan
        self.ci.SetData('y', y)
        self.run_('Lab derivative', ds_y='y', ds_x='x', ds_out='d')
        d = self.data('d')
        self.assertTrue(N.isnan(d[10]))
        ok = N.isfinite(y)
        close(d[ok], N.gradient(y[ok], self.x[ok]))

    def testDerivativeRepeatedX(self):
        self.ci.SetData('x', [0., 1., 1., 2.])
        self.ci.SetData('y', [0., 1., 2., 3.])
        self.run_('Lab derivative', ds_y='y', ds_x='x', ds_out='d')
        self.assertIn('repeated', self.log.getvalue())
        self.assertEqual(len(self.data('d')), 0)

    @needscipy
    def testIntegralMatchesScipy(self):
        from scipy.integrate import cumulative_trapezoid
        self.run_('Lab integral', ds_y='y', ds_x='x', ds_out='i')
        self.run_('Lab integral', ds_y='y', ds_out='i0')
        close(self.data('i'),
              cumulative_trapezoid(self.y, self.x, initial=0))
        close(self.data('i0'), cumulative_trapezoid(self.y, initial=0))

    def testIntegralNumpy(self):
        self.run_('Lab integral', ds_y='y', ds_x='x', ds_out='i')
        i = self.data('i')
        self.assertEqual(i[0], 0.)
        ref = N.sum(0.5*(self.y[1:]+self.y[:-1])*N.diff(self.x))
        self.assertAlmostEqual(i[-1], ref)
        self.assertEqual(len(i), len(self.y))

    def testIntegralSkipsNan(self):
        y = self.y.copy()
        y[5] = N.nan
        self.ci.SetData('y', y)
        self.run_('Lab integral', ds_y='y', ds_x='x', ds_out='i')
        i = self.data('i')
        self.assertTrue(N.isnan(i[5]))
        ok = N.isfinite(y)
        self.assertAlmostEqual(
            i[-1], labsignal.trapezoidArea(y[ok], self.x[ok]))

    def testDifferentLengths(self):
        self.ci.SetData('ylong', N.concatenate([self.y, [1., 2., 3.]]))
        self.run_('Lab integral', ds_y='ylong', ds_x='x', ds_out='i')
        self.assertEqual(len(self.data('i')), len(self.x))

class InterpolateTest(PluginCase):

    def setUp(self):
        PluginCase.setUp(self)
        self.x = unevenX(25)
        self.y = N.sin(self.x) + 0.3*N.cos(3*self.x)
        self.ci.SetData('x', self.x)
        self.ci.SetData('y', self.y)

    @needscipy
    def testMatchesScipy(self):
        from scipy.interpolate import (
            CubicSpline, Akima1DInterpolator, PchipInterpolator)
        ref = {
            'Cubic spline': CubicSpline,
            'Akima': Akima1DInterpolator,
            'PCHIP (monotonic)': PchipInterpolator,
        }
        xnew = N.linspace(self.x.min(), self.x.max(), 77)
        for method, kls in ref.items():
            self.run_('Lab interpolate', ds_x='x', ds_y='y', method=method,
                      npoints=77, ds_xout='xn', ds_yout='yn')
            close(self.data('xn'), xnew)
            close(self.data('yn'), kls(self.x, self.y)(xnew),
                  err_msg=method)

    def testLinear(self):
        self.run_('Lab interpolate', ds_x='x', ds_y='y', method='Linear',
                  npoints=50, ds_xout='xn', ds_yout='yn')
        xnew = N.linspace(self.x.min(), self.x.max(), 50)
        close(self.data('yn'), N.interp(xnew, self.x, self.y))

    def testStepAndRange(self):
        self.ci.SetData('x', [0., 1., 2., 4.])
        self.ci.SetData('y', [0., 2., 4., 8.])
        self.run_('Lab interpolate', ds_x='x', ds_y='y', method='Linear',
                  step=0.5, ds_xout='xn', ds_yout='yn')
        close(self.data('xn'), N.arange(0, 4.01, 0.5))
        close(self.data('yn'), 2*N.arange(0, 4.01, 0.5))
        # given range, part of it outside the data
        self.run_('Lab interpolate', ds_x='x', ds_y='y', method='Linear',
                  step=1., xmin=-1., xmax=3., ds_xout='xr', ds_yout='yr')
        close(self.data('xr'), [-1., 0., 1., 2., 3.])
        yr = self.data('yr')
        self.assertTrue(N.isnan(yr[0]))
        close(yr[1:], [0., 2., 4., 6.])

    def testGivenXUnsortedAndRepeated(self):
        # unsorted input with a repeated x (averaged) and a nan
        self.ci.SetData('x', [2., 0., 1., 1., 3., N.nan])
        self.ci.SetData('y', [4., 0., 1., 3., 6., 9.])
        self.ci.SetData('xw', [0.5, 1., 2.5, 5.])
        self.run_('Lab interpolate', ds_x='x', ds_y='y', method='Linear',
                  ds_xnew='xw', ds_xout='', ds_yout='yn')
        yn = self.data('yn')
        close(yn[:3], [1., 2., 5.])
        self.assertTrue(N.isnan(yn[3]))

    @needscipy
    def testSplineOutsideIsNan(self):
        self.ci.SetData('xw', [self.x.min()-1, self.x.mean(),
                               self.x.max()+1])
        for method in labsignal.INTERP_METHODS:
            self.run_('Lab interpolate', ds_x='x', ds_y='y', method=method,
                      ds_xnew='xw', ds_yout='yn')
            yn = self.data('yn')
            self.assertTrue(N.isnan(yn[0]) and N.isnan(yn[2]), method)
            self.assertTrue(N.isfinite(yn[1]), method)

class FFTTest(PluginCase):

    def testSineAmplitude(self):
        # sines fitting a whole number of times: exact peak heights
        n, dt = 256, 0.01
        t = N.arange(n)*dt
        f1, f2 = 8/(n*dt), 30/(n*dt)
        y = 1.5 + 2.*N.sin(2*N.pi*f1*t) + 0.5*N.cos(2*N.pi*f2*t)
        self.ci.SetData('t', t)
        self.ci.SetData('y', y)
        for window in labsignal.FFT_WINDOWS:
            self.run_('Lab FFT spectrum', ds_y='y', ds_x='t', window=window,
                      detrend=False, ds_freq='f', ds_amp='a', ds_power='p',
                      ds_phase='ph')
            f, a = self.data('f'), self.data('a')
            self.assertEqual(len(f), n//2 + 1)
            close(f, N.arange(n//2 + 1)/(n*dt))
            close(a[[0, 8, 30]], [1.5, 2., 0.5], rtol=1e-9,
                  err_msg=window)
            close(self.data('p'), a**2)
        # phases (no window): sine is -pi/2, cosine is 0
        self.run_('Lab FFT spectrum', ds_y='y', ds_x='t', detrend=False,
                  ds_freq='f', ds_phase='ph')
        close(self.data('ph')[[8, 30]], [-N.pi/2, 0.], atol=1e-9)

    @needscipy
    def testMatchesScipy(self):
        import scipy.fft
        import scipy.signal
        t, y = signal(n=200)
        dt = t[1] - t[0]
        self.ci.SetData('y', y)
        for window, sname in (
                ('None', 'boxcar'), ('Hann', 'hann'),
                ('Hamming', 'hamming'), ('Blackman', 'blackman'),
                ('Bartlett', 'bartlett')):
            self.run_('Lab FFT spectrum', ds_y='y', dx=dt, window=window,
                      ds_freq='f', ds_amp='a', ds_power='p', ds_phase='ph')
            win = scipy.signal.get_window(sname, len(y))
            spec = scipy.fft.rfft((y - y.mean())*win)
            amp = 2*N.abs(spec)/win.sum()
            amp[0] /= 2
            amp[-1] /= 2
            close(self.data('f'), scipy.fft.rfftfreq(len(y), dt))
            close(self.data('a'), amp, atol=1e-12, err_msg=window)
            close(self.data('p'), amp**2, atol=1e-12)
        # the two sines in the signal are the two largest peaks
        self.run_('Lab FFT spectrum', ds_y='y', dx=dt, window='Hann',
                  ds_freq='f', ds_amp='a')
        f, a = self.data('f'), self.data('a')
        peaks = [i for i in range(1, len(a)-1)
                 if a[i] > a[i-1] and a[i] > a[i+1] and a[i] > 0.3]
        close(f[peaks], [1.5, 6.], atol=0.25)

    def testOddLengthAndDetrend(self):
        y = N.array([3., 4., 6., 5., 2., 4., 7.])
        self.ci.SetData('y', y)
        self.run_('Lab FFT spectrum', ds_y='y', ds_freq='f', ds_amp='a')
        self.assertEqual(len(self.data('f')), 4)
        self.assertAlmostEqual(self.data('a')[0], 0.)
        ref = 2*N.abs(N.fft.rfft(y - y.mean()))/len(y)
        close(self.data('a')[1:], ref[1:])

    def testUnevenRefused(self):
        self.ci.SetData('x', unevenX(20))
        self.ci.SetData('y', N.arange(20.))
        self.run_('Lab FFT spectrum', ds_y='y', ds_x='x', ds_freq='f')
        self.assertIn('evenly spaced', self.log.getvalue())
        self.assertEqual(len(self.data('f')), 0)

    def testFilterSeparatesSines(self):
        n, dt = 400, 0.005
        t = N.arange(n)*dt
        slow = N.sin(2*N.pi*2.*t)       # 4 cycles
        fast = 0.3*N.sin(2*N.pi*40.*t)  # 80 cycles
        self.ci.SetData('t', t)
        self.ci.SetData('y', 1. + slow + fast)
        self.run_('Lab FFT filter', ds_y='y', ds_x='t', kind='Low-pass',
                  cutoff=10., ds_out='lo')
        self.run_('Lab FFT filter', ds_y='y', ds_x='t', kind='High-pass',
                  cutoff=10., ds_out='hi')
        close(self.data('lo'), 1. + slow, atol=1e-9)
        close(self.data('hi'), fast, atol=1e-9)

    @needscipy
    def testFilterMatchesScipy(self):
        import scipy.fft
        t, y = signal(n=201)
        dt = t[1] - t[0]
        self.ci.SetData('y', y)
        self.run_('Lab FFT filter', ds_y='y', dx=dt, cutoff=3., ds_out='lo')
        spec = scipy.fft.rfft(y)
        spec[scipy.fft.rfftfreq(len(y), dt) > 3.] = 0
        close(self.data('lo'), scipy.fft.irfft(spec, n=len(y)), atol=1e-12)
        self.assertEqual(len(self.data('lo')), len(y))

    def testFilterBadCutoff(self):
        self.ci.SetData('y', N.arange(10.))
        self.run_('Lab FFT filter', ds_y='y', cutoff=0., ds_out='lo')
        self.assertIn('greater than zero', self.log.getvalue())

class NormalizeTest(PluginCase):

    def setUp(self):
        PluginCase.setUp(self)
        self.x = N.array([0., 1., 2., 4., 5.])
        self.y = N.array([1., 3., 5., 2., N.nan])
        self.ci.SetData('x', self.x)
        self.ci.SetData('y', self.y, symerr=[.1, .1, .2, .2, .1])

    def testMaximum(self):
        self.run_('Lab normalize', ds_y='y', ds_out='n')
        close(self.data('n'), self.y/5.)
        close(self.doc.data['n'].serr, N.array([.1, .1, .2, .2, .1])/5.)

    def testArea(self):
        self.run_('Lab normalize', ds_y='y', ds_x='x', method='Area',
                  ds_out='n')
        area = 2. + 4. + 7.
        close(self.data('n'), self.y/area)
        self.assertAlmostEqual(
            labsignal.trapezoidArea(self.data('n'), self.x), 1.)
        if HAVE_SCIPY:
            from scipy.integrate import trapezoid
            self.assertAlmostEqual(
                trapezoid(self.data('n')[:4], self.x[:4]), 1.)
        # x running backwards gives the same answer
        self.ci.SetData('xr', self.x[::-1])
        self.ci.SetData('yr', self.y[::-1])
        self.run_('Lab normalize', ds_y='yr', ds_x='xr', method='Area',
                  ds_out='nr')
        close(self.data('nr'), self.y[::-1]/area)
        # no x: against point number
        self.run_('Lab normalize', ds_y='y', method='Area', ds_out='np')
        close(self.data('np'), self.y/(2. + 4. + 3.5))

    def testMinMax(self):
        self.run_('Lab normalize', ds_y='y',
                  method='Minimum to maximum (0 to 1)', ds_out='n')
        close(self.data('n'), (self.y - 1.)/4.)
        close(self.doc.data['n'].serr, N.array([.1, .1, .2, .2, .1])/4.)

    def testValueAtX(self):
        self.run_('Lab normalize', ds_y='y', ds_x='x', method='Value at x',
                  xvalue=3., ds_out='n')
        close(self.data('n'), self.y/3.5)
        self.run_('Lab normalize', ds_y='y', ds_x='x', method='Value at x',
                  xvalue=9., ds_out='bad')
        self.assertIn('outside the range', self.log.getvalue())
        self.run_('Lab normalize', ds_y='y', method='Value at x',
                  xvalue=1., ds_out='bad2')
        self.assertIn('x dataset is needed', self.log.getvalue())

    def testNegativeFactorSwapsErrors(self):
        self.ci.SetData('m', [-1., -2., -4.], poserr=[.1, .2, .3],
                        negerr=[-.4, -.5, -.6])
        self.run_('Lab normalize', ds_y='m', ds_out='n')
        ds = self.doc.data['n']
        close(ds.data, [1., 2., 4.])
        close(ds.perr, [.4, .5, .6])
        close(ds.nerr, [-.1, -.2, -.3])

    def testZeroRefused(self):
        self.ci.SetData('z', [0., 0., 0.])
        self.run_('Lab normalize', ds_y='z', ds_out='n')
        self.assertIn('zero', self.log.getvalue())

class LiveUpdateTest(PluginCase):
    """Outputs follow changes to the input datasets, and are saved
    in documents as plugin commands."""

    def testNumpyToolsUpdate(self):
        x = N.linspace(0, 1, 32)
        self.ci.SetData('x', x)
        self.ci.SetData('y', x**2)
        self.run_('Lab derivative', ds_y='y', ds_x='x', ds_out='d')
        self.run_('Lab integral', ds_y='y', ds_x='x', ds_out='i')
        self.run_('Lab normalize', ds_y='y', ds_out='n')
        self.run_('Lab FFT spectrum', ds_y='y', ds_x='x', ds_freq='f',
                  ds_amp='a')
        self.run_('Lab FFT filter', ds_y='y', ds_x='x', cutoff=5.,
                  ds_out='lo')
        self.run_('Lab interpolate', ds_x='x', ds_y='y', method='Linear',
                  npoints=5, ds_xout='xn', ds_yout='yn')
        before = {
            n: self.data(n) for n in ('d', 'i', 'n', 'a', 'lo', 'yn')}

        # change the source data (and its length)
        x2 = N.linspace(0, 2, 40)
        y2 = 3*x2 + 1
        self.ci.SetData('x', x2)
        self.ci.SetData('y', y2)
        close(self.data('d'), N.gradient(y2, x2))
        close(self.data('i')[-1], 8., rtol=1e-9)
        close(self.data('n'), y2/7.)
        self.assertEqual(len(self.data('f')), 21)
        self.assertEqual(len(self.data('lo')), 40)
        close(self.data('xn'), [0., .5, 1., 1.5, 2.])
        close(self.data('yn'), [1., 2.5, 4., 5.5, 7.])
        for name, old in before.items():
            new = self.data(name)
            self.assertFalse(
                len(new) == len(old) and N.allclose(new, old), name)

    @needscipy
    def testScipyToolsUpdate(self):
        from scipy.signal import savgol_filter
        from scipy.interpolate import Akima1DInterpolator
        t, y = signal()
        self.ci.SetData('t', t)
        self.ci.SetData('y', y)
        self.run_('Lab Savitzky-Golay', ds_y='y', ds_x='t', window=11,
                  polyorder=2, ds_out='ys', ds_d1='d1')
        self.run_('Lab interpolate', ds_x='t', ds_y='y', method='Akima',
                  npoints=33, ds_xout='tn', ds_yout='yn')
        close(self.data('ys'), savgol_filter(y, 11, 2))

        t2, y2 = signal(n=101, seed=7)
        t2 = t2*2
        self.ci.SetData('t', t2)
        self.ci.SetData('y', y2)
        close(self.data('ys'), savgol_filter(y2, 11, 2))
        close(self.data('d1'),
              savgol_filter(y2, 11, 2, deriv=1, delta=t2[1]-t2[0]))
        tn = N.linspace(0, 8, 33)
        close(self.data('tn'), tn)
        close(self.data('yn'), Akima1DInterpolator(t2, y2)(tn))

    def testSavedAndReloaded(self):
        x = N.linspace(0, 1, 16)
        self.ci.SetData('x', x)
        self.ci.SetData('y', x**2)
        self.run_('Lab integral', ds_y='y', ds_x='x', ds_out='i')
        self.run_('Lab normalize', ds_y='y', ds_x='x', method='Area',
                  ds_out='n')
        f = io.StringIO()
        self.doc.saveToFile(f)
        text = f.getvalue()
        self.assertIn("DatasetPlugin('Lab integral'", text)
        self.assertIn("DatasetPlugin('Lab normalize'", text)

        doc2 = document.Document()
        ci2 = document.CommandInterface(doc2)
        ci2.SetData('x', x)
        ci2.SetData('y', x**2)
        for line in text.splitlines():
            if line.startswith('DatasetPlugin('):
                eval('ci2.' + line, {'ci2': ci2})
        close(doc2.data['i'].data, self.data('i'))
        close(doc2.data['n'].data, self.data('n'))

class NoScipyTest(PluginCase):
    """Without scipy, the tools which need it say so and the others
    carry on working."""

    def testMessages(self):
        t, y = signal(n=64)
        self.ci.SetData('t', t)
        self.ci.SetData('y', y)
        with BlockModules('scipy'):
            self.assertFalse(labdeps.available('scipy'))

            self.run_('Lab Savitzky-Golay', ds_y='y', window=5,
                      polyorder=2, ds_out='ys')
            self.assertIn('needs package scipy', self.log.getvalue())
            self.assertIn('pip install scipy', self.log.getvalue())
            self.assertEqual(len(self.data('ys')), 0)

            for method in ('Cubic spline', 'Akima', 'PCHIP (monotonic)'):
                self.log.seek(0)
                self.log.truncate()
                self.run_('Lab interpolate', ds_x='t', ds_y='y',
                          method=method, ds_xout='tn', ds_yout='yn')
                self.assertIn('needs package scipy', self.log.getvalue())
                self.assertEqual(len(self.data('yn')), 0)

            # with raiseerrors (as the plugin dialog does) it is an
            # exception Veusz shows in a message box
            from veusz.document import operations
            op = operations.OperationDatasetPlugin(
                labsignal.SavitzkyGolayPlugin(),
                {'ds_y': 'y', 'window': 5, 'polyorder': 2, 'ds_out': 'q'},
                raiseerrors=True)
            self.doc.applyOperation(op)
            with self.assertRaises(plugins.DatasetPluginException) as cm:
                op.validate()
            self.assertIn('pip install scipy', str(cm.exception))

            # numpy-only tools are unaffected
            self.log.seek(0)
            self.log.truncate()
            self.run_('Lab derivative', ds_y='y', ds_x='t', ds_out='d')
            self.run_('Lab integral', ds_y='y', ds_x='t', ds_out='i')
            self.run_('Lab normalize', ds_y='y', ds_x='t', method='Area',
                      ds_out='n')
            self.run_('Lab FFT spectrum', ds_y='y', ds_x='t',
                      window='Hann', ds_freq='f', ds_amp='a')
            self.run_('Lab FFT filter', ds_y='y', ds_x='t', cutoff=3.,
                      ds_out='lo')
            self.run_('Lab interpolate', ds_x='t', ds_y='y',
                      method='Linear', ds_xout='tl', ds_yout='yl')
            for name, length in (('d', 64), ('i', 64), ('n', 64),
                                 ('f', 33), ('a', 33), ('lo', 64),
                                 ('yl', 200)):
                self.assertEqual(len(self.data(name)), length, name)
                self.assertTrue(N.all(N.isfinite(self.data(name))), name)

if __name__ == '__main__':
    unittest.main()
