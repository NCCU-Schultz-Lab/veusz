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

"""Export the pages of many saved documents in one go."""

import os
import os.path

from .. import qtall as qt
from .. import setting
from . import doc as docmod
from . import export
from . import exportpresets
from . import loader

def _(text, disambiguation=None, context='BatchExport'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# extensions of Veusz documents
doc_extensions = ('.vsz', '.vszh5')

# formats which can hold several pages in one file
multipage_formats = ('pdf', 'ps')

def findDocuments(dirname, recursive=False):
    """Return sorted list of Veusz documents in a directory."""
    out = []
    if recursive:
        for root, dirs, files in os.walk(dirname):
            dirs.sort()
            for f in sorted(files):
                if os.path.splitext(f)[1].lower() in doc_extensions:
                    out.append(os.path.join(root, f))
    else:
        for f in sorted(os.listdir(dirname)):
            full = os.path.join(dirname, f)
            if (os.path.splitext(f)[1].lower() in doc_extensions and
                os.path.isfile(full)):
                out.append(full)
    return out

def exportOptionsFromSettings():
    """Options for AsyncExport as last used in the export dialog."""
    setdb = setting.settingdb
    return {
        'bitmapdpi': setdb['export_DPI'],
        'pdfdpi': setdb['export_DPI_PDF2'],
        'antialias': setdb['export_antialias'],
        'color': setdb['export_color'],
        'quality': setdb['export_quality'],
        'backcolor': setdb['export_background'],
        'svgtextastext': setdb['export_SVG_text_as_text'],
        'svgdpi': setdb['export_DPI_SVG'],
        'transparent': setdb.get('export_transparent', False),
    }

def expandTemplate(template, docname, pagenumber=None, pagename=None):
    """Fill in %DOCNAME%, %PAGE%, %PAGE00%, %PAGE000% and %PAGENAME%.

    pagenumber is 0-based. If it is None the output is for the
    document as a whole and the page parts are dropped."""

    out = template.replace('%DOCNAME%', docname)
    if pagenumber is None:
        for part in ('%PAGE000%', '%PAGE00%', '%PAGE%', '%PAGENAME%'):
            out = out.replace(part, '')
        return out.rstrip('_-. ') or docname
    pg = pagenumber+1
    out = out.replace('%PAGE000%', '%03i' % pg)
    out = out.replace('%PAGE00%', '%02i' % pg)
    out = out.replace('%PAGE%', str(pg))
    out = out.replace('%PAGENAME%', pagename or str(pg))
    return out

def planOutputs(docfile, pages, pagenames, outdir, fmt,
                singlefile=False, template_single=None,
                template_multi=None):
    """Work out the files to write for a document.

    pages: list of (0-based) page numbers to export
    pagenames: dict of page number to page name
    singlefile: write all the pages to one file if the format allows

    Returns list of (filename, [pages])."""

    setdb = setting.settingdb
    if template_single is None:
        template_single = setdb['export_template_single']
    if template_multi is None:
        template_multi = setdb['export_template_multi']
    if '%PAGE' not in template_multi:
        # otherwise pages would overwrite each other
        template_multi += '_%PAGE00%'

    docname = os.path.splitext(os.path.basename(docfile))[0]
    if not pages:
        return []

    if len(pages) == 1 or (singlefile and fmt in multipage_formats):
        name = expandTemplate(template_single, docname)
        return [(os.path.join(outdir, name+'.'+fmt), list(pages))]

    return [
        (os.path.join(outdir, expandTemplate(
            template_multi, docname, pagenumber=page,
            pagename=pagenames.get(page)) + '.' + fmt), [page])
        for page in pages
    ]

def loadDocument(filename, callbackunsafe=None):
    """Load a saved document for exporting. Returns the Document.

    Raises loader.LoadError if it cannot be loaded."""

    # make sure the widgets and import commands in documents are known
    from .. import widgets, dataimport  # noqa: F401

    thedoc = docmod.Document()
    mode = 'hdf5' if os.path.splitext(filename)[1].lower() == '.vszh5' else 'vsz'
    loader.loadDocument(
        thedoc, filename, mode=mode, callbackunsafe=callbackunsafe)
    return thedoc

class BatchResult:
    """What happened to one document.

    filename: the document
    written: list of files written
    skipped: list of files not written as they already exist
    error: text of error, or None
    """

    def __init__(self, filename):
        self.filename = filename
        self.written = []
        self.skipped = []
        self.error = None

def exportDocumentFile(
        filename, fmt, outdir=None, options=None, preset=None,
        resize=False, singlefile=False, overwrite=True,
        callbackunsafe=None, usednames=None, waitfn=None):
    """Export every visible page of a saved document.

    filename: Veusz document to load
    fmt: output format (file extension without the dot)
    outdir: where to write (default: beside the document)
    options: dict of options for AsyncExport (default from settings)
    preset: export preset (dict) giving the format options
    resize: also set the page size from the preset
    singlefile: write multi-page documents to one file (pdf, ps)
    overwrite: replace existing files
    callbackunsafe: called if the document has unsafe commands; return
      True to load it anyway
    usednames: set of output filenames written so far in a batch, used
      to keep documents with the same name apart
    waitfn: called with the AsyncExport to wait for the export (default
      is to block until it is done)

    Returns a BatchResult."""

    result = BatchResult(filename)
    if usednames is None:
        usednames = set()

    opts = exportOptionsFromSettings()
    if options:
        opts.update(options)
    if preset is not None and preset['dpi']:
        opts['bitmapdpi'] = preset['dpi']

    try:
        thedoc = loadDocument(filename, callbackunsafe=callbackunsafe)
    except loader.LoadError as e:
        result.error = str(e)
        return result
    except Exception as e:
        result.error = '%s: %s' % (type(e).__name__, e)
        return result

    pages = thedoc.getVisiblePages()
    if not pages:
        result.error = _('No visible pages')
        return result

    if preset is not None and resize:
        op = exportpresets.pageSizeOperation(thedoc, preset)
        if op is not None:
            thedoc.applyOperation(op)

    if outdir is None:
        outdir = os.path.dirname(os.path.abspath(filename))
    pagenames = {p: thedoc.getPage(p).name for p in pages}
    outputs = planOutputs(
        filename, pages, pagenames, outdir, fmt, singlefile=singlefile)

    # files being replaced are written to a temporary name first and
    # renamed when done, so a failed export keeps the old file
    replacing = []
    try:
        os.makedirs(outdir, exist_ok=True)
        exporter = export.AsyncExport(thedoc, **opts)
        for outname, outpages in outputs:
            # two documents with the same name must not collide
            base, ext = os.path.splitext(outname)
            count = 2
            while os.path.normcase(outname) in usednames:
                outname = '%s_%i%s' % (base, count, ext)
                count += 1
            usednames.add(os.path.normcase(outname))

            target = outname
            if os.path.exists(outname):
                if not overwrite:
                    result.skipped.append(outname)
                    continue
                tbase, text = os.path.splitext(outname)
                target = '%s.partial%s' % (tbase, text)
                replacing.append((target, outname))
            exporter.add(target, outpages)
            result.written.append(outname)

        if waitfn is None:
            exporter.finish()
        else:
            waitfn(exporter)
        for tmpname, outname in replacing:
            os.replace(tmpname, outname)
        replacing = []
    except (RuntimeError, EnvironmentError, KeyError) as e:
        if isinstance(e, EnvironmentError) and e.strerror:
            result.error = e.strerror
        elif isinstance(e, KeyError):
            result.error = _('Cannot export to format %s') % fmt
        else:
            result.error = str(e)
        # an unfinished replacement leaves the old file as it was
        unfinished = set()
        for tmpname, outname in replacing:
            unfinished.add(outname)
            try:
                os.remove(tmpname)
            except OSError:
                pass
        result.written = [
            f for f in result.written
            if os.path.exists(f) and f not in unfinished]

    return result

def batchExport(filenames, fmt, progress=None, **args):
    """Export every page of each of the documents.

    progress(index, filename): called before each document; return
      False to stop.
    Other arguments are as exportDocumentFile.

    Returns list of BatchResult."""

    results = []
    usednames = set()
    for idx, filename in enumerate(filenames):
        if progress is not None and progress(idx, filename) is False:
            break
        results.append(exportDocumentFile(
            filename, fmt, usednames=usednames, **args))
    return results
