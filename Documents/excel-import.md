# Importing Excel workbooks

Veusz can read `.xlsx` (and `.xlsm`) workbooks directly, without saving them
as CSV first. Open **Data > Import** and pick the file: the **Excel** tab is
chosen for you. The same importer is also listed on the **Plugins** tab as
*Lab Excel workbook (.xlsx)*.

It needs the Python package `openpyxl` (`pip install openpyxl`). Without it,
Veusz still starts, and the Excel tab says what to install.

## Options

| Option | What it does |
| --- | --- |
| Sheet | *First sheet* (default), *All sheets*, or a sheet by name. The list fills in from the workbook once a file is chosen. With *All sheets*, dataset names start with the sheet name, such as `Kinetics/Time`. |
| Cell range | Optional, such as `A3:F200`, `B:D` (whole columns) or `5:100` (whole rows). Blank means every cell in the sheet. |
| Row with names | Which row of the range holds the column names (default 1). 0 means no names: columns are named by their letter (`A`, `B`, ...). |
| Row with units | Optional (0 for none). Units are added to the name: `Absorbance` with units `a.u.` becomes `Absorbance (a.u.)`. |
| Row with comments | Optional (0 for none). |
| Comments | *Drop*, or *Add to name*: `Absorbance baseline corrected (a.u.)`. |
| Blank cells | *NaN* keeps each blank as a gap. *Skip row* drops every row that has a blank cell in any column, so x and y columns stay paired. |

Row numbers count from the top of the cell range, and data starts on the row
after the last header row. The preview shows the first rows of each chosen
sheet and the datasets that will be made, and updates as the options change.

## Columns

- A column whose cells are all numbers becomes a numeric dataset. Numbers
  stored as text (`"1.5"`) count as numbers.
- A column of dates or date-times becomes a date dataset.
- Durations and times of day become numbers of seconds.
- Anything else becomes a text dataset, which can label bar charts. A single
  word in a column of numbers makes the whole column text: set the header
  rows or the cell range so the column holds only data.
- Blank cells and formula errors (`#DIV/0!`, `#N/A`, ...) count as blank.
  Blank cells at the end of a column are dropped, so columns can have
  different lengths.
- Columns with no data are left out. Repeated names get `_2`, `_3`, ...

## Reloading

With **Link datasets to file** ticked (the default), **Data > Reload** reads
the workbook again, so edits made in the spreadsheet show up in the plot. The
link and the import options are saved in the `.vsz` document.

Veusz reads the values a spreadsheet program saved with the formulas, not the
formulas themselves. A workbook written by a script and never opened and
saved in a spreadsheet program may have no saved values for its formulas;
those cells read as blank.

## From a script

```python
ImportFilePlugin('Lab Excel workbook (.xlsx)', 'results.xlsx',
                 sheet='Kinetics', range='A1:D200',
                 namerow=1, unitsrow=2, commentrow=0,
                 comments='Drop', blanks='NaN', linked=True)
```

## For developers

The importer is `ImportPluginExcel` in `veusz/plugins/labimport.py`. The
table logic, `columnsFromRows()`, works on plain lists of rows and knows
nothing about Excel, so other table importers can reuse it. Dataset names
come from the shared header-row helpers in `veusz/plugins/labheaders.py`. Tests are in
`tests/test_labimport.py`, with the invented workbook
`tests/data/lab_excel_import.xlsx` (made by `tests/data/make_fixtures.py`).
