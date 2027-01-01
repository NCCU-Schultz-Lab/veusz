# Faster plot building

These additions cut the clicks needed for the everyday figure: several columns plotted against one X, with a key, and perhaps a second Y axis on the right. Everything they make is an ordinary Veusz widget, so the documents open in standard Veusz too.

## Plot the selected datasets

Select datasets in the **Data** panel, then use the **Plot** button above the list, or **Plot** on the right-click menu:

| Entry | What it does |
| --- | --- |
| Plot in selected graph | Adds the curves to the graph selected in the widget tree (or the graph holding the selected widget) |
| Plot in new graph on this page | Adds a new graph to the page of the selected widget (inside its grid, if it is in one), or to the page shown |
| Plot on new page | Adds a new page with a new graph |

- With two or more datasets, the **first selected** dataset is X and each of the others becomes one xy curve. Select X first: click it, then Ctrl+click the Y datasets in the order wanted. (A Shift+click range is taken in the order the list shows.)
- With one dataset, it is plotted against the X the graph's curves already use, or against row number if there is none.
- Each curve's key text is its dataset name (see below), and a key is added when the graph ends up with two or more curves and has no key yet.
- Text and 2D datasets in the selection are left out, with a note in the status bar.
- The whole plot is one step on **Edit → Undo**.

The import dialog has an **Import and plot** box under its general options. When it is ticked, the datasets just imported are plotted in the same way (first column as X): in the selected graph if it has no curves yet, otherwise on a new page. It works with every import tab, and is remembered between sessions.

## Key text from dataset names

Curves made by **Plot** get their key text at once. For curves made another way, **Tools → Lab → Fill key text from dataset names** sets the key text of every curve, fit and bar chart in the chosen graph (or page) that has none to the name of its Y dataset:

- units in brackets at the end are kept (`Abs (a.u.)` stays `Abs (a.u.)`);
- a trailing error suffix is left out (`A_err`, `A sd`, `A_stderr` give `A`);
- a fit gets `A fit`; a bar chart gets one entry per dataset;
- characters that mean something in Veusz text (`_ ^ { } [ ] \`) are escaped, so `T_1` shows as typed rather than as a subscript;
- key text already typed is never changed. It is one undo step.

An empty key text still means "leave this curve out of the key", as in standard Veusz.

## A second axis in one step

- **Insert → Axis → Second Y axis (right)** adds a vertical axis called `y2` at the right of the graph; **Second X axis (top)** adds a horizontal `x2` along the top. If the graph's margin on that side is narrower than on the other, it is widened to match so the tick labels fit on the page.
- **Move to second Y axis**, on the right-click menu of the widget tree and of the plot, plots the selected curves, fits, functions or bar charts against `y2`, making the axis first if the graph has none. When everything selected is already on `y2`, the entry reads **Move to first Y axis** and moves them back. Each is one undo step.

## Keys and menus in the widget tree and the plot

| Key or entry | What it does |
| --- | --- |
| Delete | Deletes the selected widgets |
| F2 | Renames the selected widget |
| Ctrl+D, Edit → Duplicate | Puts a copy of the selected widgets just after them (the clipboard is not used) |
| Move up, Move down | Move every selected widget, not only the first |
| Add (tree right-click menu) | Lists the widgets that can be added under the selected one |

Delete, F2 and Ctrl+D act only when the widget tree or the plot has the keyboard focus, so they never take keys typed in a text box, the Data panel or the on-plot text editor.

Right-clicking a widget on the plot selects it, and the menu then starts with Cut, Copy, Paste, Duplicate, Delete, Hide and Move to second Y axis for it.
