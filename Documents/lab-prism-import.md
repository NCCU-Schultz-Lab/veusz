# Lab Prism import

The **Lab Prism** tab of **Data → Import** reads the data tables of GraphPad Prism XML files (`.pzfx`). It lives in `veusz/plugins/labprism.py` and reads the XML with Python's standard library, so no extra package is needed. Choosing a `.pzfx` file opens this tab.

The newer `.prism` format is not read; where your Prism version offers it, save a copy as `.pzfx` first.

## What it reads

| In the table | What happens |
| --- | --- |
| X column | A numeric dataset named by its title (a text dataset if it holds text). An X error subcolumn becomes its error bars. |
| Row titles | A text dataset, usable as bar or point labels. |
| Y columns with replicates | By default the mean of each row with the SD as error bars. Options: mean with SEM, or one dataset per replicate (`Signal_1`, `Signal_2`, ...). Blank cells are left out of the mean. |
| Y entered as mean with SD, SEM or %CV (with or without N) | The mean with matching symmetric error bars (N is not imported). |
| Y entered as mean with + and - errors, or with upper and lower limits | The mean with asymmetric error bars. |
| Column tables (one-way data) | Every value of each column is kept, one dataset per column. |
| Excluded values | Become NaN (left out of means), unless *Keep excluded values* is on. |

Dataset names are the column titles. When more than one table is imported, each name starts with the table title and a slash, such as `Binding/Signal`, as the Excel import does with sheet names. Repeated names get `_2`, `_3`, ...

## Options

| Option | Default | Use it when |
| --- | --- | --- |
| Table title | blank (all tables) | You want one table only: type its title as Prism shows it. Names then have no table prefix. |
| Replicates | mean and SD | Choose *mean and SEM*, or *each replicate* to plot or fit the individual values. |
| Keep excluded values | off | You want the values Prism marks as excluded. |

The dialog's prefix, suffix, link and tag options work as for any import, and linked imports reload with **Data → Reload**.

## From a script

```python
ImportFilePlugin('Lab Prism pzfx', 'assay.pzfx', table='Binding',
                 replicates='mean and SEM', linked=True)
```

## Tests

```
cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labprism.py
```

The fixtures are the invented `tests/data/labprism_tables.pzfx` (made by `tests/data/make_prism_fixtures.py`) and `tests/data/lab_table.pzfx`.
