#    Copyright (C) 2011 Jeremy S. Sanders
#    Email: Jeremy Sanders <jeremy@jeremysanders.net>
#    Changed by the NCCU Schultz Lab in 2026 (see the git history for details).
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

"""A widget for navigating datasets."""

import os.path
import textwrap

import numpy as N

from .. import qtall as qt
from .. import setting
from .. import document
from .. import utils

from .lineeditwithclear import LineEditWithClear
from ..utils.treemodel import TMNode, TreeModel

def _(text, disambiguation=None, context="DatasetBrowser"):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

def datasetLinkFile(ds):
    """Get a linked filename from a dataset."""
    return "/" if ds.linked is None else ds.linked.filename

def wrap(text, width):
    """Wrap text at columns. This needs to be split and rejoined."""
    lines = text.split("\n\n")
    out = [textwrap.fill(l, width).strip() for l in lines]
    return "\n\n".join(out)

class DatasetNode(TMNode):
    """Node for a dataset."""

    def __init__(self, model, dsname, cols, parent):
        ds = model.doc.data[dsname]
        data = []
        assert cols[0] == "name"
        for c in cols:
            if c == "name":
                data.append( dsname )
            elif c == "size":
                data.append( ds.userSize() )
            elif c == "type":
                data.append( ds.dstype )
            elif c == "linkfile":
                data.append( os.path.basename(datasetLinkFile(ds)) )
            elif c == "check":
                data.append( dsname in model.checked_datasets )

        TMNode.__init__(self, tuple(data), parent)
        self.model = model
        self.cols = cols
        self.dsname = dsname

    def getPreviewPixmap(self, ds):
        """Get a preview pixmap for a dataset."""
        size = (140, 70)
        if ds.dimensions != 1 or ds.datatype != "numeric":
            return None

        pixmap = qt.QPixmap(*size)
        pixmap.fill(qt.Qt.GlobalColor.transparent)
        p = qt.QPainter(pixmap)
        p.setRenderHint(qt.QPainter.RenderHint.Antialiasing)

        # calculate data points
        try:
            if len(ds.data) < size[1]:
                y = ds.data
            else:
                intvl = len(ds.data)//size[1]+1
                y = ds.data[::intvl]
            x = N.arange(len(y))

            # plot data points on image
            minval, maxval = N.nanmin(y), N.nanmax(y)
            y = (y-minval) / (maxval-minval) * size[1]
            finite = N.isfinite(y)
            x, y = x[finite], y[finite]
            x = x * (1./len(x)) * size[0]

            poly = qt.QPolygonF()
            utils.addNumpyToPolygonF(poly, x, size[1]-y)
            p.setPen( qt.QPen(qt.Qt.GlobalColor.blue) )
            p.drawPolyline(poly)

            # draw x axis if span 0
            p.setPen( qt.QPen(qt.Qt.GlobalColor.black) )
            if minval <= 0 and maxval > 0:
                y0 = size[1] - (0-minval)/(maxval-minval)*size[1]
                p.drawLine(qt.QLineF(x[0], y0, x[-1], y0))
            else:
                p.drawLine(qt.QLineF(x[0], size[1], x[-1], size[1]))
            p.drawLine(qt.QLineF(x[0], 0, x[0], size[1]))

        except (ValueError, ZeroDivisionError):
            # zero sized array after filtering or min == max, so return None
            p.end()
            return None

        p.end()
        return pixmap

    def toolTip(self, column):
        """Return tooltip for column."""
        try:
            ds = self.model.doc.data[self.data[0]]
        except KeyError:
            return None

        c = self.cols[column]
        if c == "name":
            text = '%s: %s' % (self.data[0], ds.description())
            if ds.linked:
                text += '\n\n' + _('Linked to %s') % ds.linked.filename
            if ds.tags:
                text += '\n\n' + _('Tags: %s') % (' '.join(sorted(ds.tags)))
            return wrap(text, 40)
        elif c == "size" or (c == 'type' and 'size' not in self.cols):
            text = ds.userPreview()
            # add preview of dataset if possible
            pix = self.getPreviewPixmap(ds)
            if pix:
                text = text.replace("\n", "<br>")
                text = "<html>%s<br>%s</html>" % (text, utils.pixmapAsHtml(pix))
            return text
        elif c == "linkfile" or c == "type":
            return wrap(ds.linkedInformation(), 40)
        return None

    def dataset(self):
        """Get associated dataset."""
        try:
            return self.model.doc.data[self.data[0]]
        except KeyError:
            return None

    def datasetName(self):
        """Get dataset name."""
        return self.data[0]

    def cloneTo(self, newroot):
        """Make a clone of self at the root given."""
        return self.__class__(
            self.model, self.dsname, self.cols, newroot)

class FilenameNode(TMNode):
    """A special node for holding filenames of files."""

    def nodeData(self, column):
        """basename of filename for data."""
        if column == 0:
            if self.data[0] == "/":
                return "/"
            else:
                return os.path.basename(self.data[0])
        return None

    def filename(self):
        """Return filename."""
        return self.data[0]

    def toolTip(self, column):
        """Full filename for tooltip."""
        if column == 0:
            return self.data[0]
        return None

def treeFromList(nodelist, rootdata):
    """Construct a tree from a list of nodes."""
    tree = TMNode( rootdata, None )
    for node in nodelist:
        tree.insertChildSorted(node)
    return tree

class DatasetRelationModel(TreeModel):
    """A model to show how the datasets are related to each file."""
    def __init__(self, doc, grouping="filename", readonly=False,
                 filterdims=None, filterdtype=None,
                 checkable=False):
        """Model parameters:
        doc: document
        group: how to group datasets
        readonly: no modification of data
        filterdims/filterdtype: filter dimensions and datatypes.
        checkable: whether datasets are checkable
        """

        TreeModel.__init__(self, (_("Dataset"), _("Size"), _("Type")))
        self.doc = doc
        self.linkednodes = {}
        self.grouping = grouping
        self.filter = ""
        self.readonly = readonly
        self.filterdims = filterdims
        self.filterdtype = filterdtype
        self.checkable = checkable
        self.checked_datasets = set()
        self.refresh()

        doc.signalModified.connect(self.refresh)

    def datasetFilterOut(self, ds, node):
        """Should dataset be filtered out by filter options."""
        filterout = False

        # is filter text not in node text or text
        keep = True
        if self.filter != "":
            # case does not matter
            filt = self.filter.lower()
            keep = False
            if any([t.lower().find(filt) >= 0 for t in ds.tags
                    if isinstance(t, str)]):
                keep = True
            if any([t.lower().find(filt) >= 0 for t in node.data
                    if isinstance(t, str)]):
                keep = True
        # check dimensions haven't been filtered
        if ( self.filterdims is not None and
             ds.dimensions not in self.filterdims ):
            filterout = True
        # check type hasn't been filtered
        if ( self.filterdtype is not None and
             ds.datatype not in self.filterdtype and
             'all' not in self.filterdtype):
            filterout = True

        if filterout:
            return True
        return not keep

    def makeGrpTreeNone(self):
        """Make tree with no grouping."""

        heads = [_("Dataset"), _("Size"), _("Type"), _("File")]
        cols = ["name", "size", "type", "linkfile"]
        if self.checkable:
            heads += [_('Select')]
            cols += [_('check')]

        tree = TMNode(heads , None)
        for name, ds in self.doc.data.items():
            child = DatasetNode(self, name, cols, None)

            # add if not filtered for filtering
            if not self.datasetFilterOut(ds, child):
                tree.insertChildSorted(child)
        return tree

    def makeGrpTree(self, coltitles, colitems, grouper, GrpNodeClass):
        """Make a tree grouping with function:
        coltitles: tuple of titles of columns for user
        colitems: tuple of items to lookup in DatasetNode
        grouper: function of dataset to return text for grouping
        GrpNodeClass: class for creating grouping nodes
        """

        if self.checkable:
            coltitles = coltitles + [_('Select')]
            colitems = colitems + [_('check')]

        grpnodes = {}
        for name, ds in self.doc.data.items():
            child = DatasetNode(self, name, colitems, None)

            # check whether filtered out
            if not self.datasetFilterOut(ds, child):
                # get group
                grps = grouper(ds)
                for grp in grps:
                    if grp not in grpnodes:
                        grpnodes[grp] = GrpNodeClass( (grp,), None )
                    # add to group
                    grpnodes[grp].insertChildSorted(child)

        return treeFromList(list(grpnodes.values()), coltitles)

    def makeGrpTreeFilename(self):
        """Make a tree of datasets grouped by linked file."""
        return self.makeGrpTree(
            [_("Dataset"), _("Size"), _("Type")],
            ["name", "size", "type"],
            lambda ds: (datasetLinkFile(ds),),
            FilenameNode
        )

    def makeGrpTreeSize(self):
        """Make a tree of datasets grouped by dataset size."""
        return self.makeGrpTree(
            [_("Dataset"), _("Type"), _("Filename")],
            ["name", "type", "linkfile"],
            lambda ds: (ds.userSize(),),
            TMNode
        )

    def makeGrpTreeType(self):
        """Make a tree of datasets grouped by dataset type."""
        return self.makeGrpTree(
            [_("Dataset"), _("Size"), _("Filename")],
            ["name", "size", "linkfile"],
            lambda ds: (ds.dstype,),
            TMNode
        )

    def makeGrpTreeTags(self):
        """Make a tree of datasets grouped by tags."""

        def getgrp(ds):
            if ds.tags:
                return sorted(ds.tags)
            else:
                return [_("None")]

        return self.makeGrpTree(
            [_("Dataset"), _("Size"), _("Type"), _("Filename")],
            ["name", "size", "type", "linkfile"],
            getgrp,
            TMNode
        )

    def flags(self, idx):
        """Return model flags for index."""
        f = TreeModel.flags(self, idx)
        # allow dataset names to be edited
        obj = self.objFromIndex(idx)
        if idx.isValid() and isinstance(obj, DatasetNode):
            col = idx.column()
            if not self.readonly and col == 0:
                # renameable dataset
                f |= qt.Qt.ItemFlag.ItemIsEditable
            elif obj.cols[col] == "check":
                # checkable dataset
                f |= qt.Qt.ItemFlag.ItemIsUserCheckable
        return f

    def setData(self, idx, val, role):
        """Rename dataset."""
        dsnode = self.objFromIndex(idx)
        name = dsnode.cols[idx.column()]

        if name == "name":
            if( not utils.validateDatasetName(val) or
                val in self.doc.data ):
                return False

            self.doc.applyOperation(
                document.OperationDatasetRename(dsnode.data[0], val))
            self.dataChanged.emit(idx, idx)
            return True

        elif name == "check":
            # update check box
            name = dsnode.dsname
            if val:
                self.checked_datasets.add(name)
            else:
                self.checked_datasets.remove(name)
            # emitted by refresh: self.dataChanged.emit(idx, idx)
            self.refresh()
            return True

    @qt.pyqtSlot()
    def refresh(self):
        """Update tree of datasets when document changes."""

        tree = {
            "none": self.makeGrpTreeNone,
            "filename": self.makeGrpTreeFilename,
            "size": self.makeGrpTreeSize,
            "type": self.makeGrpTreeType,
            "tags": self.makeGrpTreeTags,
        }[self.grouping]()

        self.syncTree(tree)

class DatasetsNavigatorTree(qt.QTreeView):
    """Tree view for dataset names."""

    updateitem = qt.pyqtSignal()
    selecteddatasets = qt.pyqtSignal(list)

    def __init__(self, doc, mainwin, grouping, parent,
                 readonly=False, filterdims=None, filterdtype=None,
                 checkable=False):
        """Initialise the dataset tree view.
        doc: veusz document
        mainwin: veusz main window (or None if readonly)
        grouping: grouping mode of datasets
        parent: parent window or None
        filterdims: if set, only show datasets with dimensions given
        filterdtype: if set, only show datasets with type given
        checkable: allow datasets to be selected
        """

        qt.QTreeView.__init__(self, parent)
        self.doc = doc
        self.mainwindow = mainwin
        self.model = DatasetRelationModel(
            doc, grouping, readonly=readonly,
            filterdims=filterdims,
            filterdtype=filterdtype,
            checkable=checkable)

        self.setModel(self.model)
        self.setSelectionMode(qt.QTreeView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(qt.QTreeView.SelectionBehavior.SelectRows)
        self.setUniformRowHeights(True)
        self.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
        if not readonly:
            self.customContextMenuRequested.connect(self.showContextMenu)
        self.model.refresh()
        self.expandAll()

        # stretch of columns
        hdr = self.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, qt.QHeaderView.ResizeMode.Stretch)
        for col in range(1, 3):
            hdr.setSectionResizeMode(col, qt.QHeaderView.ResizeMode.ResizeToContents)

        # when documents have finished opening, expand all nodes
        if mainwin is not None:
            mainwin.documentOpened.connect(self.expandAll)

        # keep track of selection
        self.selectionModel().selectionChanged.connect(self.slotNewSelection)

        # expand nodes by default
        self.model.rowsInserted.connect(self.slotNewRow)

    def changeGrouping(self, grouping):
        """Change the tree grouping behaviour."""
        self.model.grouping = grouping
        self.model.refresh()
        self.expandAll()

    def changeFilter(self, filtertext):
        """Change filtering text."""
        self.model.filter = filtertext
        self.model.refresh()
        self.expandAll()

    def selectDataset(self, dsname):
        """Find, and if possible select dataset name."""

        matches = self.model.match(
            self.model.index(0, 0, qt.QModelIndex()),
            qt.Qt.ItemDataRole.DisplayRole, dsname, -1,
            qt.Qt.MatchFlag.MatchFixedString |
            qt.Qt.MatchFlag.MatchCaseSensitive |
            qt.Qt.MatchFlag.MatchRecursive,
        )
        for idx in matches:
            if isinstance(self.model.objFromIndex(idx), DatasetNode):
                self.selectionModel().setCurrentIndex(
                    idx,
                    qt.QItemSelectionModel.SelectionFlag.SelectCurrent |
                    qt.QItemSelectionModel.SelectionFlag.Clear |
                    qt.QItemSelectionModel.SelectionFlag.Rows,
                )

    def showContextMenu(self, pt):
        """Context menu for nodes."""

        # get selected nodes
        idxs = self.selectionModel().selection().indexes()
        nodes = [ self.model.objFromIndex(i)
                  for i in idxs if i.column() == 0 ]

        # unique list of types of nodes
        types = set([ type(n) for n in nodes ])

        menu = qt.QMenu()
        # put contexts onto submenus if multiple types selected
        if DatasetNode in types:
            thismenu = menu
            if len(types) > 1:
                thismenu = menu.addMenu(_("Datasets"))
            self.datasetContextMenu(
                [n for n in nodes if isinstance(n, DatasetNode)],
                thismenu)
        elif FilenameNode in types:
            thismenu = menu
            if len(types) > 1:
                thismenu = menu.addMenu(_("Files"))
            self.filenameContextMenu(
                [n for n in nodes if isinstance(n, FilenameNode)],
                thismenu)

        def _paste():
            """Paste dataset(s)."""
            if document.isClipboardDataMime():
                mime = qt.QApplication.clipboard().mimeData()
                try:
                    self.doc.applyOperation(
                        document.OperationDataPaste(mime))
                except RuntimeError as e:
                    # for example, refused as potentially unsafe
                    qt.QMessageBox.warning(
                        self, _("Error - Veusz"), str(e))

        # if there is data to paste, add menu item
        if document.isClipboardDataMime():
            menu.addAction(_("Paste"), _paste)
        if self.mainwindow is not None:
            if qt.QApplication.clipboard().text().strip():
                menu.addAction(
                    _("Paste as new datasets"),
                    self.mainwindow.slotDataPasteAsNew)
            menu.addAction(
                _("Select unused datasets"), self.selectUnusedDatasets)

        if len( menu.actions() ) != 0:
            menu.exec(self.mapToGlobal(pt))

    def datasetContextMenu(self, dsnodes, menu):
        """Return context menu for datasets."""
        from ..dialogs import dataeditdialog

        datasets = [d.dataset() for d in dsnodes]
        dsnames = [d.datasetName() for d in dsnodes]

        def _edit():
            """Open up dialog box to recreate dataset."""
            for dataset, dsname in zip(datasets, dsnames):
                if type(dataset) in dataeditdialog.recreate_register:
                    dataeditdialog.recreate_register[type(dataset)](
                        self.mainwindow, self.doc, dataset, dsname)
        def _edit_data():
            """Open up data edit dialog."""
            for dataset, dsname in zip(datasets, dsnames):
                if type(dataset) not in dataeditdialog.recreate_register:
                    self.mainwindow.slotDataEdit(editdataset=dsname)
        def _delete():
            """Delete datasets, after a warning if they are used."""
            self.deleteDatasets(dsnames)
        def _unlink_file():
            """Unlink dataset from file."""
            self.doc.applyOperation(
                document.OperationMultiple(
                    [document.OperationDatasetUnlinkFile(n)
                     for d,n in zip(datasets,dsnames)
                     if d.canUnlink() and d.linked],
                    descr=_('unlink datasets')))
        def _unlink_relation():
            """Unlink dataset from relation."""
            self.doc.applyOperation(
                document.OperationMultiple(
                    [document.OperationDatasetUnlinkRelation(n)
                     for d,n in zip(datasets,dsnames)
                     if d.canUnlink() and not d.linked],
                    descr=_('unlink datasets')))
        def _copy():
            """Copy data to clipboard."""
            mime = document.generateDatasetsMime(dsnames, self.doc)
            qt.QApplication.clipboard().setMimeData(mime)
        def _export():
            """Open dialog to export datasets to a data file."""
            self.mainwindow.slotDataExport(datasets=dsnames)

        # editing
        recreate = [type(d) in dataeditdialog.recreate_register
                    for d in datasets]
        if any(recreate):
            menu.addAction(_("Edit"), _edit)
        if not all(recreate):
            menu.addAction(_("Edit data"), _edit_data)

        # deletion
        act = menu.addAction(_("Delete"), _delete)
        act.setShortcut(qt.QKeySequence(qt.QKeySequence.StandardKey.Delete))
        if len(dsnames) == 1:
            menu.addAction(
                _("Rename…"), lambda: self.renameDatasetAsk(dsnames[0]))
        menu.addAction(_("Used by"), lambda: self.showUses(dsnames))

        # linking
        unlink_file = [d.canUnlink() and d.linked for d in datasets]
        if any(unlink_file):
            menu.addAction(_("Unlink file"), _unlink_file)
        unlink_relation = [d.canUnlink() and not d.linked for d in datasets]
        if any(unlink_relation):
            menu.addAction(_("Unlink relation"), _unlink_relation)

        # tagging submenu
        tagmenu = menu.addMenu(_("Tags"))
        for tag in self.doc.datasetTags():
            def toggle(tag=tag):
                state = [tag in d.tags for d in datasets]
                if all(state):
                    op = document.OperationDataUntag
                else:
                    op = document.OperationDataTag
                self.doc.applyOperation(op(tag, dsnames))

            a = tagmenu.addAction(tag, toggle)
            a.setCheckable(True)
            state = [tag in d.tags for d in datasets]
            a.setChecked( all(state) )

        def addtag():
            tag, ok = qt.QInputDialog.getText(
                self, _("New tag"), _("Enter new tag"))
            if ok:
                tag = tag.strip().replace(' ', '')
                if tag:
                    self.doc.applyOperation( document.OperationDataTag(
                        tag, dsnames) )
        tagmenu.addAction(_("Add…"), addtag)

        # copy
        menu.addAction(_("Copy"), _copy)

        # export to data file
        if any(d.dimensions in (1, 2) for d in datasets):
            menu.addAction(_("Export…"), _export)

        if len(datasets) == 1:
            useasmenu = menu.addMenu(_("Use as"))
            self.getMenuUseAs(useasmenu, datasets[0])

        # plot the datasets in one step
        if self.mainwindow is not None:
            plotmenu = menu.addMenu(_("Plot"))
            self.addPlotActions(plotmenu, dsnames)

    def keyPressEvent(self, event):
        """Enter key selects widget; Delete deletes the selected
        datasets."""
        if event.key() in (qt.Qt.Key.Key_Return, qt.Qt.Key.Key_Enter):
            self.updateitem.emit()
            return
        if (event.key() == qt.Qt.Key.Key_Delete and
                self.mainwindow is not None and
                event.modifiers() == qt.Qt.KeyboardModifier.NoModifier):
            names = self.selectedDatasetNames()
            if names:
                event.accept()
                self.deleteDatasets(names)
                return
        qt.QTreeView.keyPressEvent(self, event)

    def usesText(self, names):
        """Text saying which widgets and datasets use the datasets, or
        '' if none are used."""
        from ..document import labdatapaste
        lines = []
        for name in names:
            widgets, dsnames = labdatapaste.datasetUses(self.doc, name)
            parts = [w.path for w in widgets] + [
                _('dataset %s') % n for n in dsnames]
            if parts:
                lines.append(_('%s is used by %s') % (name, ', '.join(parts)))
        return '\n'.join(lines)

    def deleteDatasets(self, names, ask=True):
        """Delete datasets, asking first if any of them is used by a
        widget or another dataset. Returns True if deleted."""
        uses = self.usesText(names)
        if uses and ask:
            ret = qt.QMessageBox.question(
                self, _("Delete datasets - Veusz"),
                _("%s\n\nDelete anyway? (Edit > Undo brings the "
                  "datasets back.)") % uses,
                qt.QMessageBox.StandardButton.Yes |
                qt.QMessageBox.StandardButton.No)
            if ret != qt.QMessageBox.StandardButton.Yes:
                return False
        self.doc.applyOperation(
            document.OperationMultiple(
                [document.OperationDatasetDelete(n) for n in names
                 if n in self.doc.data],
                descr=_('delete datasets')))
        return True

    def renameDatasetAsk(self, name):
        """Ask for a new name for a dataset."""
        newname, ok = qt.QInputDialog.getText(
            self, _("Rename dataset - Veusz"), _("New name:"),
            qt.QLineEdit.EchoMode.Normal, name)
        if ok:
            err = self.renameDataset(name, newname)
            if err:
                qt.QMessageBox.warning(self, _("Rename - Veusz"), err)

    def renameDataset(self, name, newname):
        """Rename a dataset. Returns '' if done, else the reason not."""
        newname = newname.strip()
        if newname == name:
            return ''
        if not utils.validateDatasetName(newname):
            return _('"%s" is not an allowed dataset name') % newname
        if newname in self.doc.data:
            return _('A dataset called "%s" exists already') % newname
        from ..document import labdatapaste
        ops = [document.OperationDatasetRename(name, newname)]
        ops += labdatapaste.renameReferenceOps(self.doc, name, newname)
        self.doc.applyOperation(
            document.OperationMultiple(ops, descr=_('rename dataset')))
        self.selectDataset(newname)
        return ''

    def showUses(self, names):
        """Select the widgets using the datasets, and say which
        datasets use them."""
        from ..document import labdatapaste
        widgets = []
        for name in names:
            widgets += labdatapaste.datasetUses(self.doc, name)[0]
        treeedit = getattr(self.mainwindow, 'treeedit', None)
        if treeedit is not None and widgets:
            treeedit.selectWidget(widgets[0])
            for w in widgets[1:]:
                treeedit.selectWidget(w, mode='add')
        text = self.usesText(names) or (
            _('Not used by any widget or dataset: %s') % ', '.join(names))
        if hasattr(self.mainwindow, 'statusBar'):
            self.mainwindow.statusBar().showMessage(
                text.replace('\n', '; '), 10000)
        return widgets

    def selectUnusedDatasets(self):
        """Select the datasets no widget or dataset uses."""
        from ..document import labdatapaste
        names = labdatapaste.unusedDatasets(self.doc)
        sm = self.selectionModel()
        sm.clearSelection()
        for name in names:
            for idx in self.model.match(
                    self.model.index(0, 0, qt.QModelIndex()),
                    qt.Qt.ItemDataRole.DisplayRole, name, -1,
                    qt.Qt.MatchFlag.MatchFixedString |
                    qt.Qt.MatchFlag.MatchCaseSensitive |
                    qt.Qt.MatchFlag.MatchRecursive):
                if isinstance(self.model.objFromIndex(idx), DatasetNode):
                    sm.select(
                        idx,
                        qt.QItemSelectionModel.SelectionFlag.Select |
                        qt.QItemSelectionModel.SelectionFlag.Rows)
        if hasattr(self.mainwindow, 'statusBar'):
            self.mainwindow.statusBar().showMessage(
                _('%i unused datasets selected') % len(names), 8000)
        return names

    def selectedDatasetNames(self):
        """Names of the selected datasets, in the order selected."""
        names = []
        for idx in self.selectionModel().selectedRows():
            node = self.model.objFromIndex(idx)
            if isinstance(node, DatasetNode):
                names.append(node.datasetName())
        return names

    def addPlotActions(self, menu, dsnames=None):
        """Add the "Plot" actions for datasets dsnames (or the
        selected datasets when the menu is shown, if None)."""

        from ..document import labplotdatasets as lpd

        def plotfn(mode):
            return lambda: self.plotDatasets(
                self.selectedDatasetNames() if dsnames is None
                else dsnames, mode)

        actgraph = menu.addAction(
            _("Plot in selected graph"), plotfn('graph'))
        actgraph.setToolTip(_(
            "Plot the datasets in the graph selected in the widget tree: "
            "the first dataset is X and each of the others is one curve"))
        menu.addAction(
            _("Plot in new graph on this page"), plotfn('newgraph'))
        menu.addAction(
            _("Plot on new page"), plotfn('newpage'))
        menu.setToolTipsVisible(True)

        def updateenabled():
            names = (
                self.selectedDatasetNames() if dsnames is None else dsnames)
            ok = any(lpd.isPlottable(self.doc, n) for n in names)
            for act in menu.actions():
                act.setEnabled(ok)
            actgraph.setEnabled(
                ok and lpd.findGraph(self._plotTargetWidget()) is not None)
        updateenabled()
        menu.aboutToShow.connect(updateenabled)

    def _plotTargetWidget(self):
        """Widget selected in the widget tree, or the page shown in
        the plot window if that is the root."""
        mw = self.mainwindow
        widget = None
        sel = getattr(getattr(mw, 'treeedit', None), 'selwidgets', None)
        if sel:
            widget = sel[0]
        if widget is None or widget is self.doc.basewidget:
            pages = self.doc.basewidget.children
            try:
                num = mw.plot.getPageNumber()
            except AttributeError:
                num = 0
            if 0 <= num < len(pages):
                widget = pages[num]
            else:
                widget = None
        return widget

    def plotDatasets(self, dsnames, mode):
        """Plot datasets in one step (see labplotdatasets)."""

        from ..document import labplotdatasets as lpd

        op = lpd.OperationPlotDatasets(
            dsnames, mode, widget=self._plotTargetWidget())
        try:
            graph = self.doc.applyOperation(op)
        except RuntimeError as e:
            qt.QMessageBox.warning(self, _("Plot - Veusz"), str(e))
            return

        mw = self.mainwindow
        treeedit = getattr(mw, 'treeedit', None)
        if treeedit is not None and graph is not None:
            treeedit.selectWidget(graph)
        if op.skipped and hasattr(mw, 'statusBar'):
            mw.statusBar().showMessage(
                _("Not plotted (not one-dimensional numeric data): %s")
                % ', '.join(op.skipped), 8000)

    def filenameContextMenu(self, nodes, menu):
        """Return context menu for filenames."""

        from ..dialogs.reloaddata import ReloadData

        filenames = [n.filename() for n in nodes if n.filename() != '/']
        if not filenames:
            return

        def _reload():
            """Reload data in this file."""
            d = ReloadData(self.doc, self.mainwindow, filenames=set(filenames))
            self.mainwindow.showDialog(d)
        def _unlink_all():
            """Unlink all datasets associated with file."""
            self.doc.applyOperation(
                document.OperationMultiple(
                    [document.OperationDatasetUnlinkByFile(f) for f in filenames],
                    descr=_('unlink by file')))
        def _delete_all():
            """Delete all datasets associated with file."""
            self.doc.applyOperation(
                document.OperationMultiple(
                    [document.OperationDatasetDeleteByFile(f) for f in filenames],
                    descr=_('delete by file')))
        def _find_file():
            """Find file in file explorer."""
            for fn in filenames:
                utils.findFileBrowser(fn)

        menu.addAction(_("Reload"), _reload)
        menu.addAction(_("Unlink all"), _unlink_all)
        menu.addAction(_("Delete all"), _delete_all)
        menu.addAction(_("Find file"), _find_file)

    def getMenuUseAs(self, menu, dataset):
        """Build up menu of widget settings to use dataset in."""

        def addifdatasetsetting(path, setn):
            def _setdataset():
                self.doc.applyOperation(
                    document.OperationSettingSet(
                        path, self.doc.datasetName(dataset)) )

            if ( isinstance(setn, setting.Dataset) and
                 setn.dimensions == dataset.dimensions and
                 setn.datatype == dataset.datatype and
                 path[:12] != "/StyleSheet/" ):
                menu.addAction(path, _setdataset)

        self.doc.walkNodes(addifdatasetsetting, nodetypes=("setting",))


    def mouseDoubleClickEvent(self, event):
        """Emit updateitem signal if double clicked."""
        retn = qt.QTreeView.mouseDoubleClickEvent(self, event)
        self.updateitem.emit()
        return retn

    def slotNewSelection(self, selected, deselected):
        """Emit selecteditem signal on new selection."""
        self.selecteddatasets.emit(self.getSelectedDatasets())

    def slotNewRow(self, parent, start, end):
        """Expand parent if added."""
        self.expand(parent)

    def getSelectedDatasets(self):
        """Returns list of selected datasets."""

        datasets = []
        for idx in self.selectionModel().selectedRows():
            node = self.model.objFromIndex(idx)
            try:
                name = node.datasetName()
                if name in self.doc.data:
                    datasets.append(name)
            except AttributeError:
                pass
        return datasets

    def checkedDatasets(self):
        """Returns list of checked datasets (if checkable was True)."""
        return sorted(self.model.checked_datasets)

    def setCheckedDatasets(self, checked):
        """Update list of checked datasets."""
        self.model.checked_datasets = set(checked)
        self.model.refresh()

    def resetChecks(self):
        """Reset checked datasets."""
        self.model.checked_datasets.clear()
        self.model.refresh()

class DatasetBrowser(qt.QWidget):
    """Widget which shows the document's datasets."""

    # how datasets can be grouped
    grpnames = ("none", "filename", "type", "size", "tags")
    grpentries = {
        "none": _("None"),
        "filename": _("Filename"),
        "type": _("Type"),
        "size": _("Size"),
        "tags": _("Tags"),
    }

    def __init__(self, thedocument, mainwin, parent, readonly=False,
                 filterdims=None, filterdtype=None, checkable=False):
        """Initialise widget:
        thedocument: document to show
        mainwin: main window of application (or None if readonly)
        parent: parent of widget.
        readonly: for choosing datasets only
        filterdims: if set, only show datasets with dimensions given
        filterdtype: if set, only show datasets with type given
        checkable: allow datasets to be selected
        """

        qt.QWidget.__init__(self, parent)
        self.layout = qt.QVBoxLayout()
        self.setLayout(self.layout)

        # options for navigator are in this layout
        self.optslayout = qt.QHBoxLayout()

        # grouping options - use a menu to choose the grouping
        self.grpbutton = qt.QPushButton(_("Group"))
        self.grpmenu = qt.QMenu()
        self.grouping = setting.settingdb.get("navtree_grouping", "filename")
        self.grpact = qt.QActionGroup(self)
        self.grpact.setExclusive(True)

        buttonwidth = self.fontMetrics().horizontalAdvance(_("Group")) + 20
        buttonheight = self.fontMetrics().height() + 10
        self.grpbutton.setMinimumWidth(buttonwidth)
        self.grpbutton.setMinimumHeight(buttonheight)

        for name in self.grpnames:
            a = self.grpmenu.addAction(self.grpentries[name])
            a.grpname = name
            a.setCheckable(True)
            if name == self.grouping:
                a.setChecked(True)
            self.grpact.addAction(a)
        self.grpact.triggered.connect(self.slotGrpChanged)
        self.grpbutton.setMenu(self.grpmenu)
        self.grpbutton.setToolTip(_("Group datasets with property given"))
        self.optslayout.addWidget(self.grpbutton)

        # filtering by entering text
        searchlabel = qt.QLabel()
        searchlabel.setPixmap(utils.getIcon('kde-search-jss').pixmap(18,18))
        self.optslayout.addWidget(searchlabel)
        self.filteredit = LineEditWithClear()
        self.filteredit.setToolTip(_("Search for dataset names"))
        self.filteredit.textChanged.connect(self.slotFilterChanged)
        self.optslayout.addWidget(self.filteredit)

        self.layout.addLayout(self.optslayout)

        # the actual widget tree
        self.navtree = DatasetsNavigatorTree(
            thedocument, mainwin, self.grouping, None,
            readonly=readonly, filterdims=filterdims, filterdtype=filterdtype,
            checkable=checkable)
        self.layout.addWidget(self.navtree)

        # button to plot the selected datasets
        if mainwin is not None and not readonly:
            self.plotbutton = qt.QPushButton(_("Plot"))
            self.plotbutton.setMinimumHeight(buttonheight)
            self.plotbutton.setToolTip(_(
                "Plot the selected datasets: the first is X and each of "
                "the others becomes one curve"))
            self.plotmenu = qt.QMenu(self.plotbutton)
            self.navtree.addPlotActions(self.plotmenu)
            self.plotbutton.setMenu(self.plotmenu)
            self.optslayout.insertWidget(1, self.plotbutton)

    def slotGrpChanged(self, action):
        """Grouping changed by user."""
        self.navtree.changeGrouping(action.grpname)
        setting.settingdb["navtree_grouping"] = action.grpname

    def slotFilterChanged(self, filtertext):
        """Filtering changed by user."""
        self.navtree.changeFilter(filtertext)

    def selectDataset(self, dsname):
        """Find, and if possible select dataset name."""
        self.navtree.selectDataset(dsname)

    def checkedDatasets(self):
        """Returns list of checked datasets (if checkable was True)."""
        return self.navtree.checkedDatasets()

    def setCheckedDatasets(self, checked):
        """Update list of checked datasets."""
        self.navtree.setCheckedDatasets(checked)

    def reset(self):
        """Uncheck all items."""
        self.navtree.resetChecks()
        self.filteredit.clear()

class DatasetBrowserPopup(DatasetBrowser):
    """Popup window for dataset browser for selecting datasets.
    This is used by setting.controls.Dataset
    """

    closing = qt.pyqtSignal()
    newdataset = qt.pyqtSignal(str)
    newdatasets = qt.pyqtSignal(list)

    def __init__(self, document, dsname, parent,
                 filterdims=None, filterdtype=None):
        """Open popup window for document
        dsname: dataset name
        parent: window parent
        filterdims: if set, only show datasets with dimensions given
        filterdtype: if set, only show datasets with type given
        """

        DatasetBrowser.__init__(
            self, document, None, parent, readonly=True,
            filterdims=filterdims, filterdtype=filterdtype)
        
        self.applybutton = qt.QPushButton(_("Apply"))
        self.applybutton.clicked.connect(self.slotUpdateItem)
        buttonwidth = self.fontMetrics().horizontalAdvance(_("Apply")) + 20
        buttonheight = self.fontMetrics().height() + 10
        self.applybutton.setMinimumWidth(buttonwidth)
        self.applybutton.setMinimumHeight(buttonheight)
        footerlayout = qt.QHBoxLayout()
        footerlayout.addStretch()
        footerlayout.addWidget(self.applybutton)
        self.layout.addLayout(footerlayout)

        self.setWindowFlags(qt.Qt.WindowType.Popup)
        self.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.spacing = self.fontMetrics().height()

        utils.positionFloatingPopup(self, parent)
        self.selectDataset(dsname)
        self.installEventFilter(self)

        self.navtree.setFocus()

        self.navtree.updateitem.connect(self.slotUpdateItem)

    def eventFilter(self, node, event):
        """Grab clicks outside this window to close it."""
        if ( isinstance(event, qt.QMouseEvent) and
             event.buttons() != qt.Qt.MouseButton.NoButton ):
            frame = qt.QRect(0, 0, self.width(), self.height())
            if not frame.contains(event.pos()):
                self.close()
                return True
        return DatasetBrowser.eventFilter(self, node, event)

    def sizeHint(self):
        """A reasonable size for the text editor."""
        return qt.QSize(self.spacing*30, self.spacing*20)

    def closeEvent(self, event):
        """Tell the calling widget that we are closing."""
        self.closing.emit()
        event.accept()

    def slotUpdateItem(self):
        """Emit new dataset signal."""
        selected_idxs = self.navtree.selectionModel().selectedIndexes()
        datasets = []
        for idx in selected_idxs:
            if idx.isValid() and idx.column() == 0:
                n = self.navtree.model.objFromIndex(idx)
                if isinstance(n, DatasetNode):
                    datasets.append(n.data[0])
        if datasets:
            if len(datasets) == 1:
                self.newdataset.emit(datasets[0])
            else:
                self.newdatasets.emit(datasets)
            self.close()
