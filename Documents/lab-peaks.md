# Baseline and peaks

These plugins take a spectrum from raw data to a peak table (position, height,
FWHM and area of each peak) and on to a multi-peak fit. They live in
`veusz/plugins/labpeaks.py`.

| Where | Plugin | Does | Needs |
| --- | --- | --- | --- |
| Data → Operations → Lab | **Baseline** | Estimates the baseline and subtracts it | scipy for one of the three methods |
| Data → Operations → Lab | **Find peaks** | Peak positions and heights, to plot as markers | scipy |
| Data → Operations → Lab | **Peak table** | Position, height, FWHM and area of each peak | numpy only |
| Tools → Lab | **Show peaks on graph** | Adds peak markers, position labels and the table to a graph | |
| Tools → Lab | **Fit found peaks** | Adds a fit of one Gaussian or Lorentzian per peak, starting from the table | |

The three dataset plugins make linked datasets: change the source data, or
reopen a plugin from the dataset browser and change a setting, and everything
downstream updates, including the markers and the table on the graph.

## The usual chain

1. **Baseline** on the raw X and Y, giving for example `baseline` and
   `corrected`.
2. **Find peaks** on X and `corrected`, giving `peak_x` and `peak_y`.
3. **Peak table** on X, `corrected` and `peak_x`, with prefix `peak`.
4. **Show peaks on graph** with prefix `peak`, on the graph showing
   `corrected`.
5. Optionally **Fit found peaks** on X and `corrected` with prefix `peak`.

## Baseline

Outputs the baseline and the corrected curve (data minus baseline); leave
either name empty to skip it. Rows with a missing X or Y stay missing in the
outputs. Error bars of the Y dataset are carried to the corrected curve.

| Method | How it works | Settings |
| --- | --- | --- |
| Polynomial | Fits a polynomial to the points inside the anchor regions only | *Order* (0 to 12; 1 is a straight line). *Anchor regions*: ranges of X holding no peaks, written `400:650, 1800:2000`. With no regions, all points are used. |
| Asymmetric least squares | A smooth curve that hugs the bottom of the data (Eilers and Boelens, 2005). Treats the points as evenly spaced. Needs scipy. | *Smoothness*: larger is stiffer; try 100 to 1e9, changing by factors of 10. *Asymmetry*: smaller follows the bottom of the noise more closely; try 0.001 to 0.1. |
| Rubber band | A band stretched under the curve from end to end (the lower convex hull) | None. Suits baselines that are straight or curve upwards; it cannot follow a hump. |

Tick *Peaks point downwards* for curves with dips, such as transmittance: the
last two methods then follow the top of the curve.

## Find peaks

Outputs the X and Y of each peak. Plot them as points without a line to mark
the peaks, or let **Show peaks on graph** do it.

| Setting | Meaning |
| --- | --- |
| Minimum prominence | How far a peak must stand above the higher of the valleys either side, in units of Y. The best single setting for skipping noise. Auto means 5% of the range of Y. |
| Minimum height | In units of Y, measured from zero. Auto means no limit. |
| Minimum distance between peaks | In units of X; of two peaks closer than this, the higher is kept. Auto means no limit. |
| Minimum width | Width at half prominence, in units of X. Auto means no limit. |
| Peaks point downwards | Find dips instead. Minimum height then means "at most this value". |
| Refine positions between data points | Take the position and height from a parabola fitted to the top tenth of each peak, instead of the highest data point. On by default. |

Subtract a baseline first if the curve sits on a sloping background.

## Peak table

Give it X, the baseline-corrected Y and a dataset of approximate peak
positions: normally the peak X output of **Find peaks**, but positions typed
into a dataset by hand work too. Each position is moved uphill to the nearest
maximum, so it only needs to be on the right peak.

For each peak:

* **Position** and **height** come from a parabola fitted to the top tenth of
  the peak, which averages over noise.
* **FWHM** is the distance between the two half-height points, interpolated
  between data points. Height is measured from zero, so correct the baseline
  first. If the curve does not drop to half height before the valley shared
  with a neighbouring peak, the valley is used and the width is a lower
  limit.
* **Area** is a trapezoid integral of the curve between two limits, chosen by
  *Integrate area*:

  | Choice | Limits | Note |
  | --- | --- | --- |
  | Within N x FWHM of the centre | Position ± N × FWHM | The default, with N = 1.5, holds over 99.9% of a Gaussian peak and about 80% of a Lorentzian one; raise N for peaks with long tails |
  | Between half-maximum points | The two half-height points | 76% of a Gaussian peak, 50% of a Lorentzian one |
  | Within the ranges given | Ranges of X you type, like `900:1100, 1400:1500` | Each peak uses the range holding its position; a peak in no range gets no area |

  The first two stop at the lowest point of the valley shared with a
  neighbouring peak, so overlapping peaks do not count the same area twice.
  For overlapping peaks a fit separates the areas better.

With prefix `peak` the outputs are:

| Dataset | Holds |
| --- | --- |
| `peak_position`, `peak_height`, `peak_fwhm`, `peak_area` | One value per peak, in order of position |
| `peak_left`, `peak_right` | The integration limits used |
| `peak_table` | Text: a heading row, then a row per peak |
| `peak_label` | Text: each position, for labelling markers |

Heights and areas of dips are negative. The numeric datasets can be plotted,
used in expressions or exported like any other dataset.

## Show peaks on graph

Adds to the chosen graph, for the peak table with the prefix given:

* an `xy` widget with an arrow on each peak, labelled with its position
  (untick *Label markers with positions* for arrows only);
* a text label holding the table, at the top right. Its text is
  `%{{ JOIN(DATA('peak_table')) }}%`, which re-reads the table each time the
  page is drawn. `JOIN(items)` joins the rows with line breaks and can be
  used in any label.

Both are ordinary widgets: move, restyle or delete them as usual.

## Fit found peaks

Adds a fit widget to the chosen graph with one term per peak in the table and
starting values from the measured heights, positions and widths, then runs the
fit (untick *Run the fit now* to adjust it first). The parameters of peak 1
are `A1` (height), `c1` (centre) and `w1` (FWHM), and so on:

| Shape | Term for each peak | Area of the peak |
| --- | --- | --- |
| Gaussian | `A*exp(-4 ln2 ((x-c)/w)**2)` | 1.0645 × A × w |
| Lorentzian | `A/(1+4*((x-c)/w)**2)` | 1.5708 × A × w |

*Background* adds a constant `b0` or a line `b0 + b1*x`, for fitting raw data
instead of baseline-corrected data. The result is an ordinary fit widget, so
the expression and values can be edited and the fit run again from its
properties.

## Tests

`tests/test_labpeaks.py` checks the routines and plugins on an invented
spectrum: three Gaussian peaks of known position, width and area on a sloping
baseline. Positions, heights, FWHMs and areas come back within 1%.
`tests/selftests/lab_peaks.vsz` is the rendering test (numpy only).
