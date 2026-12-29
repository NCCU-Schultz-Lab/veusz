#    Copyright (C) 2026 NCCU Schultz Lab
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

"""Dataset plugins for 2D data.

Scattered data:
  * Grid scattered x,y,z points onto a 2D dataset
  * Contour lines of scattered x,y,z points (no gridding)
  * Kernel density estimate (KDE) of an x,y scatter, with
    enclosed-probability maps and density levels

2D datasets:
  * Smooth (Gaussian, boxcar, median)
  * Resample / upsample
  * Transpose
  * Crop to an x/y range
  * Line profiles (row, column, or between two points)

The scattered-data plugins and the median filter need scipy. The
others only use numpy.
"""

import numpy as N

from .. import qtall as qt
from . import field
from .datasetplugin import (
    DatasetPlugin, DatasetPluginException, Dataset1D, Dataset2D,
    datasetpluginregistry)

def _(text, disambiguation=None, context='DatasetPlugin'):
    """Translate text."""
    return qt.QCoreApplication.translate(context, text, disambiguation)

_menu2d = _('2D data')

##############################################################################
# helpers

def _needScipy(what):
    """Import scipy or raise a helpful exception."""
    try:
        import scipy
    except ImportError:
        raise DatasetPluginException(
            _("%s needs the scipy Python package. "
              "Install it with 'pip install scipy' and restart Veusz.") % what)
    return scipy

def _checkName(name):
    if not name or not name.strip():
        raise DatasetPluginException(_('Invalid output dataset name'))
    return name

def _finiteXYZ(helper, fields, need_z=True):
    """Get x, y, (z) 1D arrays from fields, dropping non-finite rows."""
    x = helper.getDataset(fields['ds_x']).data
    y = helper.getDataset(fields['ds_y']).data
    arrs = [x, y]
    if need_z:
        arrs.append(helper.getDataset(fields['ds_z']).data)
    n = min(len(a) for a in arrs)
    arrs = [N.asarray(a[:n], dtype=N.float64) for a in arrs]
    ok = N.ones(n, dtype=bool)
    for a in arrs:
        ok &= N.isfinite(a)
    return [a[ok] for a in arrs]

def _autoRange(vals, minval, maxval, pad=0.):
    """Return (min, max) using values if 'Auto' given."""
    lo = N.nanmin(vals) if minval == 'Auto' else float(minval)
    hi = N.nanmax(vals) if maxval == 'Auto' else float(maxval)
    if pad:
        if minval == 'Auto':
            lo -= pad
        if maxval == 'Auto':
            hi += pad
    if not (N.isfinite(lo) and N.isfinite(hi)) or hi <= lo:
        raise DatasetPluginException(_('Invalid or empty range'))
    return lo, hi

def _centresFromRange(rng, n):
    """Pixel centres for n pixels spanning range rng (edges)."""
    return (N.arange(n) + 0.5) * ((rng[1]-rng[0])/n) + rng[0]

def _pixelCentres(ds):
    """Pixel centres (xc, yc) of a plugin Dataset2D."""
    ny, nx = ds.data.shape
    if ds.xcent is not None:
        xc = N.asarray(ds.xcent, dtype=N.float64)
    elif ds.xedge is not None:
        xe = N.asarray(ds.xedge, dtype=N.float64)
        xc = 0.5*(xe[:-1]+xe[1:])
    else:
        xc = _centresFromRange(ds.rangex, nx)
    if ds.ycent is not None:
        yc = N.asarray(ds.ycent, dtype=N.float64)
    elif ds.yedge is not None:
        ye = N.asarray(ds.yedge, dtype=N.float64)
        yc = 0.5*(ye[:-1]+ye[1:])
    else:
        yc = _centresFromRange(ds.rangey, ny)
    return xc, yc

def _pixelEdges(ds):
    """Pixel edges (xe, ye) of a plugin Dataset2D."""
    def fromcentres(c):
        if len(c) == 1:
            return N.array([c[0]-0.5, c[0]+0.5])
        return N.concatenate((
            [c[0]-0.5*(c[1]-c[0])], 0.5*(c[:-1]+c[1:]),
            [c[-1]+0.5*(c[-1]-c[-2])]))

    ny, nx = ds.data.shape
    if ds.xedge is not None:
        xe = N.asarray(ds.xedge, dtype=N.float64)
    elif ds.xcent is not None:
        xe = fromcentres(N.asarray(ds.xcent, dtype=N.float64))
    else:
        xe = N.linspace(ds.rangex[0], ds.rangex[1], nx+1)
    if ds.yedge is not None:
        ye = N.asarray(ds.yedge, dtype=N.float64)
    elif ds.ycent is not None:
        ye = fromcentres(N.asarray(ds.ycent, dtype=N.float64))
    else:
        ye = N.linspace(ds.rangey[0], ds.rangey[1], ny+1)
    return xe, ye

def _isUniform(vals):
    if len(vals) < 3:
        return True
    d = N.diff(vals)
    return N.all(N.abs(d-d[0]) <= 1e-6*N.abs(d[0]))

def _make2D(out, data, xc, yc):
    """Update plugin dataset out with data on given pixel centres.
    Uses a simple range when the centres are uniform."""
    if _isUniform(xc) and _isUniform(yc) and len(xc) > 1 and len(yc) > 1:
        dx = (xc[-1]-xc[0])/(len(xc)-1)
        dy = (yc[-1]-yc[0])/(len(yc)-1)
        if dx > 0 and dy > 0:
            out.update(
                data,
                rangex=(xc[0]-0.5*dx, xc[-1]+0.5*dx),
                rangey=(yc[0]-0.5*dy, yc[-1]+0.5*dy))
            return
    out.update(data, xcent=N.array(xc), ycent=N.array(yc))

def _ascending(xc, yc, data):
    """Return centres and data reordered to be ascending."""
    if len(xc) > 1 and xc[0] > xc[-1]:
        xc = xc[::-1]
        data = data[:, ::-1]
    if len(yc) > 1 and yc[0] > yc[-1]:
        yc = yc[::-1]
        data = data[::-1, :]
    return xc, yc, data

def _interp1dIndex(c, v):
    """For sorted centres c, return (i0, frac) for values v so that
    the value is c[i0]*(1-frac) + c[i0+1]*frac. Outside gives NaN frac."""
    v = N.asarray(v, dtype=N.float64)
    if len(c) == 1:
        i0 = N.zeros(v.shape, dtype=int)
        frac = N.where(N.isclose(v, c[0]), 0., N.nan)
        return i0, frac
    i0 = N.clip(N.searchsorted(c, v, side='right')-1, 0, len(c)-2)
    frac = (v-c[i0]) / (c[i0+1]-c[i0])
    eps = 1e-9
    frac = N.where((frac < -eps) | (frac > 1+eps) | ~N.isfinite(v), N.nan, frac)
    return i0, N.clip(frac, 0, 1)

def _sample2D(xc, yc, data, xs, ys, method='linear'):
    """Sample image (ascending centres) at points xs, ys.
    method: linear, nearest or cubic (cubic needs scipy)."""
    xs = N.asarray(xs, dtype=N.float64)
    ys = N.asarray(ys, dtype=N.float64)
    if method == 'cubic':
        _needScipy(_('Cubic interpolation'))
        from scipy.interpolate import RegularGridInterpolator
        if len(xc) < 4 or len(yc) < 4:
            raise DatasetPluginException(
                _('Cubic interpolation needs at least 4 pixels in x and y'))
        bad = ~N.isfinite(data)
        filled = data
        if bad.all():
            return N.full(xs.shape, N.nan)
        if bad.any():
            # the spline cannot take NaNs: fill them from the nearest
            # good pixel, then blank the output near them again
            from scipy.ndimage import distance_transform_edt
            idx = distance_transform_edt(
                bad, return_distances=False, return_indices=True)
            filled = data[tuple(idx)]
        interp = RegularGridInterpolator(
            (yc, xc), filled, method='cubic', bounds_error=False,
            fill_value=N.nan)
        pts = N.column_stack((ys.ravel(), xs.ravel()))
        out = interp(pts).reshape(xs.shape)
        if bad.any():
            lin = _sample2D(xc, yc, data, xs, ys, method='linear')
            out[N.isnan(lin)] = N.nan
        return out

    ix, fx = _interp1dIndex(xc, xs)
    iy, fy = _interp1dIndex(yc, ys)
    bad = N.isnan(fx) | N.isnan(fy)
    fx = N.nan_to_num(fx)
    fy = N.nan_to_num(fy)

    if method == 'nearest':
        jx = N.minimum(ix + (fx >= 0.5), len(xc)-1)
        jy = N.minimum(iy + (fy >= 0.5), len(yc)-1)
        out = data[jy, jx].astype(N.float64)
    else:
        ix1 = N.minimum(ix+1, len(xc)-1)
        iy1 = N.minimum(iy+1, len(yc)-1)
        v00 = data[iy, ix]
        v01 = data[iy, ix1]
        v10 = data[iy1, ix]
        v11 = data[iy1, ix1]
        # avoid NaN from 0*NaN for points lying exactly on a pixel
        def lerp(a, b, f):
            return N.where(f == 0, a, N.where(f == 1, b, a*(1-f) + b*f))
        out = lerp(lerp(v00, v01, fx), lerp(v10, v11, fx), fy)
    out = N.array(out, dtype=N.float64)
    out[bad] = N.nan
    return out

def _get2D(helper, name):
    ds = helper.getDataset(name, dimensions=2)
    data = N.array(ds.data, dtype=N.float64)
    if data.ndim != 2 or data.size == 0:
        raise DatasetPluginException(_('Input 2D dataset is empty'))
    return ds, data

class _OneOutput2DPlugin(DatasetPlugin):
    """Plugin with a single 2D output in field ds_out."""

    def getDatasets(self, fields):
        self.dsout = Dataset2D(_checkName(fields['ds_out']))
        return [self.dsout]

##############################################################################
# Scattered data

class GridScatteredPlugin(_OneOutput2DPlugin):
    """Interpolate scattered x,y,z points onto a regular 2D grid."""

    menu = (_menu2d, _('Grid scattered x,y,z'),)
    name = 'Grid scattered xyz'
    description_short = _(
        'Interpolate scattered x, y, z points onto a 2D dataset')
    description_full = _(
        'Interpolate scattered or unevenly spaced x, y, z points (for '
        'example uneven or partial scans) onto a regular grid, giving a 2D '
        'dataset for image and contour widgets. Linear and cubic '
        'interpolation leave cells outside the convex hull of the points '
        'blank; nearest fills everything. Use the mask distance to blank '
        'cells far from any point, so gaps in a scan are not filled in. '
        'Coordinates are scaled to a unit range before interpolating, so '
        'x and y may have very different units. Needs scipy.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_x', _('Input x dataset')),
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset('ds_z', _('Input z (value) dataset')),
            field.FieldCombo(
                'method', _('Interpolation'),
                items=('linear', 'cubic', 'nearest'),
                default='linear', editable=False),
            field.FieldInt(
                'nx', _('Number of x pixels'), default=100, minval=2,
                maxval=10000),
            field.FieldInt(
                'ny', _('Number of y pixels'), default=100, minval=2,
                maxval=10000),
            field.FieldFloatOrAuto('minx', _('Minimum x')),
            field.FieldFloatOrAuto('maxx', _('Maximum x')),
            field.FieldFloatOrAuto('miny', _('Minimum y')),
            field.FieldFloatOrAuto('maxy', _('Maximum y')),
            field.FieldFloat(
                'maskdist',
                _('Blank pixels further than this many pixels from a '
                  'point (0 = off)'),
                default=0., minval=0.),
            field.FieldDataset('ds_out', _('Output 2D dataset'), dims=2),
        ]

    def updateDatasets(self, fields, helper):
        _needScipy(self.name)
        from scipy.interpolate import griddata
        x, y, z = _finiteXYZ(helper, fields)
        if len(x) < 3:
            raise DatasetPluginException(_('Need at least 3 finite points'))

        nx, ny = fields['nx'], fields['ny']
        xr = _autoRange(x, fields['minx'], fields['maxx'])
        yr = _autoRange(y, fields['miny'], fields['maxy'])
        # pixel centres run from min to max, so points at the
        # extremes fall on pixel centres
        xc = N.linspace(xr[0], xr[1], nx)
        yc = N.linspace(yr[0], yr[1], ny)
        gx, gy = N.meshgrid(xc, yc)

        # scale coordinates to unit range for interpolation
        sx = (xr[1]-xr[0]) or 1.
        sy = (yr[1]-yr[0]) or 1.
        pts = N.column_stack(((x-xr[0])/sx, (y-yr[0])/sy))
        gpts = ((gx-xr[0])/sx, (gy-yr[0])/sy)

        method = fields['method']
        try:
            out = griddata(pts, z, gpts, method=method, fill_value=N.nan)
        except Exception as e:
            raise DatasetPluginException(
                _('Interpolation failed: %s') % str(e))

        # distance of each pixel to the nearest point, in pixels
        from scipy.spatial import cKDTree
        dx = sx/max(nx-1, 1)
        dy = sy/max(ny-1, 1)
        tree = cKDTree(N.column_stack(((x-xr[0])/dx, (y-yr[0])/dy)))
        d, near = tree.query(N.column_stack((
            ((gx-xr[0])/dx).ravel(), ((gy-yr[0])/dy).ravel())))
        d = d.reshape(gx.shape)
        near = near.reshape(gx.shape)
        out = N.array(out, dtype=N.float64)

        # pixels just outside the convex hull (e.g. edge points of a
        # regular grid with tiny noise in the coordinates) take the
        # value of the nearest point, so edges are not lost
        edge = N.isnan(out) & (d <= 0.5)
        out[edge] = z[near[edge]]

        if fields['maskdist'] > 0:
            out[d > fields['maskdist']] = N.nan

        _make2D(self.dsout, out, xc, yc)

def _autoLevels(zmin, zmax, n):
    """n levels evenly spaced strictly inside (zmin, zmax)."""
    return list(N.linspace(zmin, zmax, n+2)[1:-1])

def _triContourSegments(tx, ty, tz, tris, level):
    """Marching triangles for one level.

    Returns list of polylines (each an (n,2) array).
    """
    zt = tz[tris]                    # (ntri, 3)
    above = zt >= level
    nabove = above.sum(axis=1)
    sel = (nabove == 1) | (nabove == 2)
    tris = tris[sel]
    zt = zt[sel]
    above = above[sel]
    if len(tris) == 0:
        return []

    # edges (0,1), (1,2), (2,0); each crossing edge gives a point
    epairs = ((0, 1), (1, 2), (2, 0))
    ek = []
    px = []
    py = []
    for a, b in epairs:
        cross = above[:, a] != above[:, b]
        va = tris[:, a]
        vb = tris[:, b]
        za = zt[:, a]
        zb = zt[:, b]
        with N.errstate(invalid='ignore', divide='ignore'):
            f = (level - za) / (zb - za)
        f = N.where(cross, f, 0.)
        ek.append(N.where(
            cross, N.minimum(va, vb)*(len(tx)+1) + N.maximum(va, vb), -1))
        px.append(tx[va] + f*(tx[vb]-tx[va]))
        py.append(ty[va] + f*(ty[vb]-ty[va]))
    ek = N.column_stack(ek)
    px = N.column_stack(px)
    py = N.column_stack(py)

    # each triangle gives one segment between its two crossing edges
    order = N.argsort(ek < 0, axis=1, kind='stable')[:, :2]
    rows = N.arange(len(tris))[:, None]
    segk = ek[rows, order]           # (nseg, 2) edge keys
    segx = px[rows, order]
    segy = py[rows, order]

    # point coordinates for each edge key
    pointof = {}
    for k, xx, yy in zip(segk.ravel(), segx.ravel(), segy.ravel()):
        pointof[k] = (xx, yy)

    # adjacency: edge key -> segment indices
    adj = {}
    for i, (k0, k1) in enumerate(segk):
        adj.setdefault(k0, []).append(i)
        adj.setdefault(k1, []).append(i)

    used = N.zeros(len(segk), dtype=bool)
    lines = []

    def walk(start_seg, start_key):
        """Walk from start_key through start_seg, return list of keys."""
        keys = [start_key]
        seg = start_seg
        key = start_key
        while True:
            used[seg] = True
            k0, k1 = segk[seg]
            key = k1 if key == k0 else k0
            keys.append(key)
            nxt = [s for s in adj[key] if not used[s]]
            if not nxt:
                return keys
            seg = nxt[0]

    # start with open ends (keys with one segment), then closed loops
    starts = [k for k, s in adj.items() if len(s) == 1]
    for k in starts:
        s = adj[k][0]
        if not used[s]:
            lines.append(walk(s, k))
    for i in range(len(segk)):
        if not used[i]:
            lines.append(walk(i, segk[i][0]))

    return [N.array([pointof[k] for k in keys]) for keys in lines]

class ContourScatteredPlugin(DatasetPlugin):
    """Contour lines of scattered x,y,z points by triangulation."""

    menu = (_menu2d, _('Contour scattered x,y,z'),)
    name = 'Contour scattered xyz'
    description_short = _(
        'Contour lines of scattered x, y, z points, without gridding')
    description_full = _(
        'Compute contour lines directly from scattered (unstructured) '
        'x, y, z points using a Delaunay triangulation, as with '
        'tricontour in other packages. The output x and y datasets hold '
        'the lines, with NaN breaks between line pieces, to be drawn with '
        'an xy widget (markers off). Optionally one x, y pair per level '
        'is made, named <prefix>_x1, <prefix>_y1 and so on, so each level '
        'can be styled separately. The level of each point is also given '
        'in <prefix>_level. Long, thin triangles that bridge gaps or '
        'concave edges can be dropped with the maximum edge length, as a '
        'fraction of the data range. For filled contours, grid the points '
        'first with "Grid scattered x,y,z" and use a contour widget. '
        'Needs scipy.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_x', _('Input x dataset')),
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset('ds_z', _('Input z (value) dataset')),
            field.FieldFloatList(
                'levels', _('Contour levels (blank for automatic)')),
            field.FieldInt(
                'numlevels', _('Number of automatic levels'), default=5,
                minval=1, maxval=1000),
            field.FieldFloat(
                'maxedge',
                _('Drop triangles with an edge longer than this fraction '
                  'of the range (0 = off)'),
                default=0., minval=0.),
            field.FieldBool(
                'perlevel', _('Also output x, y datasets for each level'),
                default=False),
            field.FieldText(
                'ds_out', _('Output dataset prefix'), default='contour'),
        ]

    def _levels(self, fields, z=None):
        levels = list(fields['levels'])
        if levels:
            return sorted(levels)
        if z is None:
            return [None]*fields['numlevels']
        return _autoLevels(N.nanmin(z), N.nanmax(z), fields['numlevels'])

    def getDatasets(self, fields):
        prefix = _checkName(fields['ds_out']).strip()
        self.dsx = Dataset1D(prefix + '_x')
        self.dsy = Dataset1D(prefix + '_y')
        self.dslev = Dataset1D(prefix + '_level')
        self.perlevel = []
        out = [self.dsx, self.dsy, self.dslev]
        if fields['perlevel']:
            for i in range(len(self._levels(fields))):
                px = Dataset1D('%s_x%i' % (prefix, i+1))
                py = Dataset1D('%s_y%i' % (prefix, i+1))
                self.perlevel.append((px, py))
                out += [px, py]
        return out

    def updateDatasets(self, fields, helper):
        _needScipy(self.name)
        from scipy.spatial import Delaunay, QhullError

        x, y, z = _finiteXYZ(helper, fields)
        if len(x) < 3:
            raise DatasetPluginException(_('Need at least 3 finite points'))

        # triangulate in scaled coordinates, so units do not matter
        sx = (N.ptp(x) or 1.)
        sy = (N.ptp(y) or 1.)
        xs = (x-x.min())/sx
        ys = (y-y.min())/sy
        try:
            tri = Delaunay(N.column_stack((xs, ys)))
        except (QhullError, ValueError) as e:
            raise DatasetPluginException(
                _('Triangulation failed (are the points collinear?): %s')
                % str(e).split('\n')[0])
        tris = tri.simplices

        if fields['maxedge'] > 0:
            p = N.column_stack((xs, ys))
            def elen(a, b):
                return N.hypot(*(p[tris[:, a]]-p[tris[:, b]]).T)
            longest = N.maximum.reduce((elen(0, 1), elen(1, 2), elen(2, 0)))
            tris = tris[longest <= fields['maxedge']]

        levels = self._levels(fields, z)
        allx, ally, alll = [], [], []
        for i, lev in enumerate(levels):
            lines = _triContourSegments(x, y, z, tris, lev)
            lx, ly = [], []
            for ln in lines:
                lx += list(ln[:, 0]) + [N.nan]
                ly += list(ln[:, 1]) + [N.nan]
            allx += lx
            ally += ly
            alll += [lev]*len(lx)
            if i < len(self.perlevel):
                self.perlevel[i][0].update(data=lx)
                self.perlevel[i][1].update(data=ly)

        self.dsx.update(data=allx)
        self.dsy.update(data=ally)
        self.dslev.update(data=alll)

def enclosedProbability(density):
    """Convert a density image to the fraction of the total enclosed
    by the contour through each pixel (highest density first).

    A contour at value p of the result encloses fraction p of the
    total. NaN pixels stay NaN.
    """
    vals = N.ravel(density)
    ok = N.isfinite(vals)
    out = N.full(vals.shape, N.nan)
    v = vals[ok]
    if len(v) == 0 or N.sum(v) <= 0:
        return out.reshape(density.shape)
    order = N.argsort(v)[::-1]
    cum = N.cumsum(v[order])
    cum /= cum[-1]
    # pixels with equal density get the same (largest) value
    sv = v[order]
    lastsame = N.concatenate((sv[1:] != sv[:-1], [True]))
    # index of the last element of each run of equal values
    idx = N.minimum.accumulate(
        N.where(lastsame, N.arange(len(sv)), len(sv)-1)[::-1])[::-1]
    res = N.empty(len(v))
    res[order] = cum[idx]
    out[ok] = res
    return out.reshape(density.shape)

def densityLevels(density, fractions):
    """Density values whose contours enclose the given fractions
    of the total (highest density first)."""
    v = N.ravel(density)
    v = N.sort(v[N.isfinite(v)])[::-1]
    if len(v) == 0 or N.sum(v) <= 0:
        return [N.nan]*len(fractions)
    cum = N.cumsum(v)
    cum /= cum[-1]
    out = []
    for f in fractions:
        i = N.searchsorted(cum, f)
        out.append(v[min(i, len(v)-1)])
    return out

def pointsEnclosedProbability(density, ptdens, ptweights):
    """Fraction of points (weighted) whose density is at least the
    density of each pixel, i.e. the fraction of points enclosed by the
    contour through that pixel."""
    order = N.argsort(ptdens)
    pd = ptdens[order]
    # weight of points with density >= value, from the top
    cw = N.cumsum(ptweights[order][::-1])[::-1]
    cw = N.concatenate((cw, [0.])) / cw[0]
    idx = N.searchsorted(pd, N.ravel(density), side='left')
    # pixels denser than every point enclose nothing (0); less dense
    # than every point enclose everything (1)
    return cw[idx].reshape(density.shape)

def pointsDensityLevels(ptdens, ptweights, fractions):
    """Density levels enclosing the given fractions of the points."""
    order = N.argsort(ptdens)[::-1]
    pd = ptdens[order]
    cw = N.cumsum(ptweights[order])
    cw /= cw[-1]
    out = []
    for f in fractions:
        i = min(N.searchsorted(cw, f), len(pd)-1)
        out.append(pd[i])
    return out

# limits on the KDE output grid, and on pixels times points
_KDE_MAXCELLS = 4000000
_KDE_MAXWORK = 2e9

class KDEDensityPlugin(DatasetPlugin):
    """Kernel density estimate of a 2D scatter."""

    menu = (_menu2d, _('Density of scatter (KDE)'),)
    name = 'KDE density 2D'
    description_short = _(
        'Smooth density map (Gaussian KDE) of x, y points')
    description_full = _(
        'Compute a smooth density map of an x, y scatter with a Gaussian '
        'kernel density estimate (scipy.stats.gaussian_kde), optionally '
        'weighted. The output is either the density, or the enclosed '
        'probability: the fraction of points inside the contour through '
        'each pixel. Contour the enclosed probability at 0.68 and 0.95 to '
        'draw the regions holding 68% and 95% of the points. The fraction '
        'can count the input points themselves (default) or the smoothed '
        'density, which encloses slightly more points as the kernel '
        'broadens the distribution (in 2D, 1, 2 '
        'and 3 sigma of a Gaussian enclose 0.393, 0.865 and 0.989). The '
        'density values at the requested fractions are also put into a 1D '
        'dataset, for use as manual contour levels on a density map. The '
        'range is padded by 3 bandwidths when automatic, so that the '
        'enclosed fractions are accurate. Needs scipy.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_x', _('Input x dataset')),
            field.FieldDataset('ds_y', _('Input y dataset')),
            field.FieldDataset(
                'ds_w', _('Weights dataset (optional)')),
            field.FieldCombo(
                'bandwidth', _('Bandwidth (scott, silverman or a factor)'),
                items=('scott', 'silverman'), default='scott',
                editable=True),
            field.FieldInt(
                'nx', _('Number of x pixels'), default=100, minval=2,
                maxval=5000),
            field.FieldInt(
                'ny', _('Number of y pixels'), default=100, minval=2,
                maxval=5000),
            field.FieldFloatOrAuto('minx', _('Minimum x')),
            field.FieldFloatOrAuto('maxx', _('Maximum x')),
            field.FieldFloatOrAuto('miny', _('Minimum y')),
            field.FieldFloatOrAuto('maxy', _('Maximum y')),
            field.FieldCombo(
                'mode', _('Output'),
                items=('Density', 'Enclosed probability'),
                default='Density', editable=False),
            field.FieldCombo(
                'probfrom', _('Enclosed fraction counts'),
                items=('Points', 'Density'),
                default='Points', editable=False),
            field.FieldFloatList(
                'fractions', _('Fractions enclosed for levels dataset'),
                default=(0.68, 0.95)),
            field.FieldDataset('ds_out', _('Output 2D dataset'), dims=2),
            field.FieldDataset(
                'ds_levels', _('Output density levels (optional)')),
        ]

    def getDatasets(self, fields):
        self.dsout = Dataset2D(_checkName(fields['ds_out']))
        out = [self.dsout]
        self.dslev = None
        if fields['ds_levels'].strip():
            self.dslev = Dataset1D(fields['ds_levels'].strip())
            out.append(self.dslev)
        return out

    def updateDatasets(self, fields, helper):
        _needScipy(self.name)
        from scipy.stats import gaussian_kde

        x = N.asarray(helper.getDataset(fields['ds_x']).data, dtype=float)
        y = N.asarray(helper.getDataset(fields['ds_y']).data, dtype=float)
        n = min(len(x), len(y))
        x, y = x[:n], y[:n]
        w = None
        if fields['ds_w'].strip():
            w = N.asarray(
                helper.getDataset(fields['ds_w'].strip()).data, dtype=float)
            n = min(n, len(w))
            x, y, w = x[:n], y[:n], w[:n]
        ok = N.isfinite(x) & N.isfinite(y)
        if w is not None:
            ok &= N.isfinite(w) & (w >= 0)
            w = w[ok]
        x, y = x[ok], y[ok]
        if len(x) < 3:
            raise DatasetPluginException(_('Need at least 3 finite points'))

        bw = fields['bandwidth'].strip()
        if bw not in ('scott', 'silverman'):
            try:
                bw = float(bw)
            except ValueError:
                raise DatasetPluginException(
                    _("Bandwidth should be 'scott', 'silverman' or a number"))
            if bw <= 0:
                raise DatasetPluginException(_('Bandwidth must be positive'))

        try:
            kde = gaussian_kde(N.vstack((x, y)), bw_method=bw, weights=w)
        except Exception as e:
            raise DatasetPluginException(
                _('KDE failed (are the points all on a line?): %s') % str(e))

        sd = N.sqrt(N.diag(kde.covariance))
        xr = _autoRange(x, fields['minx'], fields['maxx'], pad=3*sd[0])
        yr = _autoRange(y, fields['miny'], fields['maxy'], pad=3*sd[1])
        nx, ny = fields['nx'], fields['ny']
        # each output pixel is evaluated against every point, so keep
        # the work (and memory) within reach
        if nx*ny > _KDE_MAXCELLS:
            raise DatasetPluginException(
                _('Output grid is too large (%i by %i); use at most %i '
                  'pixels in total') % (nx, ny, _KDE_MAXCELLS))
        if float(nx*ny)*len(x) > _KDE_MAXWORK:
            raise DatasetPluginException(
                _('Too much work: %i pixels against %i points. Use fewer '
                  'pixels or fewer points') % (nx*ny, len(x)))
        xc = _centresFromRange(xr, nx)
        yc = _centresFromRange(yr, ny)
        gx, gy = N.meshgrid(xc, yc)
        dens = kde(N.vstack((gx.ravel(), gy.ravel()))).reshape(gx.shape)

        fracs = [f for f in fields['fractions'] if 0 < f <= 1]
        if fields['probfrom'] == 'Points':
            # fraction of the points (weighted) lying above each density,
            # using up to 5000 points for speed
            if len(x) > 5000:
                sel = N.random.default_rng(0).choice(
                    len(x), 5000, replace=False)
            else:
                sel = slice(None)
            pd = kde(N.vstack((x[sel], y[sel])))
            pw = N.ones(len(pd)) if w is None else w[sel]
            probmap = pointsEnclosedProbability(dens, pd, pw)
            levels = pointsDensityLevels(pd, pw, fracs)
        else:
            probmap = None
            levels = densityLevels(dens, fracs)

        if fields['mode'] == 'Enclosed probability':
            out = probmap if probmap is not None else enclosedProbability(dens)
        else:
            out = dens
        self.dsout.update(out, rangex=xr, rangey=yr)

        if self.dslev is not None:
            self.dslev.update(data=levels)

##############################################################################
# 2D dataset operations

def _nanFilter(data, kernfn):
    """Apply a linear filter ignoring NaNs (normalised convolution)."""
    ok = N.isfinite(data)
    filled = N.where(ok, data, 0.)
    num = kernfn(filled)
    den = kernfn(ok.astype(N.float64))
    with N.errstate(invalid='ignore', divide='ignore'):
        out = num / den
    out[den < 1e-8] = N.nan
    return out

def _convolve1d(data, kern, axis):
    """Convolve along axis with a symmetric kernel, zero outside."""
    data = N.moveaxis(data, axis, -1)
    h = len(kern)//2
    padded = N.pad(data, [(0, 0)]*(data.ndim-1) + [(h, h)])
    out = N.zeros(data.shape)
    n = data.shape[-1]
    for i, k in enumerate(kern):
        out += k * padded[..., i:i+n]
    return N.moveaxis(out, -1, axis)

def _gaussKernel(sigma):
    h = max(int(N.ceil(4*sigma)), 1)
    k = N.exp(-0.5*(N.arange(-h, h+1)/sigma)**2)
    return k/k.sum()

def _boxKernel(width):
    w = max(int(round(width)), 1)
    if w % 2 == 0:
        w += 1
    return N.ones(w)/w

class Smooth2DPlugin(_OneOutput2DPlugin):
    """Smooth a 2D dataset."""

    menu = (_menu2d, _('Smooth'),)
    name = 'Smooth 2D'
    description_short = _('Smooth a 2D dataset (Gaussian, boxcar, median)')
    description_full = _(
        'Smooth a 2D dataset with a Gaussian (width given as sigma in '
        'pixels), a boxcar (moving average, width in pixels) or a median '
        'filter (width in pixels). Missing (NaN) pixels are ignored and '
        'stay missing, and edges are not pulled towards zero. A width of 0 '
        'leaves that direction unsmoothed. The median filter needs scipy.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_in', _('Input 2D dataset'), dims=2),
            field.FieldCombo(
                'filter', _('Filter'),
                items=('Gaussian', 'Boxcar', 'Median'),
                default='Gaussian', editable=False),
            field.FieldFloat(
                'widthx', _('Width in x (pixels)'), default=1., minval=0.),
            field.FieldFloat(
                'widthy', _('Width in y (pixels)'), default=1., minval=0.),
            field.FieldBool(
                'keepnan', _('Keep missing pixels missing'), default=True),
            field.FieldDataset('ds_out', _('Output 2D dataset'), dims=2),
        ]

    def updateDatasets(self, fields, helper):
        ds, data = _get2D(helper, fields['ds_in'])
        wx, wy = fields['widthx'], fields['widthy']
        filt = fields['filter']

        if filt == 'Median':
            _needScipy(_('The median filter'))
            from scipy.ndimage import generic_filter, rank_filter
            sx = max(int(round(wx)), 1)
            sy = max(int(round(wy)), 1)
            if N.all(N.isfinite(data)):
                # fast compiled filter when there are no gaps to skip
                # (an even window takes the mean of the middle two,
                # as numpy's median does)
                n = sx*sy
                out = rank_filter(
                    data, n//2, size=(sy, sx), mode='nearest')
                if n % 2 == 0:
                    out = 0.5*(out + rank_filter(
                        data, n//2-1, size=(sy, sx), mode='nearest'))
            else:
                # slower, but leaves out the missing values
                import warnings
                with N.errstate(all='ignore'), warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    out = generic_filter(
                        data, N.nanmedian, size=(sy, sx), mode='nearest')
        else:
            if filt == 'Gaussian':
                kx = _gaussKernel(wx) if wx > 0 else None
                ky = _gaussKernel(wy) if wy > 0 else None
            else:
                kx = _boxKernel(wx) if wx > 0 else None
                ky = _boxKernel(wy) if wy > 0 else None

            def kern(a):
                if kx is not None:
                    a = _convolve1d(a, kx, 1)
                if ky is not None:
                    a = _convolve1d(a, ky, 0)
                return a
            out = _nanFilter(data, kern)

        if fields['keepnan']:
            out[~N.isfinite(data)] = N.nan

        self.dsout.update(
            out, rangex=ds.rangex, rangey=ds.rangey,
            xedge=ds.xedge, yedge=ds.yedge, xcent=ds.xcent, ycent=ds.ycent)

class Resample2DPlugin(_OneOutput2DPlugin):
    """Resample/upsample a 2D dataset."""

    menu = (_menu2d, _('Resample / upsample'),)
    name = 'Resample 2D'
    description_short = _('Resample or upsample a 2D dataset onto a new grid')
    description_full = _(
        'Interpolate a 2D dataset onto a new regular grid, given either '
        'as a factor (2 doubles the pixels in each direction) or as a '
        'number of pixels. The new grid spans the centres of the first and '
        'last input pixels, so no values are extrapolated. Works with '
        'uneven input grids, giving an even output grid. Linear and '
        'nearest use numpy; cubic needs scipy.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_in', _('Input 2D dataset'), dims=2),
            field.FieldCombo(
                'method', _('Interpolation'),
                items=('linear', 'nearest', 'cubic'),
                default='linear', editable=False),
            field.FieldFloat(
                'factor', _('Scale factor (used if pixel counts are 0)'),
                default=2., minval=0.01, maxval=100.),
            field.FieldInt(
                'nx', _('Number of x pixels (0 = use factor)'), default=0,
                minval=0, maxval=10000),
            field.FieldInt(
                'ny', _('Number of y pixels (0 = use factor)'), default=0,
                minval=0, maxval=10000),
            field.FieldDataset('ds_out', _('Output 2D dataset'), dims=2),
        ]

    def updateDatasets(self, fields, helper):
        ds, data = _get2D(helper, fields['ds_in'])
        xc, yc = _pixelCentres(ds)
        xc, yc, data = _ascending(xc, yc, data)
        ny0, nx0 = data.shape
        if nx0 < 2 or ny0 < 2:
            raise DatasetPluginException(
                _('Input needs at least 2 pixels in x and y'))

        f = fields['factor']
        # keep the pixel spacing ratio: n-1 intervals scale by factor
        nx = fields['nx'] or max(int(round((nx0-1)*f))+1, 2)
        ny = fields['ny'] or max(int(round((ny0-1)*f))+1, 2)
        if nx*ny > 50e6:
            raise DatasetPluginException(_('Output grid is too large'))

        nxc = N.linspace(xc[0], xc[-1], nx)
        nyc = N.linspace(yc[0], yc[-1], ny)
        gx, gy = N.meshgrid(nxc, nyc)
        out = _sample2D(xc, yc, data, gx, gy, method=fields['method'])
        _make2D(self.dsout, out, nxc, nyc)

class Transpose2DPlugin(_OneOutput2DPlugin):
    """Transpose a 2D dataset, swapping x and y."""

    menu = (_menu2d, _('Transpose'),)
    name = 'Transpose 2D'
    description_short = _('Swap the x and y axes of a 2D dataset')
    description_full = _(
        'Transpose a 2D dataset, so that x becomes y and y becomes x, '
        'keeping the pixel coordinates.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_in', _('Input 2D dataset'), dims=2),
            field.FieldDataset('ds_out', _('Output 2D dataset'), dims=2),
        ]

    def updateDatasets(self, fields, helper):
        ds, data = _get2D(helper, fields['ds_in'])
        self.dsout.update(
            N.transpose(data).copy(),
            rangex=ds.rangey, rangey=ds.rangex,
            xedge=ds.yedge, yedge=ds.xedge,
            xcent=ds.ycent, ycent=ds.xcent)

class Crop2DPlugin(_OneOutput2DPlugin):
    """Crop a 2D dataset to a range in x and y."""

    menu = (_menu2d, _('Crop / slice'),)
    name = 'Crop 2D'
    description_short = _('Cut out a region of a 2D dataset')
    description_full = _(
        'Keep only the pixels of a 2D dataset whose centres lie inside the '
        'given x and y ranges (Auto keeps that side), keeping their '
        'coordinates. Optionally keep every Nth pixel.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_in', _('Input 2D dataset'), dims=2),
            field.FieldFloatOrAuto('minx', _('Minimum x')),
            field.FieldFloatOrAuto('maxx', _('Maximum x')),
            field.FieldFloatOrAuto('miny', _('Minimum y')),
            field.FieldFloatOrAuto('maxy', _('Maximum y')),
            field.FieldInt(
                'stepx', _('Keep every Nth pixel in x'), default=1,
                minval=1),
            field.FieldInt(
                'stepy', _('Keep every Nth pixel in y'), default=1,
                minval=1),
            field.FieldDataset('ds_out', _('Output 2D dataset'), dims=2),
        ]

    def updateDatasets(self, fields, helper):
        ds, data = _get2D(helper, fields['ds_in'])
        xc, yc = _pixelCentres(ds)
        xe, ye = _pixelEdges(ds)

        def sel(c, lo, hi, step):
            keep = N.ones(len(c), dtype=bool)
            if lo != 'Auto':
                keep &= c >= lo
            if hi != 'Auto':
                keep &= c <= hi
            idx = N.nonzero(keep)[0][::step]
            if len(idx) == 0:
                raise DatasetPluginException(_('No pixels in the range'))
            return idx

        ix = sel(xc, fields['minx'], fields['maxx'], fields['stepx'])
        iy = sel(yc, fields['miny'], fields['maxy'], fields['stepy'])
        out = data[N.ix_(iy, ix)]

        if fields['stepx'] == 1 and fields['stepy'] == 1:
            # contiguous: keep exact pixel edges
            self.dsout.update(
                out,
                xedge=xe[ix[0]:ix[-1]+2], yedge=ye[iy[0]:iy[-1]+2])
        else:
            _make2D(self.dsout, out, xc[ix], yc[iy])

class LineProfile2DPlugin(DatasetPlugin):
    """Extract a line profile from a 2D dataset."""

    menu = (_menu2d, _('Line profile'),)
    name = 'Line profile 2D'
    description_short = _('Extract a 1D profile (cut) from a 2D dataset')
    description_full = _(
        'Extract values along a line through a 2D dataset. Horizontal cuts '
        'run along x at a given y, vertical cuts run along y at a given x, '
        'and a free line runs from (x1, y1) to (x2, y2). For horizontal '
        'and vertical cuts a band width can be given, to average all rows '
        '(or columns) whose centres lie within half the width of the line; '
        'with 0, values are interpolated at the exact position. Outputs the '
        'position along the cut (x, y, or distance from the start), the '
        'values, and the x and y coordinates of each sample.')

    def __init__(self):
        self.fields = [
            field.FieldDataset('ds_in', _('Input 2D dataset'), dims=2),
            field.FieldCombo(
                'mode', _('Cut'),
                items=('Horizontal (constant y)', 'Vertical (constant x)',
                       'Between two points'),
                default='Horizontal (constant y)', editable=False),
            field.FieldFloat(
                'pos', _('Position of horizontal/vertical cut'),
                default=0.),
            field.FieldFloat(
                'width', _('Band width to average (0 = none)'),
                default=0., minval=0.),
            field.FieldFloat('x1', _('Start x (two points)'), default=0.),
            field.FieldFloat('y1', _('Start y (two points)'), default=0.),
            field.FieldFloat('x2', _('End x (two points)'), default=1.),
            field.FieldFloat('y2', _('End y (two points)'), default=1.),
            field.FieldInt(
                'npts', _('Number of samples (two points; 0 = auto)'),
                default=0, minval=0, maxval=1000000),
            field.FieldCombo(
                'method', _('Interpolation'),
                items=('linear', 'nearest', 'cubic'),
                default='linear', editable=False),
            field.FieldText(
                'ds_out', _('Output dataset prefix'), default='profile'),
        ]

    def getDatasets(self, fields):
        prefix = _checkName(fields['ds_out']).strip()
        self.dspos = Dataset1D(prefix + '_pos')
        self.dsval = Dataset1D(prefix + '_val')
        self.dsx = Dataset1D(prefix + '_x')
        self.dsy = Dataset1D(prefix + '_y')
        return [self.dspos, self.dsval, self.dsx, self.dsy]

    def updateDatasets(self, fields, helper):
        ds, data = _get2D(helper, fields['ds_in'])
        xc, yc = _pixelCentres(ds)
        xc, yc, data = _ascending(xc, yc, data)
        mode = fields['mode']
        method = fields['method']
        width = fields['width']
        pos = fields['pos']

        if mode.startswith('Horizontal') or mode.startswith('Vertical'):
            horiz = mode.startswith('Horizontal')
            if not horiz:
                # swap axes and treat as horizontal
                data = data.T
                xc, yc = yc, xc
            if width > 0:
                rows = N.nonzero(N.abs(yc-pos) <= 0.5*width)[0]
                if len(rows) == 0:
                    raise DatasetPluginException(
                        _('No pixels within the band'))
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    vals = N.nanmean(data[rows, :], axis=0)
            else:
                vals = _sample2D(
                    xc, yc, data, xc, N.full(len(xc), pos), method=method)
            along = N.array(xc)
            across = N.full(len(xc), pos)
            if horiz:
                sx, sy = along, across
            else:
                sx, sy = across, along
            p = along
        else:
            x1, y1, x2, y2 = (
                fields['x1'], fields['y1'], fields['x2'], fields['y2'])
            length = N.hypot(x2-x1, y2-y1)
            if length == 0:
                raise DatasetPluginException(
                    _('Start and end points are the same'))
            n = fields['npts']
            if n <= 0:
                # about one sample per pixel along the line
                dx = N.median(N.diff(xc)) if len(xc) > 1 else 1.
                dy = N.median(N.diff(yc)) if len(yc) > 1 else 1.
                n = int(N.hypot((x2-x1)/dx, (y2-y1)/dy)) + 1
                n = min(max(n, 2), 100000)
            t = N.linspace(0, 1, n)
            sx = x1 + t*(x2-x1)
            sy = y1 + t*(y2-y1)
            vals = _sample2D(xc, yc, data, sx, sy, method=method)
            p = t*length

        self.dspos.update(data=p)
        self.dsval.update(data=vals)
        self.dsx.update(data=sx)
        self.dsy.update(data=sy)

datasetpluginregistry += [
    GridScatteredPlugin,
    ContourScatteredPlugin,
    KDEDensityPlugin,
    Smooth2DPlugin,
    Resample2DPlugin,
    Transpose2DPlugin,
    Crop2DPlugin,
    LineProfile2DPlugin,
]
