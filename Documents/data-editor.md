# Data editor and Data panel

These additions make it quicker to get numbers into Veusz by hand or from a spreadsheet, and to keep the list of datasets tidy.

## Pasting a table

Copy a block of cells in a spreadsheet, click the cell of the data editor (**Data → Editor**) where the top-left value should go, and press **Ctrl+V** (or right-click → **Paste**).

- Cells are split on tabs and rows on line ends, as spreadsheets copy them. Text with commas or semicolons and no tabs works too.
- The values go into the columns shown from the current one rightwards, across datasets when several are selected, and the datasets grow if the paste runs past their end. Rows added this way have no value in the other columns.
- A first row of text over numeric columns is taken as a header and not pasted.
- An empty cell gives no value (NaN, or empty text). A cell that is not a number in a numeric column stops the paste and says which one.
- If the table is wider than the columns shown, the editor asks whether to make new datasets for the extra columns, named from the header row (or `pasted`, `pasted_2`, ...).
- The whole paste is one step on **Edit → Undo**.

**Data → Paste as new datasets** (also on the Data panel's right-click menu) makes new datasets from a table on the clipboard without opening the import dialog. It reads the text as **Lab CSV** import reads a file: header rows with names and units, decimal commas, dates, text columns and error columns headed `+-` are understood. Names never replace existing datasets (`Abs` becomes `Abs_2`).

## Working with cells and rows

| Key or entry | What it does |
| --- | --- |
| Ctrl+C, Copy | Copies the selected cells as tab-separated text |
| Delete, Clear cells | Removes the values of the selected cells (NaN, or empty text) |
| Delete rows, Insert rows | Act on every selected row (Insert adds as many rows as are selected, above the first) |
| Sort rows by this column | Sorts the rows of all shown datasets that have the same length as this column's dataset, by this column, ascending or descending. Missing values go last; text sorts ignoring case |
| Fill selection | Fills the selected cells with one value, or with a start and a step such as `0; 0.5`, going down each column |
| Go to row (Ctrl+G) | Jumps to a row number |
| New column from formula | Opens **Data → Create** with an expression using this column's dataset, ready to edit |

**New** asks for the name of the new dataset, with a default without spaces (`new_dataset`).

Each of these is one undo step. The keys act while the table has the keyboard focus, not while a cell is being typed in.

## Data panel

- The search box ignores case (`abs` finds `Absorbance`).
- The **Delete** key deletes the selected datasets. If a widget or another dataset uses one of them, Veusz says which and asks first; the data editor's Delete button does the same.
- **Used by** selects the widgets that use the dataset in the widget tree and lists, in the status bar, the widgets and datasets (expressions, filters, plugin outputs) that use it.
- **Select unused datasets** selects every dataset nothing uses, such as the extra outputs of a fit, ready to delete.
- **Rename…** renames a dataset, and widgets whose data setting named it follow the new name, in one undo step. Expressions that use the old name are not changed.
