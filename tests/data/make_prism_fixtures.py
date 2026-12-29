#!/usr/bin/env python3
"""Make the invented Prism XML fixture file labprism_tables.pzfx.

Every value here is made up for testing; none of it is real lab data.
The layout follows Prism's XML format (namespace, TableSequence, Table
and HugeTable elements with Title, RowTitlesColumn, XColumn and
YColumn holding Subcolumn and d elements).

Run from anywhere:
  python tests/data/make_prism_fixtures.py
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))

def d(v):
    """A cell: a number, None for blank, or (value, 'excluded')."""
    if v is None:
        return '<d/>'
    if isinstance(v, tuple):
        return '<d Excluded="1">%s</d>' % v[0]
    return '<d>%s</d>' % v

def column(tag, title, subcols):
    out = ['<%s Width="89" Decimals="3" Subcolumns="%i">' % (
        tag, len(subcols))]
    if title is not None:
        out.append('<Title>%s</Title>' % title)
    for sc in subcols:
        out.append('<Subcolumn>%s</Subcolumn>' % ''.join(d(v) for v in sc))
    out.append('</%s>' % tag)
    return '\n'.join(out)

def table(elem, tid, title, attrs, cols):
    a = ' '.join('%s="%s"' % kv for kv in attrs)
    return '<%s ID="%s" %s>\n<Title>%s</Title>\n%s\n</%s>' % (
        elem, tid, a, title, '\n'.join(cols), elem)

def main():
    tables = []

    # XY table, 3 replicates, row titles, a blank and an excluded value
    tables.append(table('Table', 'Table0', 'Binding', [
        ('XFormat', 'numbers'), ('YFormat', 'replicates'),
        ('Replicates', '3'), ('TableType', 'XY'),
        ('EVFormat', 'AsteriskAfterNumber')], [
        column('RowTitlesColumn', None, [['r1', 'r2', 'r3', 'r4']]),
        column('XColumn', 'Conc (nM)', [[1, 10, 100, 1000]]),
        column('YColumn', 'Signal', [
            [1.0, 2.0, 5.0, 9.0],
            [2.0, 3.0, 6.0, 9.5],
            [3.0, None, (70.0, 'excluded'), 10.0]]),
        column('YColumn', 'Control', [
            [0.5, 0.5, 0.5, 0.5],
            [0.7, 0.7, 0.7, 0.7],
            [0.6, 0.6, 0.6, 0.6]]),
    ]))

    # Y entered as mean, SD and N; text title with formatting tags
    tables.append(table('Table', 'Table1', 'Summary', [
        ('XFormat', 'numbers'), ('YFormat', 'SDN'),
        ('TableType', 'XY')], [
        column('XColumn', 'Time', [[0, 1, 2]]),
        '<YColumn Width="89" Decimals="3" Subcolumns="3">'
        '<Title><Font Size="10">Growth</Font></Title>'
        '<Subcolumn><d>1</d><d>2</d><d>4</d></Subcolumn>'
        '<Subcolumn><d>0.1</d><d>0.2</d><d>0.4</d></Subcolumn>'
        '<Subcolumn><d>3</d><d>3</d><d>3</d></Subcolumn></YColumn>',
    ]))

    # mean with + and - errors
    tables.append(table('Table', 'Table2', 'Asymmetric', [
        ('XFormat', 'numbers'), ('YFormat', 'low-high'),
        ('TableType', 'XY')], [
        column('XColumn', 'x', [[1, 2]]),
        column('YColumn', 'y', [[10, 20], [1, 2], [3, 4]]),
    ]))

    # column table (one-way): every value kept; HugeTable element
    tables.append(table('HugeTable', 'Table3', 'Groups', [
        ('XFormat', 'none'), ('YFormat', 'replicates'),
        ('TableType', 'OneWay')], [
        column('YColumn', 'WT', [[5.1, 4.9, 5.3]]),
        column('YColumn', 'KO', [[3.2, 3.0, None]]),
    ]))

    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<GraphPadPrismFile xmlns="http://graphpad.com/prism/Prism.htm" '
        'PrismXMLVersion="5.00">\n'
        '<Created><OriginalVersion CreatedByProgram="Invented" '
        'CreatedByVersion="0"/></Created>\n'
        '<InfoSequence><Ref ID="Info0" Selected="1"/></InfoSequence>\n'
        '<Info ID="Info0"><Title>Project info 1</Title>'
        '<Notes>invented</Notes></Info>\n'
        '<TableSequence>%s</TableSequence>\n%s\n'
        '</GraphPadPrismFile>\n') % (
            ''.join('<Ref ID="Table%i"/>' % i for i in range(len(tables))),
            '\n'.join(tables))
    with open(os.path.join(HERE, 'labprism_tables.pzfx'), 'w',
              newline='\n') as f:
        f.write(text)

if __name__ == '__main__':
    main()
