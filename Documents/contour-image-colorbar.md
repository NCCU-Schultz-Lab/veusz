# Contour, image and colorbar options, page background, transparent export

This build adds options to the contour, image (heat map) and colorbar widgets,
a background colour for pages, and transparent export. All of them are off by
default, so existing documents draw exactly as before. Changing any of them
makes the document open only in this build until you use **File → Save a Copy
for Standard Veusz…** (see `standard-veusz-compatibility.md`).

## Contour widget

**Levels.** Two new choices for *Scaling* on the main tab:

| Scaling | Levels |
| --- | --- |
| `nice` | Round numbers between the minimum and maximum (like axis ticks), as many as roughly *Number levels* |
| `step` | Every *Level step* from the minimum to the maximum |

With `log` scaling, if the data minimum is zero or negative, the automatic
minimum is now the smallest positive value.

**Fills** (Fills tab):

| Setting | Meaning |
| --- | --- |
| *Use colormap* | Colour the filled bands from a colormap instead of the list of fill styles |
| *Colormap*, *Invert colormap* | Which colormap, and whether to run it backwards |
| *Transparency* | Transparency of colormap fills, in percent |
| *Extend fills* | Also fill below the lowest level and/or above the highest level (`none`, `below`, `above`, `both`) |

**Lines** (Lines tab):

| Setting | Meaning |
| --- | --- |
| *Use colormap* | Colour each contour line from a colormap instead of the line style colours |
| *Colormap*, *Invert colormap* | As for fills |
| *Style negative*, *Negative style* | Draw lines at negative levels in another style (dashed by default), as is usual for difference maps |

## Image widget (heat maps)

**Colour scaling.** Three new choices for *Color scaling*:

| Scaling | Use |
| --- | --- |
| `diverging` | Data either side of a centre value (*Centre value*, default 0) are mapped symmetrically, so the centre is the middle colour of a diverging colormap |
| `symlog` | Logarithmic on both sides of zero, linear within *Linear width* of zero |
| `asinh` | Smooth version of symlog (inverse hyperbolic sine), with the same *Linear width* |

**Out-of-range and missing values.** *Under color* and *Over color* set the
colour of values below the minimum and above the maximum (by default the end
colours of the colormap). *Missing color* sets the colour of NaN cells (by
default they are transparent).

**Cell labels** (Cell labels tab). Un-hide to write each cell's value in the
cell, with a number *Format* and a *Scale* factor. *Auto contrast* picks black
or white text to suit the cell colour. Meant for small matrices (for example a
correlation matrix): images with more than 10,000 cells are drawn without
labels, as drawing that many would freeze the window.

**Labels for rows and columns.** *X labels* and *Y labels* take a text dataset
or a comma-separated list, and are shown on an axis whose *Mode* is `labels`.

## Colorbar widget

*End arrows* draws triangles at the ends of the bar for values outside the
range: `none`, `both`, `min`, `max`, or `auto` (shown where the data go
outside the range or under and over colours are set).

A colorbar added from the toolbar is placed beside the right of the graph,
vertical, with its range fitted exactly to the data. This applies only to
widgets added in the window; scripts and saved documents are not affected.

## Page background

The document's *Page background* setting (select the document at the top of
the editing tree) fills every page with a colour. It is left out when
exporting with a transparent background.

## Transparent export

The Export dialog has a *Transparent background* option for PNG, TIFF, WebP,
SVG and PDF. It leaves out page and graph backgrounds. From a script:

```python
Export('figure.png', transparent=True)
```

## Tests

The drawing comparisons in `tests/selftests/lab_*.vsz` cover these options;
run `python tests/labtestrunner.py` or **Tools → Lab → Run test suite**.
