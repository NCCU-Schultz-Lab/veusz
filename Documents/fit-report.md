# Fit report: parameter errors, goodness of fit, residuals and confidence band

After you press **Fit function** on a fit widget, Veusz now reports what you
need to write the result up: each parameter with its standard error, R² and
adjusted R², the residuals, and a confidence band for the curve. Nothing has
to be read from the console.

![The fit report window beside a fit with its confidence band and residuals](images/fit-report.png)

## The fit report window

**View → Windows → Fit report window** shows or hides a docked panel. It opens
by itself the first time you run a fit, and updates on every fit.

The panel shows, for the fit chosen in the box at the top:

- what was fitted (function, datasets, range of the data used, fitting method);
- how the points were weighted, and whether the parameter errors were scaled
  (see below);
- each parameter with its value, standard error and confidence interval;
- number of points, degrees of freedom, R² and adjusted R², and either the
  residual sum of squares and residual standard deviation (data without error
  bars) or chi-squared and reduced chi-squared (data with error bars);
- the correlation matrix of the parameters;
- the names of the output datasets.

Selecting a fit widget in the editing window switches the report to that fit.
**Copy** puts the report on the clipboard as text. **Save as CSV...** writes
the same numbers, at full precision, as a table for a spreadsheet.

The report is stored in the document, as a one-line text dataset called
`fit1_fitstats` (after the fit widget's name), so a file you save and reopen
still shows the errors of its fits without fitting again. Because it is an
ordinary text dataset, the document still opens in standard Veusz. Undo takes
back a fit and its report together.

## How the errors are calculated

The covariance matrix of the parameters is `(JᵀWJ)⁻¹`, where `J` holds the
derivatives of the function with respect to each parameter at every data
point and `W` holds the weights. Standard errors are the square roots of its
diagonal. This is the same for both fitting methods (Minuit, if the optional
`iminuit` package is installed, and the built-in Levenberg-Marquardt fitter).

- **Data with error bars:** the weights are 1/error², and the errors are used
  as they are. The report shows chi-squared and reduced chi-squared, and
  confidence intervals use the normal distribution.
- **Data without error bars:** every point gets the same weight (or 1/y² if
  *Def. error type* is `relative`), and the covariance matrix is multiplied by
  reduced chi-squared, so the size of the *Default error* setting does not
  change the result. Confidence intervals use Student's t with N − p degrees
  of freedom.

R² is 1 − SS(residual)/SS(total), using the same weights as the fit, and
adjusted R² is 1 − (1 − R²)(N − 1)/(N − p).

The built-in fitter and the statistics are checked against the certified
values of NIST Statistical Reference Datasets problems (Misra1a, DanWood and
Thurber) in `tests/test_fitreport.py`.

## Output datasets

Each fit writes these datasets, named after the fit widget (here `fit1`).
They are replaced every time the fit is run again, so plots made from them
follow the fit. A fit never overwrites a dataset it did not make itself: if
you already have a dataset called, say, `fit1_lo`, the fit writes
`fit1_lo_2` instead and says so in the console.

| Dataset | Contents |
| --- | --- |
| `fit1_resid` | Residuals (data − fit), one for every point of the fitted data |
| `fit1_bandx` | Evenly spaced values across the range fitted (as many as the widget's *Steps* setting) |
| `fit1_lo`, `fit1_hi` | Lower and upper edge of the confidence band at `fit1_bandx` |
| `fit1_band` | The fitted curve at `fit1_bandx`, with the half-width of the band as its error bar |

The band is the confidence band of the fitted curve by the delta method: the
half-width is the critical value times √(gᵀCg), where `g` is the gradient of
the function with respect to the parameters and `C` the covariance matrix. It
describes the uncertainty of the curve, not where new data points will fall
(that would be a prediction band, which is wider).

Settings of the fit widget which control this:

| Setting | Meaning |
| --- | --- |
| *Confidence level* | Level of the band and the parameter intervals in percent (default 95) |
| *Output datasets* | Turn the datasets off if you do not want them (the `fit1_fitstats` dataset holding the report is still written) |
| *Dataset prefix* | Start of the dataset names, if you want something other than the widget's name (useful when two graphs both have a `fit1`) |
| *Label format* | What is written to the *Output label*: values only (as before), values ± standard errors with R², or those plus adjusted R² and N |

### Residual plot

Add a graph (for example below the first one in a grid), add an **xy** widget
to it, and set its X data to your x dataset and its Y data to `fit1_resid`.

### Shaded confidence band

Add an **xy** widget to the graph with the fit. Set X data to `fit1_bandx`
and Y data to `fit1_band`, set *Marker* to `none`, and on the Formatting tab
hide the plot line and set *Error style* to `fillvert`; then un-hide the
error fill under *Fill below* and *Fill above* and pick a colour and
transparency. Alternatively plot `fit1_lo` and `fit1_hi` against `fit1_bandx`
as two lines.

## Changes to the built-in fitter

The Levenberg-Marquardt fitter used when `iminuit` is not installed was made
more reliable so its results can be trusted to more digits: derivatives use
central differences with a step relative to the size of each parameter, the
stopping test is relative rather than absolute, and it allows up to 200
improving steps instead of 20. With Minuit, a fit of data without error bars
is run a second time with the errors scaled to the scatter, because Minuit's
stopping rule depends on the size of the errors.

**Results differ slightly from standard Veusz.** Because the fits are now
converged more tightly, the fitted values of every fit, with or without
bounds, can differ from those standard Veusz gives for the same document,
usually in the fifth or sixth significant figure. That is far inside the
standard errors. The built-in fitter and Minuit now agree with each other to
about six figures, which standard Veusz's did not.

## Console output and preferences

After each fit the console shows the report above. The parameters at every
step of the fit are printed only if **Edit → Preferences → View → Print every
fitting step in the console** is ticked.

The report panel opens by itself after each fit. To stop that, untick
**Show the fit report after each fit** in the same place; the panel is still
kept up to date and can be opened from the **View** menu.

## Not included

Prediction bands, errors on x, and fits which share parameters between
datasets are not part of this. Parameter bounds are described in
`fit-presets-bounds.md`; a parameter that ends up on one of its bounds is
marked in the report.
