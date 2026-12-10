"""
Turns the world's land shapes into evenly spaced dots for the globe.

We place points evenly over a sphere (a "Fibonacci sphere") and keep the
ones that fall on land. The land outlines come from Natural Earth via the
`world-atlas` project (simulation/data/land-110m.json, public domain).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.prepared import prep


def _decode_topojson(topo: dict, name: str):
    """Minimal TopoJSON → shapely decoder (enough for world-atlas files)."""
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(indices):
        out = []
        for i in indices:
            pts = arcs[i] if i >= 0 else list(reversed(arcs[~i]))
            out.extend(pts if not out else pts[1:])
        return out

    polys = []
    for geom in topo["objects"][name]["geometries"]:
        if geom["type"] == "Polygon":
            parts = [geom["arcs"]]
        elif geom["type"] == "MultiPolygon":
            parts = geom["arcs"]
        else:
            continue
        for p in parts:
            rings = [ring(r) for r in p]
            poly = Polygon(rings[0], rings[1:]).buffer(0)
            if not poly.is_empty:
                polys.append(poly)
    return MultiPolygon([g for p in polys for g in (p.geoms if hasattr(p, "geoms") else [p])])


def land_dots(topojson_path: Path, n: int = 64000) -> list[int]:
    topo = json.loads(Path(topojson_path).read_text())
    land = prep(_decode_topojson(topo, "land"))
    golden = math.pi * (3 - math.sqrt(5))
    out: list[int] = []
    for i in range(n):
        y = 1 - (i / (n - 1)) * 2
        lat = math.degrees(math.asin(y))
        if lat < -60:          # skip Antarctica, nobody to deliver to
            continue
        lon = math.degrees((golden * i) % (2 * math.pi)) - 180
        if land.contains(Point(lon, lat)):
            # store as integers (tenths of a degree) to keep the file small
            out += [round(lat * 10), round(lon * 10)]
    return out
