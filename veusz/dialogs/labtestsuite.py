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

"""Window running the local test suite (Tools -> Lab -> Run test suite).

The test files run one after another, each in its own process, so the
window stays responsive and a crash in a test can't take Veusz down.
"""

import os.path

from .. import qtall as qt
from ..plugins import labtestsuite as lts

def _(text, disambiguation=None, context='LabTestSuite'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

STATUS_COLOURS = {
    'passed': '#1a7f37', 'failed': '#b42318', 'broken': '#b42318',
    'timedout': '#b42318',
    'running': '#1f5fbf', 'stopped': '#8a6d00',
}

class TestSuiteDialog(qt.QDialog):
    """Run the tests and show what the outcome means."""

    dialogFinished = qt.pyqtSignal(qt.QDialog)

    def __init__(self, mainwindow, testdir=None, python=None):
        qt.QDialog.__init__(self, mainwindow)
        self.setWindowTitle(_('Run test suite - Veusz'))
        self.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.mainwindow = mainwindow

        self.testdir = testdir if testdir is not None else (
            lts.testDirectory())
        self.python = python or lts.pythonExecutable()
        self.run = lts.TestRun(self.testdir)
        self.queue = []
        self.current = None
        self.proc = None
        self.stopping = False
        self.buffer = b''
        self.timer = qt.QElapsedTimer()
        # stops a test file which runs for too long
        self.limittimer = qt.QTimer(self)
        self.limittimer.setSingleShot(True)
        self.limittimer.timeout.connect(self.slotTimeLimit)
        self.timedout = False
        self.times = {}

        self.makeWidgets()
        self.fillTree()
        self.updateReport()
        self.updateButtons()
        self.resize(820, 720)

    def makeWidgets(self):
        layout = qt.QVBoxLayout(self)

        if self.testdir:
            intro = _(
                'Runs the tests in %s, each test file in its own process. '
                'Untick areas to leave them out. A full run takes about a '
                'minute; you can keep using Veusz meanwhile.') % (
                    self.testdir)
        else:
            intro = _(
                'The test suite was not found. It is only there when Veusz '
                'runs from its source folder (expected in %s).') % (
                    os.path.join(lts.repoDirectory(), 'tests'))
        self.introLabel = qt.QLabel(intro)
        self.introLabel.setWordWrap(True)
        layout.addWidget(self.introLabel)

        split = qt.QSplitter(qt.Qt.Orientation.Vertical)
        layout.addWidget(split, 1)

        self.tree = qt.QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels([_('Area'), _('Result'), _('Time')])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.currentItemChanged.connect(self.slotSelected)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(
            0, qt.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, qt.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            2, qt.QHeaderView.ResizeMode.ResizeToContents)
        split.addWidget(self.tree)

        self.tabs = qt.QTabWidget()
        self.reportView = qt.QTextBrowser()
        self.reportView.setOpenExternalLinks(False)
        self.tabs.addTab(self.reportView, _('What it means'))
        self.outputView = qt.QPlainTextEdit()
        self.outputView.setReadOnly(True)
        self.outputView.setLineWrapMode(
            qt.QPlainTextEdit.LineWrapMode.NoWrap)
        font = qt.QFontDatabase.systemFont(
            qt.QFontDatabase.SystemFont.FixedFont)
        self.outputView.setFont(font)
        self.tabs.addTab(self.outputView, _('Details'))
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)

        row = qt.QHBoxLayout()
        self.runButton = qt.QPushButton(_('&Run ticked'))
        self.runButton.setDefault(True)
        self.runButton.clicked.connect(self.slotRun)
        self.rerunButton = qt.QPushButton(_('Run &problems again'))
        self.rerunButton.setToolTip(
            _('Run only the areas that failed or could not run'))
        self.rerunButton.clicked.connect(self.slotRerun)
        self.stopButton = qt.QPushButton(_('&Stop'))
        self.stopButton.clicked.connect(self.slotStop)
        self.tickButton = qt.QPushButton(_('Tick &all'))
        self.tickButton.clicked.connect(self.slotTickAll)
        for w in (self.runButton, self.rerunButton, self.stopButton,
                  self.tickButton):
            row.addWidget(w)
        self.progress = qt.QProgressBar()
        self.progress.setTextVisible(True)
        row.addWidget(self.progress, 1)
        layout.addLayout(row)

        row = qt.QHBoxLayout()
        self.copyButton = qt.QPushButton(_('&Copy report'))
        self.copyButton.setToolTip(
            _('Copy the report as text, e.g. to paste into a message'))
        self.copyButton.clicked.connect(self.slotCopy)
        self.saveButton = qt.QPushButton(_('Sa&ve report...'))
        self.saveButton.clicked.connect(self.slotSave)
        closeButton = qt.QPushButton(_('Close'))
        closeButton.clicked.connect(self.close)
        row.addWidget(self.copyButton)
        row.addWidget(self.saveButton)
        row.addStretch(1)
        row.addWidget(closeButton)
        layout.addLayout(row)

    ##########################################################################
    # the table of areas

    def fillTree(self):
        self.items = {}
        self.tree.clear()
        for suite in self.run.suites:
            item = qt.QTreeWidgetItem([suite.title, '', ''])
            item.setFlags(item.flags() | qt.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, qt.Qt.CheckState.Checked)
            item.setToolTip(0, '%s\n%s' % (suite.filename, suite.about))
            item.setData(0, qt.Qt.ItemDataRole.UserRole, suite.filename)
            self.tree.addTopLevelItem(item)
            self.items[suite.filename] = item
            self.updateItem(suite)

    def updateItem(self, suite):
        item = self.items[suite.filename]
        item.setText(1, suite.statusText())
        colour = STATUS_COLOURS.get(suite.status)
        brush = (qt.QBrush(qt.QColor(colour)) if colour else qt.QBrush())
        item.setForeground(1, brush)
        if suite.filename in self.times:
            item.setText(2, '%.1f s' % self.times[suite.filename])
        else:
            item.setText(2, '')

        # children: the tests that did not pass
        item.takeChildren()
        notes = []
        if suite.loaderror:
            notes.append((_('Could not run'), suite.loaderror))
        for res in suite.problems():
            notes.append((_('Failed'), res))
        for res in suite.skips():
            notes.append((_('Skipped'), res))
        for label, res in notes:
            name = res.get('doc') or lts.readableName(res.get('name', ''))
            child = qt.QTreeWidgetItem(
                [name or label, '%s: %s' % (label, res.get('message', ''))])
            child.setToolTip(1, res.get('message', ''))
            child.setData(0, qt.Qt.ItemDataRole.UserRole, res)
            if label != _('Skipped'):
                child.setForeground(1, qt.QBrush(qt.QColor('#b42318')))
            item.addChild(child)
        if suite.problems() or suite.loaderror:
            item.setExpanded(True)

    def checkedSuites(self):
        return [s for s in self.run.suites
                if self.items[s.filename].checkState(0) ==
                qt.Qt.CheckState.Checked]

    def slotTickAll(self):
        for item in self.items.values():
            item.setCheckState(0, qt.Qt.CheckState.Checked)

    def slotSelected(self, item, previous):
        """Show the output of an area, or the error of a test."""
        if item is None:
            return
        data = item.data(0, qt.Qt.ItemDataRole.UserRole)
        if isinstance(data, dict):
            text = data.get('detail') or data.get('message', '')
        else:
            suite = self.run.suite(data)
            text = '\n'.join(suite.output) if suite else ''
            if suite and suite.status == 'waiting':
                text = _('Not run yet.')
        self.outputView.setPlainText(text)

    ##########################################################################
    # running

    def isRunning(self):
        return self.current is not None

    def updateButtons(self):
        running = self.isRunning()
        have = bool(self.run.suites)
        self.runButton.setEnabled(have and not running)
        self.rerunButton.setEnabled(not running and any(
            s.status in ('failed', 'broken', 'timedout') for s in self.run.suites))
        self.stopButton.setEnabled(running)
        self.tickButton.setEnabled(have and not running)
        self.copyButton.setEnabled(bool(self.run.finished()))
        self.saveButton.setEnabled(bool(self.run.finished()))

    def slotRun(self):
        self.startQueue(self.checkedSuites())

    def slotRerun(self):
        suites = [s for s in self.run.suites
                  if s.status in ('failed', 'broken', 'timedout')]
        for s in self.run.suites:
            self.items[s.filename].setCheckState(
                0, qt.Qt.CheckState.Checked if s in suites
                else qt.Qt.CheckState.Unchecked)
        self.startQueue(suites)

    def startQueue(self, suites):
        if not suites or self.isRunning():
            return
        self.stopping = False
        for s in self.run.suites:
            # areas left out of this run are shown as not run
            s.reset()
            self.times.pop(s.filename, None)
            self.updateItem(s)
        self.queue = list(suites)
        self.progress.setRange(0, len(self.queue))
        self.progress.setValue(0)
        self.tabs.setCurrentIndex(0)
        self.startNext()

    def startNext(self):
        if self.stopping or not self.queue:
            self.current = None
            self.progress.setFormat(
                _('Stopped') if self.stopping else _('Finished'))
            self.updateReport()
            self.updateButtons()
            return

        suite = self.current = self.queue.pop(0)
        self.run.start(suite)
        self.updateItem(suite)
        self.progress.setFormat(_('Running: %s') % suite.title)
        self.updateButtons()

        self.buffer = b''
        proc = self.proc = qt.QProcess(self)
        proc.setProcessChannelMode(
            qt.QProcess.ProcessChannelMode.MergedChannels)
        proc.setWorkingDirectory(self.testdir)
        env = qt.QProcessEnvironment()
        for key, val in lts.childEnvironment(self.testdir).items():
            env.insert(key, val)
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(self.slotRead)
        proc.finished.connect(self.slotFinished)
        proc.errorOccurred.connect(self.slotError)

        cmd = self.run.command(suite, self.python)
        self.timer.start()
        self.timedout = False
        self.limittimer.start(int(suite.timeLimit() * 1000))
        proc.start(cmd[0], cmd[1:])

    def slotRead(self):
        proc = self.sender()
        if proc is not self.proc or self.current is None:
            return
        self.buffer += bytes(proc.readAllStandardOutput())
        *lines, self.buffer = self.buffer.split(b'\n')
        for line in lines:
            self.run.feed(
                self.current, line.decode('utf-8', errors='replace'))
        self.updateItem(self.current)

    def slotError(self, error):
        if (error == qt.QProcess.ProcessError.FailedToStart and
                self.sender() is self.proc and self.current is not None):
            self.current.output.append(
                _('Could not start %s: %s') % (
                    self.python, self.proc.errorString()))
            self.endCurrent(-1)

    def slotFinished(self, exitcode, exitstatus):
        if self.sender() is not self.proc or self.current is None:
            return
        self.slotRead()
        if self.buffer:
            self.run.feed(
                self.current, self.buffer.decode('utf-8', errors='replace'))
            self.buffer = b''
        if exitstatus == qt.QProcess.ExitStatus.CrashExit and not \
                self.stopping:
            self.current.output.append(_('The test program crashed.'))
        self.endCurrent(exitcode)

    def slotTimeLimit(self):
        """The current test file has run for too long: stop it."""
        if self.proc is not None and self.current is not None:
            self.timedout = True
            self.proc.kill()

    def endCurrent(self, exitcode):
        suite = self.current
        self.limittimer.stop()
        self.times[suite.filename] = self.timer.elapsed() / 1000.
        self.run.finish(
            suite, exitcode, stopped=self.stopping, timedout=self.timedout)
        self.timedout = False
        self.updateItem(suite)
        self.progress.setValue(self.progress.value() + 1)
        self.updateReport()
        proc, self.proc = self.proc, None
        if proc is not None:
            proc.deleteLater()
        self.startNext()

    def slotStop(self):
        if self.proc is not None:
            self.stopping = True
            self.queue = []
            self.proc.kill()

    def stopNow(self):
        """Stop at once, e.g. when the window closes."""
        self.limittimer.stop()
        self.queue = []
        self.stopping = True
        if self.proc is not None:
            proc = self.proc
            try:
                proc.finished.disconnect(self.slotFinished)
            except TypeError:
                pass
            proc.kill()
            proc.waitForFinished(3000)
            self.proc = None
        self.current = None

    ##########################################################################
    # report

    def updateReport(self):
        if not self.run.suites:
            self.reportView.setHtml('<p>%s</p>' % self.introLabel.text())
            return
        if not self.run.finished():
            self.reportView.setHtml('<p>%s</p>' % _(
                'Press Run to check this copy of Veusz. The result and '
                'what it means will appear here.'))
            return
        self.reportView.setHtml(lts.reportHTML(self.run))

    def reportText(self):
        head = _('Veusz test suite report') + '\n'
        head += _('Tests: %s') % self.testdir + '\n'
        head += _('Python: %s') % self.python + '\n\n'
        return head + lts.reportText(self.run)

    def slotCopy(self):
        qt.QApplication.clipboard().setText(self.reportText())
        self.progress.setFormat(_('Report copied'))

    def slotSave(self):
        fn, _filt = qt.QFileDialog.getSaveFileName(
            self, _('Save test report'), 'veusz-test-report.txt',
            _('Text files (*.txt)'))
        if fn:
            with open(fn, 'w', encoding='utf-8') as f:
                f.write(self.reportText())

    ##########################################################################

    def closeEvent(self, event):
        self.stopNow()
        qt.QDialog.closeEvent(self, event)

    def hideEvent(self, event):
        """Emits dialogFinished if hidden."""
        if not event.spontaneous():
            self.stopNow()
            self.dialogFinished.emit(self)
        qt.QDialog.hideEvent(self, event)
