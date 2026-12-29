# Offsetting curves for waterfall plots

**Tools → Lab → Offset curves (waterfall)** shifts each xy curve in a graph by
a constant step from the one before, to stack a series of spectra or traces
so they can be compared. It can also label each curve at its right-hand end.

![Ten spectra stacked with a Y step of 0.5 and labels](images/offset-curves.png)

## How to use it

1. Plot the curves as xy widgets in one graph, in the order they should be
   stacked (the first stays where it is).
2. Select the graph, or any one of its curves, and choose **Tools → Lab →
   Offset curves (waterfall)**.
3. Set the options and click **Apply**.

| Option | Meaning |
| --- | --- |
| Graph holding the curves | The graph to work on. A page or grid works on every graph inside it, one sequence over all of them |
| Only curves named | Names of the xy widgets to include, with `*` and `?` wildcards; several patterns can be separated by commas. `*` means all |
| Y step between curves | Each curve is moved up by this much more than the one before. A negative value stacks downwards. `Auto` uses the height of the tallest curve, rounded up, so the curves just clear each other |
| X step between curves | The same for a sideways shift, giving a slanted waterfall. Usually 0 |
| Label each curve at its right end | Adds a text label above the right-hand end of each curve, showing the curve's key text, or the name of its Y dataset if it has none |

Hidden curves are skipped. The whole change is one step in **Edit → Undo**.

## What it does to the document

The original data are not changed. For each shifted curve the tool makes a
linked dataset named after the original with `_offset` added (for example
`A03_offset`, defined as `` `A03` + 1.5 ``) and plots that instead. Error bars
are kept. Because these are ordinary linked datasets:

* the offsets are saved in the document and are still there when it is
  reopened;
* they follow the original data if these are reloaded or edited;
* a single offset can be changed by hand in **Data → Edit**.

Labels are ordinary label widgets named `offsetlabel_` plus the curve name,
positioned in axis coordinates. They can be moved or restyled, but are placed
again if the tool is rerun.

Running the tool again replaces the earlier offsets and labels, so the steps
can be tuned by trying values. Steps of 0 (with labels unticked) put every
curve back on its original data and remove the offset datasets.

Fitting or other analysis should use the original datasets, not the `_offset`
ones.
