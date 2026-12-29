# Getting figures into papers, reports and slides

Three things help move a finished figure out of Veusz: copying the page
as a picture, export presets for journal column widths and slides, and
exporting many documents in one go.

## Copy page as a picture

**Edit > Copy page as picture** (Ctrl+Alt+C, also on the right-click menu
of the plot) puts the page being shown on the clipboard. Paste it into a
word processor, a presentation or an email.

The page goes on the clipboard in several formats at once, and the program
you paste into takes the one it likes best:

| Format | Kind | Notes |
| --- | --- | --- |
| SVG | vector | Sharp at any zoom. Read by current versions of Word, PowerPoint and LibreOffice. |
| EMF | vector | Windows metafile, read by all versions of Office. Needs the `pyemf3` package (see below). |
| PDF | vector | macOS only. |
| PNG | bitmap | 300 dpi unless changed. For programs which take only bitmaps (chat, email, image editors). |

Settings are under **Edit > Preferences > Figure export**:

- **Put on clipboard**: *Vector and bitmap* (default), *Vector only* or
  *Bitmap only*. If a program pastes the bitmap when you wanted the vector
  picture, choose *Vector only*, or use *Paste Special* in that program
  and pick the SVG or Enhanced Metafile entry.
- **Bitmap resolution**: dots per inch of the PNG.

The background, the transparent-background option and "text as text" for
SVG follow the last settings used in the export dialog. With *SVG text as
text* switched on (choose SVG in **File > Export** to see the option) the
labels are written as text instead of outlines, which then depends on the
fonts installed where the picture is pasted.

### EMF support

EMF needs the `pyemf3` package, which is not on PyPI. Install it into the
Python environment Veusz runs from with

```
pip install git+https://github.com/jeremysanders/pyemf3
```

and restart Veusz. Without it, copying still works with the other formats,
and EMF is greyed out in the export dialog.

## Export presets

A preset sets the **page size**, the **file format** and the **resolution**
together. In **File > Export**, pick one from the **Preset** list at the top
and click **Apply**. The status line at the bottom says what was set.

Presets supplied:

| Preset | Page width | Format | Resolution |
| --- | --- | --- | --- |
| ACS single column | 8.25 cm (3.25 in) | TIFF | 600 dpi |
| ACS double column | 17.78 cm (7 in) | TIFF | 600 dpi |
| RSC single column | 8.3 cm | TIFF | 600 dpi |
| RSC double column | 17.1 cm | TIFF | 600 dpi |
| Slide 16:9 | 33.867 x 19.05 cm (a whole slide) | PNG | 300 dpi |

Things to know:

- Applying a preset **changes the page size of the document** (Formatting
  of the document, *Page width* and *Page height*). It is a normal edit:
  **Edit > Undo** puts the old size back, and nothing is saved until you
  save. Pages which had a size of their own are resized too.
- A preset with no height keeps the shape (aspect ratio) of the page. One
  with a height sets both.
- Font sizes, line widths and margins are absolute in Veusz, so they do
  not shrink with the page. That is what a journal wants (the figure is
  made at its printed size), but a figure designed on a large page will
  need its margins or font sizes looked at after going down to a single
  column.
- Bitmaps come out at the width asked for: a single ACS column at 600 dpi
  is 1949 pixels across, and the TIFF records 600 dpi.
- The widths and resolutions are those in the publishers' author
  guidelines when this was written. Journals differ in detail (ACS, for
  instance, asks for 1200 dpi for pure black-and-white line art and 300
  dpi for colour images), so check the guidelines of the journal before
  submitting and edit the preset if needed.

### Editing the list

**Edit > Preferences > Figure export** (or **Edit presets…** in the export
dialog) shows the presets as a table: name, width, height, format and
resolution. Double-click a cell to change it; **Add** and **Remove** change
the list; **Restore defaults** brings back the supplied presets.

- Sizes are written as `8.25cm`, `83mm`, `3.25in` or `240pt`.
- Leave the width empty for a preset which only sets format and resolution.
- Leave the height empty to keep the shape of the page.
- Format is a file extension: `pdf`, `svg`, `emf`, `eps`, `ps`, `png`,
  `tiff`, `jpg`, `bmp`, `webp`. Leave it empty to keep the format chosen.
- Leave the resolution empty to keep the bitmap resolution chosen.

## Batch export

**File > Batch export…** exports every visible page of a set of saved
documents (`.vsz` and `.vszh5`).

1. **Add files…** or **Add folder…** (every document in that folder).
2. Choose where to write: beside each document, or all into one folder.
3. Choose the format and, for bitmaps, the resolution. Picking a **Preset**
   fills these in; with **Resize pages to the size of the preset** ticked
   each page is exported at the preset's size. The saved documents are
   not changed.
4. **Export**. The list at the bottom shows each file written, anything
   skipped and any document which could not be loaded. One bad document
   does not stop the rest. **Stop** ends the run after the current
   document.

File names follow the export templates in **Preferences > File**: a document
with one page gives `name.png`; one with several pages gives `name_01.png`,
`name_02.png` and so on. For PDF (and PS) the pages of a document can go
into a single file instead. If two documents have the same name and are
written to the same folder, the second gets `_2` added.

Documents with commands Veusz considers unsafe (for instance custom Python
imports) ask before they are loaded, as when opening them normally.

The same can be scripted without the window:

```python
from veusz.document import batchexport, exportpresets

files = batchexport.findDocuments('figures')
results = batchexport.batchExport(
    files, 'tiff', outdir='figures/exported',
    preset=exportpresets.findPreset('RSC single column'), resize=True)
for r in results:
    print(r.filename, r.written, r.error)
```

## Tests

`tests/test_figureexport.py` covers the presets, the clipboard formats,
batch export and the three dialogs:

```
cd tests && PYTHONPATH=.. QT_QPA_PLATFORM=offscreen python test_figureexport.py
```
