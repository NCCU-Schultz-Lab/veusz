# Editing text in place on the plot

Double-click text on the plot to edit it right there, as in OriginPro,
instead of going through the Properties panel.

Editable text:

- axis labels (including colour bar labels)
- text labels (the `label` widget, which is also how graph titles are made)
- key (legend) titles
- key entries (the `key` setting of xy, function, fit... plots, and each
  entry of a bar chart's `keys` list)

How it works:

- Double-click the text in Select mode. The widget is selected and an editor
  opens over the text, with the current text selected.
- Type the new text. Veusz text markup works as usual, for example
  `x^{2}`, `\alpha_{max}`, `\textbf{bold}` or `\italic{x}`.
- **Enter** or clicking elsewhere applies the change; **Escape** cancels.
- The change is one Undo step (Edit > Undo, Ctrl+Z).

Text that is generated rather than typed (contour level keys, labels taken
from a text dataset, tick labels) is not editable this way.

Implementation: widgets call `PaintHelper.registerEditableText()` when they
draw text that comes from a setting; `PlotWindow.mouseDoubleClickEvent` looks
the point up and shows an `InPlaceTextEdit`, and the edit is applied with
`OperationSettingSet`.
