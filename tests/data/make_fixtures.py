#!/usr/bin/env python3
"""Recreate the small invented fixture files in this folder.

Every value here is made up for testing; none of it is real lab data.
The .csv and .pzfx files are plain text and kept in git as written.
The .xlsx file needs openpyxl to rebuild (pip install openpyxl).

Run from anywhere:
  python tests/data/make_fixtures.py
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))

TIME = [0, 1, 2, 3, 4, 5]
SAMPLE_A = [0.10, 0.35, 0.60, 0.80, 0.95, 1.00]
SAMPLE_B = [0.20, 0.30, 0.45, 0.55, 0.62, 0.65]

def writeCSV():
    """A CSV with three header rows: names, units and comments."""
    lines = [
        'Time,Sample A,Sample B',
        's,a.u.,a.u.',
        'invented data,first run,second run',
    ]
    for row in zip(TIME, SAMPLE_A, SAMPLE_B):
        lines.append('%g,%g,%g' % row)
    with open(os.path.join(HERE, 'lab_header_rows.csv'), 'w',
              newline='\n') as f:
        f.write('\n'.join(lines) + '\n')

def writePZFX():
    """A minimal Prism-style XML file holding one XY table."""
    def col(tag, title, values):
        ds = ''.join('<d>%g</d>' % v for v in values)
        return ('<%s Width="81" Decimals="2" Subcolumns="1">'
                '<Title>%s</Title><Subcolumn>%s</Subcolumn></%s>\n'
                % (tag, title, ds, tag))
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<GraphPadPrismFile PrismXMLVersion="5.00">\n'
        '<Table ID="Table0" XFormat="numbers" TableType="XY" '
        'EVFormat="AsteriskAfterNumber">\n'
        '<Title>Invented kinetics</Title>\n'
        + col('XColumn', 'Time', TIME)
        + col('YColumn', 'Sample A', SAMPLE_A)
        + col('YColumn', 'Sample B', SAMPLE_B)
        + '</Table>\n</GraphPadPrismFile>\n')
    with open(os.path.join(HERE, 'lab_table.pzfx'), 'w',
              newline='\n') as f:
        f.write(text)

def writeXLSX():
    """A workbook with three sheets: data with units, notes, and empty."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Kinetics'
    ws.append(['Time', 'Sample A', 'Sample B'])
    ws.append(['s', 'a.u.', 'a.u.'])
    for row in zip(TIME, SAMPLE_A, SAMPLE_B):
        ws.append(list(row))
    notes = wb.create_sheet('Notes')
    notes.append(['Invented fixture for the lab plugin tests'])
    wb.create_sheet('Empty')
    # fixed metadata so the file is the same each time it is made
    import datetime
    stamp = datetime.datetime(2026, 1, 1)
    wb.properties.creator = 'veusz tests'
    wb.properties.created = wb.properties.modified = stamp
    wb.save(os.path.join(HERE, 'lab_three_sheets.xlsx'))

if __name__ == '__main__':
    writeCSV()
    writePZFX()
    writeXLSX()
