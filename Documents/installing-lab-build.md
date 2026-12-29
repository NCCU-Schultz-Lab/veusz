# Installing the lab build

This is a modified build of Veusz. There are no ready-made installers for it
yet, so it is run from a source checkout. The standard Veusz installers from
the Veusz website do not include the lab additions.

## What you need

- Python 3.10 or newer
- A C++ compiler (on Windows, Visual Studio Build Tools with the "Desktop
  development with C++" workload; on macOS, the Xcode command line tools; on
  Linux, `g++` and `make`)
- Qt 6 development headers and `qmake` (on Ubuntu or Debian:
  `sudo apt install qt6-base-dev qmake6`; on Windows or macOS, the Qt online
  installer, or the headers from a Qt installation)

## Steps

```bash
git clone https://github.com/NCCU-Schultz-Lab/veusz
cd veusz
python -m venv venv
# Windows: venv\Scripts\activate     macOS/Linux: source venv/bin/activate
pip install numpy PyQt6 "sip>=6.8,<7" setuptools wheel
pip install openpyxl scipy iminuit       # optional, see below
python setup.py build_ext --inplace
python veusz/veusz_main.py
```

`build_ext --inplace` compiles the C++ helpers next to the Python code, so the
checkout runs as it is. Run it again after pulling changes to files in `src/`.

### If you use `pip install .`

Since Veusz 4.2.1, `pip install .` (and `setup.py build`) also compiles the
translation files and stops with "Could not find lrelease executable" unless
Qt's `lrelease` tool is on the path. Either install it (on Ubuntu,
`qt6-l10n-tools`, which puts it in `/usr/lib/qt6/bin`) or point to it:

```bash
LRELEASE_EXE=/usr/lib/qt6/bin/lrelease pip install .
```

The `build_ext --inplace` route above does not need `lrelease`.

## Optional packages

The lab build starts and works without any of these; the features that need
one say so when you use them, and **Tools → Lab → Run test suite** lists what
is missing.

| Package | Needed for |
| --- | --- |
| `openpyxl` | Excel `.xlsx` import and export |
| `scipy` | 2D data plugins, Voigt fits, parts of the signal tools |
| `iminuit` | The Minuit fitter (otherwise the built-in fitter is used) |
| `pyemf3` | EMF export and vector "Copy page as picture" for Word and PowerPoint on Windows. It is not on PyPI: `pip install git+https://github.com/jeremysanders/pyemf3` |

`pip install ".[lab]"` installs `openpyxl` and `scipy` together.

## Checking the build

Run **Tools → Lab → Run test suite** in Veusz, or from the checkout:

```bash
python tests/labtestrunner.py
```

## Sharing documents with people who use standard Veusz

See `standard-veusz-compatibility.md`.
