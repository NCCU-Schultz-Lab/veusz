# Fit presets and parameter bounds

The fit widget has a menu of ready-made model functions which estimates starting values from the data, and a table to limit or fix each parameter. The presets are a table in `veusz/utils/fitpresets.py`, the bounded fitter is `veusz/utils/fitbounds.py`, and the two new controls are in `veusz/widgets/fitcontrols.py`. Nothing here needs an extra package except the Voigt preset, which needs scipy.

![Fit widget with the preset menu and the bounds table](images/fit-presets-bounds.png)

## Using a preset

1. Add a fit widget and choose its X and Y data as usual.
2. Pick a model from **Preset**. This fills in **Function**, **Parameters** and **Bounds** in one step (one undo). The starting values are estimated from the data, within **Min. fit range** and **Max. fit range** if those are set.
3. Press **Fit function**.

**Apply preset** does step 2 again, which is useful after changing the data, the fit range or the number of peaks. From a script:

```python
Set('fit1/preset', 'Gaussian')
Action('applyPreset', 'fit1')
Action('fit', 'fit1')
```

After applying a preset the function is ordinary text and can be edited freely.

## The presets

Peak models share one convention: `A` is the height above the offset `y0`, `xc` the centre and `w` the full width at half maximum.

| Preset | Function | Parameters |
| --- | --- | --- |
| Linear | `a + b*x` | intercept, slope |
| Polynomial (order 2 to 5) | `c0 + c1*x + c2*x**2 ...` | coefficients |
| Gaussian | `y0 + A*exp(-4*log(2)*((x-xc)/w)**2)` | offset, height, centre, FWHM |
| Lorentzian | `y0 + A/(1 + 4*((x-xc)/w)**2)` | offset, height, centre, FWHM |
| Pseudo-Voigt | `y0 + A*(eta*L + (1-eta)*G)` | as above, plus `eta`, the Lorentzian fraction (0 to 1) |
| Voigt | `y0 + A*voigt_profile(x-xc, sigma, gamma)` | `A` is the area; `sigma` the Gaussian standard deviation, `gamma` the Lorentzian half width. Needs scipy |
| Sum of Gaussians, Sum of Lorentzians | `y0 + A1*... + A2*... + ...` | one `A`, `xc`, `w` per peak. Set **Preset peaks** (1 to 12) first |
| Exponential decay | `y0 + A*exp(-x/tau)` | value at long x, amplitude, decay constant |
| Double exponential decay | `y0 + A1*exp(-x/tau1) + A2*exp(-x/tau2)` | two amplitudes and decay constants |
| Exponential rise to maximum | `y0 + A*(1 - exp(-x/tau))` | start value, total rise, time constant |
| Boltzmann sigmoid | `A2 + (A1-A2)/(1 + exp((x-x0)/dx))` | low and high plateaux, midpoint, step width |
| Hill | `Vmax*x**n/(K**n + x**n)` | plateau, half-saturation point, Hill coefficient |
| Michaelis-Menten | `Vmax*x/(Km + x)` | maximum rate, Michaelis constant |
| Power law | `A*x**b` | prefactor, exponent |
| Arrhenius | `exp(lnA - Ea/(8.314462618*x))` | x is temperature in kelvin; `lnA` is the natural log of the pre-exponential factor, `Ea` is in J/mol |

Hovering over an entry in the menu shows its function and what the parameters mean.

Presets set default bounds where a parameter only makes sense in a range: widths and decay constants have a minimum of 0, and `eta` lies between 0 and 1.

### Starting values

| Model | How the starting values are found |
| --- | --- |
| Linear, polynomial | Direct least-squares solution |
| Single peak | Offset from the ends of the data, then the largest excursion (up or down) and its width at half height |
| Sum of peaks | The most prominent peaks in lightly smoothed data, each with its own half-height width. If fewer peaks are found than asked for, the rest are spread across the range with a small height |
| Exponentials | A straight-line solution using the running integral of the data, so no first guess is needed |
| Sigmoid, Hill, Michaelis-Menten, power law, Arrhenius | Plateaux and midpoint, or the usual linearised plot of each model |

## Bounds and fixed parameters

The **Bounds** table has a row for each parameter:

- **Min** and **Max**: leave empty for no limit. A fitted value never goes outside them.
- **Fixed**: the parameter keeps its current value during the fit. Fixed parameters do not count against the degrees of freedom.

A starting value on or outside a limit is moved just inside before fitting. If a minimum is not below its maximum the fit does not run and says why.

In a saved document or a script the setting is a dictionary:

```python
Set('fit1/bounds', {'w': {'min': 0.0, 'max': 40.0}, 'y0': {'fixed': True}})
```

Which fitter does the work:

| Installed | No bounds | Bounds or fixed parameters |
| --- | --- | --- |
| iminuit | iminuit, as before | iminuit limits and fixed parameters |
| scipy, no iminuit | built-in Levenberg-Marquardt, as before | `scipy.optimize.least_squares` with bounds |
| neither | built-in Levenberg-Marquardt, as before | built-in Levenberg-Marquardt on transformed parameters |

Fits without any bounds run exactly as they did before.

## Your own presets

**Save current function as preset...** at the bottom of the Preset menu stores the current function, parameter values and bounds under a name. Saved presets are kept in the Veusz preferences on that computer, so they are available in every document, and appear in the menu below the built-in ones. **Remove a saved preset...** deletes one. A document which names a preset saved on another computer still opens and fits normally: the function itself is stored in the document.

## Tests

`tests/test_fitpresets.py` fits every preset to a noisy synthetic curve from its automatic starting values with each available fitter, and checks that bounded parameters stay inside their limits and fixed ones do not move.

```
cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_fitpresets.py
```
