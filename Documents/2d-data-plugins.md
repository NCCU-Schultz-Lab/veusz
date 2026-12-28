# 2D data plugins

These dataset plugins live in `veusz/plugins/twodplugins.py` and appear in
Veusz under **Data → Operations → 2D data**. Each one creates linked datasets
that update when their inputs change, and they are saved in the document.

The first three need [scipy](https://scipy.org) (`pip install scipy`), as does
the median filter and cubic interpolation. The rest use numpy only.

| Menu item | What it does | Outputs |
| --- | --- | --- |
| Grid scattered x,y,z | Interpolates scattered or uneven x, y, z points (uneven or partial scans) onto a regular grid with `scipy.interpolate.griddata`: linear, cubic or nearest. Coordinates are scaled to a unit range first, so x and y can have different units. Pixels just outside the hull take the nearest point's value, so a noisy regular grid keeps its edges. "Blank pixels further than N pixels from a point" stops gaps in a scan being filled in. | One 2D dataset |
| Contour scattered x,y,z | Contour lines straight from scattered points, by Delaunay triangulation (like `tricontour`). Levels are typed in, or a number of evenly spaced levels. Long triangles that bridge gaps or concave edges can be dropped. | `<prefix>_x`, `<prefix>_y` (NaN breaks between pieces) and `<prefix>_level`; optionally `<prefix>_x1`, `<prefix>_y1`… per level. Draw with an xy widget, markers off. |
| Density of scatter (KDE) | Gaussian kernel density estimate (`scipy.stats.gaussian_kde`) of x, y points, optionally weighted. Bandwidth `scott`, `silverman` or a number. Output the density, or the enclosed probability: contour that at 0.68 and 0.95 to enclose 68% and 95% of the points. | One 2D dataset; optionally a 1D dataset of the density values at the chosen fractions |
| Smooth | Gaussian (sigma in pixels), boxcar or median filter, with separate x and y widths. Missing pixels are ignored and edges aren't pulled towards zero. | One 2D dataset |
| Resample / upsample | Interpolates onto a new even grid by a factor or a pixel count: linear, nearest or cubic. Works on uneven input grids. | One 2D dataset |
| Transpose | Swaps x and y, keeping the coordinates. | One 2D dataset |
| Crop / slice | Keeps the pixels inside an x and y range, optionally every Nth pixel. | One 2D dataset |
| Line profile | A cut along x at a given y, along y at a given x (optionally averaged over a band), or between two points. | `<prefix>_pos`, `<prefix>_val`, `<prefix>_x`, `<prefix>_y` |

## Typical workflows

* **Uneven or partial scan to a heatmap and contours:** import the x, y, z
  columns, run *Grid scattered x,y,z*, then point an image and a contour widget
  at the output.
* **Contours without gridding:** run *Contour scattered x,y,z* and draw the
  `_x`/`_y` datasets with an xy widget (marker `none`).
* **68%/95% regions of a scatter:** run *Density of scatter (KDE)* with output
  *Enclosed probability*, add a contour widget on it with manual levels
  `0.68 0.95`. In 2D, a Gaussian's 1, 2 and 3 sigma regions hold 0.393, 0.865
  and 0.989 of the points.
* **A cut through a map:** run *Line profile* on the 2D dataset and plot
  `_pos` against `_val`.

A worked example covering all eight is `tests/selftests/scipy_twodplugins.vsz`.
