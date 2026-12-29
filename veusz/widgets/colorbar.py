#    Copyright (C) 2007 Jeremy S. Sanders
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

"""A colorbar widget for the image widget. Should show the scale of
the image."""

from .. import qtall as qt
import numpy as N

from .. import document
from .. import setting
from .. import utils
from ..helpers import qtloops

from . import widget
from . import axis
from . import axisticks

# colorbar scalings shown with a non-linear axis
_nonlinear_scalings = ('diverging', 'symlog', 'asinh')

def symlogTicks(lo, hi, linwidth, maxmajor=9):
    """Return major and minor ticks for a symlog/asinh axis from lo to hi.

    Ticks are placed at zero and at powers of ten (positive and
    negative) above the linear width."""

    lo, hi = min(lo, hi), max(lo, hi)
    amax = max(abs(lo), abs(hi))
    if amax == 0 or not N.isfinite(amax):
        return N.array([lo, hi]), N.array([])
    lw = abs(linwidth) if linwidth else 1.
    kmax = int(N.floor(N.log10(amax)))
    # first decade above the linear region, so labels don't crowd zero
    kmin = int(N.floor(N.log10(lw))) + 1
    kmin = min(kmin, kmax)

    decades = N.arange(kmin, kmax+1)
    # thin out decades if there are too many
    step = 1
    while 2*len(decades[::step])+1 > maxmajor and step < len(decades):
        step += 1
    decades = decades[::-1][::step][::-1]

    pos = 10.**decades
    major = N.concatenate((-pos[::-1], [0.], pos))
    minor = []
    if step == 1:
        for d in N.arange(kmin, kmax+1):
            for m in range(2, 10):
                minor += [m*10.**d, -m*10.**d]
    minor = N.array(minor)

    eps = (hi-lo)*1e-9
    major = major[(major >= lo-eps) & (major <= hi+eps)]
    minor = minor[(minor >= lo-eps) & (minor <= hi+eps)]
    return major, minor

def _(text, disambiguation=None, context='ColorBar'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class ColorBar(axis.Axis):
    """Color bar for showing scale of image.

    This naturally is descended from an axis
    """

    typename='colorbar'
    allowusercreation = True
    description = _('Image color bar')
    isaxis = False

    @classmethod
    def addSettings(klass, s):
        """Construct list of settings."""
        axis.Axis.addSettings(s)

        s.add( setting.WidgetChoice(
            'widgetName', '',
            descr=_('Corresponding widget'),
            widgettypes=('image', 'xy', 'nonorthpoint', 'contour'),
            usertext = _('Widget')), 0 )

        s.get('log').readonly = True
        s.get('datascale').readonly = True

        s.add( setting.AlignHorzWManual(
            'horzPosn',
            'right',
            descr = _('Horizontal position'),
            usertext=_('Horz posn'),
            formatting=True) )
        s.add( setting.AlignVertWManual(
            'vertPosn',
            'bottom',
            descr = _('Vertical position'),
            usertext=_('Vert posn'),
            formatting=True) )
        s.add( setting.DistanceOrAuto(
            'width', 'Auto',
            descr = _('Width of colorbar'),
            usertext=_('Width'),
            formatting=True) )
        s.add( setting.DistanceOrAuto(
            'height', 'Auto',
            descr = _('Height of colorbar'),
            usertext=_('Height'),
            formatting=True) )

        s.add( setting.Float(
            'horzManual',
            0.,
            descr = _('Manual horizontal fractional position'),
            usertext=_('Horz manual'),
            formatting=True) )
        s.add( setting.Float(
            'vertManual',
            0.,
            descr = _('Manual vertical fractional position'),
            usertext=_('Vert manual'),
            formatting=True) )

        s.add( setting.Choice(
            'extendArrows',
            ('none', 'auto', 'min', 'max', 'both'),
            'none',
            descr = _('Show triangles at the ends of the colorbar for values '
                      'outside the range. auto shows them where the data '
                      'go outside the range or out-of-range colors are set'),
            usertext=_('End arrows'),
            formatting=True) )

        s.add( setting.Line(
            'Border', descr = _('Colorbar border line'),
            usertext=_('Border')),
            pixmap='settings_border')

        s.add( setting.SettingBackwardCompat('image', 'widgetName', None) )

    @classmethod
    def newWidgetDefaults(klass):
        """Settings for colorbars created in the user interface: vertical,
        beside the right of the graph, with text offset from the bar.

        (Scripts and saved documents keep the original defaults.)"""
        return {
            'direction': 'vertical',
            'horzPosn': 'manual',
            'horzManual': 1.03,
            'vertPosn': 'centre',
            'otherPosition': 1.,
            'autoRange': 'exact',
            'TickLabels/offset': '3pt',
            'Label/offset': '3pt',
        }

    @classmethod
    def allowedParentTypes(klass):
        from . import graph, grid, nonorthgraph
        return (graph.Graph, grid.Grid, nonorthgraph.NonOrthGraph)

    @property
    def userdescription(self):
        return _("widget='%s', label='%s'") % (
            self.settings.widgetName, self.settings.label)

    def chooseName(self):
        """Get name of widget."""

        # override axis naming of x and y
        return widget.Widget.chooseName(self)

    def _computeScale(self):
        """(mode, centre, linear width) for a non-linear colorbar axis,
        or None, from the current settings of the image widget."""
        imgwidget = self.settings.get('widgetName').findWidget()
        if imgwidget is None or not hasattr(
                imgwidget, 'getColorbarParameters'):
            return None
        axisscale = imgwidget.getColorbarParameters()[2]
        if axisscale not in _nonlinear_scalings:
            return None
        ims = imgwidget.settings
        return (
            axisscale,
            getattr(ims, 'scaleCentre', 0.),
            getattr(ims, 'scaleLinWidth', 1.))

    @property
    def _cbscale(self):
        """Mode for non-linear colorbar axes, or None. Worked out from
        the image widget whenever asked for, so it is right even before
        the colorbar is first drawn."""
        cs = self.document.changeset if self.document is not None else None
        cache = getattr(self, '_cbscalecache', None)
        if cache is None or cache[0] != cs or cs is None:
            cache = self._cbscalecache = (cs, self._computeScale())
        return cache[1]

    def isLinear(self):
        return self._cbscale is None and axis.Axis.isLinear(self)

    def _scaleFrac(self, vals):
        """Fractional position along non-linear colorbar axis."""
        mode, centre, linwidth = self._cbscale
        return utils.applyScaling(
            N.array(vals, dtype=N.float64), mode,
            self.plottedrange[0], self.plottedrange[1],
            centre=centre, linwidth=linwidth)

    def _graphToPlotter(self, vals):
        if self._cbscale is None:
            return axis.Axis._graphToPlotter(self, vals)
        fracs = self._scaleFrac(N.atleast_1d(vals))
        return self.coordParr1 + fracs*(self.coordParr2-self.coordParr1)

    def plotterToGraphCoords(self, bounds, vals):
        if self._cbscale is None:
            return axis.Axis.plotterToGraphCoords(self, bounds, vals)
        self.updateAxisLocation(bounds)
        frac = (
            (N.asarray(vals, dtype=N.float64) - self.coordParr1) /
            (self.coordParr2 - self.coordParr1) )
        # invert scaling numerically
        grid = N.linspace(self.plottedrange[0], self.plottedrange[1], 4001)
        gfrac = self._scaleFrac(grid)
        order = N.argsort(gfrac)
        return N.interp(frac, gfrac[order], grid[order])

    def computeTicks(self, allowauto=True):
        if self._cbscale is None:
            return axis.Axis.computeTicks(self, allowauto=allowauto)

        # no extension of the range for non-linear scales
        axis.Axis.computeTicks(self, allowauto=False)
        s = self.settings
        mode, centre, linwidth = self._cbscale
        lo, hi = min(self.plottedrange), max(self.plottedrange)

        if mode in ('symlog', 'asinh'):
            major, minor = symlogTicks(lo, hi, linwidth)
        else:
            # diverging: linear ticks either side of centre
            c = min(max(centre, lo), hi)
            major, minor = [], []
            for a, b in ((lo, c), (c, hi)):
                if b <= a:
                    continue
                t = axisticks.AxisTicks(
                    a, b, max(s.MajorTicks.number//2, 2),
                    s.MinorTicks.number//2)
                t.getTicks()
                major.append(t.tickvals[(t.tickvals >= a) & (t.tickvals <= b)])
                minor.append(t.minorticks[
                    (t.minorticks >= a) & (t.minorticks <= b)])
            major = N.unique(N.concatenate(major + [[c]]))
            minor = N.unique(N.concatenate(minor)) if minor else N.array([])

        if len(s.MajorTicks.manualTicks) == 0:
            self.majortickscalc = N.array(major)
        if len(s.MinorTicks.manualTicks) == 0:
            self.minortickscalc = N.array(minor)

    def _axisDraw(self, posn, parentposn, outerbounds, painter, phelper):
        """Do actual drawing."""

        s = self.settings

        # get height of label font
        bounds = self.computeBounds(parentposn, phelper)

        font = s.get('Label').makeQFont(phelper)
        painter.setFont(font)
        fontheight = utils.FontMetrics(font, painter.device()).height()

        horz = s.direction == 'horizontal'

        # use above to estimate width and height if necessary
        w = s.get('width')
        if w.isAuto():
            if horz:
                totalwidth = bounds[2] - bounds[0] - 2*fontheight
            else:
                totalwidth = fontheight
        else:
            totalwidth = w.convert(painter)

        h = s.get('height')
        if h.isAuto():
            if horz:
                totalheight = fontheight
            else:
                totalheight = bounds[3] - bounds[1] - 2*fontheight
        else:
            totalheight = h.convert(painter)

        # work out horizontal position
        h = s.horzPosn
        if h == 'left':
            bounds[0] += fontheight
            bounds[2] = bounds[0] + totalwidth
        elif h == 'right':
            bounds[2] -= fontheight
            bounds[0] = bounds[2] - totalwidth
        elif h == 'centre':
            delta = (bounds[2]-bounds[0]-totalwidth)/2.
            bounds[0] += delta
            bounds[2] -= delta
        elif h == 'manual':
            bounds[0] += (bounds[2]-bounds[0])*s.horzManual
            bounds[2] = bounds[0] + totalwidth

        # work out vertical position
        v = s.vertPosn
        if v == 'top':
            bounds[1] += fontheight
            bounds[3] = bounds[1] + totalheight
        elif v == 'bottom':
            bounds[3] -= fontheight
            bounds[1] = bounds[3] - totalheight
        elif v == 'centre':
            delta = (bounds[3]-bounds[1]-totalheight)/2.
            bounds[1] += delta
            bounds[3] -= delta
        elif v == 'manual':
            bounds[1] += (bounds[3]-bounds[1])*s.vertManual
            bounds[3] = bounds[1] + totalheight

        # FIXME: this is ugly - update bounds in helper state
        phelper.states[(self,0)].bounds = bounds

        # do no painting if hidden or no image
        imgwidget = s.get('widgetName').findWidget()
        if s.hide:
            return bounds

        self.updateAxisLocation(bounds)

        # update image if necessary with new settings
        extras = {}
        cmap = None
        if imgwidget is not None:
            minval, maxval, axisscale, cmapname, trans, invert = \
                imgwidget.getColorbarParameters()
            if hasattr(imgwidget, 'getColorbarExtras'):
                extras = imgwidget.getColorbarExtras(painter)

            cmap = self.document.evaluate.getColormap(cmapname, invert)

            if extras.get('bands'):
                # discrete bands are drawn below
                img = None
            elif self._cbscale is not None:
                # colors are linear in position along the non-linear axis
                img = utils.makeColorbarImage(
                    0., 1., 'linear', cmap, trans, direction=s.direction,
                    barsize=256)
            else:
                img = utils.makeColorbarImage(
                    minval, maxval, axisscale, cmap, trans,
                    direction=s.direction,
                    centre=extras.get('centre', 0.),
                    linwidth=extras.get('linwidth', 1.))
        else:
            # couldn't find widget
            minval, maxval, axisscale = 0., 1., 'linear'
            img = None

        s.get('log').setSilent(axisscale == 'log')
        self.setAutoRange([minval, maxval])
        self.computePlottedRange(force=True)

        # now draw image on axis...
        minpix, maxpix = self.graphToPlotterCoords(
            bounds, N.array([minval, maxval]) )

        # make space for any arrows at the ends
        arrows = self._arrowEnds(extras) if imgwidget is not None else ()
        if arrows:
            thick = (bounds[3]-bounds[1]) if horz else (bounds[2]-bounds[0])
            arrowlen = abs(thick)
            for end in arrows:
                pix = minpix if end == 'min' else maxpix
                other = maxpix if end == 'min' else minpix
                if horz:
                    if pix <= other:
                        bounds[0] += arrowlen
                    else:
                        bounds[2] -= arrowlen
                else:
                    if pix >= other:
                        bounds[3] -= arrowlen
                    else:
                        bounds[1] += arrowlen
            phelper.states[(self,0)].bounds = bounds
            self.updateAxisLocation(bounds)
            self.computePlottedRange(force=True)
            minpix, maxpix = self.graphToPlotterCoords(
                bounds, N.array([minval, maxval]) )

        routside = qt.QRectF(
            bounds[0], bounds[1],
            bounds[2]-bounds[0], bounds[3]-bounds[1] )

        # really draw the img
        if img is not None:
            # coordinates to draw image and to clip rectangle
            if s.direction == 'horizontal':
                c = [ minpix, bounds[1], maxpix, bounds[3] ]
                cl = [ self.coordParr1, bounds[1], self.coordParr2, bounds[3] ]
            else:
                c = [ bounds[0], maxpix, bounds[2], minpix ]
                cl = [ bounds[0], self.coordParr1, bounds[2], self.coordParr2 ]
            r = qt.QRectF(c[0], c[1], c[2]-c[0], c[3]-c[1])
            rclip = qt.QRectF(cl[0], cl[1], cl[2]-cl[0], cl[3]-cl[1])

            painter.save()
            painter.setClipRect(rclip & routside)
            painter.drawImage(r, img)
            #qtloops.plotImageAsRects(painter, r, img)
            painter.restore()

        # draw discrete bands, e.g. for contour fills
        if extras.get('bands'):
            painter.save()
            painter.setClipRect(routside)
            painter.setPen(qt.QPen(qt.Qt.PenStyle.NoPen))
            for lo, hi, col in extras['bands']:
                p1, p2 = self.graphToPlotterCoords(bounds, N.array([lo, hi]))
                if horz:
                    rect = qt.QRectF(
                        qt.QPointF(p1, bounds[1]), qt.QPointF(p2, bounds[3]))
                else:
                    rect = qt.QRectF(
                        qt.QPointF(bounds[0], p1), qt.QPointF(bounds[2], p2))
                painter.fillRect(rect.normalized(), col)
            painter.restore()

        # draw end arrows
        for end in arrows:
            self._drawArrow(
                painter, bounds, horz, end, minpix, maxpix, extras, cmap,
                s.get('Border'))

        # if there's a border
        if not s.Border.hide:
            painter.setPen( s.get('Border').makeQPen(painter) )
            painter.setBrush( qt.QBrush() )
            painter.drawRect( routside )

        # actually draw axis
        axis.Axis._axisDraw(
            self, bounds, parentposn, None, painter, phelper)

    def _arrowEnds(self, extras):
        """Which ends of colorbar should have arrows."""
        mode = self.settings.extendArrows
        if mode == 'none':
            return ()
        elif mode == 'min':
            return ('min',)
        elif mode == 'max':
            return ('max',)
        elif mode == 'both':
            return ('min', 'max')
        # auto
        out = []
        if extras.get('clippedlow') or extras.get('under') is not None:
            out.append('min')
        if extras.get('clippedhigh') or extras.get('over') is not None:
            out.append('max')
        return tuple(out)

    def _drawArrow(self, painter, bounds, horz, end, minpix, maxpix,
                   extras, cmap, borderset):
        """Draw triangle at end of colorbar."""

        col = extras.get('under' if end == 'min' else 'over')
        if col is None:
            if extras.get('bands'):
                bands = extras['bands']
                col = bands[0][2] if end == 'min' else bands[-1][2]
            elif cmap is not None:
                col = utils.colormapColors(
                    cmap, [0. if end == 'min' else 1.])[0]
            else:
                col = qt.QColor('grey')

        # place arrow at the edge of the bar on the side of this end
        pix = minpix if end == 'min' else maxpix
        other = maxpix if end == 'min' else minpix
        sign = -1 if pix < other else 1
        if horz:
            pix = bounds[0] if sign < 0 else bounds[2]
        else:
            pix = bounds[1] if sign < 0 else bounds[3]

        if horz:
            thick = bounds[3]-bounds[1]
            tip = pix + sign*abs(thick)
            mid = 0.5*(bounds[1]+bounds[3])
            pts = [qt.QPointF(pix, bounds[1]), qt.QPointF(tip, mid),
                   qt.QPointF(pix, bounds[3])]
        else:
            thick = bounds[2]-bounds[0]
            tip = pix + sign*abs(thick)
            mid = 0.5*(bounds[0]+bounds[2])
            pts = [qt.QPointF(bounds[0], pix), qt.QPointF(mid, tip),
                   qt.QPointF(bounds[2], pix)]

        poly = qt.QPolygonF(pts)
        painter.save()
        painter.setBrush(qt.QBrush(col))
        if borderset.hide:
            painter.setPen(qt.QPen(qt.Qt.PenStyle.NoPen))
        else:
            painter.setPen(borderset.makeQPen(painter))
        painter.drawPolygon(poly)
        painter.restore()

# allow the factory to instantiate a colorbar
document.thefactory.register(ColorBar)
