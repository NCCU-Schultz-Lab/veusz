# Size of the undo history

Each document keeps a list of the most recent operations for **Edit → Undo**.
The number kept is set by **Edit → Preferences → View → Undo history size**.
The default is 50 (it was fixed at 10 before). A change applies to the next
operation made in any open document.

Most operations cost almost nothing to remember: 1000 changes to settings take
about 0.2 MB. Operations which replace data keep a copy of the old data, so
the cost depends on the size of the datasets. Measured by replacing datasets
over and over:

| Dataset size | History of 10 | History of 50 | History of 100 |
| --- | --- | --- | --- |
| 1 000 points | 0.3 MB | 0.6 MB | 1.0 MB |
| 100 000 points | 24 MB | 56 MB | 96 MB |
| 1 000 000 points | 120 MB | 440 MB | 840 MB |

That is about 8 MB for each million points in each remembered data
operation. Lower the setting if you edit or reload very large datasets many
times in a session and memory is short.
