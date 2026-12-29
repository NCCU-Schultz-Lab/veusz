# Lab JCAMP-DX import

The **Lab JCAMP-DX** tab of **Data → Import** reads JCAMP-DX spectra (`.jdx`, `.dx`, `.jcm`), the open text format that IR, Raman, UV-Vis, NMR and mass spectrometer software exports. It lives in `veusz/plugins/labjcamp.py` and needs no extra packages. Choosing a file with one of those extensions opens this tab.

## What it reads

| In the file | What happens |
| --- | --- |
| `##XYDATA=(X++(Y..Y))` | Evenly spaced spectra, plain (AFFN) or compressed (PAC, SQZ, DIF, DUP), with the Y check value at the start of each DIF line removed. X values come from `##FIRSTX`, `##LASTX` and `##NPOINTS`, or from the X at the start of each line if those are missing. |
| `##XYPOINTS`, `##XYDATA=(XY..XY)` | Unevenly spaced x, y pairs. |
| `##PEAK TABLE=(XY..XY)`, `(XYW..XYW)` or `(XYM..XYM)` | Peak positions and heights, and widths or multiplicities (such as S, D, T, Q) if given. |
| `##NTUPLES` with `##PAGE` and `##DATA TABLE` | Each page becomes a spectrum: NMR real and imaginary parts, or one mass spectrum per retention time. |
| Several blocks (`##BLOCKS=`) | Every block holding data is imported; link and structure blocks are skipped. |
| `##XFACTOR`, `##YFACTOR`, NTUPLES `##FACTOR` | Applied, so the datasets hold real values. |
| NMR in Hz with `##.OBSERVE FREQUENCY` | Converted to ppm (option). |

Each spectrum makes two datasets, `<name>_x` and `<name>_y`, plus `<name>_w` for peak widths or a text dataset `<name>_m` for peak multiplicities. `<name>` is the block's `##TITLE`; when a block holds more than one spectrum, a part such as `_real`, `_imag` or `_peaks` is added. With units in names (the default) they look like `Ethanol IR_x (1/CM)` and `Ethanol IR_y (ABSORBANCE)`.

Not read: peak assignments (`##PEAK ASSIGNMENTS`), chemical structure blocks, and 2D NMR.

## Options

| Option | Default | Use it when |
| --- | --- | --- |
| Dataset name | blank | You want short names instead of the block title. With several blocks, `_1`, `_2`, ... are added. |
| Put units in dataset names | on | Turn off for plain names. |
| NMR shifts in ppm | on | Turn off to keep Hz. |
| Import peak tables | on | Turn off to import only the spectra. |

The dialog's prefix, suffix, link and tag options work as for any import, and linked imports reload with **Data → Reload**.

## From a script

```python
ImportFilePlugin('Lab JCAMP-DX', 'sample.jdx', linked=True, name='ir')
```

## Tests

```
cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_labjcamp.py
```

The fixtures are the invented `tests/data/labjcamp_*.jdx` files, made by `tests/data/make_jcamp_fixtures.py`; its small compressor is also used by the tests to check that compressed data decode back to the same numbers.
