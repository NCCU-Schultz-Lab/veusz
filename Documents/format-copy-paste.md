# Copy Format / Paste Format

Copy the look of one widget and apply it to others, without touching
their data.

![Copy and paste format demo](images/format-copy-paste.png)

## Using it

1. Select the widget whose formatting you like (a graph, an xy plot,
   an axis, a colorbar...), in the editing tree or by clicking it on
   the plot.
2. Right-click it and choose **Copy Format** (Ctrl+Shift+C). It is
   also in the Edit menu.
3. Select one or more widgets of the same type, right-click and choose
   **Paste Format** (Ctrl+Shift+V).

Right-clicking on the plot selects the widget under the cursor first,
so you can copy and paste formats directly on the page.

Paste Format is a single step in the undo history (Edit > Undo).

## What is copied

* Everything on the widget's formatting tabs: line, marker, fill,
  font, tick, grid line, border and background settings, and the main
  settings marked as formatting (such as marker size or graph
  margins).
* The formatting of child widgets. Pasting a graph's format onto
  another graph also styles its axes, plotters, labels, keys and so
  on. Children are paired by type and name first, then by type in
  order, so `xy1` in one graph styles the first `xy` in the other even
  if it has another name.
* Links to the stylesheet stay links.

## What is not copied

* Anything on the properties tab: dataset names, expressions,
  functions, axis ranges, log/linear scale, axis labels, label text
  and positions tied to data.
* Whether a widget is hidden.
* Children that have no counterpart in the target are skipped; no
  widgets are added or removed.

The format is stored on the clipboard (`text/x-vnd.veusz-format-1`),
so it can be pasted into another Veusz window.
