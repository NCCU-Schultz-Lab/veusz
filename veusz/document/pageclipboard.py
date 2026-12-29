#    Copyright (C) 2026 Schultz Lab, NCCU
#
#    This file is part of Veusz.
#
#    Veusz is free software: you can redistribute it and/or modify it
#    under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 2 of the License, or
#    (at your option) any later version.
#
#    Veusz is distributed in the hope that it will be useful, but
#    WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
#    General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with Veusz. If not, see <https://www.gnu.org/licenses/>.
#
##############################################################################

"""Copy a page to the clipboard as a picture.

The page is put on the clipboard in several formats at once, so the
program pasted into can take the best one it understands:

* vector: SVG, Enhanced Metafile (if the EMF exporter is available) and,
  on macOS, PDF. A paste of one of these stays sharp at any zoom;
* bitmap: a PNG at a high resolution.

On Windows the formats are written with the native clipboard functions,
as a metafile has to be given to the clipboard as a metafile handle
(CF_ENHMETAFILE), which Qt cannot do. Elsewhere Qt's QMimeData is used.
"""

import os
import os.path
import sys
import tempfile

from .. import qtall as qt
from .. import setting
from . import export

def _(text, disambiguation=None, context='PageClipboard'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# what to put on the clipboard: setting value -> description
copy_modes = (
    ('both', _('Vector and bitmap')),
    ('vector', _('Vector only (SVG, EMF)')),
    ('bitmap', _('Bitmap only (PNG)')),
)

# names for formats in messages
format_names = {
    'svg': 'SVG', 'emf': 'EMF', 'pdf': 'PDF', 'png': 'PNG',
}

def formatsForMode(mode, platform=None):
    """List of file extensions to render for the copy mode."""
    if platform is None:
        platform = sys.platform
    exts = []
    if mode in ('both', 'vector'):
        exts.append('svg')
        if export.hasemf:
            exts.append('emf')
        if platform == 'darwin':
            exts.append('pdf')
    if mode in ('both', 'bitmap'):
        exts.append('png')
    return exts

def renderPage(doc, pagenumber, exts, dpi=None):
    """Render the page in each of the formats given.

    Returns a dict mapping extension to the bytes of the file.
    The other options follow the settings of the export dialog."""

    setdb = setting.settingdb
    if dpi is None:
        dpi = setdb.get('copy_picture_DPI', 300)
    exporter = export.AsyncExport(
        doc,
        bitmapdpi=dpi,
        pdfdpi=setdb['export_DPI_PDF2'],
        antialias=setdb['export_antialias'],
        color=setdb['export_color'],
        quality=setdb['export_quality'],
        backcolor=setdb['export_background'],
        svgtextastext=setdb['export_SVG_text_as_text'],
        svgdpi=setdb['export_DPI_SVG'],
        transparent=setdb.get('export_transparent', False),
    )

    out = {}
    with tempfile.TemporaryDirectory(prefix='veusz-copy') as tmpdir:
        for ext in exts:
            exporter.add(os.path.join(tmpdir, 'page.'+ext), [pagenumber])
        # the files are written in other threads: keep the window
        # drawing (but ignore clicks and keys) while they are
        app = qt.QCoreApplication.instance()
        while app is not None and not exporter.haveDone():
            app.processEvents(
                qt.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 50)
        exporter.finish()
        for ext in exts:
            with open(os.path.join(tmpdir, 'page.'+ext), 'rb') as f:
                out[ext] = f.read()
    return out

def pngToOpaqueImage(pngdata):
    """Convert PNG data to a QImage on a white background."""
    image = qt.QImage.fromData(pngdata, 'PNG')
    opaque = qt.QImage(image.size(), qt.QImage.Format.Format_RGB32)
    opaque.setDotsPerMeterX(image.dotsPerMeterX())
    opaque.setDotsPerMeterY(image.dotsPerMeterY())
    opaque.fill(qt.QColor('white'))
    painter = qt.QPainter(opaque)
    painter.drawImage(0, 0, image)
    painter.end()
    return opaque

def imageToDIB(image):
    """Convert a QImage to a device independent bitmap (CF_DIB)."""
    ba = qt.QByteArray()
    buf = qt.QBuffer(ba)
    buf.open(qt.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, 'BMP')
    buf.close()
    # a DIB is a .bmp file without its 14 byte file header
    return bytes(ba)[14:]

def makeMimeData(rendered):
    """Make a QMimeData from a dict of rendered formats."""
    data = qt.QMimeData()
    mimes = (
        ('svg', 'image/svg+xml'),
        ('emf', 'image/x-emf'),
        ('pdf', 'application/pdf'),
        ('png', 'image/png'),
    )
    for ext, mime in mimes:
        if ext in rendered:
            data.setData(mime, qt.QByteArray(rendered[ext]))
    if 'png' in rendered:
        # for programs which want a plain bitmap
        data.setImageData(pngToOpaqueImage(rendered['png']))
    return data

def windowsClipboardItems(rendered):
    """List the items to place on the Windows clipboard, best first.

    Each is (format, data), where format is 'emf' for a metafile, a
    number for a standard clipboard format or the name of a registered
    format."""

    CF_DIB = 8
    items = []
    if 'svg' in rendered:
        items.append(('image/svg+xml', rendered['svg']))
    if 'emf' in rendered:
        items.append(('emf', rendered['emf']))
    if 'png' in rendered:
        items.append(('PNG', rendered['png']))
        items.append(('image/png', rendered['png']))
        items.append(
            (CF_DIB, imageToDIB(pngToOpaqueImage(rendered['png']))))
    return items

def setWindowsClipboard(items, hwnd=None):
    """Replace the contents of the Windows clipboard with items.

    items is as returned by windowsClipboardItems.
    Raises OSError if the clipboard cannot be written."""

    import ctypes
    import time
    from ctypes import wintypes

    CF_ENHMETAFILE = 14
    GMEM_MOVEABLE = 0x0002

    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)

    # handles are pointer sized, so give every prototype
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL
    gdi32.SetEnhMetaFileBits.argtypes = [wintypes.UINT, ctypes.c_char_p]
    gdi32.SetEnhMetaFileBits.restype = wintypes.HANDLE
    gdi32.DeleteEnhMetaFile.argtypes = [wintypes.HANDLE]
    gdi32.DeleteEnhMetaFile.restype = wintypes.BOOL

    def winError(what):
        return OSError('%s failed (error %i)' % (what, ctypes.get_last_error()))

    # another program may hold the clipboard for a moment
    for attempt in range(10):
        if user32.OpenClipboard(hwnd):
            break
        time.sleep(0.05)
    else:
        raise winError('OpenClipboard')

    placed = 0
    try:
        if not user32.EmptyClipboard():
            raise winError('EmptyClipboard')

        for fmt, data in items:
            if fmt == 'emf':
                handle = gdi32.SetEnhMetaFileBits(len(data), data)
                if not handle:
                    continue
                if user32.SetClipboardData(CF_ENHMETAFILE, handle):
                    placed += 1
                else:
                    gdi32.DeleteEnhMetaFile(handle)
                continue

            if isinstance(fmt, str):
                fmt = user32.RegisterClipboardFormatW(fmt)
                if not fmt:
                    continue

            hglobal = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not hglobal:
                continue
            ptr = kernel32.GlobalLock(hglobal)
            if not ptr:
                kernel32.GlobalFree(hglobal)
                continue
            ctypes.memmove(ptr, data, len(data))
            kernel32.GlobalUnlock(hglobal)
            # the clipboard owns the memory once it is set
            if user32.SetClipboardData(fmt, hglobal):
                placed += 1
            else:
                kernel32.GlobalFree(hglobal)
    finally:
        user32.CloseClipboard()

    if placed == 0:
        raise OSError('No formats could be placed on the clipboard')

def copyPageToClipboard(doc, pagenumber, mode=None, dpi=None, hwnd=None):
    """Copy a page of the document to the clipboard as a picture.

    mode: 'both', 'vector' or 'bitmap' (default from the settings)
    dpi: resolution of the bitmap (default from the settings)
    hwnd: window handle owning the clipboard (Windows only)

    Returns the list of names of the formats copied."""

    if mode is None:
        mode = setting.settingdb.get('copy_picture_formats', 'both')
    if mode not in ('both', 'vector', 'bitmap'):
        mode = 'both'

    exts = formatsForMode(mode)
    rendered = renderPage(doc, pagenumber, exts, dpi=dpi)

    done = False
    if sys.platform == 'win32':
        try:
            setWindowsClipboard(windowsClipboardItems(rendered), hwnd=hwnd)
            done = True
        except Exception:
            # fall back on Qt below
            pass
    if not done:
        qt.QApplication.clipboard().setMimeData(makeMimeData(rendered))

    return [format_names[e] for e in exts if e in rendered]
