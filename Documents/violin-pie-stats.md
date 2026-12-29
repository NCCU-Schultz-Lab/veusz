# Violin plots, pie charts and a statistics table

Two more chart types and a small statistics tool. All three use numpy only,
so they need no extra packages.

## Violin plots

A violin plot shows how the values of each dataset are distributed, as a
smoothed density curve mirrored about a centre line. It is used like the box
plot: add a graph, then **Insert > Add violin** (or the violin button on the
toolbar), and list one or more datasets under **Datasets**. Each dataset gets
its own violin, at positions 1, 2, 3, ... unless **Positions** says otherwise.
To name the violins on the axis, give a text dataset under **Labels** and set
the axis **Mode** to *labels*.

| Setting | What it does |
| --- | --- |
| Datasets | One violin per dataset. Values which are not finite are ignored. |
| Positions | Optional dataset or list of numbers placing the violins along the axis. |
| Labels | Text dataset (or text) naming the violins on a *labels* axis. |
| Direction | *vertical* or *horizontal* violins. |
| Inside | What is drawn inside each violin: *box* (a small box plot: quartile box, whiskers to the furthest values within 1.5 times the interquartile range, and a marker at the median), *quartiles* (a line at the median and dashed lines at the quartiles), *median* (one line) or *none*. |
| Show points | Draw every data value inside its violin, spread sideways so they overlap less. |
| Side | *both* halves, or only the *left* or *right* half (towards lower or higher positions). Two half violins at the same positions, one of each side, compare two groups back to back. |
| Scale | *width*: every violin is as wide as the space allows. *area*: every violin has the same area. *count*: areas are proportional to the number of values. |
| Cut | How far the curve runs past the smallest and largest values, in units of the smoothing bandwidth. The default 2 lets the tails taper off; 0 stops at the data. |
| Smoothing | Multiplies the bandwidth. Below 1 follows the data more closely; above 1 smooths more. |
| Bandwidth rule | *scott* or *silverman* rule of thumb for the bandwidth before the Smoothing factor. |

Formatting has the fill fraction (how much of the space between violins is
used), the width of the inner box, markers for the median, mean (off by
default) and points, and tabs for the violin fill, outline, inner line and
marker lines and fills. **Violin fill** holds a list of fill styles used in
turn, one per dataset; a fill with the colour *auto* takes the next colour of
the document's colour theme.

Notes:

- The density is a Gaussian kernel density estimate. With fewer than two
  different values there is nothing to smooth, so only the inside markers and
  points are drawn.
- On a logarithmic axis the smoothing is done on the logarithm of the values,
  and values of zero or less are left out.
- The axis range covers the tails of the violins, not just the data.

## Pie and doughnut charts

A pie chart sits directly on a page or in a grid, not in a graph. Select the
page (or grid) and choose **Insert > Add pie**. Give the slice sizes under
**Values** as a dataset or a list of numbers such as `35, 25, 20`. Values are
shown as shares of their total; values which are zero, negative or not finite
get no slice.

| Setting | What it does |
| --- | --- |
| Values | Dataset or list of numbers giving the slice sizes. |
| Labels | Text dataset naming the slices. |
| Slice text | What is written for each slice: *auto* (label and percentage, or just the percentage when there are no labels), *label*, *percent*, *value*, *label-percent*, *label-value* or *none*. |
| Text position | *outside* the slices (the pie shrinks to make room) or *inside* them. |
| Percent format, Value format | Number formats, as used for axis tick labels (`%.1f` gives one decimal place). |
| Min. percent | Slices smaller than this get no text, to keep small slices from colliding. |
| Start angle | Where the first slice starts, in degrees anticlockwise from 3 o'clock (default 90: the top). |
| Direction | *clockwise* or *anticlockwise*. |
| Hole | Size of the hole as a fraction of the radius. 0 is a pie; around 0.5 gives a doughnut. |
| Explode | Optional dataset or list of numbers pulling slices out, as fractions of the radius. `0, 0.1` pulls out the second slice. |

Formatting has the margins, the gap between the pie and outside text, and tabs
for the slice fills, the slice border and the text font. **Slice fill** is a
list of fill styles used in turn; fills with the colour *auto* take the
colours of the document's colour theme in order. To choose colours by hand,
add one fill per slice.

If text outside the pie leaves the pie too small, use a smaller font, shorter
labels, or put the text inside.

## Statistics table

**Tools > Lab > Statistics table** adds a text label to the current page with
a table of descriptive statistics for the datasets you choose:

```
Dataset    N   Mean      SD      SEM  Median    Min    Max
control   24  5.107  0.9123   0.1862    5.13  2.565  7.528
treated   24  6.821   1.221   0.2492   6.707   4.12  9.978
```

N is the number of finite values, SD the sample standard deviation (n - 1 in
the denominator) and SEM the standard error of the mean (SD divided by the
square root of N).

| Option | What it does |
| --- | --- |
| Datasets | The numeric datasets to summarise, one row each. |
| Significant figures | For the numbers in the table. |
| Add table to page | Adds the label to the page of the selected widget (or the first page). It is an ordinary label in a fixed-width font: move, restyle or edit it like any other. |
| Write statistics to datasets | Also makes datasets, named with the prefix (default `stats_`): `stats_dataset` (the names), `stats_n`, `stats_mean`, `stats_sd`, `stats_sem`, `stats_median`, `stats_min` and `stats_max`. These can be plotted, for example as a bar chart of means with SD error bars. |

The table and the datasets are a snapshot: they do not update when the data
change. Run the tool again to refresh them. One undo step removes everything
the tool added.

This tool is only for a quick summary on a figure. For hypothesis tests and
analysis of variance, use a statistics package.

## Tests

`tests/test_labcharts.py` covers the density estimate, the statistics, the
drawing options and odd data (empty, constant, non-finite). The rendering self
tests are `tests/selftests/lab_violin.vsz` and `lab_pie.vsz`.
