# Behaviour changes against standard Veusz

This lab build adds features to Veusz 4.2.1, and in a few places it also behaves differently from standard Veusz in work you already do. This page lists those differences, so that nobody is surprised by them. Everything that standard Veusz draws from an existing document is drawn the same way, with the few corrections listed below: five of upstream's reference comparisons in `tests/comparison` were updated for them (four gain the minor tick at the end of an axis, and the Gnuplot 2D import is placed half a cell differently).

## Drawing and export

| Area | Standard Veusz | This build | Why |
| --- | --- | --- | --- |
| Bitmap export size | The page size in pixels is truncated | The page size is rounded, so an image can be one pixel larger (the default page at 100 dpi is 591 by 591 pixels instead of 590 by 590) | Rounding gives the size closest to the page size asked for, and the export presets rely on it to give exact journal widths |
| Edit > Copy as Image | SVG, PNG and BMP on the clipboard, drawn in the background | SVG, PNG, EMF where `pyemf3` is installed, and PDF on macOS. The window waits while the picture is drawn, but keeps repainting | Vector formats paste better into office programs; BMP is still put on the Windows clipboard by Copy page as picture |
| Export dialog presets | Not present | Applying a preset changes the page size of the document. Edit > Undo restores it | A journal preset sets the size the figure is drawn at, not only the size of the file |
| Log contour levels when the data minimum is zero or negative | Poor or no levels | The automatic minimum is the smallest positive value | Only affects cases that standard Veusz drew badly |

| Tick at the end of an axis | Often missing when the axis range is typed in (an axis from 0 to 0.6 has no tick or label at 0.6), because of rounding | Present | A fix. Four upstream reference plots gain a minor tick at the end of an axis |
| Automatic axis range with an infinite value (such as a division by zero) | The axis stretches to 1e100 | Infinite values are left out of the range | A fix |
| Box plot whiskers (1.5 IQR) when half the values are equal | Whisker beyond the box or below it, wrong outliers | The whiskers reach the furthest values within 1.5 IQR of the box | A fix |
| Histogram with log bins and zero or negative values | The bins start at 1e-99 | The bins start at the smallest positive value | A fix |
| Export to a file that cannot be written, or to `.emf` without `pyemf3` | PNG, JPG and PDF export report nothing; EMF export from a script ends the program | An error message | A fix. `.tif` is accepted as well as `.tiff` |
| PDF, EPS and PS export at a resolution other than 72 dpi | The drawing is shrunk into the top-left corner of the page (at 150 dpi, the default of `Export()` in scripts and of `veusz --export`, to 48 percent of its size) | The drawing fills the page at any resolution | A fix. The resolution setting has no visible effect on a PDF, because Qt writes PDF at 72 dpi only |

## Saving and importing data

| Area | Standard Veusz | This build | Why |
| --- | --- | --- | --- |
| Numbers of datasets stored in a `.vsz` document | Written with 7 significant figures, so `1000000.1` and `1000000.2` both come back as `1000000` | Written as the shortest text that reads back as exactly the same number | A saved document must hold the data it was given. Standard Veusz reads these documents without any difference. Files with many long numbers are larger; short numbers such as `0.1` take less room than before |
| Saving a linked import made with an import plugin (Lab CSV, Excel, JCAMP-DX and the others) | Options that are off, zero or empty are left out of the document, so the plugin uses its defaults for them when the document is opened again | Every option is saved | A document must open with the data it was saved with |
| Two columns with the same name in the standard CSV import | Merged cell by cell into one dataset | The second is named `name_2` (the third `name_3`), with a message in the console | Two different series must not be interleaved. A linked file with repeated names gives these new names when it is reloaded |
| Text such as "N/A" or "-" among numbers in the standard CSV import (multiple header mode, the default) | Taken as the name of a new dataset, which gets the rest of the column | A missing value (NaN). A row that holds no number or date in any numeric column still starts new datasets | Values must not move to another dataset silently |
| A number such as `1,234` in the standard CSV import (a single group separator and no decimal mark) | Read as 1234 | Not read as a number (the column becomes text, or the cell NaN) | Such a file nearly always uses a decimal comma; choose the matching locale. `1,234.5` and `1,234,567` are still read |
| Short rows in the standard text import, when the descriptor names several columns | Values of later rows move into the gap | The missing values are NaN, with a message in the console | Values on one row must stay together |
| Dates with a time zone (`Z`, `+02:00`) | Not understood (NaN) | Read, and converted to UTC | Previously gave nothing |
| NetCDF files through the HDF5 import | The fill value is kept as data under newer numpy; `scale_factor` and `add_offset` are ignored | Fill values become NaN, and packed values are unpacked. Skipped datasets are listed in the console | A fix |
| The "Example plugin" import plugin | In the list of import plugins | Not in the list (it is an example for plugin writers and adds test constants to the document) | A document that used it must be imported another way |
| Blank cell in the standard CSV import, with "Treat blanks as data values" off | The cell is dropped and every value below it in the column moves up one row | A blank cell with a value below it in its column is read as a missing value (NaN, or empty text). Blank cells at the end of a column and rows that are blank in every column are still left out | Values on one row of the file must stay together. A linked CSV file that has such gaps now gives longer datasets with NaN in the gaps |

## Dataset tools

| Tool | Standard Veusz | This build |
| --- | --- | --- |
| Add Datasets, Multiply Datasets | A missing value counts as 0 (add) or 1 (multiply); inputs shorter than the longest are used where they exist | The result is NaN where any input is missing |
| Multiply Datasets error bars | NaN where an input is zero | The error of each input times the other inputs, added in quadrature |
| Mean of datasets | Counts the error bar of a missing value | Only errors of values used in the mean |
| Bin X,Y in sum mode | Errors divided by the number of points; negative errors become positive | Errors added in quadrature; negative errors stay negative |
| Subtract Mean, dividing by the standard deviation | Error bars unchanged | Error bars divided by the same number |
| Linear interpolation | Wrong when x decreases | Sorts by x first |
| Filter | A NaN condition keeps the value | A NaN condition never keeps the value |
| Moving average | Fills missing points | Missing points stay missing |
| Expression datasets | A dataset named `name_data` cannot be used; negative error expressions keep their sign as given | Such a dataset is used as itself; negative errors are stored as negative numbers, as in other datasets |

## Working in the window

| Area | Standard Veusz | This build |
| --- | --- | --- |
| Right-click on the plot | The selection stays as it is | The widget under the cursor is selected first, so the menu acts on what you clicked |
| Double-click on an axis label, text label or key | Nothing | Edits the text in place (see `inplace-text-edit.md`) |
| Undo history | 10 steps | 50 steps, set in Preferences (see `undo-history.md`) |
| New graph or other widget added from the toolbar or menus | Upstream defaults | Lab defaults for widgets added by hand. Scripts and saved documents are not affected |
| Opening a `.csv` or `.tsv` file in the import dialog | The CSV tab | The Lab CSV tab, which guesses the delimiter, decimal comma and header rows (see `lab-csv-import.md`). The standard CSV tab is still there |
| Move up and Move down with several widgets selected | Only the first selected widget moves | All selected widgets move, in one undo step (see `plot-building.md`) |
| Delete and F2 keys in the widget tree or plot | Nothing (Delete and Rename had no key) | Delete the selected widgets, and rename the selected widget. They do not act while typing in a text box |
| Search box of the Data panel | Matches case | Ignores case (see `data-editor.md`) |
| Deleting a dataset that a widget or another dataset uses | Deleted without a word | Veusz says what uses it and asks first |
| Insert row and Delete row in the data editor | Act on the current row only | Act on every selected row |
| New dataset in the data editor | Named `new dataset` | Asks for a name, with the default `new_dataset` |
| Dropping a data file (not a Veusz document) on the window | Refused | Opens the import dialog with the file (see `import-dialog.md`) |
| Browse in the import dialog | One file | Several files, imported together as one undo step |
| Result text after an import | Dataset list (the Standard tab also counted failed conversions) | Starts with a summary of rows, empty and unreadable cells, and warnings |
| Options of the lab import tabs | Back to defaults each time | Remembered per tab; Reset restores the defaults |
| ISO dates with `Z` or an offset in the CSV tab | Read as text | Read as dates, converted to UTC |

## Fitting

| Area | Standard Veusz | This build |
| --- | --- | --- |
| Datasets after a fit | None | One text dataset, `<fit name>_fitstats`, holds the statistics for the fit report; the residual and confidence band datasets can be turned off with the fit's Output datasets setting. A fit never replaces a dataset it did not make: it picks a free name (`_2`, `_3` and so on) and says so in the console |
| Parameter values | Baseline | The same fit can differ in the fifth or sixth significant figure, because the fitter now also works out the parameter errors |
| Console output | A line for each fitting step | The result only; tick Edit > Preferences > View > Print every fitting step in the console for the step-by-step output |
| Fit report | Not present | Opens after each fit; untick Show the fit report after each fit in the same place to stop that. It says when the function, parameters, limits or data have changed since the fit |
| Fit range limits when fitting x as a function of y | Applied to x | Applied to y, the fit variable |
| Fit only range, on a reversed axis | Nothing is fitted | The visible range is used |
| Points with a zero error bar | Infinite weight, and the fit fails | Left out, with a message |
| Fit messages (no errors, not fitting and so on) | On the terminal only | Also in the console window |
| Output expression | Wrong for negative values and names with underscores | Whole names are replaced; negative values are in brackets |

## Plugins

The statistics, peak, baseline and signal tools write their results to datasets named from a prefix you choose. Like the plugins of standard Veusz, they replace any dataset that already has one of those names, and Edit > Undo brings it back. Choose a different prefix to keep earlier results.

## Translations

The lab additions are written in English only. Their strings go through Veusz's translation function, but they are not in the translation files yet, so a Veusz set to another language shows the lab menus and dialogs in English.

## Code in files and on the clipboard

| Area | Standard Veusz | This build |
| --- | --- | --- |
| Loading a style sheet or custom definitions file | Any code in it runs without a question | Checked like a document: if it holds potentially unsafe code and the document is not trusted, Veusz asks first |
| Pasting widgets or datasets | Commands from the clipboard run without a check | Refused with a message if they hold potentially unsafe code or a command that writes files, unless the document is trusted |
| `veusz --export` | Runs any code in the document | A document with potentially unsafe code is only exported with `--unsafe-mode` (or from a trusted location) |

## Sharing documents

A document that uses lab features opens only in this build. To give a document to someone with standard Veusz, use File > Save a Copy for Standard Veusz (see `standard-veusz-compatibility.md`).

## Updates and reports

This build does not check the Veusz website for new versions, does not send usage statistics, and does not offer to send crash reports to the Veusz authors, because problems in this build are not theirs to fix. The About dialog says that this is a modified build.
