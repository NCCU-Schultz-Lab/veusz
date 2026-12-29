# Behaviour changes against standard Veusz

This lab build adds features to Veusz 4.2.1, and in a few places it also behaves differently from standard Veusz in work you already do. This page lists those differences, so that nobody is surprised by them. Everything that standard Veusz draws from an existing document is drawn the same way: all of upstream's reference comparisons in `tests/comparison` pass unchanged.

## Drawing and export

| Area | Standard Veusz | This build | Why |
| --- | --- | --- | --- |
| Bitmap export size | The page size in pixels is truncated | The page size is rounded, so an image can be one pixel larger (the default page at 100 dpi is 591 by 591 pixels instead of 590 by 590) | Rounding gives the size closest to the page size asked for, and the export presets rely on it to give exact journal widths |
| Edit > Copy as Image | SVG, PNG and BMP on the clipboard, drawn in the background | SVG, PNG, EMF where `pyemf3` is installed, and PDF on macOS. The window waits while the picture is drawn, but keeps repainting | Vector formats paste better into office programs; BMP is still put on the Windows clipboard by Copy page as picture |
| Export dialog presets | Not present | Applying a preset changes the page size of the document. Edit > Undo restores it | A journal preset sets the size the figure is drawn at, not only the size of the file |
| Log contour levels when the data minimum is zero or negative | Poor or no levels | The automatic minimum is the smallest positive value | Only affects cases that standard Veusz drew badly |

## Working in the window

| Area | Standard Veusz | This build |
| --- | --- | --- |
| Right-click on the plot | The selection stays as it is | The widget under the cursor is selected first, so the menu acts on what you clicked |
| Double-click on an axis label, text label or key | Nothing | Edits the text in place (see `inplace-text-edit.md`) |
| Undo history | 10 steps | 50 steps, set in Preferences (see `undo-history.md`) |
| New graph or other widget added from the toolbar or menus | Upstream defaults | Lab defaults for widgets added by hand. Scripts and saved documents are not affected |
| Opening a `.csv` or `.tsv` file in the import dialog | The CSV tab | The Lab CSV tab, which guesses the delimiter, decimal comma and header rows (see `lab-csv-import.md`). The standard CSV tab is still there |

## Fitting

| Area | Standard Veusz | This build |
| --- | --- | --- |
| Datasets after a fit | None | One text dataset, `<fit name>_fitstats`, holds the statistics for the fit report; the residual and confidence band datasets can be turned off with the fit's Output datasets setting. A fit never replaces a dataset it did not make: it picks a free name (`_2`, `_3` and so on) and says so in the console |
| Parameter values | Baseline | The same fit can differ in the fifth or sixth significant figure, because the fitter now also works out the parameter errors |
| Console output | A line for each fitting step | The result only; tick Edit > Preferences > View > Print every fitting step in the console for the step-by-step output |
| Fit report | Not present | Opens after each fit; untick Show the fit report after each fit in the same place to stop that |

## Plugins

The statistics, peak, baseline and signal tools write their results to datasets named from a prefix you choose. Like the plugins of standard Veusz, they replace any dataset that already has one of those names, and Edit > Undo brings it back. Choose a different prefix to keep earlier results.

## Translations

The lab additions are written in English only. Their strings go through Veusz's translation function, but they are not in the translation files yet, so a Veusz set to another language shows the lab menus and dialogs in English.

## Sharing documents

A document that uses lab features opens only in this build. To give a document to someone with standard Veusz, use File > Save a Copy for Standard Veusz (see `standard-veusz-compatibility.md`).

## Updates and reports

This build does not check the Veusz website for new versions, does not send usage statistics, and does not offer to send crash reports to the Veusz authors, because problems in this build are not theirs to fix. The About dialog says that this is a modified build.
