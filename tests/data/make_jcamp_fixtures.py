#!/usr/bin/env python3
"""Make the invented JCAMP-DX fixture files (labjcamp_*.jdx).

Every value here is made up for testing; none of it is real lab data.
The spectra are smooth invented curves, written in the plain (AFFN)
form and in the compressed forms (SQZ, DIF and DUP) by the small
encoder below, which tests/test_labjcamp.py also uses.

Run from anywhere:
  python tests/data/make_jcamp_fixtures.py
"""

import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

SQZPOS = '@ABCDEFGHI'
SQZNEG = '@abcdefghi'
DIFPOS = '%JKLMNOPQR'
DIFNEG = '%jklmnopqr'
DUPCH = 'STUVWXYZs'

def _sqz(v):
    s = str(abs(v))
    return (SQZPOS if v >= 0 else SQZNEG)[int(s[0])] + s[1:]

def _dif(v):
    s = str(abs(v))
    return (DIFPOS if v >= 0 else DIFNEG)[int(s[0])] + s[1:]

def _dup(n):
    s = str(n)
    return DUPCH[int(s[0])-1] + s[1:]

def encodeDIFDUP(xs, ys, perline=10):
    """Lines of (X++(Y..Y)) data in DIFDUP form for integer xs, ys.

    Each line holds up to perline Y values; the next line starts with
    the last Y of the line before as a check value."""
    lines = []
    i = 0
    n = len(ys)
    while i < n:
        chunk = ys[i:i+perline]
        toks = [_sqz(chunk[0])]
        diffs = [b - a for a, b in zip(chunk[:-1], chunk[1:])]
        j = 0
        while j < len(diffs):
            k = j
            while k + 1 < len(diffs) and diffs[k+1] == diffs[j]:
                k += 1
            toks.append(_dif(diffs[j]))
            if k > j:
                toks.append(_dup(k - j + 1))
            j = k + 1
        lines.append('%i%s' % (xs[i], ''.join(toks)))
        # the next line repeats this line's last value (Y check)
        i += perline - 1 if i + perline < n else perline
    # final check line, as written by most software
    return lines

def encodeSQZ(xs, ys, perline=10):
    """Lines in SQZ form (no differences)."""
    lines = []
    for i in range(0, len(ys), perline):
        lines.append('%i%s' % (
            xs[i], ''.join(_sqz(v) for v in ys[i:i+perline])))
    return lines

def encodeAFFN(xs, ys, perline=8):
    lines = []
    for i in range(0, len(ys), perline):
        lines.append('%i %s' % (
            xs[i], ' '.join('%i' % v for v in ys[i:i+perline])))
    return lines

def irSpectrum():
    """Invented IR-like spectrum: wavenumber and absorbance."""
    xs = list(range(4000, 3880, -2))     # 60 points, cm-1, step -2
    ys = []
    for x in xs:
        a = 0.05 + 0.8*math.exp(-((x-3950)/12.)**2) + \
            0.3*math.exp(-((x-3905)/6.)**2)
        ys.append(int(round(a*10000)))  # YFACTOR 0.0001
    # a flat stretch so that DUP is used
    for i in range(20, 26):
        ys[i] = ys[20]
    return xs, ys

def header(title, extra=()):
    return ['##TITLE=%s' % title, '##JCAMP-DX=4.24 $$ invented test file'] \
        + list(extra)

def irHeader(xs, n, form):
    return [
        '##DATA TYPE=INFRARED SPECTRUM',
        '##XUNITS=1/CM',
        '##YUNITS=ABSORBANCE',
        '##XFACTOR=1.0',
        '##YFACTOR=0.0001',
        '##FIRSTX=%i' % xs[0],
        '##LASTX=%i' % xs[-1],
        '##DELTAX=-2',
        '##NPOINTS=%i' % n,
        '##XYDATA=(X++(Y..Y)) $$ %s' % form,
    ]

def write(name, lines):
    with open(os.path.join(HERE, name), 'w', newline='\r\n') as f:
        f.write('\n'.join(lines) + '\n')

def main():
    xs, ys = irSpectrum()
    n = len(ys)

    write('labjcamp_ir_affn.jdx',
          header('Invented IR AFFN') + irHeader(xs, n, 'AFFN') +
          encodeAFFN(xs, ys) + ['##END='])
    write('labjcamp_ir_difdup.jdx',
          header('Invented IR DIFDUP') + irHeader(xs, n, 'DIFDUP') +
          encodeDIFDUP(xs, ys) + ['##END='])

    # link block holding a compressed spectrum and a peak table
    peaks = [(3950.0, 0.85, 20.0), (3905.0, 0.35, 10.0)]
    write('labjcamp_multiblock.jdx', [
        '##TITLE=Invented sample',
        '##JCAMP-DX=5.01 $$ invented test file',
        '##DATA TYPE=LINK',
        '##BLOCKS=2',
    ] + header('Invented sample IR', ['##BLOCK_ID=1']) +
        irHeader(xs, n, 'SQZ') + encodeSQZ(xs, ys) + ['##END='] +
        header('Invented sample peaks', [
            '##BLOCK_ID=2',
            '##DATA TYPE=INFRARED PEAK TABLE',
            '##XUNITS=1/CM',
            '##YUNITS=ABSORBANCE',
            '##NPOINTS=2',
            '##PEAK TABLE=(XYW..XYW)',
        ]) + ['%.1f, %.2f, %.1f' % p for p in peaks] +
        ['##END=', '##END='])

    # NMR NTUPLES: real and imaginary pages in Hz
    npts = 32
    freq = 100.0     # MHz, so 1 Hz = 0.01 ppm
    hz = [1000. - 10.*i for i in range(npts)]
    real = [int(round(1000*math.exp(-((h-850)/20.)**2))) for h in hz]
    imag = [int(round(300*math.sin(i/3.))) for i in range(npts)]
    hzint = [int(h) for h in hz]
    write('labjcamp_nmr_ntuples.jdx', header('Invented NMR', [
        '##DATA TYPE=NMR SPECTRUM',
        '##DATA CLASS=NTUPLES',
        '##.OBSERVE FREQUENCY=%g' % freq,
        '##.OBSERVE NUCLEUS=^1H',
        '##NTUPLES=NMR SPECTRUM',
        '##VAR_NAME=FREQUENCY, SPECTRUM/REAL, SPECTRUM/IMAG, PAGE NUMBER',
        '##SYMBOL=X, R, I, N',
        '##VAR_TYPE=INDEPENDENT, DEPENDENT, DEPENDENT, PAGE',
        '##VAR_FORM=AFFN, ASDF, ASDF, AFFN',
        '##VAR_DIM=%i, %i, %i, 2' % (npts, npts, npts),
        '##UNITS=HZ, ARBITRARY UNITS, ARBITRARY UNITS,',
        '##FIRST=%g, , , 1' % hz[0],
        '##LAST=%g, , , 2' % hz[-1],
        '##FACTOR=1, 0.5, 0.5, 1',
        '##PAGE=N=1',
        '##DATA TABLE=(X++(R..R)), XYDATA $$ real',
    ]) + encodeDIFDUP(hzint, real, perline=8) + [
        '##PAGE=N=2',
        '##DATA TABLE=(X++(I..I)), XYDATA $$ imaginary',
    ] + encodeDIFDUP(hzint, imag, perline=8) + [
        '##END NTUPLES=NMR SPECTRUM',
        '##END=',
    ])

if __name__ == '__main__':
    main()
