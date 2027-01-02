# Lab CSV import

The **Lab CSV** tab of **Data → Import** reads CSV and other delimited text
tables without settings in most cases. It lives in `veusz/plugins/labcsv.py`;
the header-row logic it shares with other lab importers is in
`veusz/plugins/labheaders.py`. It needs no extra packages.

Choosing a `.csv` or `.tsv` file in the import dialog opens this tab. The
built-in **CSV** tab is still there and unchanged.

## What it handles

| In the file | What happens |
| --- | --- |
| Encoding | UTF-8 with or without a byte order mark, UTF-16 and UTF-32 with a byte order mark, UTF-16 without one, otherwise Windows-1252 (so `µ` and `°` from older software come through). Choosing an encoding other than UTF-8 under *Character encoding* uses that encoding instead. |
| Delimiter | Tab, semicolon, comma, pipe or runs of spaces, guessed from the data lines. Quoted cells may contain the delimiter. |
| Decimal comma | `1,5;2,5` reads as 1.5 and 2.5. Grouped thousands (`1.234,5` or `1,234.5`) also work. |
| Preamble | Lines above the table (instrument settings, `Key: value` lines, notes) are skipped. |
| Header rows | Up to three rows directly above the data, read by default as long name, units and comments. Units go into the dataset name, such as `Absorbance (a.u.)`. A header line starting with `#` works too. A header row of numbers (such as temperatures over spectra columns) is recognised. |
| Column types | Numbers become numeric datasets, ISO dates (and the local date format) become date datasets, anything else becomes a text dataset (usable as bar or point labels). |
| Missing values | Blank cells, `NaN`, `NA`, `N/A`, `#N/A`, `--`, `-`, `null` and spreadsheet error values become NaN. A few stray text cells in a numeric column also become NaN, and the import summary counts them as unreadable cells. A row with such a cell does not end the data: the rows above it are still data, not header rows. |
| Error bars | A column headed `+-` (or `±`) holds symmetric errors for the column before it; `+` and `-` columns hold asymmetric errors, as in the built-in CSV import. With *Error column suffixes* set to, say, `SD, _err`, a column named `Intensity SD` becomes the error bars of `Intensity`. |
| Odd rows | Short rows are padded with NaN, blank lines inside the data are skipped, a trailing delimiter does not make an empty dataset, text lines after the data (footers) are ignored, repeated column names get `_2`, `_3`, ... |

The preview lists the datasets it will make, then how it read the file: the
encoding, delimiter, decimal separator, how many preamble lines it skipped,
which rows it took as header rows and with what role, and where the data
start.

## Options

| Option | Default | Use it when |
| --- | --- | --- |
| Delimiter | auto | The guess is wrong. Pick one, or type a single character. |
| Decimal separator | auto | A file with a semicolon or tab delimiter has numbers like `1,234` that are thousands, not decimals. |
| Skip lines at top | 0 | Always ignore this many lines first (before any guessing). |
| Header rows | auto | The guess takes the wrong rows. A number means: after the skipped lines, this many non-blank rows are header rows and every non-blank row after them is data. |
| Header row roles | `names, units, comments` | The rows come in a different order, or some should be ignored, such as `names, ignore, units`. Roles: `names`, `units`, `comments`, `ignore`. Header rows beyond the list are ignored. |
| Put units in dataset names | on | Turn off for plain names. |
| Put comments in dataset names | off | Turn on to tell apart columns with the same name, such as two `Absorbance` columns with comments `run 1` and `run 2`. |
| Error column suffixes | empty | Error columns are named after their data column, such as `Intensity SD` or `y_err`. Comma separated. |
| Read date columns as dates | on | Turn off to keep dates as text. |
| Date format | empty | Dates are not ISO (`2026-03-01 12:00`, with or without a `Z` or `+02:00` time zone). Give the layout with the CSV tab's codes, such as `DD/MM/YYYY\| \|hh:mm`. |
| Import text columns | on | Turn off to read every column as numbers (text cells become NaN). |

The options are remembered for the next time the dialog opens; **Reset** restores the defaults. The general options of the dialog (prefix, suffix, link to file, tags) work
as for any import. Linked imports reload with **Data → Reload**.

## From a script

```python
ImportFilePlugin('Lab CSV', 'spectrum.csv', linked=True)
ImportFilePlugin('Lab CSV', 'run.txt', delimiter='tab', header_rows='2',
                 header_roles='names, units', error_suffixes='SD')
```

Every option above is a keyword: `delimiter`, `decimal`, `skip_lines`,
`header_rows` (`'auto'` or a number as text), `header_roles`, `units_in_name`,
`comments_in_name`, `error_suffixes`, `detect_dates` and `import_text`.

## Shared header helper

`labheaders.datasetNames(rows, roles, ncols, unitsinname=True,
commentsinname=False, fallback=None)` turns header rows (lists of cells of
any type; `None` or whitespace is blank) into one unique dataset name per
column. `fallback(i)` gives the name of a column with no name (default
`col1`, `col2`, ...). `parseRoles('names, units')` reads a role list.

## Tests

```
cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labcsv.py
```

The fixtures are the invented `tests/data/labcsv_*` files.
