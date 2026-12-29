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


"""Pie and doughnut charts."""

import math
import numpy as N

from .. import qtall as qt
from .. import setting
from .. import document
from ..document import colors
from .. import utils

from . import controlgraph
from .widget import Widget

def _(text, disambiguation=None, context='Pie'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

class PieFill(setting.Settings):
    '''Fills of the slices.'''
    def __init__(self, name, **args):
        setting.Settings.__init__(self, name, **args)
        self.add( setting.FillSet(
            'fills', [('solid', 'auto', False)],
            descr = _('Fill styles for the slices (used in turn)'),
            usertext=_('Fill styles')) )

class PieLine(setting.Line):
    '''Line around slices.'''
    def __init__(self, name, **args):
        setting.Line.__init__(self, name, **args)
        self.get('color').newDefault('background')
        self.get('width').newDefault('1pt')

def sliceAngles(values, startangle=90., clockwise=True):
    """Return (fractions, start angles, sweeps) in degrees for values.

    Values which are not finite or not positive get an empty slice.
    Angles are measured anticlockwise from 3 o'clock; sweeps are
    negative for clockwise pies.
    """
    vals = N.array(values, dtype=N.float64)
    vals[~N.isfinite(vals) | (vals < 0)] = 0.
    total = vals.sum()
    if total <= 0:
        z = N.zeros(len(vals))
        return z, z, z
    fracs = vals/total
    sweeps = fracs*360.
    if clockwise:
        sweeps = -sweeps
    starts = startangle + N.concatenate(([0.], N.cumsum(sweeps)[:-1]))
    return fracs, starts, sweeps

class Pie(Widget):
    """Pie or doughnut chart."""

    typename = 'pie'
    allowusercreation = True
    description = _('Pie or doughnut chart')

    @classmethod
    def allowedParentTypes(klass):
        from . import page, grid
        return (page.Page, grid.Grid)

    @classmethod
    def addSettings(klass, s):
        '''Construct list of settings.'''
        Widget.addSettings(s)

        s.add( setting.DatasetExtended(
            'values', '',
            descr=_('Dataset or list of values giving the slice sizes'),
            usertext=_('Values')) )
        s.add( setting.DatasetOrStr(
            'labels', '',
            descr=_('Dataset or string to label the slices'),
            usertext=_('Labels')) )
        s.add( setting.Choice(
            'labeltype',
            ('auto', 'label', 'percent', 'value',
             'label-percent', 'label-value', 'none'),
            'auto',
            descr=_(
                'Text to show for each slice (auto shows the label and '
                'percentage, or just the percentage without labels)'),
            usertext=_('Slice text')) )
        s.add( setting.Choice(
            'labelposn',
            ('outside', 'inside'),
            'outside',
            descr=_('Put the slice text outside or inside the slices'),
            usertext=_('Text position')) )
        s.add( setting.Str(
            'percentformat', '%.3Vg',
            descr=_('Format for percentages'),
            usertext=_('Percent format')) )
        s.add( setting.Str(
            'valueformat', '%Vg',
            descr=_('Format for values'),
            usertext=_('Value format')) )
        s.add( setting.Float(
            'minpercent', 0.,
            minval=0., maxval=100.,
            descr=_('Do not write text for slices under this percentage'),
            usertext=_('Min. percent')) )
        s.add( setting.Float(
            'startangle', 90.,
            descr=_(
                'Angle of the start of the first slice, in degrees '
                'anticlockwise from 3 o\'clock'),
            usertext=_('Start angle')) )
        s.add( setting.Choice(
            'direction',
            ('clockwise', 'anticlockwise'),
            'clockwise',
            descr=_('Direction in which slices are placed'),
            usertext=_('Direction')) )
        s.add( setting.Float(
            'hole', 0.,
            minval=0., maxval=0.95,
            descr=_(
                'Size of the hole in the middle as a fraction of the '
                'radius (0 for a pie; 0.5 gives a doughnut)'),
            usertext=_('Hole')) )
        s.add( setting.DatasetExtended(
            'explode', '',
            descr=_(
                'Dataset or list of values giving how far to pull each '
                'slice out, as fractions of the radius (optional)'),
            usertext=_('Explode')) )

        s.add( setting.Distance(
            'leftMargin', '0.5cm',
            descr=_('Distance from left of chart to edge'),
            usertext=_('Left margin'),
            formatting=True) )
        s.add( setting.Distance(
            'rightMargin', '0.5cm',
            descr=_('Distance from right of chart to edge'),
            usertext=_('Right margin'),
            formatting=True) )
        s.add( setting.Distance(
            'topMargin', '0.5cm',
            descr=_('Distance from top of chart to edge'),
            usertext=_('Top margin'),
            formatting=True) )
        s.add( setting.Distance(
            'bottomMargin', '0.5cm',
            descr=_('Distance from bottom of chart to edge'),
            usertext=_('Bottom margin'),
            formatting=True) )
        s.add( setting.DistancePt(
            'labelgap', '4pt',
            descr=_('Gap between the slices and text outside them'),
            usertext=_('Text gap'),
            formatting=True) )

        s.add( PieFill(
            'Fill',
            descr=_('Slice fill'),
            usertext=_('Slice fill')),
            pixmap='settings_bgfill' )
        s.add( PieLine(
            'Border',
            descr=_('Line around slices'),
            usertext=_('Slice border')),
            pixmap='settings_border' )
        s.add( setting.Text(
            'Label',
            descr=_('Slice text settings'),
            usertext=_('Slice text')),
            pixmap='settings_axislabel' )

    @property
    def userdescription(self):
        """Friendly description for user."""
        s = self.settings
        vals = s.values
        if not isinstance(vals, str):
            vals = ', '.join('%g' % v for v in vals)
        return "values='%s', labels='%s'" % (vals, s.labels)

    def autoColor(self, painter, dataindex=0):
        """Slices take the document's automatic colors in turn."""
        # single-color themes (as in old documents) would make every
        # slice the same, so use the standard theme colors instead
        if painter.colors.maxthemeidx <= 1:
            theme = colors.colorthemes['default-latest']
            return theme[dataindex % len(theme)]
        return painter.docColorAuto(dataindex)

    def getMargins(self, painthelper):
        """Use settings to compute margins."""
        s = self.settings
        return (
            s.get('leftMargin').convert(painthelper),
            s.get('topMargin').convert(painthelper),
            s.get('rightMargin').convert(painthelper),
            s.get('bottomMargin').convert(painthelper)
        )

    def getValues(self):
        """Return array of slice values (or None)."""
        ds = self.settings.get('values').getData(self.document)
        if ds is None:
            return None
        return N.array(ds.data, dtype=N.float64)

    def getSliceTexts(self, values, fracs):
        """Return list of text for the slices ('' for none)."""
        s = self.settings
        doc = self.document
        num = len(values)

        labels = s.get('labels').getData(doc, checknull=True)
        ltype = s.labeltype
        if ltype == 'auto':
            ltype = 'percent' if labels is None else 'label-percent'
        if ltype == 'none':
            return ['']*num
        if labels is None:
            labels = []
        labels = list(labels) + ['']*(num-len(labels))

        out = []
        for i in range(num):
            pct = fracs[i]*100.
            if fracs[i] <= 0 or pct < s.minpercent:
                out.append('')
                continue
            parts = []
            if ltype in ('label', 'label-percent', 'label-value'):
                if labels[i]:
                    parts.append(labels[i])
            if ltype in ('percent', 'label-percent'):
                parts.append(utils.formatNumber(
                    pct, s.percentformat, locale=doc.locale) + '%')
            elif ltype in ('value', 'label-value'):
                parts.append(utils.formatNumber(
                    values[i], s.valueformat, locale=doc.locale))
            # label above its number
            out.append('\\\\'.join(parts))
        return out

    def draw(self, parentposn, phelper, outerbounds=None):
        '''Draw the chart.'''

        s = self.settings

        bounds = self.computeBounds(parentposn, phelper)
        maxbounds = self.computeBounds(parentposn, phelper, withmargin=False)

        if s.hide:
            return bounds

        painter = phelper.painter(self, bounds)
        with painter:
            self.drawPie(painter, bounds)

        # controls for adjusting margins
        phelper.setControlGraph(self, [
            controlgraph.ControlMarginBox(self, bounds, maxbounds, phelper)])

        return bounds

    def updateControlItem(self, cgi):
        """Chart resized or moved - call helper routine to move self."""
        cgi.setWidgetMargins()

    def drawPie(self, painter, bounds):
        """Draw slices and text inside bounds."""

        s = self.settings
        values = self.getValues()
        if values is None or len(values) == 0:
            return

        fracs, starts, sweeps = sliceAngles(
            values, s.startangle, s.direction == 'clockwise')
        if fracs.sum() <= 0:
            return
        num = len(values)

        # how far each slice is pulled out
        explode = N.zeros(num)
        eds = s.get('explode').getData(self.document)
        if eds is not None and len(eds.data) > 0:
            edata = N.array(eds.data, dtype=N.float64)[:num]
            edata[~N.isfinite(edata)] = 0.
            explode[:len(edata)] = N.clip(edata, 0., 10.)
        maxexplode = explode[fracs > 0].max() if N.any(fracs > 0) else 0.

        # text for slices, and the space it needs outside the pie
        texts = self.getSliceTexts(values, fracs)
        font = s.Label.makeQFont(painter)
        textpen = s.Label.makeQPen(painter)
        showtext = not s.Label.hide and any(texts)
        outside = s.labelposn == 'outside'
        gap = s.get('labelgap').convert(painter)

        width = bounds[2]-bounds[0]
        height = bounds[3]-bounds[1]
        halfw, halfh = width*0.5, height*0.5

        # middle angles of slices, and alignment of text outside them
        mids = N.radians(starts + 0.5*sweeps)
        aligns = []
        for mid in mids:
            cosm, sinm = math.cos(mid), math.sin(mid)
            # text goes on the side of its point away from the pie
            ah = 0 if abs(cosm) < 0.2 else (-1 if cosm > 0 else 1)
            av = 0 if abs(sinm) < 0.2 else (-1 if sinm > 0 else 1)
            aligns.append((ah, av))

        # largest radius where the slices and the text fit
        radius = min(halfw, halfh) / (1.+maxexplode)
        if showtext and outside:
            for i in range(num):
                if not texts[i]:
                    continue
                w, h = utils.Renderer(
                    painter, font, 0, 0, texts[i],
                    doc=self.document).getDimensions()
                cosm = abs(math.cos(mids[i]))
                sinm = abs(math.sin(mids[i]))
                ah, av = aligns[i]
                reach = 1.+explode[i]
                if cosm > 1e-6:
                    space = halfw - (w if ah != 0 else w*0.5)
                    radius = min(radius, (space/cosm - gap)/reach)
                if sinm > 1e-6:
                    space = halfh - (h if av != 0 else h*0.5)
                    radius = min(radius, (space/sinm - gap)/reach)
        radius = max(radius, min(width, height)*0.2)

        xc = 0.5*(bounds[0]+bounds[2])
        yc = 0.5*(bounds[1]+bounds[3])
        hole = s.hole
        pen = s.Border.makeQPenWHide(painter)
        pen.setJoinStyle(qt.Qt.PenJoinStyle.RoundJoin)
        fills = s.Fill.get('fills')

        # centres of slices (in plotter coordinates)
        centres = []
        for i in range(num):
            off = explode[i]*radius
            centres.append((
                xc + off*math.cos(mids[i]), yc - off*math.sin(mids[i]),
                mids[i]))

        # draw slices
        for i in range(num):
            if fracs[i] <= 0:
                continue
            cx, cy, mid = centres[i]
            outer = qt.QRectF(cx-radius, cy-radius, 2*radius, 2*radius)
            path = qt.QPainterPath()
            full = abs(sweeps[i]) >= 360.-1e-9
            if hole > 0:
                rin = radius*hole
                inner = qt.QRectF(cx-rin, cy-rin, 2*rin, 2*rin)
                if full:
                    path.addEllipse(outer)
                    path.addEllipse(inner)
                else:
                    path.arcMoveTo(outer, starts[i])
                    path.arcTo(outer, starts[i], sweeps[i])
                    path.arcTo(inner, starts[i]+sweeps[i], -sweeps[i])
                    path.closeSubpath()
            else:
                if full:
                    path.addEllipse(outer)
                else:
                    path.moveTo(cx, cy)
                    path.arcTo(outer, starts[i], sweeps[i])
                    path.closeSubpath()
            utils.brushExtFillPath(
                painter, fills.returnBrushExtended(i), path,
                stroke=pen, dataindex=i)

        # draw text
        if not showtext:
            return
        painter.setPen(textpen)
        for i in range(num):
            if not texts[i]:
                continue
            cx, cy, mid = centres[i]
            cosm, sinm = math.cos(mid), math.sin(mid)
            if outside:
                r = radius + gap
                ah, av = aligns[i]
            else:
                if hole > 0:
                    r = radius*(1.+hole)*0.5
                elif abs(sweeps[i]) >= 360.-1e-9:
                    r = 0.
                else:
                    r = radius*0.65
                ah = av = 0
            utils.Renderer(
                painter, font, cx + r*cosm, cy - r*sinm, texts[i],
                alignhorz=ah, alignvert=av, usefullheight=True,
                doc=self.document).render()

# allow the factory to instantiate a pie chart
document.thefactory.register(Pie)
