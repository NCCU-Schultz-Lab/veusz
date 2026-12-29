# Signal tools: smooth, differentiate, integrate, interpolate, FFT

These dataset plugins live in `veusz/plugins/labsignal.py` and appear in Veusz
under **Data → Operations → Lab**. Each one makes new datasets that are linked
to their inputs: change or re-import the source data and the results update,
and the operation is saved in the document.

![Signal tools on an invented spectrum](images/signal-tools.png)

| Menu item | What it does | Needs |
| --- | --- | --- |
| Smooth (Savitzky-Golay) | Fits a polynomial in a window moved along the data. Smooths noise while keeping peak heights and widths better than a moving average. Also gives the smoothed first and second derivatives. | scipy |
| Derivative | First or second derivative of y against x by central differences. x may be unevenly spaced. | numpy |
| Integral (cumulative) | Running trapezoid integral of y against x, starting at zero. The last value is the total area. x may be unevenly spaced. | numpy |
| Interpolate (spline, Akima) | Cubic spline, Akima, PCHIP or linear interpolation onto a new x grid (by number of points or by step) or onto the x values in another dataset. | scipy (linear: numpy) |
| FFT spectrum | One-sided frequency, amplitude, power and phase, with a None, Hann, Hamming, Blackman or Bartlett window. | numpy |
| FFT filter | Low-pass or high-pass filter with a sharp cutoff frequency. | numpy |
| Normalize | Scales a curve so its maximum, its area or its value at a chosen x becomes 1, or so it runs from 0 to 1. Error bars are scaled to match. | numpy |

Without [scipy](https://scipy.org) (`pip install scipy`) the two tools that
need it say so in their description and when they are used; the others work as
normal.

## Notes on each tool

**Smooth (Savitzky-Golay).** The window is an odd number of points and must be
larger than the polynomial order. A wider window or a lower order smooths more.
As a start, pick a window about as wide as the narrowest feature you want to
keep, with order 2 or 3. The data must be evenly spaced; the x dataset is only
needed to scale the derivatives (without it they are per point). This is
`scipy.signal.savgol_filter` with its default edge handling.

**Derivative.** This is `numpy.gradient`, which allows for uneven steps in x.
The second derivative is the derivative of the first. Differentiating amplifies
noise, so for noisy data use the derivative outputs of the Savitzky-Golay tool
instead (top right in the figure).

**Integral (cumulative).** The output has the same length as the input. To
integrate over part of a curve, subtract the value at the start of the range
from the value at its end.

**Interpolate.** The input x values can be uneven and in any order; repeated x
values are averaged. The new grid covers the range of the data unless a minimum
or maximum is given, and values outside the range of the data are blank (nan)
rather than extrapolated. A cubic spline is smooth but can overshoot near sharp
changes, Akima overshoots less, and PCHIP never goes beyond the data values.
Use this first if another tool says the x values are not evenly spaced.

**FFT spectrum.** Frequencies are in cycles per unit of x (Hz if x is in
seconds). The amplitude is scaled so that a sine wave of amplitude A gives a
peak of height A whichever window is used; power is the amplitude squared. A
window reduces the leakage from frequencies that do not fit a whole number of
times in the data, at the cost of wider peaks; Hann is a good default.
"Subtract mean first" stops a large constant offset hiding the low
frequencies. The data must be evenly spaced (to within 1%): the spacing comes
from the x dataset if one is given, otherwise from the sample spacing entered.

**FFT filter.** Low-pass keeps the frequencies up to the cutoff, removing fast
noise; high-pass keeps those above it, removing slow drift and the mean. Use
the FFT spectrum to choose the cutoff. The cutoff is sharp, so a curve with
steps, or one that does not start and end at similar values, can show ripples;
Savitzky-Golay is usually the better choice for smoothing peaks.

**Normalize.** *Area* uses the trapezoid rule against the x dataset (or the
point number if none is given). *Value at x* interpolates between points, so
the x does not have to be one of the data values. The built-in
**Divide → By maximum** and **Lab → Scale to range** do related jobs.

**Missing values.** Derivative, Integral, Interpolate and Normalize skip
non-finite points. The Savitzky-Golay and FFT tools need a complete, evenly
spaced curve and say so if there are gaps.

## Using the tools from a script

The functions behind the plugins take and return numpy arrays and can be used
on their own:

```python
from veusz.plugins import labsignal

smooth = labsignal.savitzkyGolay(y, window=11, polyorder=3)
dydx = labsignal.derivative(y, x)
area = labsignal.cumulativeIntegral(y, x)
ynew = labsignal.interpolate(x, y, xnew, method='Akima')
freq, amp, power, phase = labsignal.fftSpectrum(y, dx=0.5, window='Hann')
low = labsignal.fftFilter(y, dx=0.5, cutoff=0.1, kind='Low-pass')
```

In a Veusz document or the console the plugins are run by name:

```python
DatasetPlugin('Lab Savitzky-Golay', {
    'ds_y': 'absorbance', 'ds_x': 'wavelength', 'window': 21, 'polyorder': 3,
    'ds_out': 'smooth', 'ds_d1': 'first_derivative'})
```

The names are `Lab Savitzky-Golay`, `Lab derivative`, `Lab integral`,
`Lab interpolate`, `Lab FFT spectrum`, `Lab FFT filter` and `Lab normalize`.

## Tests

`tests/test_labsignal.py` checks each tool against the scipy reference routine
on an invented signal, that outputs follow changes to the input, and that the
numpy-only tools work when scipy is blocked. `tests/selftests/lab_signal.vsz`
is a rendering test of the numpy-only tools.
