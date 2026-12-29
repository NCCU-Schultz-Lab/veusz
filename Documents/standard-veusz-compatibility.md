# Opening lab documents in standard Veusz

Standard Veusz stops loading a document at the first widget type, setting or
plugin it does not know. Most documents made with this build open there
without trouble, but some features of this build make a document open only
in this build.

## What keeps a document from opening in standard Veusz

| Feature | When it matters |
| --- | --- |
| Violin and pie chart widgets | Always, if the document has one |
| Datasets made by the lab dataset plugins (signal tools, baseline and peaks, the 2D data plugins, *Scale to range*) | Always, if the document has one, because the document stores how to recompute them |
| Data imported with *Lab CSV*, *Lab Excel workbook*, *Lab JCAMP-DX* or *Lab Prism pzfx* and kept linked to the file | Always, for linked imports |
| Fit parameter bounds, presets, *Label format*, *Output datasets*, *Dataset prefix*, *Confidence level* | Only if changed from their defaults |
| Page background colour | Only if set |
| New contour, image and colorbar options (colour-map fills and lines, nice or stepped levels, diverging, symlog and asinh scaling, under, over and missing colours, cell and axis labels, end arrows) | Only if changed from their defaults |
| Fill to a dataset on an xy widget | Only if used |

Running a fit does not, on its own, make a document fork-only: the fit report
is kept in an ordinary text dataset (`fit1_fitstats`), which every copy of
Veusz can load.

## Save a Copy for Standard Veusz

**File → Save a Copy for Standard Veusz…** writes a copy of the document that
standard Veusz can open. Your document itself is not changed. In the copy:

- violin and pie widgets are left out;
- the settings and choices in the table above are left out, so standard
  Veusz uses its defaults for them;
- datasets made by lab plugins or linked lab imports are written as plain
  numbers, so plots made from them still show the same values (they just no
  longer update when their inputs change).

When it has saved the copy, Veusz lists everything it left out or changed.

The lists of what standard Veusz lacks are in `veusz/document/portable.py`.
`tests/test_portable.py` compares them with the settings of standard Veusz
4.2.1 (stored in `tests/data/standard-veusz-4.2.1-settings.json`), so adding a
new setting or widget type without updating the lists makes that test fail.
