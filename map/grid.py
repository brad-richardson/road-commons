"""Snaps lines to a grid and keeps each stroke once: how the pictures and the tiles of the small scales are made light."""
import numpy as np, shapely


def snap(geoms, layer, to_grid):
    """Strokes (layer, x0, y0, x1, y1) in grid cells, unique. to_grid(lon, lat) gives x and y in cells. A line shorter than a cell stays as a dot."""
    pieces, k = shapely.get_parts(geoms, return_index=True); c, i = shapely.get_coordinates(pieces, return_index=True)
    x, y = (np.nan_to_num(a, nan=-9e6, posinf=-9e6, neginf=-9e6) for a in to_grid(c[:, 0], c[:, 1]))
    q = np.column_stack([np.rint(x), np.rint(y)]).astype(np.int32); same = i[1:] == i[:-1]
    s = np.column_stack([layer[k[i[1:]]], q[:-1], q[1:]])[same]
    moved = (s[:, 1] != s[:, 3]) | (s[:, 2] != s[:, 4]); has = np.zeros(len(pieces), bool); has[i[1:][same][moved]] = True
    dots = np.r_[True, i[1:] != i[:-1]] & ~has[i]
    s = np.vstack([s[moved], np.column_stack([layer[k[i]], q, q])[dots]])
    flip = (s[:, 1] > s[:, 3]) | ((s[:, 1] == s[:, 3]) & (s[:, 2] > s[:, 4])); s[flip] = s[flip][:, [0, 3, 4, 1, 2]]
    return np.unique(s, axis=0)


def layers(theme, kind, cls):
    """0 for what is drawn in grey: limits that are no real ones, volumes given to a group of roads. Else the class, from 1."""
    return np.where(kind <= 2 if theme == "limits" else kind != 4, cls + 1, 0)
