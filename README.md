# NCCU Schultz Lab build of Veusz

**This is a modified version of [Veusz](https://veusz.github.io/).** It adds
features used for teaching and research data analysis in the NCCU Schultz Lab:
extra data import formats, fit reports, signal and peak tools, more plot
types and export options. It is not made or supported by the Veusz authors,
so please do not report problems with it to them.

Changes from Veusz 4.2.1 were made by the NCCU Schultz Lab from December
2026 onwards; every change and its date is in this repository's git history,
and Python files changed from the original say so in their header. Like Veusz, it is
free software under the GNU General Public License, version 2 or later (see
`COPYING`).

- **Installing:** `Documents/installing-lab-build.md`
- **What the lab additions are:** the guides in `Documents/`, listed below
- **Opening lab documents in standard Veusz:**
  `Documents/standard-veusz-compatibility.md`
- **What behaves differently from standard Veusz:**
  `Documents/behaviour-changes.md`

| Guide | Feature |
| --- | --- |
| `Documents/contour-image-colorbar.md` | Contour, image and colorbar options, page background, transparent export |
| `Documents/2d-data-plugins.md` | 2D data plugins: gridding scattered points, KDE density, smoothing, resampling, cropping, line profiles |
| `Documents/format-copy-paste.md` | Copy Format and Paste Format |
| `Documents/inplace-text-edit.md` | Editing axis labels, text labels and key text in place |
| `Documents/lab-plugins.md` | The Lab menus, optional packages and test fixtures |
| `Documents/lab-csv-import.md` | Lab CSV import |
| `Documents/excel-import.md` | Excel `.xlsx` import |
| `Documents/lab-jcamp-import.md` | JCAMP-DX import |
| `Documents/lab-prism-import.md` | Prism `.pzfx` import |
| `Documents/signal-tools.md` | Smoothing, derivative, integral, interpolation, FFT, normalization |
| `Documents/fill-between.md` | Filling between two curves |
| `Documents/offset-curves.md` | Offsetting curves for waterfall plots |
| `Documents/plot-building.md` | Plotting selected datasets in one step, key text from names, second axis, widget tree keys |
| `Documents/data-editor.md` | Pasting tables into the data editor, column tools, Data panel housekeeping |
| `Documents/import-dialog.md` | Import dialog: dropped files, many files at once, import summary, remembered options, time zones |
| `Documents/undo-history.md` | Undo history size |
| `Documents/fit-presets-bounds.md` | Fit presets and parameter bounds |
| `Documents/fit-report.md` | Fit report: errors, R-squared, residuals, confidence band |
| `Documents/violin-pie-stats.md` | Violin plots, pie charts, statistics table |
| `Documents/lab-peaks.md` | Baseline, peak finding, peak table, multi-peak fit |
| `Documents/figure-export.md` | Copy page as picture, export presets, batch export |
| `Documents/standard-veusz-compatibility.md` | Saving a copy for standard Veusz |
| `Documents/behaviour-changes.md` | Where this build behaves differently from standard Veusz |

This build does not check the Veusz website for updates, does not send usage
statistics, and does not send crash reports to the Veusz authors.

The original Veusz README follows.

---

# [Veusz 4.2.1](https://veusz.github.io/)

Veusz is a scientific plotting package.  It is designed to produce
publication-ready PDF or SVG output. Graphs are built-up by combining
plotting widgets. The user interface aims to be simple, consistent and
powerful.

Veusz provides GUI, Python module, command line, scripting, DBUS and
SAMP interfaces to its plotting facilities. It also allows for
manipulation and editing of datasets. Data can be captured from
external sources such as Internet sockets or other programs.

Changes in 4.2.1:
  * Change tutorial highlight color to magenta
  * Fix missing icon in tutorial
  * Move data settings to top in fit widget
  * Fix silent uninstallation
  * Fix wrong size output PDF on MacOS
  * Update to qt-6.10.2 in binary builds

Changes in 4.2:
  * Fix for double scaled 3D point marker borders (Takuro Hosomi)
  * Allow negative offsets for some labels (Takuro Hosomi)
  * Allow iterative change of properties of multiple widgets (Takuro Hosomi)
  * Strip BOMs from Veusz and imported files
  * Fix binary import plugin
  * Fix capture dialog
  * Prefer tomllib on Python 3.11+ (Alexandre Detiste)
  * Clean up text for translation and document use of weblate in README
  * Fix inactive 2D data import range
  * Update GPL address

## Features of package:

### Plotting features:
  * X-Y plots (with errorbars)
  * Line and function plots
  * Contour plots
  * Images (with colour mappings and colorbars)
  * Stepped plots (for histograms)
  * Bar graphs
  * Vector field plots
  * Box plots
  * Polar plots
  * Ternary plots
  * Plotting dates
  * Fitting functions to data
  * Stacked plots and arrays of plots
  * Nested plots
  * Plot keys
  * Plot labels
  * Shapes and arrows on plots
  * LaTeX-like formatting for text
  * Multiple axes
  * Axes with steps in axis scale (broken axes)
  * Axis scales using functional forms
  * Plotting functions of datasets
  * 3D point plots
  * 3D surface plots
  * 3D function plots
  * 3D volumetric plots

### Input and output:
  * PDF/EPS/PNG/SVG/EMF export
  * Dataset creation/manipulation
  * Embed Veusz within other programs
  * Text, HDF5, CSV, FITS, NPY/NPZ, QDP, binary and user-plugin importing
  * Data can be captured from external sources

### Extending:
  * Use as a Python module
  * User defined functions, constants and can import external Python functions
  * Plugin interface to allow user to write or load code to
    - import data using new formats
    - make new datasets, optionally linked to existing datasets
    - arbitrarily manipulate the document
  * Scripting interface
  * Control with DBUS and SAMP

### Other features:
  * Data filtering and manipulation
  * Data picker
  * Interactive tutorial
  * Multithreaded rendering

## Installation
Please see the file `INSTALL.md` included in the distribution for installation details, or go to the [download page](https://veusz.github.io/download/).

## License
Veusz is Copyright (C) 2003-2025 Jeremy Sanders
 and contributors. It is licensed under the [GPL version 2 or greater](https://www.gnu.org/licenses/old-licenses/gpl-2.0.en.html).

## Source code
The latest source code can be found in [this GitHub repository](https://github.com/veusz/veusz).
Translations are welcome to be made [using Weblate](https://hosted.weblate.org/projects/veusz/).
