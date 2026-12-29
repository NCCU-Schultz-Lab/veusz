# Filling between two curves

An xy widget can shade the region between its plot line and a second curve,
for example a confidence band around a fit, the spread between two
measurements, or the area between a spectrum and a baseline. No polygon has to
be built by hand.

![A band around a fit, and the region between two spectra](images/fill-between.png)

## How to use it

1. Select the xy widget whose line is one edge of the region.
2. In the **Formatting** panel open the **Fill 1** (or **Fill 2**) tab.
3. Set **Fill to** to `dataset`.
4. Set **Fill dataset** to the Y values of the second curve.
5. Untick **Hide edge fill**, and pick a color, style and transparency.

**Fill dataset** takes the same kinds of value as the X and Y data settings:

| Value | Fills to |
| --- | --- |
| A dataset name, such as `lower` | That dataset, which needs one value for each X point of the widget |
| An expression, such as `y - 2*y_serr` or `fit*0.9` | The result of the expression |
| A single number, such as `0` | A constant level |
| `interp(x, x2, y2)` | A curve measured at other X values (`x2`, `y2`), put onto this widget's X points |

The two fills of a widget are independent, so one widget can fill to two
different curves, or to a curve and to an edge of the graph.

### A band around a line

To draw a line with a band around it, where the band edges are datasets `lo`
and `hi`:

* add an xy widget plotting `hi` against `x`, hide its plot line and markers,
  and fill to the dataset `lo`;
* add a second xy widget plotting the line itself.

In a script or the console:

```python
Add('xy', name='band', xData='x', yData='hi', marker='none')
Set('band/PlotLine/hide', True)
Set('band/FillBelow/hide', False)
Set('band/FillBelow/fillto', 'dataset')
Set('band/FillBelow/fillData', 'lo')
Set('band/FillBelow/transparency', 60)
Add('xy', name='line', xData='x', yData='y', marker='none')
```

## Details

* The second curve uses the X values of the widget. Points are matched by
  position in the datasets.
* Where the second curve has no value (a gap, NaN, a shorter dataset, or a
  value which cannot be shown on a log axis) nothing is filled. The plot line
  itself is not broken there.
* Stepped lines and Bezier interpolation apply to both edges of the region.
* The second curve is included when the axis range is chosen automatically,
  while the fill is shown.
* Documents which use this cannot be opened by versions of Veusz without the
  `dataset` fill mode.

`tests/selftests/xy_fillbetween.vsz` shows each of these cases.
