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


"""For making violin plots.

A violin shows the distribution of each dataset as a smoothed density
(a Gaussian kernel density estimate), optionally with a small box
plot, quartile lines or the data points drawn inside.
"""

import math
import numpy as N

from .. import qtall as qt
from .. import setting
from .. import document
from ..document import colors
from .. import utils

from .plotters import GenericPlotter
from .boxplot import percentile

def _(text, disambiguation=None, context='Violin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

# number of points along each violin outline
NUMGRID = 128
# above this number of values the data are binned before smoothing
MAXDIRECT = 4096
NUMBINS = 1024

def bandwidth(data, method='scott', scale=1.):
    """Return the kernel bandwidth for sorted, finite data.

    method is 'scott' or 'silverman'. scale multiplies the result.
    Returns 0 if there is no spread in the data.
    """
    n = len(data)
    if n < 2:
        return 0.
    std = N.std(data, ddof=1)
    if method == 'silverman':
        iqr = percentile(data, 75) - percentile(data, 25)
        spread = min(std, iqr/1.349) if iqr > 0 else std
        bw = 0.9 * spread * n**(-0.2)
    else:
        bw = std * n**(-0.2)
    return float(bw*scale)

def gaussianKDE(data, grid, bw):
    """Gaussian kernel density estimate of data at the grid points.

    Uses numpy only. Large datasets are binned first.
    """
    data = N.asarray(data, dtype=N.float64)
    n = len(data)
    if n == 0 or bw <= 0:
        return N.zeros(len(grid))

    if n > MAXDIRECT:
        weights, edges = N.histogram(data, bins=NUMBINS)
        centres = 0.5*(edges[:-1]+edges[1:])
        keep = weights > 0
        centres, weights = centres[keep], weights[keep].astype(N.float64)
    else:
        centres, weights = data, None

    diff = (grid[:, N.newaxis] - centres[N.newaxis, :]) / bw
    kern = N.exp(-0.5*diff*diff)
    if weights is None:
        dens = kern.sum(axis=1)
    else:
        dens = (kern*weights[N.newaxis, :]).sum(axis=1)
    return dens / (n*bw*math.sqrt(2*math.pi))

class ViolinStats:
    """Density and summary statistics for one violin.

    If log is True, the density is estimated in log10 space.
    Attributes (in data coordinates):
     n: number of finite values
     data: sorted finite values
     grid, density: outline (density is per unit of the smoothing space)
     median, botquart, topquart, mean
     botwhisker, topwhisker: furthest values within 1.5 IQR of the box
    """

    def __init__(self, data, bwmethod='scott', bwscale=1., cut=2.,
                 log=False):
        data = N.array(data, dtype=N.float64)
        data = data[N.isfinite(data)]
        if log:
            data = data[data > 0]
        data.sort()

        self.log = log
        self.data = data
        self.n = len(data)
        self.grid = self.density = N.array([])
        if self.n == 0:
            self.median = self.botquart = self.topquart = self.mean = \
                self.botwhisker = self.topwhisker = N.nan
            return

        # work in the smoothing space
        work = N.log10(data) if log else data

        med = percentile(work, 50)
        bot = percentile(work, 25)
        top = percentile(work, 75)
        iqr = top - bot
        topw = work[max(N.searchsorted(work, top+1.5*iqr, side='right')-1, 0)]
        botw = work[min(N.searchsorted(work, bot-1.5*iqr), self.n-1)]

        back = (lambda v: 10**v) if log else (lambda v: v)
        self.median, self.botquart, self.topquart = (
            back(med), back(bot), back(top))
        self.botwhisker, self.topwhisker = back(botw), back(topw)
        self.mean = N.mean(data)

        self.bw = bw = bandwidth(work, bwmethod, bwscale)
        if bw > 0:
            lo = work[0] - cut*bw
            hi = work[-1] + cut*bw
            grid = N.linspace(lo, hi, NUMGRID)
            self.density = gaussianKDE(work, grid, bw)
            self.grid = back(grid)

    def densityAt(self, vals):
        """Interpolate the density at the data values given."""
        if len(self.grid) == 0:
            return N.zeros(N.shape(vals))
        return N.interp(vals, self.grid, self.density, left=0., right=0.)

    def range(self):
        """Return (min, max) drawn by this violin, or None."""
        if self.n == 0:
            return None
        if len(self.grid) > 0:
            return (self.grid[0], self.grid[-1])
        return (self.data[0], self.data[-1])

class ViolinFill(setting.Settings):
    '''Fills of the violins.'''
    def __init__(self, name, **args):
        setting.Settings.__init__(self, name, **args)
        self.add( setting.FillSet(
            'fills', [('solid', 'auto', False)],
            descr = _('Fill styles for the violins (used in turn)'),
            usertext=_('Fill styles')) )

class ViolinPointsFill(setting.Brush):
    '''Fill used for data points on violin plots.'''
    def __init__(self, name, **args):
        setting.Brush.__init__(self, name, **args)
        self.get('color').newDefault('foreground')
        self.get('transparency').newDefault(50)

class Violin(GenericPlotter):
    """Plot violin plots."""

    typename='violin'
    allowusercreation=True
    description=_('Plot violin plots')

    @classmethod
    def addSettings(klass, s):
        """Construct list of settings."""
        GenericPlotter.addSettings(s)

        s.remove('key')

        s.add( setting.Bool(
            'showpoints', False,
            descr=_('Draw the data points inside the violins'),
            usertext=_('Show points')), 0 )
        s.add( setting.Choice(
            'inner',
            ('box', 'quartiles', 'median', 'none'),
            'box',
            descr=_(
                'What to draw inside each violin: a small box plot, '
                'lines at the quartiles and median, a median line '
                'or nothing'),
            usertext=_('Inside')), 0 )
        s.add( setting.Choice(
            'side',
            ('both', 'left', 'right'),
            'both',
            descr=_(
                'Draw both halves of each violin, or only the half '
                'towards lower (left) or higher (right) positions'),
            usertext=_('Side')), 0 )
        s.add( setting.Choice(
            'scale',
            ('width', 'area', 'count'),
            'width',
            descr=_(
                'width: every violin has the same maximum width; '
                'area: every violin has the same area; '
                'count: areas are proportional to the number of values'),
            usertext=_('Scale')), 0 )
        s.add( setting.Float(
            'cut', 2.,
            minval=0.,
            descr=_(
                'How far to extend each violin past its smallest and '
                'largest values, in units of the smoothing bandwidth '
                '(0 stops at the data)'),
            usertext=_('Cut')), 0 )
        s.add( setting.Float(
            'bwscale', 1.,
            minval=1e-3,
            descr=_(
                'Multiply the smoothing bandwidth by this factor '
                '(smaller follows the data more closely)'),
            usertext=_('Smoothing')), 0 )
        s.add( setting.Choice(
            'bwmethod',
            ('scott', 'silverman'),
            'scott',
            descr=_('Rule for choosing the smoothing bandwidth'),
            usertext=_('Bandwidth rule')), 0 )
        s.add( setting.Choice(
            'direction',
            ('horizontal', 'vertical'), 'vertical',
            descr=_('Horizontal or vertical violins'),
            usertext=_('Direction')), 0 )
        s.add( setting.DatasetOrStr(
            'labels', '',
            descr=_('Dataset or string to label violins'),
            usertext=_('Labels')), 0 )
        s.add( setting.DatasetExtended(
            'posn', '',
            descr=_(
                'Dataset or list of values giving positions of '
                'violins (optional)'),
            usertext=_('Positions')), 0 )
        s.add( setting.Datasets(
            'values', ('data',),
            descr=_('Datasets containing values to show distributions of'),
            usertext=_('Datasets')), 0 )

        # formatting options
        s.add( setting.Float(
            'fillfraction', 0.8,
            minval=0.,
            descr=_('Fraction of the space between violins to fill'),
            usertext=_('Fill fraction'), formatting=True) )
        s.add( setting.Float(
            'boxfraction', 0.08,
            minval=0., maxval=1.,
            descr=_('Width of the inner box as a fraction of the violin'),
            usertext=_('Box fraction'), formatting=True) )
        s.add( setting.Marker(
            'medianmarker',
            'circle',
            descr=_('Marker for the median (with the inner box)'),
            usertext=_('Median marker'), formatting=True) )
        s.add( setting.Marker(
            'meanmarker',
            'none',
            descr=_('Marker for the mean'),
            usertext=_('Mean marker'), formatting=True) )
        s.add( setting.Marker(
            'pointsmarker',
            'circle',
            descr=_('Marker for the data points'),
            usertext=_('Points marker'), formatting=True) )
        s.add( setting.DistancePt(
            'markerSize',
            '2.5pt',
            descr=_('Size of the median and mean markers'),
            usertext=_('Markers size'), formatting=True) )
        s.add( setting.DistancePt(
            'pointSize',
            '1.5pt',
            descr=_('Size of the data point markers'),
            usertext=_('Points size'), formatting=True) )
        s.add( setting.Float(
            'jitter', 0.6,
            minval=0., maxval=1.,
            descr=_(
                'Spread the data points sideways by up to this fraction '
                'of the violin width at each point (0 puts them in a line)'),
            usertext=_('Points spread'), formatting=True) )

        s.add( ViolinFill(
            'Fill',
            descr=_('Violin fill'),
            usertext=_('Violin fill')),
            pixmap='settings_bgfill' )
        s.add( setting.Line(
            'Border',
            descr=_('Violin outline'),
            usertext=_('Violin outline')),
            pixmap='settings_border')
        s.add( setting.Line(
            'Inner',
            descr=_('Line for the inner box, quartiles and median'),
            usertext=_('Inner line')),
            pixmap='settings_whisker')
        s.add( setting.Line(
            'MarkersLine',
            descr=_('Line around markers'),
            usertext=_('Markers border')),
            pixmap='settings_plotmarkerline' )
        s.add( setting.BoxPlotMarkerFillBrush(
            'MarkersFill',
            descr=_('Median and mean markers fill'),
            usertext=_('Markers fill')),
            pixmap='settings_plotmarkerfill' )
        s.add( ViolinPointsFill(
            'PointsFill',
            descr=_('Data points fill'),
            usertext=_('Points fill')),
            pixmap='settings_plotmarkerfill' )

    @property
    def userdescription(self):
        """Friendly description for user."""
        s = self.settings
        return "values='%s', position='%s'" % (
            ', '.join(s.values),  s.posn)

    def affectsAxisRange(self):
        """This widget provides range information about these axes."""
        s = self.settings
        return ( (s.xAxis, 'sx'), (s.yAxis, 'sy') )

    def autoColor(self, painter, dataindex=0):
        """Automatic color for each violin."""
        # single-color themes (as in old documents) would give solid
        # black violins hiding what is inside, so use the standard
        # theme colors instead
        idx = painter.helper.autoColorIndex((self, dataindex))
        if painter.colors.maxthemeidx <= 1:
            theme = colors.colorthemes['default-latest']
            return theme[idx % len(theme)]
        return painter.docColorAuto(idx)

    def setupAutoColor(self, painter):
        """Initialise correct number of colors."""
        values = self.settings.get('values').getData(self.document)
        for i in range(len(values) if values else 1):
            self.autoColor(painter, dataindex=i)

    def getPosns(self):
        """Get values of positions of violins."""

        s = self.settings
        doc = self.document

        posns = s.get('posn').getData(doc)
        if posns is not None:
            return posns.data
        vals = s.get('values').getData(doc)
        if vals is None:
            return N.array([])
        return N.arange(1, len(vals)+1, dtype=N.float64)

    def calcStats(self, log=False):
        """Return list of ViolinStats for the datasets (or None)."""
        s = self.settings
        values = s.get('values').getData(self.document)
        if values is None:
            return None
        return [
            ViolinStats(
                v.data, bwmethod=s.bwmethod, bwscale=s.bwscale,
                cut=s.cut, log=log)
            for v in values
        ]

    def getRange(self, axis, depname, axrange):
        """Update axis range from data."""

        s = self.settings

        if ( (depname == 'sx' and s.direction == 'horizontal') or
             (depname == 'sy' and s.direction == 'vertical') ):
            # axis in direction of data: include the tails
            stats = self.calcStats(log=axis.settings.log)
            if stats:
                for st in stats:
                    r = st.range()
                    if r is not None:
                        axrange[0] = min(axrange[0], r[0])
                        axrange[1] = max(axrange[1], r[1])
        else:
            # axis in direction of datasets
            posns = self.getPosns()
            if len(posns) > 0 and N.any(N.isfinite(posns)):
                axrange[0] = min(axrange[0], N.nanmin(posns)-0.5)
                axrange[1] = max(axrange[1], N.nanmax(posns)+0.5)

    def getAxisLabels(self, direction):
        """Get labels for axis if using a label axis."""

        s = self.settings
        doc = self.document
        text = s.get('labels').getData(doc, checknull=True)
        values = s.get('values').getData(doc)
        if text is None or values is None:
            return (None, None)
        return (text, self.getPosns())

    def _halfWidths(self, stats, width):
        """Return list of arrays of half widths in plotter units."""
        s = self.settings
        peaks = [
            (st.density.max() if len(st.density) else 0.) for st in stats]
        if s.scale == 'width':
            scales = [(1./p if p > 0 else 0.) for p in peaks]
        else:
            if s.scale == 'count':
                factors = [float(st.n) for st in stats]
            else:
                factors = [1.]*len(stats)
            top = max([p*f for p, f in zip(peaks, factors)] + [0.])
            scales = [(f/top if top > 0 else 0.) for f in factors]
        return [st.density*sc*width*0.5 for st, sc in zip(stats, scales)]

    def plotViolin(self, painter, axes, widgetposn, clip, index,
                   plotpos, stats, halfwidths, width):
        """Draw one violin at plotter position plotpos."""

        s = self.settings
        horz = (s.direction == 'horizontal')
        valaxis = axes[not horz]

        def toplt(vals):
            return valaxis.dataToPlotterCoords(
                widgetposn, N.atleast_1d(N.array(vals, dtype=N.float64)))

        def pt(across, along):
            """Point from across-violin and value coordinates."""
            if horz:
                return qt.QPointF(along, across)
            return qt.QPointF(across, along)

        # sign of the two sides: plotter y runs downwards, so lower
        # positions are below for horizontal violins
        lowsign = 1. if horz else -1.
        doleft = s.side in ('both', 'left')
        doright = s.side in ('both', 'right')

        def sides(hw):
            """Return across coordinates of the lower and higher sides."""
            zero = hw*0.
            return (
                plotpos + (lowsign*hw if doleft else zero),
                plotpos - (lowsign*hw if doright else zero) )

        # outline of violin
        if len(stats.grid) > 0:
            gridplt = toplt(stats.grid)
            lowside, highside = sides(halfwidths)
            poly = qt.QPolygonF()
            for a, v in zip(lowside, gridplt):
                poly.append(pt(a, v))
            for a, v in zip(highside[::-1], gridplt[::-1]):
                poly.append(pt(a, v))
            path = qt.QPainterPath()
            path.addPolygon(poly)
            path.closeSubpath()
            brush = s.Fill.get('fills').returnBrushExtended(index)
            utils.brushExtFillPath(
                painter, brush, path,
                stroke=s.Border.makeQPenWHide(painter), dataindex=index)

        def halfAt(val):
            """Half width of violin at a data value."""
            if len(stats.grid) == 0:
                return width*0.25
            return float(N.interp(
                val, stats.grid, halfwidths, left=0., right=0.))

        def crossLine(val):
            """Draw line across the violin at val."""
            low, high = sides(halfAt(val))
            v = toplt(val)[0]
            painter.drawLine(pt(low, v), pt(high, v))

        # data points
        if s.showpoints and stats.n > 0:
            rng = N.random.RandomState(12345+index)
            offs = rng.uniform(-1., 1., size=stats.n)
            if not doleft:
                offs = -N.abs(offs)*lowsign
            elif not doright:
                offs = N.abs(offs)*lowsign
            if len(stats.grid) > 0:
                hw = N.interp(stats.data, stats.grid, halfwidths)
            else:
                hw = N.zeros(stats.n) + width*0.25
            across = plotpos + offs*hw*s.jitter
            along = toplt(stats.data)
            painter.setPen( s.MarkersLine.makeQPenWHide(painter) )
            painter.setBrush( s.PointsFill.makeQBrushWHide(painter) )
            size = s.get('pointSize').convert(painter)
            if horz:
                x, y = along, across
            else:
                x, y = across, along
            utils.plotMarkers(
                painter, x, y, s.pointsmarker, size, clip=clip)

        # where the inner box and markers sit for half violins
        innerpos = plotpos
        boxhalf = width*0.5*s.boxfraction
        if s.side == 'left':
            innerpos = plotpos + lowsign*boxhalf
        elif s.side == 'right':
            innerpos = plotpos - lowsign*boxhalf

        pen = s.Inner.makeQPenWHide(painter)
        pen.setCapStyle(qt.Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        markersize = s.get('markerSize').convert(painter)

        if s.inner == 'box':
            medplt, botplt, topplt, botwplt, topwplt = toplt([
                stats.median, stats.botquart, stats.topquart,
                stats.botwhisker, stats.topwhisker])
            painter.drawLine(pt(innerpos, botwplt), pt(innerpos, topwplt))
            if not s.Inner.hide:
                col = pen.color()
                painter.fillRect(
                    qt.QRectF(
                        pt(innerpos-boxhalf, botplt),
                        pt(innerpos+boxhalf, topplt)).normalized(),
                    qt.QBrush(col))
            painter.setPen( s.MarkersLine.makeQPenWHide(painter) )
            painter.setBrush( s.MarkersFill.makeQBrushWHide(painter) )
            p = pt(innerpos, medplt)
            utils.plotMarker(
                painter, p.x(), p.y(), s.medianmarker, markersize)
        elif s.inner == 'quartiles':
            crossLine(stats.median)
            dash = qt.QPen(pen)
            dash.setStyle(qt.Qt.PenStyle.DashLine)
            if not s.Inner.hide:
                painter.setPen(dash)
                crossLine(stats.botquart)
                crossLine(stats.topquart)
        elif s.inner == 'median':
            crossLine(stats.median)

        if s.meanmarker != 'none':
            painter.setPen( s.MarkersLine.makeQPenWHide(painter) )
            painter.setBrush( s.MarkersFill.makeQBrushWHide(painter) )
            p = pt(innerpos, toplt(stats.mean)[0])
            utils.plotMarker(
                painter, p.x(), p.y(), s.meanmarker, markersize)

    def dataDraw(self, painter, axes, widgetposn, clip):
        """Plot the data on a plotter."""

        s = self.settings
        horz = (s.direction == 'horizontal')

        stats = self.calcStats(log=axes[not horz].settings.log)
        if not stats:
            return
        positions = self.getPosns()

        # work out the space for each violin from the visible positions
        plotposns = axes[horz].dataToPlotterCoords(widgetposn, positions)
        if horz:
            inplot = (plotposns > widgetposn[1]) & (plotposns < widgetposn[3])
            fullwidth = widgetposn[3]-widgetposn[1]
        else:
            inplot = (plotposns > widgetposn[0]) & (plotposns < widgetposn[2])
            fullwidth = widgetposn[2]-widgetposn[0]
        inplotposn = plotposns[inplot]
        if inplotposn.shape[0] < 2:
            width = fullwidth*0.5
        else:
            inplotposn.sort()
            width = N.nanmin(inplotposn[1:] - inplotposn[:-1])
        width = width * s.fillfraction

        halfwidths = self._halfWidths(stats, width)
        for i, (st, hw, plotpos) in enumerate(
                zip(stats, halfwidths, plotposns)):
            if st.n == 0 or not N.isfinite(plotpos):
                continue
            self.plotViolin(
                painter, axes, widgetposn, clip, i, plotpos, st, hw, width)

# allow the factory to instantiate a violin plot
document.thefactory.register(Violin)
