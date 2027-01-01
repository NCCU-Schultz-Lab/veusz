# Import dialog: many files, dropped files, summary

These additions make the import dialog (**Data → Import**) quicker to use with a folder of instrument files, and say what an import did to the data.

## Dropping files

Drag a data file from the file manager onto the main window: the import dialog opens with the file filled in and the tab chosen from its extension (a `.csv` file opens on the **Lab CSV** tab), so the preview is on screen at once. Veusz documents (`.vsz`, `.vszh5`) dropped with it still open as documents. If the import dialog is already open, the file goes to it. Files can be dropped on the import dialog too.

Typing or pasting a file name in the file name box and pressing Enter (or leaving the box) also chooses the tab from the extension, once for each name, so a tab picked by hand afterwards stays.

## Importing many files at once

**Browse…** lets you select several files, and dropping several files does the same. The files are listed under the file name box:

- Highlight a file in the list to see its preview. The options of the current tab are used for every file.
- The **Prefix** is set to `$FILENAME_` if it was empty, so the datasets of each file get their own names (`run1.csv_x`, `run2.csv_x`, ...).
- **Import** reads every file in the list. One **Edit → Undo** removes all of them (and their plot, with **Import and plot**).
- The result box under the list says for each file whether it was imported, with its summary (below) and the names of its datasets. A file that cannot be read is reported there and the others are still imported.
- With **Import and plot**, the curves of all files go into one graph: each file's first column is X for that file's other columns.
- **Single file** forgets the list and goes back to importing only the file in the box.

## The import summary

After an import, the result text of the CSV, Standard and lab tabs (Lab CSV and the other plugin tabs) starts with a summary:

```
Summary: 2 datasets, 8 rows
Empty cells: 1, in y (1)
Unreadable cells (not numbers, imported as NaN): 1, in y (1)
```

*Empty cells* are blank or missing values. *Unreadable cells* are cells in a numeric column that are not numbers (such as `foo` or `n/a` typed by hand); they are imported as NaN so the other values stay on their rows. Warnings from the importer, such as a renamed column, are listed after the summary.

## Remembered options

The lab tabs (Lab CSV, Excel, JCAMP-DX and the other plugin tabs) remember their options, per tab, the next time the dialog opens, as the standard tabs already did. **Reset** puts them back to their defaults. The Lab CSV preview, which lists the datasets that will be made, now gets most of the height of the tab.

## Dates with a time zone, and other date layouts

ISO dates with a time zone, such as `2026-03-01T12:00:00Z` or `2026-03-01T14:00:00+02:00`, are converted to UTC by both the CSV and the Lab CSV tabs, so the three examples `12:00:00Z`, `14:00:00+02:00` and `07:00:00-05:00` on the same day give the same time.

For other layouts, the CSV tab already has a date format box; the Lab CSV tab now has **Date format** too. Leave it blank for ISO dates, or give a layout such as `DD/MM/YYYY| |hh:mm` (the same codes as the CSV tab: `YYYY`, `MM`, `DD`, `hh`, `mm`, `ss`, with `|` between optional parts).
