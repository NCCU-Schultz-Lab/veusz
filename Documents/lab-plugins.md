# Lab plugins: layout, optional packages and tests

This fork keeps its own plugins apart from the built-in ones, so they are easy
to find in the menus and easy to keep out of anything sent upstream.

## Where lab plugins go

Each group of lab plugins is a module in `veusz/plugins/`, imported in
`veusz/plugins/__init__.py` and appended to the matching registry
(`datasetpluginregistry`, `toolspluginregistry` or `importpluginregistry`).

| Module | What it holds |
| --- | --- |
| `labdeps.py` | Shared helpers: the `LAB_MENU` name and the optional-package helper below |
| `labtools.py` | General dataset plugins (now: *Scale to range*) |
| `labplot.py` | Plotting tools (now: *Offset curves (waterfall)*, see `offset-curves.md`, and *Fill key text from dataset names*, see `plot-building.md`) |
| `labimport.py` | Import plugins (now: *Excel workbook*, see `excel-import.md`) |
| `labheaders.py` | Header rows (names, units, comments) to dataset names, shared by the importers |
| `labcsv.py` | Import plugin *Lab CSV* (see `lab-csv-import.md`) |
| `labjcamp.py` | Import plugin *Lab JCAMP-DX* (see `lab-jcamp-import.md`) |
| `labprism.py` | Import plugin *Lab Prism pzfx* (see `lab-prism-import.md`); reads the XML with the standard library, so the `pzfx` package is not needed |
| `labstats.py` | Statistics tools (now: *Statistics table*, see `violin-pie-stats.md`) |
| `labsignal.py` | Signal-processing dataset plugins: smoothing, derivative, integral, interpolation, FFT and normalization (see `signal-tools.md`) |
| `labpeaks.py` | Baseline, peak finding, peak table and multi-peak fit (see `lab-peaks.md`) |

Dataset and tools plugins put `LAB_MENU` first in their `menu` tuple, so they
appear under **Data → Operations → Lab** or **Tools → Lab**:

```python
from .labdeps import LAB_MENU

class MyPlugin(DatasetPlugin):
    menu = (LAB_MENU, _('My operation'),)
    name = 'Lab my operation'   # unique; used in saved documents
```

Start the `name` of a lab plugin with `Lab` so it cannot clash with a built-in
or upstream plugin. Import plugins have no menu; they are listed in the import
dialog.

## Optional packages

Veusz must start with none of the lab's extra packages installed. A lab plugin
module never imports one at the top of the file. Instead it uses `labdeps`:

```python
from .labdeps import LAB_MENU, describe, require

class ExcelThing(ImportPlugin):
    name = 'Lab Excel thing'
    description = describe(_('Read an Excel workbook'), 'openpyxl')

    def doImport(self, params):
        openpyxl = require('openpyxl', self.name, ImportPluginException)
        ...
```

| Function | Does |
| --- | --- |
| `optional(name)` | Returns the module, or `None` if it is not installed (cached) |
| `available(*names)` | `True` if all are installed |
| `missing(*names)` | List of those not installed |
| `require(name, what=None, exception=ImportError)` | Returns the module, or raises `exception` with "*what* needs package *name*: pip install *pip-name* (then restart Veusz)" |
| `describe(text, *names)` | `text`, plus "(Needs package *name*: pip install …)" for each missing package; use it for plugin descriptions so the menu tooltip and plugin dialog say so up front |
| `missingMessage(name, what=None)` | Just the message |

Packages it knows the pip names for are listed in `KNOWN_PACKAGES`:
`openpyxl` (Excel `.xlsx`), `scipy` (fitting, filters, signal processing) and
`pzfx` (Prism `.pzfx`). Other names are passed to pip as they are.

Raise the plugin's own exception type (`DatasetPluginException`,
`ToolsPluginException` or `ImportPluginException`) so Veusz shows the message
in a dialog box rather than a crash report.

## Tests and fixture files

* Fixture files go in `tests/data/`. They are tiny and invented; never commit
  real lab data. `tests/data/make_fixtures.py` recreates them (the `.xlsx`
  needs openpyxl). Now there are:
  * `lab_header_rows.csv`: three header rows (names, units, comments) then data
  * `lab_three_sheets.xlsx`: sheets *Kinetics* (names and units rows, then
    data), *Notes* and *Empty*
  * `lab_table.pzfx`: one XY table in Prism XML
  * `labcsv_*`: CSV and text tables for `tests/test_labcsv.py`
  * `labjcamp_*.jdx`: JCAMP-DX spectra made by `make_jcamp_fixtures.py`, for `tests/test_labjcamp.py`
  * `labprism_tables.pzfx`: four Prism tables (replicates with row titles and an excluded value, mean/SD/N, +/- errors, a column table) made by `make_prism_fixtures.py`, for `tests/test_labprism.py`
  * `lab_excel_import.xlsx`: sheets *Spectra* (names, units and comment
    rows, blanks, a formula error, text), *Kinetics* (dates, repeated and
    missing names) and *Offset* (a table starting at C3), for the Excel
    importer tests in `tests/test_labimport.py`
* Unit tests are plain `unittest` files, like `tests/test_labplugins.py`.
  Run one with:

  ```
  cd tests
  PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labplugins.py
  ```

  Skip a test that needs an optional package with
  `@unittest.skipUnless(labdeps.available('openpyxl'), 'needs openpyxl')`.
* Rendering tests go in `tests/selftests/` with a comparison file in
  `tests/comparison/`, and run in `tests/runselftest.py` like the rest. Name a
  test `scipy_*.vsz` or `openpyxl_*.vsz` if it needs that package; the self
  test skips it when the package is missing. `lab_scaletorange.vsz` is the
  first one.

`test_labplugins.py` also checks that Veusz loads its plugins and main window
with openpyxl, scipy and pzfx all blocked, so a stray top-level import fails
the tests.

### Running the whole suite

Inside Veusz, **Tools > Lab > Run test suite** runs `runselftest.py` and every
`tests/test_*.py`, each in its own process, and explains the outcome: which
areas passed, which checks failed and what they were checking, which were
skipped because an optional package is missing (with the install command), and
which are skipped on purpose on this platform. **Copy report** puts the same
report on the clipboard as text. It needs `tests/`, so the menu item is only
there when Veusz runs from its source folder (an installed copy has no tests).

Each test file may run for at most 5 minutes (the drawing self-test 15
minutes). One that is still running then is stopped and reported as *timed
out*, and the next file runs. The command line runner below uses the same
limits. They are `TIME_LIMIT` and `SELFTEST_TIME_LIMIT` in
`veusz/plugins/labtestsuite.py`.

The same tests run on GitHub for every push and pull request to
`schultz-lab` (`.github/workflows/lab-tests.yml`).

The same report on the command line (from any folder):

```
python tests/labtestrunner.py
```

A new `tests/test_*.py` is picked up automatically. Its area name comes from
the first line of its docstring ("Tests for X" gives "X") unless
`FEATURE_NAMES` in `veusz/plugins/labtestsuite.py` names it; start each test
method with a one-line docstring, since the report shows it as what was being
checked. If a skip reason names a package listed in `PACKAGES` there (e.g.
`'needs scipy'`), the report groups it under that package.

## Build notes

The lab build is the normal Veusz build (see `installing-lab-build.md`) plus these optional
packages, installed into the same Python environment:

```
pip install openpyxl scipy
```

None are needed to build or start Veusz. A feature whose package is missing
says which package to install when you use it; restart Veusz after installing.
To run the self test as a check both ways, run it once in an environment with
the packages and once without.
